#!/usr/bin/env python3
import math, fcntl, socket, struct
import argparse, csv, hashlib, json, os, secrets, sqlite3, subprocess, sys, time, uuid, shutil, tempfile, threading, re, datetime, zipfile, posixpath
from urllib.parse import parse_qs, unquote
from xml.etree import ElementTree as ET
from pathlib import Path
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlparse
from contextlib import contextmanager, closing
from collections import Counter, defaultdict
import recovery
from indexer import scan, scan_folders
from ebook import ebook_path, read_book, MAX_CHAPTERS
import library_features as features
import outline_ai, signal
import reading_stats
import study_tools
import pdf_ink
import importlib.util

def xdg(k, fallback):
    p=Path(os.environ.get(k,'') or Path.home()/fallback)
    return p if p.is_absolute() else Path.home()/fallback
APP=Path(__file__).resolve().parent
STATE=xdg('XDG_STATE_HOME','.local/state')/'library'
CONFIG=xdg('XDG_CONFIG_HOME','.config')/'library'/'config.json'
DB=STATE/'library.sqlite3'
STATUSES=['Не начато','В процессе','Завершено','Отложено']

def config(): return json.loads(CONFIG.read_text())
def base():
    conf=config();root=Path(conf['base']).resolve()
    recovery.library_mount(root,conf.get('library_mount',recovery.AUTO_LIBRARY_MOUNT))
    return root
def port(): return int(config().get('port',18764))
def encode(x): return json.dumps(x,ensure_ascii=False,separators=(',',':'))
def safe(x): return encode(x).replace('<','\\u003c').replace('>','\\u003e').replace('&','\\u0026')
@contextmanager
def connect():
    with recovery.data_access(STATE,DB):
        with _connect() as c:
            yield c

@contextmanager
def _connect():
    STATE.mkdir(parents=True,exist_ok=True,mode=0o700)
    with closing(sqlite3.connect(DB,timeout=30)) as c, c:
        c.row_factory=sqlite3.Row
        c.execute('PRAGMA journal_mode=WAL')
        c.executescript('''CREATE TABLE IF NOT EXISTS items(id TEXT PRIMARY KEY,path TEXT NOT NULL,legacy TEXT NOT NULL,hash TEXT,mtime INTEGER,size INTEGER,payload TEXT NOT NULL,present INTEGER NOT NULL DEFAULT 1);
        CREATE INDEX IF NOT EXISTS item_path ON items(path); CREATE INDEX IF NOT EXISTS item_hash ON items(hash);
        CREATE TABLE IF NOT EXISTS folders(path TEXT PRIMARY KEY,payload TEXT NOT NULL);
        CREATE TABLE IF NOT EXISTS progress(id TEXT PRIMARY KEY,status TEXT,detail TEXT NOT NULL);
        CREATE TABLE IF NOT EXISTS reader_bookmarks(id TEXT NOT NULL,page INTEGER NOT NULL,label TEXT NOT NULL,created INTEGER NOT NULL,PRIMARY KEY(id,page));
        CREATE TABLE IF NOT EXISTS reader_positions(id TEXT PRIMARY KEY,page INTEGER NOT NULL,zoom TEXT NOT NULL,updated INTEGER NOT NULL);
        CREATE TABLE IF NOT EXISTS ebook_positions(id TEXT PRIMARY KEY,chapter INTEGER NOT NULL,offset REAL NOT NULL,progress REAL NOT NULL,updated INTEGER NOT NULL);
        CREATE TABLE IF NOT EXISTS annotations(book TEXT NOT NULL,id TEXT NOT NULL,unit INTEGER NOT NULL,start INTEGER NOT NULL,end INTEGER NOT NULL,quote TEXT NOT NULL,kind TEXT NOT NULL,color TEXT NOT NULL,note TEXT NOT NULL,created INTEGER NOT NULL,updated INTEGER NOT NULL,PRIMARY KEY(book,id));
        CREATE TABLE IF NOT EXISTS ebook_bookmarks(id TEXT NOT NULL,chapter INTEGER NOT NULL,offset REAL NOT NULL,created INTEGER NOT NULL,PRIMARY KEY(id,chapter));
        CREATE TABLE IF NOT EXISTS generated_outlines(book TEXT NOT NULL,signature TEXT NOT NULL,pages INTEGER NOT NULL,payload TEXT NOT NULL,PRIMARY KEY(book,signature));
        CREATE TABLE IF NOT EXISTS outline_drafts(book TEXT NOT NULL,signature TEXT NOT NULL,pages INTEGER NOT NULL,revision TEXT NOT NULL,payload TEXT NOT NULL,base_payload TEXT NOT NULL,PRIMARY KEY(book,signature));
        CREATE TABLE IF NOT EXISTS reader_regions(book TEXT NOT NULL,signature TEXT NOT NULL,id TEXT NOT NULL,page INTEGER NOT NULL,x REAL NOT NULL,y REAL NOT NULL,w REAL NOT NULL,h REAL NOT NULL,label TEXT NOT NULL,PRIMARY KEY(book,signature,id));
        CREATE TABLE IF NOT EXISTS ocr_pages(book TEXT NOT NULL,signature TEXT NOT NULL,page INTEGER NOT NULL,language TEXT NOT NULL,payload TEXT NOT NULL,updated INTEGER NOT NULL,PRIMARY KEY(book,signature,page));
        CREATE TABLE IF NOT EXISTS annotation_segments(book TEXT NOT NULL,id TEXT NOT NULL,segments TEXT NOT NULL,PRIMARY KEY(book,id));
        CREATE TABLE IF NOT EXISTS bookmark_notes(book TEXT NOT NULL,unit INTEGER NOT NULL,note TEXT NOT NULL,updated INTEGER NOT NULL,PRIMARY KEY(book,unit));
        CREATE TABLE IF NOT EXISTS settings(key TEXT PRIMARY KEY,value TEXT NOT NULL);
        INSERT OR IGNORE INTO settings VALUES('revision','0'); INSERT OR IGNORE INTO settings VALUES('preferences','{}');''')
        c.executescript(features.SCHEMA)
        c.executescript(reading_stats.SCHEMA)
        c.executescript(study_tools.SCHEMA)
        c.executescript(pdf_ink.SCHEMA)
        c.executescript("""BEGIN IMMEDIATE;
        CREATE TABLE IF NOT EXISTS ebook_marks_v2(id TEXT NOT NULL,chapter INTEGER NOT NULL,position INTEGER NOT NULL,created INTEGER NOT NULL,note TEXT NOT NULL DEFAULT '',updated INTEGER NOT NULL,PRIMARY KEY(id,chapter,position));
        INSERT OR IGNORE INTO ebook_marks_v2
        SELECT b.id,b.chapter,CAST(round(b.offset*1000000) AS INTEGER),b.created,coalesce(n.note,''),coalesce(n.updated,b.created)
        FROM ebook_bookmarks b LEFT JOIN bookmark_notes n ON n.book=b.id AND n.unit=b.chapter
        WHERE NOT EXISTS(SELECT 1 FROM settings WHERE key='ebook_marks_v2_migrated');
        INSERT OR IGNORE INTO settings VALUES('ebook_marks_v2_migrated','1');
        COMMIT;""")
        yield c

def digest(p):
    h=hashlib.sha256()
    with p.open('rb') as f:
        for chunk in iter(lambda:f.read(1024*1024),b''): h.update(chunk)
    return h.hexdigest()

def refresh():
    if DB!=STATE/'library.sqlite3':
        return _refresh()
    recovery.assert_idle(STATE)
    STATE.mkdir(parents=True,exist_ok=True,mode=0o700)
    with (STATE/'launch.lock').open('a') as lock:
        try:fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        except BlockingIOError as exc:raise ValueError('Libra launch or maintenance active; retry refresh') from exc
        recovery.assert_idle(STATE)
        return _refresh()

def refresh_catalog(obj):
    # Reuse the locked local refresh operation; no user-supplied paths or commands.
    if obj != {}:
        raise ValueError('Недопустимые параметры обновления каталога')
    refresh()
    return {'ok':True}

def assign_unmatched(prior,prepared,currentpaths,used):
    """Match moved items only when the old and new identity groups are unique."""
    def key(legacy,digest):
        return ('hash',digest) if digest is not None else ('legacy',legacy)
    candidates=defaultdict(list)
    for old in prior:
        if old['id'] not in used and old['path'] not in currentpaths:
            candidates[key(old['legacy'],old['hash'])].append(old['id'])
    counts=Counter(key(row['id'],digest) for row,_,digest,ident in prepared if not ident)
    for i,(row,st,digest,ident) in enumerate(prepared):
        if ident:continue
        group=key(row['id'],digest)
        old=candidates.get(group,())
        ident=old[0] if len(old)==1 and counts[group]==1 else str(uuid.uuid4())
        prepared[i]=(row,st,digest,ident)
    return prepared

def _refresh():
    root=base()
    for n in ('Books','Courses'):
        if not (root/n).is_dir() or (root/n).is_symlink(): raise RuntimeError('Missing library root: '+n)
    entries=scan(root,APP/'library-rename-plan.tsv'); folders=scan_folders(root)
    with connect() as c:
        c.execute('BEGIN IMMEDIATE')
        prior=[dict(r) for r in c.execute('SELECT * FROM items')]
        bypath={r['path']:r for r in prior if r['present']}; used=set(); prepared=[]
        currentpaths={r['path'] for r in entries}
        for r in entries:
            p=root/r['path']; st=p.stat(); old=bypath.get(r['path']); h=None
            if r['kind']!='Course':
                h=old['hash'] if old and old['legacy']==r['id'] and old['mtime']==st.st_mtime_ns and old['size']==st.st_size and old['hash'] else digest(p)
                after=p.stat()
                if (st.st_size,st.st_mtime_ns,st.st_ino)!=(after.st_size,after.st_mtime_ns,after.st_ino): raise RuntimeError('File changed during scan: '+str(p))
            same=old and ((h is not None and h==old['hash']) or (h is None and old['legacy']==r['id']))
            if same: ident=old['id'];used.add(ident)
            else: ident=None
            prepared.append((r,st,h,ident))
        assign_unmatched(prior,prepared,currentpaths,used)
        prior_by_id={row['id']:row for row in prior}
        c.execute('UPDATE items SET present=0')
        for r,st,h,ident in prepared:
            oldrow=prior_by_id.get(ident)
            if oldrow and h and oldrow['hash']==h and c.execute('SELECT 1 FROM reader_positions WHERE id=?',(ident,)).fetchone():
                actual=json.loads(oldrow['payload']).get('pages')
                if actual:r['pages']=actual
            legacy=r['id']; r['legacy']=legacy; r['id']=ident; r['url']='/open-placeholder'
            c.execute('INSERT INTO items VALUES(?,?,?,?,?,?,?,1) ON CONFLICT(id) DO UPDATE SET path=excluded.path,legacy=excluded.legacy,hash=excluded.hash,mtime=excluded.mtime,size=excluded.size,payload=excluded.payload,present=1',(ident,r['path'],legacy,h,st.st_mtime_ns,st.st_size,encode(r)))
        c.execute('DELETE FROM folders')
        for r in folders:
            r['url']='/open-placeholder'; c.execute('INSERT INTO folders VALUES(?,?)',(r['path'],encode(r)))
    print(f'Indexed {len(entries)} catalog items, {len(folders)} filesystem objects.',flush=True)

def load(c):
    data=[json.loads(r[0]) for r in c.execute('SELECT payload FROM items WHERE present=1 ORDER BY path')]
    positions={r['id']:r['page'] for r in c.execute('SELECT id,page FROM reader_positions')}
    ebooks={r['id']:r['progress'] for r in c.execute('SELECT id,progress FROM ebook_positions')}
    for r in data:
        features.enrich(c,r)
        if r['id'] in positions: r['readerPage']=positions[r['id']]
        if r['id'] in ebooks: r['ebookProgress']=ebooks[r['id']]
    fs=[json.loads(r[0]) for r in c.execute('SELECT payload FROM folders ORDER BY path')]
    # Use URL solely as an encoded path selector, never as direct filesystem access.
    from urllib.parse import quote
    for r in data+fs: r['url']='/open-placeholder?path='+quote(r['path'],safe='')
    rows=list(c.execute('SELECT * FROM progress'))
    state={'statuses':{r['id']:r['status'] for r in rows if r['status'] in STATUSES},'details':{r['id']:json.loads(r['detail']) for r in rows},'preferences':json.loads(c.execute("SELECT value FROM settings WHERE key='preferences'").fetchone()[0]),'revision':int(c.execute("SELECT value FROM settings WHERE key='revision'").fetchone()[0])}
    state['collections']=features.groups(c)
    return data,fs,state

def clean_preferences(pp, items):
    out={k:v for k,v in pp.items() if (k=='view' and v in ('list','grid','table')) or (k=='theme' and v in ('white','light','dark','black')) or (k=='sidebarHidden' and type(v) is bool)}
    cats=pp.get('collapsedCategories',[])
    if isinstance(cats,list): out['collapsedCategories']=list(dict.fromkeys(x[:200] for x in cats[:500] if isinstance(x,str)))
    def string(v,n):
        if not isinstance(v,str) or len(v)>n: raise ValueError('Invalid planner text')
        return v
    def ident(v):
        if not isinstance(v,str) or not re.fullmatch(r'[a-zA-Z0-9_-]{1,80}',v): raise ValueError('Invalid planner identifier')
        return v
    def date(v):
        if v=='': return v
        if not isinstance(v,str) or not re.fullmatch(r'\d{4}-\d{2}-\d{2}',v): raise ValueError('Invalid planner date')
        datetime.date.fromisoformat(v); return v
    cycle=pp.get('cycleCalendar',{'enabled':False,'start':''})
    if not isinstance(cycle,dict) or type(cycle.get('enabled')) is not bool:raise ValueError('Invalid cycle calendar')
    start=date(cycle.get('start',''))
    if start and datetime.date.fromisoformat(start).weekday()!=0:raise ValueError('Cycle calendar starts on Monday')
    if cycle['enabled'] and not start:raise ValueError('Cycle calendar start is required')
    out['cycleCalendar']={'enabled':cycle['enabled'],'start':start}
    plans=pp.get('plans',[])
    if not isinstance(plans,list) or len(plans)>100: raise ValueError('Invalid plans (maximum 100)')
    result=[]; ids=set(); total=0
    for p in plans:
        if not isinstance(p,dict): raise ValueError('Invalid plan')
        pid=ident(p.get('id')); title=string(p.get('title'),200).strip()
        if not title or pid in ids: raise ValueError('Empty or duplicate plan')
        ids.add(pid); tasks=p.get('tasks',[])
        if not isinstance(tasks,list) or len(tasks)>300: raise ValueError('Invalid tasks (maximum 300 per plan)')
        total+=len(tasks)
        if total>3000: raise ValueError('Too many tasks')
        clean=[]; tids=set()
        for t in tasks:
            if not isinstance(t,dict): raise ValueError('Invalid task')
            tid=ident(t.get('id')); title2=string(t.get('title'),300).strip(); material=string(t.get('material',''),80)
            if not title2 or tid in tids or type(t.get('done')) is not bool: raise ValueError('Invalid task')
            tids.add(tid)
            due=date(t.get('due',''))
            repeat=t.get('repeat','none')
            if repeat not in ('none','daily','weekly'):raise ValueError('Invalid recurrence')
            until=date(t.get('until',''))
            if repeat!='none' and (not due or until and until<due):raise ValueError('Invalid recurrence dates')
            if repeat=='none':until=''
            clock=string(t.get('time',''),5)
            if clock and not re.fullmatch(r'(?:[01][0-9]|2[0-3]):[0-5][0-9]',clock):raise ValueError('Invalid session time')
            minutes=t.get('minutes',0)
            if type(minutes) is not int or not 0<=minutes<=1440:raise ValueError('Invalid session duration')
            unit=t.get('unit',None)
            if unit is not None and (type(unit) is not int or not 0<=unit<=100000):raise ValueError('Invalid material location')
            lesson=string(t.get('lesson',''),2048)
            if lesson and (not lesson.startswith('Courses/') or '\\' in lesson or any(x in ('','.','..') for x in lesson.split('/'))):raise ValueError('Invalid lesson path')
            completed=t.get('completedDates',[])
            if not isinstance(completed,list) or len(completed)>3660:raise ValueError('Invalid completion history')
            days=set()
            for v in completed:
                v=date(v)
                if not v or repeat=='none' or v<due or until and v>until:raise ValueError('Invalid occurrence date')
                if repeat=='weekly' and (datetime.date.fromisoformat(v)-datetime.date.fromisoformat(due)).days%7:raise ValueError('Invalid weekly occurrence')
                days.add(v)
            entry=dict(id=tid,title=title2,material=material,due=due,done=t['done'],repeat=repeat,until=until,time=clock,minutes=minutes,unit=unit,lesson=lesson,completedDates=sorted(days))
            end_unit=t.get('endUnit')
            if end_unit is not None:
                if type(end_unit) is not int or type(unit) is not int or not 1<=unit<=end_unit<=100000 or not material or lesson or repeat!='none':raise ValueError('Invalid reading range')
                entry['endUnit']=end_unit
            clean.append(entry)
        result.append(dict(id=pid,title=title,goal=string(p.get('goal',''),2000),due=date(p.get('due','')),tasks=clean))
    out['plans']=result
    study=pp.get('studyMinutes',{})
    if not isinstance(study,dict) or len(study)>3660:raise ValueError('Invalid study history')
    actual={}
    for day,minutes in study.items():
        if not date(day) or type(minutes) is not int or not 1<=minutes<=1440:raise ValueError('Invalid actual study time')
        actual[day]=minutes
    out['studyMinutes']=actual
    return out

COVER_CACHE=xdg('XDG_CACHE_HOME','.cache')/'library'/'covers-v1'
COVER_SLOTS=threading.BoundedSemaphore(3)
def epub_cover(p):
    # Only use a raster cover explicitly declared by the publication.
    with zipfile.ZipFile(p) as z:
        def read(name,limit):
            i=z.getinfo(name)
            if i.file_size>limit: raise ValueError('Oversize EPUB entry')
            return z.read(i)
        container=ET.fromstring(read('META-INF/container.xml',65536))
        opf=next(x.attrib['full-path'] for x in container.iter() if x.tag.split('}')[-1]=='rootfile')
        package=ET.fromstring(read(opf,2*1024*1024)); cid=None; manifest=[]
        for x in package.iter():
            tag=x.tag.split('}')[-1]
            if tag=='meta' and x.get('name')=='cover': cid=x.get('content')
            if tag=='item': manifest.append(x)
        item=next((x for x in manifest if 'cover-image' in x.get('properties','').split() or (cid and x.get('id')==cid)),None)
        if item is None: return None
        name=posixpath.normpath(posixpath.join(posixpath.dirname(opf),unquote(item.get('href',''))))
        if name.startswith(('../','/')): return None
        b=read(name,4*1024*1024)
        if b.startswith(b'\xff\xd8\xff'): return b,'image/jpeg'
        if b.startswith(b'\x89PNG\r\n\x1a\n'): return b,'image/png'
    return None

def cover_for(ident):
    if not re.fullmatch(r'[a-f0-9-]{36}',ident): return None
    with connect() as c:
        row=c.execute('SELECT path,hash,size,mtime FROM items WHERE id=? AND present=1',(ident,)).fetchone()
        custom=c.execute('SELECT mime,body FROM custom_covers WHERE id=?',(ident,)).fetchone() if row else None
        if custom:return custom['body'],custom['mime']
    if not row or not row['hash'] or not re.fullmatch(r'[0-9a-f]{64}',row['hash']): return None
    root=base(); p=root/row['path']; ext=p.suffix.lower()
    if ext not in ('.pdf','.epub') or p.resolve()!=p or not p.is_file() or not any(p.is_relative_to(root/n) for n in ('Books','Courses')): return None
    st=p.stat()
    if (st.st_size,st.st_mtime_ns)!=(row['size'],row['mtime']): return None
    COVER_CACHE.mkdir(parents=True,exist_ok=True,mode=0o700)
    key=row['hash']; jpg=COVER_CACHE/(key+'.jpg'); png=COVER_CACHE/(key+'.png')
    for dest,typ in [(jpg,'image/jpeg'),(png,'image/png')]:
        if dest.is_file() and not dest.is_symlink(): return dest.read_bytes(),typ
    with COVER_SLOTS:
        # Recheck after waiting for another renderer.
        for dest,typ in [(jpg,'image/jpeg'),(png,'image/png')]:
            if dest.is_file() and not dest.is_symlink(): return dest.read_bytes(),typ
        if ext=='.pdf':
            tool=shutil.which('pdftoppm')
            if not tool: return None
            with tempfile.TemporaryDirectory(dir=COVER_CACHE) as td:
                prefix=Path(td)/'cover'
                proc=subprocess.run([tool,'-f','1','-l','1','-scale-to','360','-jpeg','-singlefile',str(p),str(prefix)],stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,timeout=20)
                if proc.returncode or not prefix.with_suffix('.jpg').is_file(): return None
                result=prefix.with_suffix('.jpg').read_bytes(),'image/jpeg'
        else: result=epub_cover(p)
        if not result: return None
        b,typ=result
        after=p.stat()
        if (st.st_size,st.st_mtime_ns,st.st_ino)!=(after.st_size,after.st_mtime_ns,after.st_ino): return None
        dest=jpg if typ=='image/jpeg' else png
        with tempfile.NamedTemporaryFile(dir=COVER_CACHE,delete=False) as f: f.write(b); tmp=Path(f.name)
        try: os.replace(tmp,dest)
        finally: tmp.unlink(missing_ok=True)
        return result

def store(obj):
    if not isinstance(obj,dict): raise ValueError('Invalid data')
    ss,dd,pp=[obj.get(k,{}) for k in ('statuses','details','preferences')]
    if any(not isinstance(x,dict) for x in (ss,dd,pp)): raise ValueError('Invalid progress')
    with connect() as c:
        c.execute('BEGIN IMMEDIATE')
        rev=int(c.execute("SELECT value FROM settings WHERE key='revision'").fetchone()[0])
        if obj.get('revision')!=rev: raise Conflict('Progress changed in another tab. Export unsaved data, then reload.')
        items={r['id']:json.loads(r['payload']) for r in c.execute('SELECT id,payload FROM items')}
        for ident in set(ss)|set(dd):
            if ident not in items: continue
            s=ss.get(ident); d=dd.get(ident,{})
            if s is not None and s not in STATUSES: raise ValueError('Invalid status')
            if not isinstance(d,dict): raise ValueError('Invalid detail')
            clean={}
            for k,lim in [('note',10000),('nextAction',500),('targetDate',10)]:
                if isinstance(d.get(k),str): clean[k]=d[k][:lim]
            for k,lim in [('page',int(items[ident].get('pages') or 0) if str(items[ident].get('pages','')).isdigit() else 0),('percent',100),('opened',int(time.time()*1000)+60000)]:
                if type(d.get(k)) is int and 0<=d[k]<=lim: clean[k]=d[k]
            if type(d.get('favorite')) is bool: clean['favorite']=d['favorite']
            c.execute('INSERT INTO progress VALUES(?,?,?) ON CONFLICT(id) DO UPDATE SET status=excluded.status,detail=excluded.detail',(ident,s,encode(clean)))
        prefs=clean_preferences(pp,items)
        c.execute("UPDATE settings SET value=? WHERE key='preferences'",(encode(prefs),))
        c.execute("UPDATE settings SET value=? WHERE key='revision'",(str(rev+1),))
    return {'revision':rev+1}
def card_update(obj):
    if not isinstance(obj,dict): raise ValueError('Invalid card')
    ident,field,value=(obj.get(k) for k in ('id','field','value'))
    if not isinstance(ident,str) or len(ident)>100 or field not in ('favorite','status'): raise ValueError('Invalid card')
    if (field=='favorite' and type(value) is not bool) or (field=='status' and value not in STATUSES): raise ValueError('Invalid card value')
    with connect() as c:
        c.execute('BEGIN IMMEDIATE')
        if not c.execute('SELECT 1 FROM items WHERE id=? AND present=1',(ident,)).fetchone(): raise ValueError('Unknown material')
        row=c.execute('SELECT status,detail FROM progress WHERE id=?',(ident,)).fetchone()
        status=row['status'] if row else None
        detail=json.loads(row['detail']) if row else {}
        if field=='favorite': detail['favorite']=value
        else: status=value
        rev=int(c.execute("SELECT value FROM settings WHERE key='revision'").fetchone()[0])
        c.execute('INSERT INTO progress VALUES(?,?,?) ON CONFLICT(id) DO UPDATE SET status=excluded.status,detail=excluded.detail',(ident,status,encode(detail)))
        c.execute("UPDATE settings SET value=? WHERE key='revision'",(str(rev+1),))
    return {'status':status,'detail':detail,'previousRevision':rev,'revision':rev+1}
class Conflict(Exception): pass

def pdf_plan_page_count(p):
    """Use the actual PDF, never an unverified rename-plan page count."""
    tool=shutil.which('pdfinfo')
    if not tool:raise ValueError('Установи Poppler (pdfinfo), чтобы проверить число страниц PDF.')
    # Bounded time and output; do not capture arbitrary PDF metadata in memory.
    import selectors
    proc=subprocess.Popen([tool,str(p)],stdin=subprocess.DEVNULL,stdout=subprocess.PIPE,stderr=subprocess.DEVNULL,env={**os.environ,'LC_ALL':'C'})
    data=bytearray();deadline=time.monotonic()+15
    try:
        with selectors.DefaultSelector() as sel:
            sel.register(proc.stdout,selectors.EVENT_READ)
            while True:
                left=deadline-time.monotonic()
                if left<=0 or not sel.select(left):raise ValueError('Не удалось определить число страниц PDF.')
                chunk=os.read(proc.stdout.fileno(),8192)
                if not chunk:break
                data.extend(chunk)
                if len(data)>65536:raise ValueError('Не удалось определить число страниц PDF.')
        if proc.wait(timeout=max(.01,deadline-time.monotonic()))!=0:raise ValueError('Не удалось определить число страниц PDF.')
        matches=re.findall(rb'^Pages:[ \t]+([0-9]{1,9})[ \t]*\r?$',bytes(data),re.M)
        if len(matches)!=1 or int(matches[0])<1:raise ValueError('Не удалось определить число страниц PDF.')
        return int(matches[0])
    except subprocess.TimeoutExpired as exc:raise ValueError('Не удалось определить число страниц PDF.') from exc
    finally:
        if proc.poll() is None:proc.kill()
        proc.wait();proc.stdout.close()

def reader_plan_receipt(c,key,fingerprint):
    row=c.execute('SELECT value FROM settings WHERE key=?',(key,)).fetchone()
    if row is None:return None
    receipt=json.loads(row['value'])
    if receipt['fingerprint']!=fingerprint:raise Conflict('Запрос уже использован для другого занятия')
    return {'ok':True,'plan':receipt['plan'],'replayed':True}

def reader_plan(obj):
    """Append one reading task without replacing another window's preferences."""
    action=obj.get('action')
    if action not in ('list','add'):
        raise ValueError('Недопустимое действие')
    keys={'action','path','signature'}
    if action=='add':keys|={'requestId','planId','planTitle','title','due','minutes','unit'}
    if set(obj)!=keys:raise ValueError('Недопустимые параметры')
    rel=obj['path']
    if not isinstance(rel,str) or len(rel)>4096:raise ValueError('Некорректный путь')
    ebook=ebook_path(Path(rel))
    if not isinstance(obj['signature'],str) or len(obj['signature'])>160:raise ValueError('Некорректная сигнатура')
    if action=='add':
        rid=obj['requestId'];pid=obj['planId'];pt=obj['planTitle'];title=obj['title'];due=obj['due'];minutes=obj['minutes'];unit=obj['unit']
        if not isinstance(rid,str) or not re.fullmatch(r'[0-9a-f]{32}',rid) or not isinstance(pid,str) or not re.fullmatch(r'[a-zA-Z0-9_-]{0,80}',pid):
            raise ValueError('Некорректный идентификатор')
        if not isinstance(pt,str) or len(pt)>200 or (not pid and not pt.strip()) or (pid and pt!=''):
            raise ValueError('Укажи название нового плана')
        if not isinstance(title,str) or not title.strip() or len(title)>300 or not isinstance(due,str) or not re.fullmatch(r'\d{4}-\d{2}-\d{2}',due) or type(minutes) is not int or not 1<=minutes<=1440:
            raise ValueError('Проверь название, дату и длительность')
        pt=features.clean_text(pt,200);title=features.clean_text(title,300)
        datetime.date.fromisoformat(due)
        if type(unit) is not int or not (0 if ebook else 1)<=unit<=100000:
            raise ValueError('Некорректная позиция чтения')
        receipt_key='reader-plan-request:'+rid
        fingerprint=hashlib.sha256(json.dumps(obj,sort_keys=True,ensure_ascii=True,separators=(',',':')).encode('ascii')).hexdigest()
        # A completed request is independent of the current task, plan and file.
        # Check before reading the source, then repeat under the write lock.
        with connect() as c:
            receipt=reader_plan_receipt(c,receipt_key,fingerprint)
            if receipt is not None:return receipt
    p,row=reader_file(rel,ebook=ebook)
    if not row or obj['signature']!=features.file_signature(p.stat()):
        raise Conflict('Книга изменилась или отсутствует в каталоге. Обнови каталог.')
    if action=='add':
        if ebook:
            if unit>=len(read_book(p)['chapters']):raise ValueError('Раздел не существует')
        elif unit>pdf_plan_page_count(p):raise ValueError('Страница не существует')
        if obj['signature']!=features.file_signature(p.stat()):raise Conflict('Книга изменилась. Обнови каталог.')
    with connect() as c:
        if action=='add':
            c.execute('BEGIN IMMEDIATE')
            receipt=reader_plan_receipt(c,receipt_key,fingerprint)
            if receipt is not None:return receipt
        if not c.execute('SELECT 1 FROM items WHERE id=? AND path=? AND present=1 AND mtime=? AND size=?',(row['id'],rel,row['mtime'],row['size'])).fetchone():
            raise Conflict('Каталог изменился. Открой книгу заново.')
        if obj['signature']!=features.file_signature(p.stat()):raise Conflict('Книга изменилась. Обнови каталог.')
        prefs=json.loads(c.execute("SELECT value FROM settings WHERE key='preferences'").fetchone()[0])
        plans=prefs.get('plans',[])
        if action=='list':return {'plans':[{'id':q['id'],'title':q['title'],'tasks':len(q['tasks'])} for q in plans],'canCreate':len(plans)<100,'canAdd':sum(len(q['tasks']) for q in plans)<3000}
        target=pid or 'reader-plan-'+rid
        task={'id':'reader-task-'+rid,'title':title.strip(),'material':row['id'],'due':due,'done':False,'repeat':'none','until':'','time':'','minutes':minutes,'unit':unit,'lesson':'','completedDates':[]}
        for q in plans:
            for existing in q['tasks']:
                if existing['id']==task['id']:
                    # A pre-Revision-2 or imported task has no trustworthy receipt.
                    # Fail closed rather than mint one from mutable task fields.
                    raise Conflict('Идентификатор занятия уже существует без записи запроса')
        plan=next((q for q in plans if q['id']==target),None)
        if not pid:
            if plan is not None:raise Conflict('План уже существует')
            plan={'id':target,'title':pt.strip(),'goal':'','due':'','tasks':[]}
            plans.append(plan)
        elif plan is None:raise Conflict('План был удалён. Открой форму заново.')
        if len(plans)>100 or len(plan['tasks'])>=300 or sum(len(q['tasks']) for q in plans)>=3000:raise ValueError('Достигнут лимит планов или занятий. Освободи место в планировщике.')
        plan['tasks'].append(task)
        prefs['plans']=plans
        items={r['id']:json.loads(r['payload']) for r in c.execute('SELECT id,payload FROM items')}
        prefs['plans']=clean_preferences(prefs,items)['plans']
        c.execute("UPDATE settings SET value=? WHERE key='preferences'",(encode(prefs),))
        c.execute("UPDATE settings SET value=CAST(value AS INTEGER)+1 WHERE key='revision'")
        c.execute('INSERT INTO settings(key,value) VALUES(?,?)',(receipt_key,encode({'fingerprint':fingerprint,'plan':plan['title']})))
    return {'ok':True,'plan':plan['title']}

TOKEN=secrets.token_urlsafe(32)
# Reader routes for Libra 4.1. All documents must be indexed and inside Books/Courses.
import mimetypes
from urllib.parse import quote

READER_CSP = "default-src 'none'; script-src 'self' 'wasm-unsafe-eval'; style-src 'self' 'unsafe-inline'; img-src 'self' data: blob:; font-src 'self' data: blob:; connect-src 'self'; worker-src 'self' blob:; frame-src chrome-extension: moz-extension:; base-uri 'none'; frame-ancestors 'none'; form-action 'none'"

def reader_file(rel,ebook=False):
    if not isinstance(rel,str) or len(rel)>4096: raise ValueError('Некорректный путь')
    with connect() as c:
        f=c.execute('SELECT payload FROM folders WHERE path=?',(rel,)).fetchone()
        row=c.execute('SELECT id,payload,mtime,size FROM items WHERE path=? AND present=1',(rel,)).fetchone()
    root=base(); p=root/rel
    if not f or not (ebook_path(p) if ebook else p.suffix.lower()=='.pdf') or p.resolve()!=p or not p.is_file() or not any(p.is_relative_to(root/n) for n in ('Books','Courses')): raise ValueError('Книга отсутствует в индексе или недоступна. Обнови каталог.')
    if row:
        st=p.stat()
        if st.st_size!=row['size'] or st.st_mtime_ns!=row['mtime']: raise ValueError('PDF изменился. Обнови каталог.')
    return p,dict(row) if row else None

def reader_state(rel):
    p,row=reader_file(rel); key=row['id'] if row else 'path:'+rel
    with connect() as c:
        r=c.execute('SELECT page,zoom FROM reader_positions WHERE id=?',(key,)).fetchone()
        d=c.execute('SELECT status,detail FROM progress WHERE id=?',(key,)).fetchone() if row else None
        prefs=json.loads(c.execute("SELECT value FROM settings WHERE key='preferences'").fetchone()[0])
        bookmarks=[dict(x) for x in c.execute('SELECT page,label,created FROM reader_bookmarks WHERE id=? ORDER BY page',(key,))]
    detail=json.loads(d['detail']) if d else {}
    rec=json.loads(row['payload']) if row else {}
    if row:
        with connect() as c:rec.update(features.overrides(c,key))
    return dict(path=rel,title=rec.get('title',p.stem),author=rec.get('author',''),page=r['page'] if r else max(1,detail.get('page',1)),zoom=r['zoom'] if r else 'page',theme=prefs.get('theme','light'),status=d['status'] if d and d['status'] in STATUSES else STATUSES[0],tracked=bool(row),bookmarks=bookmarks,token=TOKEN,sourceSignature=features.file_signature(p.stat()))

def reader_statistics(obj):
    rel=obj.get('path')
    if not isinstance(rel,str) or len(rel)>4096:raise ValueError('Некорректная книга')
    ebook=ebook_path(Path(rel))
    p,row=reader_file(rel,ebook=ebook)
    signature=features.file_signature(p.stat())
    if obj.get('signature')!=signature:raise ValueError('Книга изменилась. Открой её заново.')
    key=row['id'] if row else ('ebook-path:' if ebook else 'path:')+rel+':'+signature
    action=obj.get('action')
    if action not in ('record','summary'):raise ValueError('Неизвестное действие статистики')
    now=int(time.time()*1000)
    if action=='record':
        start,end=reading_stats.bounds(obj,now)
        fraction,moves=reading_stats.pace_sample(obj,end-start)
    with connect() as c:
        if action=='record':c.execute('BEGIN IMMEDIATE')
        confirm_ebook(c,rel,row,key)
        if features.file_signature(p.stat())!=signature:raise ValueError('Книга изменилась')
        if action=='record':
            added=reading_stats.record(c,key,start,end)
            if 'pace_fraction' in obj and added>0 and added==end-start:reading_stats.add_pace(c,key,signature,added,fraction,moves)
            return {'added_ms':added}
        return {**reading_stats.summary(c,key,now),'pace':reading_stats.pace_summary(c,key,signature)}

def reader_regions(obj):
    rel=obj.get('path');p,row=reader_file(rel);signature=features.file_signature(p.stat())
    if obj.get('signature')!=signature:raise ValueError('Документ изменился')
    key=row['id'] if row else 'path:'+rel
    pages,action=obj.get('pages'),obj.get('action')
    if type(pages) is not int or not 1<=pages<=100000 or action not in ('get','put','remove'):raise ValueError('Некорректная закладка области')
    if action!='get':
        ident=obj.get('id')
        if not isinstance(ident,str) or not re.fullmatch(r'[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}',ident):raise ValueError('Некорректный ID')
    if action=='put':
        page,label=obj.get('page'),obj.get('label')
        coords=[obj.get(k) for k in ('x','y','w','h')]
        if type(page) is not int or not 1<=page<=pages or not isinstance(label,str) or len(label)>200 or any(type(v) not in (int,float) or not math.isfinite(v) or not 0<=v<=1 for v in coords):raise ValueError('Некорректная область')
        x,y,w,h=coords
        if w<.0001 or h<.0001 or x+w>1.000000001 or y+h>1.000000001:raise ValueError('Некорректные границы')
    with connect() as c:
        if action!='get':c.execute('BEGIN IMMEDIATE')
        confirm_ebook(c,rel,row,key)
        if features.file_signature(p.stat())!=signature:raise ValueError('Документ изменился')
        if action=='put':
            if c.execute('SELECT count(*) FROM reader_regions WHERE book=? AND signature=?',(key,signature)).fetchone()[0]>=1000 and not c.execute('SELECT 1 FROM reader_regions WHERE book=? AND signature=? AND id=?',(key,signature,ident)).fetchone():raise ValueError('Максимум 1000 областей')
            c.execute('INSERT INTO reader_regions VALUES(?,?,?,?,?,?,?,?,?) ON CONFLICT(book,signature,id) DO UPDATE SET page=excluded.page,x=excluded.x,y=excluded.y,w=excluded.w,h=excluded.h,label=excluded.label',(key,signature,ident,page,x,y,w,h,label.strip()))
        elif action=='remove':c.execute('DELETE FROM reader_regions WHERE book=? AND signature=? AND id=?',(key,signature,ident))
        return {'regions':[dict(r) for r in c.execute('SELECT id,page,x,y,w,h,label FROM reader_regions WHERE book=? AND signature=? AND page<=? ORDER BY page,id',(key,signature,pages))]}

def reader_ink(obj):
    rel=obj.get('path');p,row=reader_file(rel);signature=features.file_signature(p.stat())
    if obj.get('signature')!=signature:raise ValueError('Документ изменился')
    key=row['id'] if row else 'path:'+rel
    with connect() as c:
        if obj.get('action')!='get':c.execute('BEGIN IMMEDIATE')
        confirm_ebook(c,rel,row,key)
        if features.file_signature(p.stat())!=signature:raise ValueError('Документ изменился')
        return pdf_ink.request(c,key,signature,obj)

def valid_zoom(v):
    return isinstance(v,str) and (v in ('width','page') or bool(re.fullmatch(r'[1-9][0-9]{1,2}',v)) and 10<=int(v)<=500)

def reader_save(obj):
    if not isinstance(obj,dict): raise ValueError('Invalid data')
    rel=obj.get('path'); p,row=reader_file(rel); key=row['id'] if row else 'path:'+rel
    page,pages,zoom,action=[obj.get(k) for k in ('page','pages','zoom','action')]
    if type(page) is not int or type(pages) is not int or not 1<=page<=pages<=100000 or not valid_zoom(zoom) or action not in ('position','read','complete','start','status:unread','status:reading','status:done','status:paused'): raise ValueError('Invalid reader state')
    with connect() as c:
        c.execute('BEGIN IMMEDIATE')
        c.execute('INSERT INTO reader_positions VALUES(?,?,?,?) ON CONFLICT(id) DO UPDATE SET page=excluded.page,zoom=excluded.zoom,updated=excluded.updated',(key,page,zoom,int(time.time()*1000)))
        status=STATUSES[0]
        if row:
            actual=c.execute('SELECT path,payload,mtime,size FROM items WHERE id=? AND present=1',(key,)).fetchone()
            if not actual or actual['path']!=rel or actual['mtime']!=row['mtime'] or actual['size']!=row['size']: raise ValueError('PDF изменился. Обнови каталог.')
            r=c.execute('SELECT status,detail FROM progress WHERE id=?',(key,)).fetchone()
            d=json.loads(r['detail']) if r else {}; status=r['status'] if r and r['status'] in STATUSES else STATUSES[0]
            d['opened']=int(time.time()*1000)
            if action.startswith('status:'):
                status=STATUSES[('unread','reading','done','paused').index(action.split(':')[1])];d.pop('percent',None)
                if status==STATUSES[0]:d['page']=0
                elif status==STATUSES[2]:d['page']=pages
                elif status==STATUSES[1]:d['page']=page
            elif action=='start' or (action=='read' and status==STATUSES[1]):
                status=STATUSES[1]; d['page']=max(0,min(pages,page)); d.pop('percent',None)
            elif action=='complete': status=STATUSES[2];d['page']=pages;d.pop('percent',None)
            payload=json.loads(actual['payload']);payload['pages']=pages
            c.execute('UPDATE items SET payload=? WHERE id=?',(encode(payload),key))
            c.execute('INSERT INTO progress VALUES(?,?,?) ON CONFLICT(id) DO UPDATE SET status=excluded.status,detail=excluded.detail',(key,status,encode(d)))
            c.execute("UPDATE settings SET value=CAST(value AS INTEGER)+1 WHERE key='revision'")
    return {'ok':True,'status':status}

def reader_bookmark(obj):
    if not isinstance(obj,dict): raise ValueError('Invalid bookmark')
    rel=obj.get('path'); _,row=reader_file(rel); key=row['id'] if row else 'path:'+rel
    page,pages,label,action=(obj.get(k) for k in ('page','pages','label','action'))
    if type(page) is not int or type(pages) is not int or not 1<=page<=pages<=100000 or action not in ('put','remove') or not isinstance(label,str) or len(label)>200: raise ValueError('Invalid bookmark')
    with connect() as c:
        c.execute('BEGIN IMMEDIATE')
        if row:
            actual=c.execute('SELECT path,mtime,size FROM items WHERE id=? AND present=1',(key,)).fetchone()
            if not actual or (actual['path'],actual['mtime'],actual['size'])!=(rel,row['mtime'],row['size']): raise ValueError('PDF изменился. Обнови каталог.')
        if action=='remove':
            if 'expected' in obj:
                mark=c.execute('SELECT created,label FROM reader_bookmarks WHERE id=? AND page=?',(key,page)).fetchone()
                note=c.execute('SELECT note,updated FROM bookmark_notes WHERE book=? AND unit=?',(key,page)).fetchone()
                if not mark or obj['expected']!={'created':mark['created'],'label':mark['label'],'note':dict(note) if note else None}:raise Conflict('Закладка изменилась в другом окне. Обнови блокнот.')
            c.execute('DELETE FROM reader_bookmarks WHERE id=? AND page=?',(key,page))
            c.execute('DELETE FROM bookmark_notes WHERE book=? AND unit=?',(key,page))
        else:
            if c.execute('SELECT count(*) FROM reader_bookmarks WHERE id=?',(key,)).fetchone()[0]>=1000 and not c.execute('SELECT 1 FROM reader_bookmarks WHERE id=? AND page=?',(key,page)).fetchone():raise ValueError('Максимум 1000 закладок на документ')
            c.execute('INSERT INTO reader_bookmarks VALUES(?,?,?,?) ON CONFLICT(id,page) DO UPDATE SET label=excluded.label',(key,page,label.strip(),int(time.time()*1000)))
        return {'bookmarks':[dict(x) for x in c.execute('SELECT page,label,created FROM reader_bookmarks WHERE id=? ORDER BY page',(key,))]}

def ebook_state(rel):
    p,row=reader_file(rel,ebook=True)
    key=row['id'] if row else 'ebook-path:'+rel
    book=read_book(p)
    # Reject a file replaced while being parsed.
    _,after=reader_file(rel,ebook=True)
    if row!=after:raise ValueError('Книга изменилась. Обнови каталог.')
    with connect() as c:
        pos=c.execute('SELECT chapter,offset,progress FROM ebook_positions WHERE id=?',(key,)).fetchone()
        progress=c.execute('SELECT status FROM progress WHERE id=?',(key,)).fetchone() if row else None
        prefs=json.loads(c.execute("SELECT value FROM settings WHERE key='preferences'").fetchone()[0])
        marks=[x for x in ebook_marks(c,key) if x['chapter']<len(book['chapters'])]
    rec=json.loads(row['payload']) if row else {}
    position=dict(pos) if pos and pos['chapter']<len(book['chapters']) else {'chapter':0,'offset':0,'progress':0}
    with connect() as c:override=features.overrides(c,key) if row else {}
    return dict(path=rel,title=override.get('title',book['title'] or rec.get('title') or p.stem),author=override.get('author',book['author'] or rec.get('author','')),chapters=book['chapters'],position=position,bookmarks=marks,theme=prefs.get('theme','light'),status=progress['status'] if progress and progress['status'] in STATUSES else STATUSES[0],tracked=bool(row),token=TOKEN,sourceSignature=features.file_signature(p.stat()))

def ebook_location(obj):
    if not isinstance(obj,dict):raise ValueError('Invalid ebook position')
    chapter,count,offset=obj.get('chapter'),obj.get('chapters'),obj.get('offset')
    if type(chapter) is not int or type(count) is not int or not 0<=chapter<count<=MAX_CHAPTERS:raise ValueError('Invalid chapter')
    if type(offset) not in (int,float) or not math.isfinite(offset) or not 0<=offset<=1:raise ValueError('Invalid offset')
    rel=obj.get('path');_,row=reader_file(rel,ebook=True)
    return rel,row,row['id'] if row else 'ebook-path:'+rel,chapter,float(offset)

def confirm_ebook(c,rel,row,key):
    if row:
        actual=c.execute('SELECT path,mtime,size FROM items WHERE id=? AND present=1',(key,)).fetchone()
        if not actual or (actual['path'],actual['mtime'],actual['size'])!=(rel,row['mtime'],row['size']):raise ValueError('Книга изменилась. Обнови каталог.')

def ebook_save(obj):
    rel,row,key,chapter,offset=ebook_location(obj)
    progress=obj.get('progress');status=obj.get('status')
    if type(progress) not in (int,float) or not math.isfinite(progress) or not 0<=progress<=100 or (status is not None and status not in STATUSES):raise ValueError('Invalid ebook progress')
    now=int(time.time()*1000)
    with connect() as c:
        c.execute('BEGIN IMMEDIATE');confirm_ebook(c,rel,row,key)
        c.execute('INSERT INTO ebook_positions VALUES(?,?,?,?,?) ON CONFLICT(id) DO UPDATE SET chapter=excluded.chapter,offset=excluded.offset,progress=excluded.progress,updated=excluded.updated',(key,chapter,offset,progress,now))
        if row:
            old=c.execute('SELECT status,detail FROM progress WHERE id=?',(key,)).fetchone()
            d=json.loads(old['detail']) if old else {}
            status=status or (old['status'] if old and old['status'] in STATUSES else STATUSES[0])
            d['opened']=now
            c.execute('INSERT INTO progress VALUES(?,?,?) ON CONFLICT(id) DO UPDATE SET status=excluded.status,detail=excluded.detail',(key,status,encode(d)))
            c.execute("UPDATE settings SET value=CAST(value AS INTEGER)+1 WHERE key='revision'")
    return {'ok':True,'status':status or STATUSES[0]}

def ebook_marks(c,key):
    return [dict(x) for x in c.execute('SELECT chapter,position/1000000.0 AS offset,created FROM ebook_marks_v2 WHERE id=? ORDER BY chapter,position',(key,))]

def ebook_bookmark(obj):
    rel,row,key,chapter,offset=ebook_location(obj)
    action=obj.get('action')
    if action not in ('put','remove'):raise ValueError('Invalid bookmark action')
    pos=round(offset*1000000)
    with connect() as c:
        c.execute('BEGIN IMMEDIATE');confirm_ebook(c,rel,row,key)
        if action=='remove':
            if 'expected' in obj:
                mark=c.execute('SELECT created,note,updated FROM ebook_marks_v2 WHERE id=? AND chapter=? AND position=?',(key,chapter,pos)).fetchone()
                if not mark or obj['expected']!={'created':mark['created'],'note':{'note':mark['note'],'updated':mark['updated']} if mark['note'] else None}:raise Conflict('Закладка изменилась в другом окне. Обнови блокнот.')
            c.execute('DELETE FROM ebook_marks_v2 WHERE id=? AND chapter=? AND position=?',(key,chapter,pos))
        else:
            if c.execute('SELECT count(*) FROM ebook_marks_v2 WHERE id=?',(key,)).fetchone()[0]>=1000 and not c.execute('SELECT 1 FROM ebook_marks_v2 WHERE id=? AND chapter=? AND position=?',(key,chapter,pos)).fetchone():raise ValueError('Максимум 1000 закладок на документ')
            now=int(time.time()*1000)
            c.execute('INSERT OR IGNORE INTO ebook_marks_v2 VALUES(?,?,?,?,?,?)',(key,chapter,pos,now,'',now))
        return {'bookmarks':ebook_marks(c,key)}

ANNOTATION_COLORS=('yellow','coral','blue','mint','gray')

def annotation_book(rel):
    p,row=reader_file(rel,ebook=ebook_path(rel) if isinstance(rel,str) else False)
    key=row['id'] if row else ('ebook-path:' if ebook_path(p) else 'path:')+rel
    return key,row,ebook_path(p)

def annotation_list(c,key):
    rows=[dict(r) for r in c.execute('SELECT id,unit,start,end,quote,kind,color,note,created,updated FROM annotations WHERE book=? ORDER BY unit,start,created',(key,))]
    segments={r['id']:json.loads(r['segments']) for r in c.execute('SELECT id,segments FROM annotation_segments WHERE book=?',(key,))}
    for r in rows:
        if r['id'] in segments:r['segments']=segments[r['id']]
    return rows

def annotation_state(rel):
    key,_,is_ebook=annotation_book(rel)
    with connect() as c:return {'annotations':annotation_list(c,key),'bookmarkNotes':bookmark_notes(c,key,is_ebook)}

def study_request(obj):
    rel=obj.get('path');key,row,is_ebook=annotation_book(rel)
    p,_=reader_file(rel,ebook=is_ebook);signature=features.file_signature(p.stat())
    action=obj.get('action')
    if obj.get('signature')!=signature:raise ValueError('Книга изменилась. Открой её заново.')
    target=None
    if action in ('link','unlink'):
        target_rel=obj.get('target_path');target,target_row,_=annotation_book(target_rel)
    with connect() as c:
        if action in ('put','remove','link','unlink'):c.execute('BEGIN IMMEDIATE')
        confirm_ebook(c,rel,row,key)
        if features.file_signature(p.stat())!=signature:raise ValueError('Книга изменилась')
        if action in ('get','put','remove'):
            return study_tools.mutate(c,key,signature,is_ebook,obj,Conflict)
        if action not in ('links','search','link','unlink'):raise ValueError('Неизвестная операция')
        ident=obj.get('id');study_tools.require_note(c,key,ident)
        if target is not None:
            confirm_ebook(c,target_rel,target_row,target)
            study_tools.change_link(c,key,ident,target,obj.get('target_id'),action)
        linked=study_tools.links(c,key,ident)
        # Resolve current paths via the same index as the global notebook.
        candidates=[r for r in features.notebook(c) if r.get('kind') in ('note','quote')]
        def public(r):
            return {k:r[k] for k in ('path','title','id','unit','quote','note','kind')}
        result={'links':[public(r) for r in candidates if (r['book'],r['id']) in linked]}
        if action=='search':
            q=study_tools.clean(obj.get('query',''),200).casefold()
            result['matches']=[public(r) for r in candidates if (r['book'],r['id'])!=(key,ident) and (r['book'],r['id']) not in linked and q in (r['title']+' '+r['quote']+' '+r['note']).casefold()][:50]
        return result

def bookmark_notes(c,key,is_ebook=False):
    if is_ebook:return [dict(r) for r in c.execute("SELECT chapter AS unit,position/1000000.0 AS offset,note,updated FROM ebook_marks_v2 WHERE id=? AND note<>'' ORDER BY chapter,position",(key,))]
    return [dict(r) for r in c.execute('SELECT unit,note,updated FROM bookmark_notes WHERE book=? ORDER BY unit',(key,))]

def bookmark_note_change(obj):
    rel=obj.get('path');key,row,is_ebook=annotation_book(rel)
    unit=obj.get('unit');note=obj.get('note')
    if type(unit) is not int or not (0<=unit<MAX_CHAPTERS if is_ebook else 1<=unit<=100000):raise ValueError('Некорректная позиция')
    note=features.clean_text(note,10000)
    with connect() as c:
        c.execute('BEGIN IMMEDIATE');confirm_ebook(c,rel,row,key)
        if is_ebook:
            offset=obj.get('offset')
            if offset is None:
                positions=c.execute('SELECT position FROM ebook_marks_v2 WHERE id=? AND chapter=?',(key,unit)).fetchall()
                if len(positions)!=1:raise ValueError('Укажи точную закладку')
                pos=positions[0][0]
            else:
                if type(offset) not in (int,float) or not math.isfinite(offset) or not 0<=offset<=1:raise ValueError('Invalid offset')
                pos=round(offset*1000000)
            if not c.execute('SELECT 1 FROM ebook_marks_v2 WHERE id=? AND chapter=? AND position=?',(key,unit,pos)).fetchone():raise ValueError('Закладка не найдена')
            c.execute('UPDATE ebook_marks_v2 SET note=?,updated=? WHERE id=? AND chapter=? AND position=?',(note,int(time.time()*1000),key,unit,pos))
            return {'bookmarkNotes':bookmark_notes(c,key,True)}
        table,col=('reader_bookmarks','page')
        if not c.execute(f'SELECT 1 FROM {table} WHERE id=? AND {col}=?',(key,unit)).fetchone():raise ValueError('Закладка не найдена')
        now=int(time.time()*1000)
        if note:c.execute('INSERT INTO bookmark_notes VALUES(?,?,?,?) ON CONFLICT(book,unit) DO UPDATE SET note=excluded.note,updated=excluded.updated',(key,unit,note,now))
        else:c.execute('DELETE FROM bookmark_notes WHERE book=? AND unit=?',(key,unit))
        return {'bookmarkNotes':bookmark_notes(c,key)}

def annotation_change(obj):
    if not isinstance(obj,dict):raise ValueError('Invalid annotation')
    rel=obj.get('path');key,row,is_ebook=annotation_book(rel)
    action=obj.get('action');ident=obj.get('id')
    if action not in ('put','remove','edit') or not isinstance(ident,str) or not re.fullmatch(r'[a-f0-9-]{36}',ident):raise ValueError('Invalid annotation operation')
    with connect() as c:
        c.execute('BEGIN IMMEDIATE');confirm_ebook(c,rel,row,key)
        if action=='remove':
            if 'expected' in obj:
                old=c.execute('SELECT kind,color,note,updated FROM annotations WHERE book=? AND id=?',(key,ident)).fetchone()
                if not old or not isinstance(obj['expected'],dict) or obj['expected']!=dict(old):
                    raise Conflict('Запись изменилась или удалена. Обновите блокнот.')
            study_tools.remove_links(c,key,ident)
            c.execute('DELETE FROM annotations WHERE book=? AND id=?',(key,ident))
            c.execute('DELETE FROM annotation_segments WHERE book=? AND id=?',(key,ident))
            return {'annotations':annotation_list(c,key)}
        if action=='edit':
            # Editing a notebook entry must never recreate a deleted annotation or change its anchor.
            old=c.execute('SELECT kind,color,note,updated FROM annotations WHERE book=? AND id=?',(key,ident)).fetchone()
            expected=obj.get('expected')
            if not old or not isinstance(expected,dict) or expected!=dict(old):
                raise ValueError('Запись изменилась или удалена. Обновите блокнот.')
            kind,color,note=(obj.get(k) for k in ('kind','color','note'))
            if kind not in ('quote','note') or color not in ANNOTATION_COLORS or not isinstance(note,str) or len(note)>10000 or (kind=='quote' and note):raise ValueError('Invalid note')
            note.encode('utf-8')
            now=max(int(time.time()*1000),old['updated']+1)
            c.execute('UPDATE annotations SET kind=?,color=?,note=?,updated=? WHERE book=? AND id=?',(kind,color,note,now,key,ident))
            return {'annotations':annotation_list(c,key)}
        unit,start,end,quote,kind,color,note=(obj.get(k) for k in ('unit','start','end','quote','kind','color','note'))
        if type(unit) is not int or not (0<=unit<MAX_CHAPTERS if is_ebook else 1<=unit<=100000):raise ValueError('Invalid location')
        if type(start) is not int or type(end) is not int or not 0<=start<end<=25000000:raise ValueError('Invalid range')
        segments=obj.get('segments')
        if not isinstance(quote,str) or not quote.strip() or len(quote)>4000:raise ValueError('Invalid quote')
        if segments is None:
            if len(quote.encode('utf-16-le'))//2!=end-start:raise ValueError('Invalid quote')
        else:
            if is_ebook or not isinstance(segments,list) or not 2<=len(segments)<=12:raise ValueError('Invalid segments')
            for i,seg in enumerate(segments):
                if not isinstance(seg,dict) or set(seg)!= {'unit','start','end','quote'}:raise ValueError('Invalid segment')
                u,a,b,t=(seg[k] for k in ('unit','start','end','quote'))
                if type(u) is not int or u!=unit+i or u>100000 or type(a) is not int or type(b) is not int or not 0<=a<b<=25000000 or not isinstance(t,str) or len(t)>4000 or len(t.encode('utf-16-le'))//2!=b-a:raise ValueError('Invalid segment')
            if (start,end)!=(segments[0]['start'],segments[0]['end']) or quote!='\n'.join(x['quote'] for x in segments):raise ValueError('Invalid combined quote')
        if kind not in ('quote','note') or color not in ANNOTATION_COLORS or not isinstance(note,str) or len(note)>10000 or (kind=='quote' and note):raise ValueError('Invalid note')
        # Reject malformed Unicode before it reaches SQLite.
        quote.encode('utf-8');note.encode('utf-8')
        old=c.execute('SELECT unit,start,end,quote FROM annotations WHERE book=? AND id=?',(key,ident)).fetchone()
        prior=c.execute('SELECT segments FROM annotation_segments WHERE book=? AND id=?',(key,ident)).fetchone()
        if old and (tuple(old)!=(unit,start,end,quote) or (json.loads(prior[0]) if prior else None)!=segments):raise ValueError('Annotation anchor is immutable')
        if not old and c.execute('SELECT count(*) FROM annotations WHERE book=?',(key,)).fetchone()[0]>=1000:raise ValueError('Максимум 1000 аннотаций на книгу')
        now=int(time.time()*1000)
        c.execute('INSERT INTO annotations VALUES(?,?,?,?,?,?,?,?,?,?,?) ON CONFLICT(book,id) DO UPDATE SET kind=excluded.kind,color=excluded.color,note=excluded.note,updated=excluded.updated',(key,ident,unit,start,end,quote,kind,color,note,now,now))
        if segments is not None:c.execute('INSERT OR IGNORE INTO annotation_segments VALUES(?,?,?)',(key,ident,encode(segments)))
        return {'annotations':annotation_list(c,key)}

INDEX_SLOT=threading.Lock()

def search_root():
    root=base()
    return root

def index_one(obj):
    ident=obj.get('id')
    if not isinstance(ident,str) or len(ident)>100:raise ValueError('Некорректный материал')
    if not INDEX_SLOT.acquire(blocking=False):raise ValueError('Индексация уже выполняется в другой вкладке')
    try:
        root=search_root()
        with connect() as c:
            row=next((x for x in features.sources(c,root) if x['id']==ident),None)
            if row is None:raise ValueError('Материал не найден. Обнови каталог.')
            prior=c.execute('SELECT status FROM text_index WHERE id=? AND hash=?',(ident,row['hash'])).fetchone()
        if prior and prior['status']!='error':return {'status':prior['status']}
        p,verified=reader_file(row['path'],ebook=ebook_path(row['path']))
        before=features.file_signature(p.stat())
        if row['tracked']:
            if not verified or verified['id']!=ident or verified['mtime']!=row['mtime'] or verified['size']!=row['size']:raise ValueError('Книга изменилась. Обнови каталог.')
        elif verified or before!=row['hash']:raise ValueError('Файл изменился. Обнови каталог.')
        chunks=[];message=''
        try:
            if row['size']>512*1024*1024:raise ValueError('Файл превышает лимит 512 МиБ')
            raw,limited=features.extract(p)
            chunks=[(ident,i,features.plain(t),features.norm(features.plain(t))) for i,t in raw if t.strip()]
            status='limited' if limited else 'ok' if chunks else 'empty'
            if limited:message='Первые 5000 страниц'
            elif not chunks:message='Нет текстового слоя; требуется OCR'
        except (ValueError,OSError,subprocess.TimeoutExpired,zipfile.BadZipFile) as exc:
            status='error';message=str(exc)[:300]
        p,after=reader_file(row['path'],ebook=ebook_path(row['path']))
        if verified!=after or features.file_signature(p.stat())!=before:raise ValueError('Книга изменилась. Обнови каталог.')
        with connect() as c:
            c.execute('BEGIN IMMEDIATE');confirm_ebook(c,row['path'],verified,ident)
            if row['tracked']:
                current=features.record(c,ident)
                if current['hash']!=row['hash']:raise ValueError('Книга изменилась')
            elif not c.execute('SELECT 1 FROM folders WHERE path=?',(row['path'],)).fetchone() or c.execute('SELECT 1 FROM items WHERE path=? AND present=1',(row['path'],)).fetchone():
                raise ValueError('Каталог изменился. Повтори индексацию.')
            c.execute('DELETE FROM text_chunks WHERE id=?',(ident,))
            c.executemany('INSERT INTO text_chunks VALUES(?,?,?,?)',chunks)
            c.execute('INSERT INTO text_index VALUES(?,?,?,?) ON CONFLICT(id) DO UPDATE SET hash=excluded.hash,status=excluded.status,message=excluded.message',(ident,row['hash'],status,message))
        return {'status':status,'message':message}
    finally:INDEX_SLOT.release()

def ebook_get(self):
    u=urlparse(self.path);route=u.path
    if route not in ('/ebook','/ebook/state','/ebook.mjs','/annotations.mjs','/reading-stats.mjs','/reader-history.mjs','/reader-extras.mjs','/study-tools.mjs','/pdf-ink.mjs','/annotations/state'):return False
    if self.headers.get('Sec-Fetch-Site')=='cross-site':self.reply(403,{'error':'Forbidden'});return True
    rel=parse_qs(u.query).get('path',[''])[0]
    try:
        if route in ('/ebook.mjs','/annotations.mjs','/reading-stats.mjs','/reader-history.mjs','/reader-extras.mjs','/study-tools.mjs','/pdf-ink.mjs'):self.reply(200,(APP/route[1:]).read_bytes(),'text/javascript');return True
        if route=='/annotations/state':self.reply(200,annotation_state(rel));return True
        if route=='/ebook/state':self.reply(200,ebook_state(rel));return True
        reader_file(rel,ebook=True)
        framed=parse_qs(u.query).get('workspace')==['1'] and self.headers.get('Sec-Fetch-Site')=='same-origin'
        if framed:self.reply(200,(APP/'ebook.html').read_bytes(),'text/html; charset=utf-8',csp=READER_CSP.replace("frame-ancestors 'none'","frame-ancestors 'self'"),framed=True)
        else:self.reply(200,(APP/'workspace.html').read_bytes(),'text/html; charset=utf-8',csp=READER_CSP.replace('frame-src chrome-extension: moz-extension:',"frame-src 'self'"))
    except (ValueError,OSError) as exc:self.reply(400,{'error':str(exc)})
    return True

def reader_range(value,size):
    if value is None: return 0,size-1,200
    m=re.fullmatch(r'bytes=(\d{0,20})-(\d{0,20})',value)
    if not m or not size or not (m[1] or m[2]): raise ValueError('Invalid range')
    if not m[1]:
        n=int(m[2]);
        if n<1: raise ValueError('Invalid range')
        return max(0,size-n),size-1,206
    start=int(m[1]);end=min(int(m[2]),size-1) if m[2] else size-1
    if start>=size or start>end: raise ValueError('Invalid range')
    return start,end,206

def serve_document(self,rel,head=False):
    try:
        p,_=reader_file(rel)
        f=os.fdopen(os.open(p,os.O_RDONLY|os.O_NOFOLLOW),'rb')
    except (ValueError,OSError): return self.reply(404,{'error':'PDF not found'})
    with f:
        size=os.fstat(f.fileno()).st_size
        try: start,end,code=reader_range(self.headers.get('Range'),size)
        except ValueError:
            self.send_response(416);self.send_header('Content-Range',f'bytes */{size}');self.send_header('Content-Length','0');self.end_headers();return
        self.send_response(code);self.send_header('Content-Type','application/octet-stream');self.send_header('Content-Disposition',"attachment; filename*=UTF-8''"+quote(p.name,safe=''));self.send_header('Accept-Ranges','bytes');self.send_header('Content-Length',str(max(0,end-start+1)));self.send_header('Cache-Control','no-store');self.send_header('X-Content-Type-Options','nosniff');self.send_header('Cross-Origin-Resource-Policy','same-origin')
        if code==206:self.send_header('Content-Range',f'bytes {start}-{end}/{size}')
        self.end_headers()
        if head:return
        f.seek(start);remaining=end-start+1
        try:
            while remaining>0:
                chunk=f.read(min(256*1024,remaining))
                if not chunk:break
                self.wfile.write(chunk);remaining-=len(chunk)
        except (BrokenPipeError,ConnectionResetError):pass

def validate_outline_draft(payload,pages):
    if not isinstance(payload,dict) or set(payload)!={'stage','entries','anchors','message'} or payload['stage'] not in ('mapping','editor'):
        raise ValueError('Некорректный черновик')
    entries,anchors,message=payload['entries'],payload['anchors'],payload['message']
    if not isinstance(entries,list) or len(entries)>1000 or not isinstance(message,str) or len(message)>2000:
        raise ValueError('Некорректные данные черновика')
    if not isinstance(anchors,dict) or not set(anchors)<={'arabic','roman'}:raise ValueError('Некорректная привязка')
    for a in anchors.values():
        if not isinstance(a,list) or len(a)!=2 or any(not isinstance(x,str) or len(x)>32 for x in a):raise ValueError('Некорректная привязка')
    for e in entries:
        if not isinstance(e,dict) or not {'title','level'}<=set(e)<={'title','page','printed','level'}:
            raise ValueError('Некорректный раздел черновика')
        if not isinstance(e['title'],str) or len(e['title'])>250 or type(e['level']) is not int or not 0<=e['level']<=3:raise ValueError('Некорректный раздел черновика')
        if 'printed' in e and (not isinstance(e['printed'],str) or not re.fullmatch(r'(?:[1-9][0-9]{0,5}|[IVXLCDM]{1,15})?',e['printed'])):raise ValueError('Некорректный печатный номер')
        page=e.get('page')
        if page is not None and (type(page) is not int or not 0<=page<=1000000):raise ValueError('Некорректная страница черновика')
    if payload['stage']=='editor' and anchors:raise ValueError('Некорректный этап черновика')
    return payload

def outline_draft_row(c,key,signature,pages):
    row=c.execute('SELECT pages,revision,payload,base_payload FROM outline_drafts WHERE book=? AND signature=?',(key,signature)).fetchone()
    if row and row['pages']!=pages:raise ValueError('Число страниц документа изменилось')
    return row

def outline_draft_result(row):
    return {'revision':row['revision'],'payload':json.loads(row['payload'])} if row else None

def generated_outline(obj):
    rel=obj.get('path');p,row=reader_file(rel);key=row['id'] if row else 'path:'+rel
    signature=features.file_signature(p.stat());action=obj.get('action');pages=obj.get('pages')
    if signature!=obj.get('signature'):raise ValueError('Документ изменился. Открой его заново.')
    if type(pages) is not int or not 1<=pages<=100000 or action not in ('get','put','remove','draft-put','draft-remove'):raise ValueError('Некорректное оглавление')
    if action=='put':
        entries=obj.get('entries')
        if not isinstance(entries,list) or len(entries)>1000:raise ValueError('Максимум 1000 разделов')
        clean=[]
        for e in entries:
            if not isinstance(e,dict) or not {'title','page'}<=set(e)<={'title','page','printed','level'} or type(e['page']) is not int or not 1<=e['page']<=pages or not isinstance(e['title'],str) or not 1<=len(e['title'].strip())<=250:raise ValueError('Некорректный раздел')
            title=' '.join(e['title'].split())
            if not title:raise ValueError('Пустой заголовок')
            item={'title':title,'page':e['page']}
            if 'level' in e:
                if type(e['level']) is not int or not 0<=e['level']<=3:raise ValueError('Некорректный уровень раздела')
                item['level']=e['level']
            if 'printed' in e:
                if not isinstance(e['printed'],str) or not re.fullmatch(r'(?:[1-9][0-9]{0,5}|[IVXLCDM]{1,15})',e['printed']):raise ValueError('Некорректный печатный номер')
                item['printed']=e['printed']
            clean.append(item)
        clean.sort(key=lambda e:e['page'])
    with connect() as c:
        if action!='get':c.execute('BEGIN IMMEDIATE')
        confirm_ebook(c,rel,row,key)
        if features.file_signature(p.stat())!=signature:raise ValueError('Документ изменился. Открой его заново.')
        if action in ('draft-put','draft-remove') or action=='put' and 'draft_revision' in obj:
            draft=outline_draft_row(c,key,signature,pages)
            expected_revision=obj.get('draft_revision')
            if 'draft_revision' not in obj or expected_revision!=(draft['revision'] if draft else None):
                raise Conflict('Черновик изменился в другом окне. Не перезаписывай его; открой книгу заново.')
            if action=='draft-put':
                payload=validate_outline_draft(obj.get('draft'),pages)
                if draft:base_payload=draft['base_payload']
                else:
                    old=c.execute('SELECT pages,payload FROM generated_outlines WHERE book=? AND signature=?',(key,signature)).fetchone()
                    accepted=json.loads(old['payload']) if old else None
                    if 'expected' not in obj or accepted!=obj['expected'] or old and old['pages']!=pages:raise Conflict('Принятое оглавление изменилось. Открой книгу заново.')
                    base_payload=encode(accepted)
                revision=uuid.uuid4().hex
                c.execute('INSERT INTO outline_drafts VALUES(?,?,?,?,?,?) ON CONFLICT(book,signature) DO UPDATE SET revision=excluded.revision,payload=excluded.payload',(key,signature,pages,revision,encode(payload),base_payload))
                return {'draft':{'revision':revision,'payload':payload}}
            if action=='draft-remove':
                c.execute('DELETE FROM outline_drafts WHERE book=? AND signature=?',(key,signature))
                return {'draft':None}
            if not draft:raise Conflict('Черновик не найден')
            payload=json.loads(draft['payload'])
            if payload['stage']!='editor' or payload['entries']!=obj['entries']:raise Conflict('Сначала сохрани текущие правки черновика')
            old=c.execute('SELECT pages,payload FROM generated_outlines WHERE book=? AND signature=?',(key,signature)).fetchone()
            if (old and old['pages']!=pages) or (json.loads(old['payload']) if old else None)!=json.loads(draft['base_payload']):
                raise Conflict('Принятое оглавление изменилось. Черновик сохранён, но не применён.')
        if action=='put':
            if 'expected' in obj:
                old=c.execute('SELECT pages,payload FROM generated_outlines WHERE book=? AND signature=?',(key,signature)).fetchone()
                if (old and old['pages']!=pages) or (json.loads(old['payload']) if old else None)!=obj['expected']:
                    raise ValueError('Оглавление изменилось в другом окне. Открой его заново; черновик не сохранён.')
            c.execute('INSERT INTO generated_outlines VALUES(?,?,?,?) ON CONFLICT(book,signature) DO UPDATE SET pages=excluded.pages,payload=excluded.payload',(key,signature,pages,encode(clean)))
            if 'draft_revision' in obj:c.execute('DELETE FROM outline_drafts WHERE book=? AND signature=?',(key,signature))
        elif action=='remove':c.execute('DELETE FROM generated_outlines WHERE book=? AND signature=?',(key,signature))
        result=c.execute('SELECT payload FROM generated_outlines WHERE book=? AND signature=? AND pages=?',(key,signature,pages)).fetchone()
        return {'entries':json.loads(result[0]) if result else None,'draft':outline_draft_result(outline_draft_row(c,key,signature,pages))}

def resolve_ai_book(owner):
    rel,signature,pages=owner
    p,_=reader_file(rel)
    if features.file_signature(p.stat())!=signature or p.stat().st_size>512*1024*1024:
        raise ValueError('PDF изменился или превышает 512 МиБ')
    return p

AI_OUTLINES=outline_ai.Manager(resolve_ai_book)

OCR_SLOT=threading.Lock()

def ocr_search(obj):
    rel=obj.get('path');p,row=reader_file(rel);key=row['id'] if row else 'path:'+rel
    signature=features.file_signature(p.stat())
    query=features.norm(features.plain(features.clean_text(obj.get('query'),300)))
    if not query:return {'hits':{}}
    hits={}
    with connect() as c:
        for r in c.execute('SELECT page,payload FROM ocr_pages WHERE book=? AND signature=? ORDER BY page',(key,signature)):
            body=' '.join(w['text'] for w in json.loads(r['payload'])['words'])
            normalized=features.norm(body);at=normalized.find(query)
            if at>=0:hits[str(r['page'])]=normalized[max(0,at-50):at+len(query)+80]
            if len(hits)>=200:break
    return {'hits':hits}

def ocr_page(obj):
    rel=obj.get('path');page=obj.get('page');action=obj.get('action')
    if type(page) is not int or not 1<=page<=100000 or action not in ('cached','recognize'):raise ValueError('Некорректная страница OCR')
    p,row=reader_file(rel);key=row['id'] if row else 'path:'+rel
    signature=features.file_signature(p.stat())
    with connect() as c:
        cached=c.execute('SELECT payload,language FROM ocr_pages WHERE book=? AND signature=? AND page=?',(key,signature,page)).fetchone()
    if action=='cached':return {'result':json.loads(cached['payload']) if cached else None,'language':cached['language'] if cached else None}
    # Keep one immutable text layer per source page so saved text anchors stay valid.
    if cached:return {'result':json.loads(cached['payload']),'language':cached['language']}
    lang=obj.get('language','rus+eng')
    if lang not in ('rus+eng','eng','rus','spa+eng','fra+eng'):raise ValueError('Неподдерживаемый язык OCR')
    if not shutil.which('tesseract') or not shutil.which('pdftoppm'):raise ValueError('Установи Tesseract и Poppler, включая выбранные языковые пакеты.')
    if p.stat().st_size>512*1024*1024:raise ValueError('PDF превышает лимит OCR 512 МиБ')
    if not OCR_SLOT.acquire(blocking=False):raise ValueError('OCR уже выполняется')
    try:
        with tempfile.TemporaryDirectory(prefix='libra-ocr-') as tmp:
            image=Path(tmp)/'page'
            try:
                subprocess.run(['pdftoppm','-f',str(page),'-l',str(page),'-r','180','-scale-to','2600','-cropbox','-singlefile','-png',str(p),str(image)],check=True,timeout=45,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
                png=image.with_suffix('.png')
                if not png.is_file() or png.stat().st_size>32*1024*1024:raise ValueError('Не удалось получить изображение страницы')
                with png.open('rb') as stream:header=stream.read(24)
                if len(header)!=24 or header[:8]!=b'\x89PNG\r\n\x1a\n':raise ValueError('Некорректное изображение')
                width,height=int.from_bytes(header[16:20],'big'),int.from_bytes(header[20:24],'big')
                if not 0<width<=2600 or not 0<height<=2600:raise ValueError('Размер страницы превышает лимит OCR')
                output=subprocess.run(['tesseract',str(png),'stdout','-l',lang,'tsv'],check=True,timeout=120,stdout=subprocess.PIPE,stderr=subprocess.DEVNULL).stdout
            except subprocess.TimeoutExpired as exc:raise ValueError('Истекло время OCR') from exc
            except subprocess.CalledProcessError as exc:raise ValueError('OCR не выполнен. Проверь страницу и языковые пакеты Tesseract.') from exc
        if len(output)>4*1024*1024:raise ValueError('Слишком большой результат OCR')
        words=[]
        for line in csv.DictReader(output.decode('utf-8',errors='replace').splitlines(),delimiter='\t'):
            if line.get('level')!='5':continue
            word=(line.get('text') or '').strip()
            if not word:continue
            try:x,y,w,h=(int(line[k]) for k in ('left','top','width','height'))
            except (ValueError,TypeError,KeyError):continue
            if len(word)>500 or not (0<=x<width and 0<=y<height and 0<w<=width-x and 0<h<=height-y):continue
            words.append({'text':word,'x':x/width,'y':y/height,'w':w/width,'h':h/height})
            if len(words)>10000:raise ValueError('Слишком много слов на странице')
        result={'words':words}
        _,after=reader_file(rel)
        if after!=row or features.file_signature(p.stat())!=signature:raise ValueError('PDF изменился во время OCR')
        with connect() as c:
            c.execute('BEGIN IMMEDIATE');confirm_ebook(c,rel,row,key)
            c.execute('INSERT OR IGNORE INTO ocr_pages VALUES(?,?,?,?,?,?)',(key,signature,page,lang,encode(result),int(time.time()*1000)))
        return {'result':result,'language':lang}
    finally:OCR_SLOT.release()

def reader_get(self,head=False):
    u=urlparse(self.path); path=u.path; rel=parse_qs(u.query).get('path',[''])[0]
    if not (path in ('/reader','/reader/state','/reader/document','/reader.css','/reader.mjs') or path.startswith('/pdfjs/')):return False
    if self.headers.get('Sec-Fetch-Site')=='cross-site':self.reply(403,{'error':'Forbidden'});return True
    if path=='/reader/document':serve_document(self,rel,head);return True
    if head:self.reply(405,{'error':'HEAD not supported'});return True
    if path=='/reader/state':
        try:self.reply(200,reader_state(rel))
        except (ValueError,OSError):self.reply(404,{'error':'PDF не найден'})
        return True
    if path=='/reader':
        try:reader_file(rel)
        except (ValueError,OSError):self.reply(404,{'error':'PDF не найден'});return True
        framed=parse_qs(u.query).get('workspace')==['1'] and self.headers.get('Sec-Fetch-Site')=='same-origin'
        if framed:self.reply(200,(APP/'reader.html').read_bytes(),'text/html; charset=utf-8',csp=READER_CSP.replace("frame-ancestors 'none'","frame-ancestors 'self'"),framed=True)
        else:self.reply(200,(APP/'workspace.html').read_bytes(),'text/html; charset=utf-8',csp=READER_CSP.replace('frame-src chrome-extension: moz-extension:',"frame-src 'self'"))
        return True
    if path in ('/reader.css','/reader.mjs'):
        content=(APP/path[1:]).read_bytes()
        if path.endswith('.css'):content+=b'\n'+(APP/'ui.css').read_bytes()
        self.reply(200,content,'text/css' if path.endswith('.css') else 'text/javascript');return True
    root=APP/'pdfjs'; p=root/unquote(path[len('/pdfjs/'):]); allowed={'build','web','cmaps','standard_fonts','wasm','iccs','image_decoders'}
    if path=='/pdfjs/web/pdf_viewer.css' and not p.exists() and not p.is_symlink():p=root/'web/viewer.css'
    if not p.is_relative_to(root) or p.resolve()!=p or not p.is_file() or p.relative_to(root).parts[0] not in allowed:self.reply(404,{'error':'Asset not found'});return True
    typ={'.mjs':'text/javascript','.js':'text/javascript','.css':'text/css','.wasm':'application/wasm','.svg':'image/svg+xml','.bcmap':'application/octet-stream'}.get(p.suffix,mimetypes.guess_type(p.name)[0] or 'application/octet-stream')
    # No vendor HTML pages or arbitrary executable content are exposed.
    if p.suffix.lower() in ('.html','.htm'):self.reply(404,{'error':'Asset not found'});return True
    self.reply(200,p.read_bytes(),typ,csp=READER_CSP);return True

# Only fixed native actions are accepted. Paths are selected by the user in
# the desktop dialog, never supplied by a browser or passed through a shell.
DATA_ACTIONS=frozenset(('backup','export','restore','import','relocate'))
DATA_DIALOG_LOCK=threading.Lock()
DATA_DIALOG_PROCESS=None

def data_settings(obj):
    global DATA_DIALOG_PROCESS
    action=obj.get('action')
    if action=='info' and set(obj)=={'action'}:
        return {'base':str(base()),'version':'6.0.0','desktop':bool(importlib.util.find_spec('tkinter') and (os.environ.get('DISPLAY') or os.environ.get('WAYLAND_DISPLAY')))}
    if not isinstance(action,str) or action not in DATA_ACTIONS or set(obj)!={'action'}:
        raise ValueError('Недопустимая операция с данными')
    if not importlib.util.find_spec('tkinter') or not (os.environ.get('DISPLAY') or os.environ.get('WAYLAND_DISPLAY')):
        raise ValueError('Системные диалоги требуют Python Tk и графический сеанс. Доступны команды library --backup / --restore / --relocate.')
    with DATA_DIALOG_LOCK:
        if DATA_DIALOG_PROCESS is not None and DATA_DIALOG_PROCESS.poll() is None:raise Conflict('Окно обслуживания уже открыто')
        with (STATE/'maintenance-gui.log').open('a') as log:
            DATA_DIALOG_PROCESS=subprocess.Popen([sys.executable,str(APP/'maintenance_gui.py'),action],cwd=APP,stdin=subprocess.DEVNULL,stdout=log,stderr=log,start_new_session=True)
        return {'opened':True}

def tcp_endpoint(address):
    host,number=address
    return '%08X:%04X'%(struct.unpack('=I',socket.inet_aton(host))[0],number)

def tcp_table():
    # A fresh proc read in the server's own network namespace.
    return Path('/proc/self/net/tcp').read_text(encoding='ascii').splitlines()[1:]

def established_socket(connection,inode):
    # Linux struct tcp_info begins with the one-byte TCP state. A closed
    # accepted socket must never inherit the identity of a new connection.
    info=connection.getsockopt(socket.IPPROTO_TCP,socket.TCP_INFO,1)
    if info!=b'\x01' or os.fstat(connection.fileno()).st_ino!=inode:
        raise ValueError('Accepted socket is no longer established')

def tcp_record(lines,key):
    """Return one established identity and whether it was duplicated."""
    matches=[]
    for line in lines:
        fields=line.split()
        if len(fields)<3 or tuple(fields[1:3])!=key:continue
        if len(fields)<10 or fields[3]!='01' or not fields[7].isdigit() or not fields[9].isdigit() or int(fields[9])<=0:
            raise ValueError('Unverifiable TCP socket')
        matches.append((int(fields[7]),int(fields[9])))
    if not matches or len(set(matches))!=1:raise ValueError('Missing or ambiguous TCP socket')
    return matches[0],len(matches)>1

def tcp_snapshot(lines,key,reverse,expected):
    # A duplicate is only a flag, never an exception that skips validation
    # of the other endpoint. Validate both identities before considering retry.
    own,own_duplicate=tcp_record(lines,reverse)
    peer,peer_duplicate=tcp_record(lines,key)
    if own!=expected:raise ValueError('Accepted socket identity mismatch')
    if peer[0]!=expected[0]:raise ValueError('Foreign TCP peer')
    if peer[1]==expected[1]:raise ValueError('TCP peer identity overlaps accepted socket')
    return peer,own_duplicate or peer_duplicate

def procfs_peer_uid(connection):
    """Correlate a live accepted socket with the reverse local TCP tuple.

    Pin the original accepted inode; require two fresh, unambiguous reads
    and final descriptor validation. A disconnected socket cannot regain
    its established entry through ordinary TCP tuple reuse.
    """
    inode=os.fstat(connection.fileno()).st_ino
    established_socket(connection,inode)
    remote=connection.getpeername()
    local=connection.getsockname()
    if connection.family!=socket.AF_INET or remote[0]!='127.0.0.1' or local[0]!='127.0.0.1':
        raise ValueError('Not a local IPv4 connection')
    key=(tcp_endpoint(remote),tcp_endpoint(local));reverse=key[::-1]
    expected=(os.geteuid(),inode)
    observed_peer=None
    for attempt in range(3):
        established_socket(connection,inode)
        peer,duplicate=tcp_snapshot(tcp_table(),key,reverse,expected)
        # Earlier observations can only veto, never authorize a later proof.
        if observed_peer is not None and peer!=observed_peer:raise ValueError('TCP peer identity changed')
        observed_peer=peer
        if not duplicate:
            second,duplicate=tcp_snapshot(tcp_table(),key,reverse,expected)
            if second!=peer:raise ValueError('TCP peer identity changed')
        established_socket(connection,inode)
        if not duplicate:return peer[0]
        # Only a fully validated duplicate snapshot permits retry. No
        # duplicated snapshot contributes to a successful two-read proof.
    raise ValueError('Persistent duplicate TCP socket records')

# Linux UAPI: NETLINK_SOCK_DIAG, SOCK_DIAG_BY_FAMILY, inet_diag_req_v2
# and inet_diag_msg. Use a fresh unicast netlink socket per exact query;
# no dump, wildcard endpoint, retries, or request-time fallback.
DIAG_NO_COOKIE=b'\xff'*8
DIAG_SO_COOKIE=getattr(socket,'SO_COOKIE',57)
DIAG_MAX_REPLY=65536

def diag_socket_cookie(connection):
    # SO_COOKIE is a native u64; inet_diag_sockid contains low/high u32.
    raw=connection.getsockopt(socket.SOL_SOCKET,DIAG_SO_COOKIE,8)
    if len(raw)!=8:raise ValueError('Invalid socket cookie size')
    value=struct.unpack('=Q',raw)[0]
    cookie=struct.pack('=II',value&0xffffffff,value>>32)
    if cookie==DIAG_NO_COOKIE:raise ValueError('Unverifiable socket cookie')
    return cookie

def diag_endpoints(local,remote):
    if local[0]!='127.0.0.1' or remote[0]!='127.0.0.1' or not 0<local[1]<=65535 or not 0<remote[1]<=65535:
        raise ValueError('Not a local IPv4 connection')
    return (struct.pack('!HH',local[1],remote[1])+socket.inet_aton(local[0])+bytes(12)
            +socket.inet_aton(remote[0])+bytes(12))

def diag_reply(data,flags,sender,pid,endpoints,cookie):
    if sender!=(0,0) or flags&(socket.MSG_TRUNC|socket.MSG_CTRUNC) or len(data)<16:
        raise ValueError('Invalid socket diagnostic transport')
    length,kind,header_flags,seq,dest=struct.unpack_from('=IHHII',data)
    if length<16 or len(data)!=((length+3)&~3) or seq!=1 or dest not in (0,pid) or header_flags!=0:
        raise ValueError('Invalid socket diagnostic header')
    msg=data[16:length]
    # NLMSG_ERROR, NLMSG_DONE, multipart and unexpected types are failures.
    if kind!=20 or len(msg)<72 or msg[:2]!=bytes((socket.AF_INET,1)) or msg[4:40]!=endpoints:
        raise ValueError('Unverifiable socket diagnostic identity')
    if msg[40:44]!=bytes(4):
        raise ValueError('Unexpected bound socket interface')
    returned=msg[44:52]
    uid,inode=struct.unpack_from('=II',msg,64)
    if not inode or returned==DIAG_NO_COOKIE or (cookie!=DIAG_NO_COOKIE and returned!=cookie):
        raise ValueError('Unverifiable socket diagnostic inode or cookie')
    # Ignore optional attributes only after checking their complete framing.
    offset=72
    while offset<len(msg):
        if len(msg)-offset<4:raise ValueError('Truncated socket diagnostic attribute')
        size,_=struct.unpack_from('=HH',msg,offset)
        if size<4 or offset+((size+3)&~3)>len(msg):
            raise ValueError('Invalid socket diagnostic attribute')
        offset+=(size+3)&~3
    return uid,inode,returned

def inet_diag_query(local,remote,cookie=DIAG_NO_COOKIE):
    endpoints=diag_endpoints(local,remote)
    if len(cookie)!=8:raise ValueError('Invalid socket diagnostic cookie')
    req=struct.pack('=BBBBI',socket.AF_INET,socket.IPPROTO_TCP,0,0,1<<1)+endpoints+bytes(4)+cookie
    with socket.socket(socket.AF_NETLINK,socket.SOCK_RAW,4) as nl:
        nl.bind((0,0))
        nl.settimeout(2)
        pid=nl.getsockname()[0]
        packet=struct.pack('=IHHII',16+len(req),20,1,1,pid)+req
        if nl.sendto(packet,(0,0))!=len(packet):raise ValueError('Short socket diagnostic request')
        data,ancillary,flags,sender=nl.recvmsg(DIAG_MAX_REPLY)
        if ancillary:raise ValueError('Unexpected socket diagnostic ancillary data')
        return diag_reply(data,flags,sender,pid,endpoints,cookie)

def tcp_peer_uid(connection):
    """Experimental exact INET_DIAG proof; original accepted FD is pinned."""
    if connection.family!=socket.AF_INET:raise ValueError('Not a local IPv4 connection')
    owner=os.geteuid()
    inode=os.fstat(connection.fileno()).st_ino
    cookie=diag_socket_cookie(connection)
    expected=owner,inode,cookie
    def check_descriptor():
        established_socket(connection,inode)
        if diag_socket_cookie(connection)!=cookie:raise ValueError('Accepted socket cookie changed')
    check_descriptor()
    local=connection.getsockname()
    remote=connection.getpeername()
    if inet_diag_query(local,remote,cookie)!=expected:
        raise ValueError('Accepted socket identity mismatch')
    peer=inet_diag_query(remote,local)
    if peer[0]!=owner or peer[1]==inode or peer[2]==cookie:
        raise ValueError('Foreign or overlapping TCP peer')
    if inet_diag_query(remote,local,peer[2])!=peer:
        raise ValueError('TCP peer identity changed')
    if inet_diag_query(local,remote,cookie)!=expected:
        raise ValueError('Accepted socket identity changed')
    check_descriptor()
    return owner

def peer_owner():
    # A foreign UID unmapped in a user namespace may appear as overflowuid.
    # Never authorize that ambiguous identity, or a setuid server.
    owner=os.geteuid()
    if owner!=os.getuid() or owner==int(Path('/proc/sys/kernel/overflowuid').read_text().strip()):
        raise ValueError('Ambiguous server UID')
    return owner

def trusted_peer(connection):
    try:
        owner=peer_owner()
        return tcp_peer_uid(connection)==owner
    except (OSError,ValueError,TypeError,AttributeError,OverflowError):
        return False

# This exit status identifies an unsupported local ownership proof, not an
# HTTP status. No request-time backend switch is permitted.
INET_DIAG_UNAVAILABLE=78

def check_inet_diag():
    """Run the actual authorization proof on a disposable same-UID TCP pair."""
    stage='uid'
    try:
        owner=peer_owner()
        stage='loopback'
        with socket.socket(socket.AF_INET,socket.SOCK_STREAM) as listener:
            listener.settimeout(2)
            listener.bind(('127.0.0.1',0))
            listener.listen(1)
            with socket.socket(socket.AF_INET,socket.SOCK_STREAM) as client:
                client.settimeout(2)
                client.connect(listener.getsockname())
                accepted,_=listener.accept()
                with accepted:
                    stage='ownership-proof'
                    if tcp_peer_uid(accepted)!=owner:
                        raise ValueError('Unexpected peer owner')
    except (OSError,ValueError,TypeError,AttributeError,OverflowError) as exc:
        # Do not log endpoints, cookies, inode values, paths or raw exceptions.
        number=exc.errno if isinstance(exc,OSError) else None
        reason=f'errno={number}' if type(number) is int else 'unverified'
        print(f'Libra: INET_DIAG compatibility check failed ({stage}; {reason}). '
              'A working local IPv4 INET_DIAG/SO_COOKIE/TCP_INFO proof is required. '
              'No fallback; server not started.',file=sys.stderr)
        raise SystemExit(INET_DIAG_UNAVAILABLE) from None


class Handler(BaseHTTPRequestHandler):
    def log_message(self,*a): pass
    def reply(self,status,body,typ='application/json; charset=utf-8',csp=None,framed=False):
        if not isinstance(body,bytes): body=encode(body).encode()
        self.send_response(status);self.send_header('Content-Type',typ);self.send_header('Content-Length',str(len(body)));self.send_header('Cache-Control','no-store');self.send_header('X-Content-Type-Options','nosniff');self.send_header('X-Frame-Options','SAMEORIGIN' if framed else 'DENY');self.send_header('Referrer-Policy','no-referrer');self.send_header('Content-Security-Policy',csp or "default-src 'none'; script-src 'unsafe-inline'; style-src 'unsafe-inline'; img-src 'self' data:; connect-src 'self'; base-uri 'none'; frame-ancestors 'none'; form-action 'none'");self.end_headers();self.wfile.write(body)
    def allowed(self): return self.headers.get('Host')==f'127.0.0.1:{port()}' and trusted_peer(self.connection)
    def do_GET(self):
        if not self.allowed(): return self.reply(403,{'error':'Forbidden local client'})
        if self.path=='/health': return self.reply(200,{'app':'library-3','version':'6.0.0','instance':config()['instance']})
        if urlparse(self.path).path in ('/workspace','/workspace.mjs'):
            if self.headers.get('Sec-Fetch-Site')=='cross-site':return self.reply(403,{'error':'Forbidden'})
            if urlparse(self.path).path=='/workspace.mjs':return self.reply(200,(APP/'workspace.mjs').read_bytes(),'text/javascript')
            return self.reply(200,(APP/'workspace.html').read_bytes(),'text/html; charset=utf-8',csp=READER_CSP.replace('frame-src chrome-extension: moz-extension:','frame-src \'self\''))
        if self.path=='/reader/catalog':
            with connect() as c:
                data=[]
                for r in c.execute("SELECT i.id,i.path,i.payload,r.page,e.chapter FROM items i LEFT JOIN reader_positions r ON i.id=r.id LEFT JOIN ebook_positions e ON i.id=e.id WHERE i.present=1 ORDER BY max(coalesce(r.updated,0),coalesce(e.updated,0)) DESC,i.path"):
                    if not (r['path'].lower().endswith('.pdf') or ebook_path(r['path'])):continue
                    d=json.loads(r['payload']);d.update(features.overrides(c,r['id']));data.append(dict(path=r['path'],title=d.get('title',Path(r['path']).stem),author=d.get('author',''),page=r['page'],chapter=r['chapter']))
            return self.reply(200,data)
        if ebook_get(self) or reader_get(self): return
        if self.path.startswith('/cover/'):
            try: result=cover_for(self.path.removeprefix('/cover/'))
            except (OSError,ValueError,KeyError,StopIteration,zipfile.BadZipFile,ET.ParseError,subprocess.TimeoutExpired): result=None
            if result: return self.reply(200,result[0],result[1])
            return self.reply(404,{'error':'No cover'})
        if self.path=='/libra.svg':return self.reply(200,(APP/'libra.svg').read_bytes(),'image/svg+xml')
        if urlparse(self.path).path not in ('/','/libra-desktop'): return self.reply(404,{'error':'Not found'})
        with connect() as c: data,fs,state=load(c)
        tpl=(APP/'template-v3.html').read_text(encoding='utf-8')
        assets={'__STYLES__':'styles.css','__CORE__':'core.js','__VIEWS__':'views.js'}
        tpl=re.sub('|'.join(assets),lambda m:(APP/assets[m.group()]).read_text(encoding='utf-8')+('\n'+(APP/'ui.css').read_text(encoding='utf-8') if m.group()=='__STYLES__' else ''),tpl)
        mapping={'__DATA__':safe(data),'__FOLDERS__':safe(fs),'__STATE__':safe(state),'__TOKEN__':safe(TOKEN),'__VERSION_LABEL__':'6.0.0'}
        html=re.sub('|'.join(mapping),lambda m:mapping[m.group()],tpl)
        self.reply(200,html.encode(),'text/html; charset=utf-8')
    def do_HEAD(self):
        if not self.allowed(): return self.reply(403,{'error':'Forbidden local client'})
        if not reader_get(self,True): self.send_response(404);self.end_headers()
    def do_POST(self):
        if not self.allowed() or self.headers.get('Origin')!=f'http://127.0.0.1:{port()}' or not secrets.compare_digest(self.headers.get('X-Library-Token',''),TOKEN): return self.reply(403,{'error':'Forbidden'})
        try:
            n=int(self.headers.get('Content-Length','0'))
            if not 0<n<=8*1024*1024 or self.headers.get_content_type()!='application/json': raise ValueError('Invalid body')
            obj=json.loads(self.rfile.read(n))
            if not isinstance(obj,dict):raise ValueError('Invalid body')
            if self.path=='/api/data-settings':return self.reply(200,data_settings(obj))
            if self.path=='/api/catalog-refresh':return self.reply(200,refresh_catalog(obj))
            if self.path=='/api/reader-plan':return self.reply(200,reader_plan(obj))
            if self.path=='/api/text-index':return self.reply(200,index_one(obj))
            if self.path in ('/api/metadata','/api/metadata-bulk','/api/collections','/api/notebook','/api/text-status','/api/text-search'):
                with connect() as c:
                    if self.path in ('/api/metadata','/api/metadata-bulk','/api/collections'):c.execute('BEGIN IMMEDIATE')
                    if self.path=='/api/metadata':result=features.metadata_change(c,obj)
                    elif self.path=='/api/metadata-bulk':result=features.bulk_metadata_change(c,obj)
                    elif self.path=='/api/collections':result=features.collection_change(c,obj)
                    elif self.path=='/api/notebook':result={'entries':features.notebook(c)}
                    elif self.path=='/api/text-status':result=features.index_status(c,search_root())
                    else:result=features.search(c,obj.get('query'),search_root())
                return self.reply(200,result)
            if self.path=='/api/generated-outline':return self.reply(200,generated_outline(obj))
            if self.path=='/api/outline-ai':return self.reply(200,AI_OUTLINES.request(obj))
            if self.path=='/api/reading-stats':return self.reply(200,reader_statistics(obj))
            if self.path=='/api/reader-regions':return self.reply(200,reader_regions(obj))
            if self.path=='/api/study':return self.reply(200,study_request(obj))
            if self.path=='/api/pdf-ink':return self.reply(200,reader_ink(obj))
            if self.path=='/api/ocr-search':return self.reply(200,ocr_search(obj))
            if self.path=='/api/ocr-page':return self.reply(200,ocr_page(obj))
            if self.path=='/api/bookmark-note':return self.reply(200,bookmark_note_change(obj))
            if self.path=='/api/annotation': return self.reply(200,annotation_change(obj))
            if self.path=='/api/ebook-position': return self.reply(200,ebook_save(obj))
            if self.path=='/api/ebook-bookmark': return self.reply(200,ebook_bookmark(obj))
            if self.path=='/api/reader-bookmark': return self.reply(200,reader_bookmark(obj))
            if self.path=='/api/reader-position': return self.reply(200,reader_save(obj))
            if self.path=='/api/card-update': return self.reply(200,card_update(obj))
            if self.path=='/api/save': return self.reply(200,store(obj))
            if self.path=='/api/open':
                rel=obj.get('path')
                if not isinstance(rel,str): raise ValueError('Invalid path')
                with connect() as c: row=c.execute('SELECT payload FROM folders WHERE path=?',(rel,)).fetchone()
                if not row: raise ValueError('Not indexed')
                root=base(); p=root/rel
                if p.resolve()!=p or not p.exists() or not any(p.is_relative_to(root/n) for n in ('Books','Courses')): raise ValueError('File missing or unsafe. Refresh the index.')
                # Never execute unknown files via the shell; use the desktop MIME handler.
                subprocess.Popen(['xdg-open',str(p)],stdin=subprocess.DEVNULL,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,start_new_session=True)
                return self.reply(200,{'ok':True})
            return self.reply(404,{'error':'Not found'})
        except Conflict as e: self.reply(409,{'error':str(e)})
        except (ValueError,TypeError,AttributeError,OSError) as e: self.reply(400,{'error':str(e)})
        except Exception as e: self.reply(500,{'error':str(e)})

def main():
    p=argparse.ArgumentParser();p.add_argument('action',choices=['refresh','serve','check-inet-diag']);a=p.parse_args()
    if a.action=='refresh': refresh()
    elif a.action=='check-inet-diag':
        check_inet_diag()
        print('Libra: INET_DIAG compatibility check passed.')
    else:
        check_inet_diag()
        recovery.assert_idle(STATE)
        STATE.mkdir(parents=True,exist_ok=True,mode=0o700)
        with (STATE/'serve.lock').open('a') as lock:
            try:fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
            except BlockingIOError:raise SystemExit('Library server or maintenance already active')
            recovery.assert_idle(STATE)
            with connect(): pass
            def terminate(*_):raise SystemExit(0)
            signal.signal(signal.SIGTERM,terminate)
            try:
                with ThreadingHTTPServer(('127.0.0.1',port()),Handler) as http:http.serve_forever()
            finally:AI_OUTLINES.close()
if __name__=='__main__': main()
