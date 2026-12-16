#!/usr/bin/env python3
"""Local setup and portable user-data maintenance for Libra."""
import argparse, contextlib, datetime, fcntl, hashlib, json, os, re, secrets, shutil, signal, socket, sqlite3, subprocess, sys, tempfile, time, zipfile
from pathlib import Path
import recovery
import uuid

FORMAT='libra-user-data-1'
MAX_DB=4*1024**3

def xdg(key,fallback):
    p=Path(os.environ.get(key) or Path.home()/fallback)
    return p if p.is_absolute() else Path.home()/fallback

def locations():
    return (xdg('XDG_DATA_HOME','.local/share')/'library',
            xdg('XDG_STATE_HOME','.local/state')/'library',
            xdg('XDG_CONFIG_HOME','.config')/'library'/'config.json',
            Path.home()/'.local/bin/library')

def sha(path):
    h=hashlib.sha256()
    with path.open('rb') as f:
        for chunk in iter(lambda:f.read(1024*1024),b''):h.update(chunk)
    return h.hexdigest()

def atomic(path,data,mode=0o600):
    with tempfile.NamedTemporaryFile(dir=path.parent,delete=False) as f:
        temp=Path(f.name);f.write(data);f.flush();os.fsync(f.fileno())
    try:temp.chmod(mode);os.replace(temp,path);recovery.sync_dir(path.parent)
    finally:temp.unlink(missing_ok=True)

def json_bytes(obj):
    return (json.dumps(obj,ensure_ascii=False,indent=2)+'\n').encode()

def root_path(value,create=False,mountpoint=recovery.AUTO_LIBRARY_MOUNT):
    p=Path(value).expanduser().resolve()
    app,state,cfg,_=locations()
    for protected in (app.resolve(),state.resolve(),cfg.parent.resolve()):
        if p==protected or p.is_relative_to(protected):raise ValueError('Choose a library outside Libra application and state directories')
        for n in ('Books','Courses'):
            if protected.is_relative_to(p/n):raise ValueError('Library folders overlap application data')
    recovery.require_disjoint((app,state,cfg.parent,p/'Books',p/'Courses'),'Library folders overlap application data')
    recovery.library_mount(p,mountpoint)
    if create:recovery.durable_mkdir(p)
    if not p.is_dir():raise ValueError('Library root does not exist: '+str(p))
    for n in ('Books','Courses'):
        q=p/n
        if q.is_symlink():raise ValueError('Unsafe library folder: '+str(q))
        if create:recovery.durable_mkdir(q)
        if not q.is_dir():raise ValueError('Missing library folder: '+str(q))
    return p

def read_config(cfg):
    value=json.loads(cfg.read_text())
    if not isinstance(value,dict) or not isinstance(value.get('instance'),str) or not isinstance(value.get('base'),str) or type(value.get('port')) is not int or not 1<=value['port']<=65535:raise ValueError('Invalid configuration')
    return value

def choose_port():
    with socket.socket() as sock:
        try:sock.bind(('127.0.0.1',18764))
        except OSError:sock.bind(('127.0.0.1',0))
        return sock.getsockname()[1]

def pdfjs_source(value):
    p=Path(value).expanduser().resolve()
    for name in ('build/pdf.mjs','build/pdf.worker.mjs'):
        q=p/name
        if not q.is_file() or q.is_symlink() or q.stat().st_size==0:raise ValueError('PDF.js distribution missing '+name)
    if not any((p/name).is_file() and not (p/name).is_symlink() and (p/name).stat().st_size>0 for name in ('web/pdf_viewer.css','web/viewer.css')):
        raise ValueError('PDF.js distribution missing viewer stylesheet')
    for q in p.rglob('*'):
        if q.is_symlink() or not (q.is_dir() or q.is_file()):raise ValueError('Unsafe PDF.js file: '+str(q))
    return p

BUNDLE_TOP=('deploy.py','launcher.py','setup_gui.py','install.sh','VERSION','README.md','baseline-4.3.1.json','baseline-4.3.2-blobs.json','docs/release-6.md','LICENSE','docs/third-party.md')
PDF_DIRS=('build','web','cmaps','standard_fonts','wasm','iccs','image_decoders')
PDF_NOTICES=('LICENSE','LICENSE.txt','NOTICE')

def verify_bundle(repo,names):
    """Check a trusted unpacked bundle for corruption, not authenticity."""
    manifest=repo/'bundle-manifest.json'
    vendor=repo/'vendor'/'pdfjs'
    if not manifest.exists() and not manifest.is_symlink():
        if vendor.exists() or vendor.is_symlink():raise ValueError('Bundled PDF.js requires a manifest')
        return False
    if manifest.is_symlink() or not manifest.is_file() or manifest.stat().st_size>8*1024*1024:
        raise ValueError('Unsafe bundle manifest')
    value=json.loads(manifest.read_text())
    if not isinstance(value,dict) or value.get('version')!=(repo/'VERSION').read_text().strip() or not isinstance(value.get('files'),dict):
        raise ValueError('Invalid bundle manifest/version')
    files=value['files']
    expected=set(BUNDLE_TOP)|{'app/'+n for n in names}
    if not vendor.is_dir() or vendor.is_symlink() or vendor.parent.is_symlink():raise ValueError('Bundled PDF.js missing or unsafe')
    for p in vendor.rglob('*'):
        if p.is_symlink() or not (p.is_dir() or p.is_file()):raise ValueError('Unsafe bundle member')
        rel=p.relative_to(vendor)
        if rel.parts[0] not in PDF_DIRS+PDF_NOTICES:raise ValueError('Unexpected PDF.js member')
        if p.is_file():expected.add(p.relative_to(repo).as_posix())
    if set(files)!=expected:raise ValueError('Bundle manifest file set mismatch')
    for rel in sorted(expected):
        p=repo/rel
        if any(q.is_symlink() for q in (p,*[q for q in p.parents if q!=repo and q.is_relative_to(repo)])) or not p.is_file():
            raise ValueError('Missing or unsafe bundle member: '+rel)
        if not isinstance(files[rel],str) or not re.fullmatch(r'[0-9a-f]{64}',files[rel]) or sha(p)!=files[rel]:
            raise ValueError('Bundle checksum mismatch: '+rel)
    if not any((vendor/n).is_file() and (vendor/n).stat().st_size for n in ('LICENSE','LICENSE.txt')):
        raise ValueError('Bundled PDF.js license missing')
    for notice in ('LICENSE','docs/third-party.md'):
        if not (repo/notice).stat().st_size:raise ValueError('Empty Libra license or third-party inventory: '+notice)
    pdfjs_source(vendor)
    return True

def install(repo,names,root=None,pdfjs=None):
    verify_bundle(repo,names)
    if root is None or pdfjs is None:
        if not sys.stdin.isatty():raise ValueError('Provide --library-root and --pdfjs-dir for non-interactive installation')
        print('Либра. — первоначальная настройка')
        if root is None:root=input('Папка библиотеки [~/Library]: ').strip() or '~/Library'
        if pdfjs is None:pdfjs=input('Распакованный официальный PDF.js (generic distribution): ').strip()
        if not pdfjs:raise ValueError('Specify a local PDF.js distribution')
    app,state,cfg,launcher=locations()
    targets=(app,state,cfg.parent,launcher)
    recovery.require_disjoint(targets,moving=True)
    with recovery.move_lock(state):
        recovery.assert_idle(state)
        for p in targets:
            if recovery.present(p) or recovery.present(retired_path(p)):
                raise ValueError('Existing installation or occupied path; inspect first: '+str(p))
        source=pdfjs_source(pdfjs)
        recovery.require_disjoint((*targets,source),'PDF.js source overlaps installation')
        requested_root=Path(root).expanduser().resolve()
        if requested_root==source or requested_root.is_relative_to(source):raise ValueError('Library must not be inside PDF.js distribution')
        mountpoint=recovery.library_mount(requested_root)
        root=root_path(root,create=True,mountpoint=mountpoint)
        payload={name:(repo/'app'/name).read_bytes() for name in names}
        launcher_data=(repo/'launcher.py').read_bytes()
        for name,data in [*payload.items(),('launcher.py',launcher_data)]:
            if name.endswith('.py'):compile(data,name,'exec')
        for p in targets:recovery.durable_mkdir(p.parent)
        token=uuid.uuid4().hex
        pairs=recovery.move_pairs(app,state,cfg,launcher,'install',token)
        staged_app,staged_config,staged_state,staged_launcher=[a for a,b in pairs]
        made=[]
        try:
            for path in (staged_app,staged_config,staged_state):
                path.mkdir(mode=0o700);made.append(path)
            for name,data in payload.items():atomic(staged_app/name,data)
            (staged_app/'pdfjs').mkdir(mode=0o700)
            for name in PDF_DIRS:
                if (source/name).is_dir():shutil.copytree(source/name,staged_app/'pdfjs'/name)
            for name in PDF_NOTICES:
                if (source/name).is_file():shutil.copy2(source/name,staged_app/'pdfjs'/name)
            conf={'base':str(root),'library_mount':mountpoint,'port':choose_port(),'instance':secrets.token_urlsafe(24)}
            atomic(staged_config/'config.json',json_bytes(conf))
            # The subprocess imports only staged code and writes only staged state.
            code="import server,sys;from pathlib import Path;server.STATE=Path(sys.argv[1]);server.CONFIG=Path(sys.argv[2]);server.DB=server.STATE/'library.sqlite3';server.refresh()"
            subprocess.run([sys.executable,'-c',code,str(staged_state),str(staged_config/'config.json')],cwd=staged_app,check=True)
            with contextlib.closing(sqlite3.connect(staged_state/'library.sqlite3')) as c:
                if c.execute('PRAGMA wal_checkpoint(TRUNCATE)').fetchone()[0]:raise ValueError('Staged SQLite checkpoint blocked')
                if c.execute('PRAGMA journal_mode=DELETE').fetchone()[0]!='delete':raise ValueError('Staged database is not standalone')
                check_db(c)
            receipt={'version':(repo/'VERSION').read_text().strip(),'hashes':{n:sha(staged_app/n) for n in names},'launcher_hash':hashlib.sha256(launcher_data).hexdigest(),'repository':str(repo)}
            atomic(staged_state/'git-deployment.json',json_bytes(receipt))
            fd=os.open(staged_launcher,os.O_WRONLY|os.O_CREAT|os.O_EXCL,0o700);made.append(staged_launcher)
            with os.fdopen(fd,'wb') as f:f.write(launcher_data);f.flush();os.fsync(f.fileno())
            for directory in (staged_app,staged_config,staged_state):
                for current,dirs,files in os.walk(directory,topdown=False):
                    for name in files:
                        p=Path(current)/name;recovery.regular(p);recovery.sync_file(p)
                    recovery.sync_dir(Path(current))
            recovery.begin_moves(app,state,cfg,launcher,'install',token)
            recovery.finish_moves(app,state,cfg,launcher)
        except BaseException:
            # Once the journal is published, preserve every member for replay.
            if not recovery.present(recovery.move_marker(state)):
                for path in reversed(made):
                    if path==staged_launcher:path.unlink(missing_ok=True)
                    elif path.exists():shutil.rmtree(path)
            raise
    print('Installed:',receipt['version'],'\nLibrary:',root,'\nOpen:',launcher)
    print('Optional desktop menu entry: library --desktop')


def readonly(path):
    return recovery.ro(path)

def check_db(c):
    if c.execute('PRAGMA integrity_check').fetchall()!=[('ok',)]:raise ValueError('SQLite integrity check failed')

def schema(c):
    rows=c.execute("SELECT type,name,tbl_name,sql FROM sqlite_master WHERE name NOT LIKE 'sqlite_%' ORDER BY type,name").fetchall()
    if any(row[0] not in ('table','index') or not isinstance(row[3],str) or (row[0]=='table' and not re.match(r'^CREATE TABLE\b',row[3],re.I)) for row in rows):raise ValueError('Unexpected database objects')
    return rows

def snapshot(db,dst):
    recovery.copy_db(db,dst,snapshot=True)

def version(state):
    return json.loads((state/'git-deployment.json').read_text())['version']

def export_archive(state,output):
    output=Path(output).expanduser().absolute()
    if output.exists() or output.is_symlink():raise ValueError('Backup destination exists; choose a new file')
    if not output.parent.is_dir():raise ValueError('Backup destination directory does not exist')
    with tempfile.TemporaryDirectory(dir=state,prefix='.snapshot-') as tmp:
        db=Path(tmp)/'library.sqlite3';snapshot(state/'library.sqlite3',db)
        if db.stat().st_size>MAX_DB:raise ValueError('Database exceeds portable archive limit')
        manifest={'format':FORMAT,'version':version(state),'created':datetime.datetime.now(datetime.timezone.utc).isoformat(),'database_bytes':db.stat().st_size,'sha256':sha(db)}
        fd,name=tempfile.mkstemp(dir=output.parent,prefix='.libra-');os.close(fd);temp=Path(name)
        try:
            with zipfile.ZipFile(temp,'w',compression=zipfile.ZIP_STORED) as z:
                z.writestr('manifest.json',json_bytes(manifest));z.write(db,'library.sqlite3')
            with temp.open('rb') as f:os.fsync(f.fileno())
            os.link(temp,output)
            # Persist the new directory entry before reporting a successful export.
            recovery.sync_dir(output.parent)
        finally:temp.unlink(missing_ok=True)
    print('Backup created:',output)
    return output

def unpack(source,dst,expected_version):
    source=Path(source).expanduser()
    if not source.is_file():raise ValueError('Backup file does not exist')
    with zipfile.ZipFile(source) as z:
        infos=z.infolist()
        if sorted(i.filename for i in infos)!=['library.sqlite3','manifest.json']:raise ValueError('Unexpected archive contents')
        meta=z.getinfo('manifest.json');data=z.getinfo('library.sqlite3')
        if meta.file_size>16384 or data.file_size<=0 or data.file_size>MAX_DB or any(i.compress_type!=zipfile.ZIP_STORED for i in infos):raise ValueError('Unsupported archive size or compression')
        manifest=json.loads(z.read(meta))
        compatible={expected_version}
        compatible.update({
            '6.0.0-rc.2': {'6.0.0-rc.1'},
            '6.0.0-rc.3': {'6.0.0-rc.1','6.0.0-rc.2'},
            '6.0.0-rc.4': {'6.0.0-rc.1','6.0.0-rc.2','6.0.0-rc.3'},
            '6.0.0-rc.5': {'6.0.0-rc.1','6.0.0-rc.2','6.0.0-rc.3','6.0.0-rc.4'},
            '6.0.0-rc.6': {'6.0.0-rc.1','6.0.0-rc.2','6.0.0-rc.3','6.0.0-rc.4','6.0.0-rc.5'},
            '6.0.0-rc.7': {'6.0.0-rc.1','6.0.0-rc.2','6.0.0-rc.3','6.0.0-rc.4','6.0.0-rc.5','6.0.0-rc.6'},
            '6.0.0-rc.8': {'6.0.0-rc.1','6.0.0-rc.2','6.0.0-rc.3','6.0.0-rc.4','6.0.0-rc.5','6.0.0-rc.6','6.0.0-rc.7'},
            '6.0.0-rc.9': {'6.0.0-rc.1','6.0.0-rc.2','6.0.0-rc.3','6.0.0-rc.4','6.0.0-rc.5','6.0.0-rc.6','6.0.0-rc.7','6.0.0-rc.8'},
            '6.0.0-rc.10': {'6.0.0-rc.1','6.0.0-rc.2','6.0.0-rc.3','6.0.0-rc.4','6.0.0-rc.5','6.0.0-rc.6','6.0.0-rc.7','6.0.0-rc.8','6.0.0-rc.9'},
            '6.0.0-rc.11': {'6.0.0-rc.1','6.0.0-rc.2','6.0.0-rc.3','6.0.0-rc.4','6.0.0-rc.5','6.0.0-rc.6','6.0.0-rc.7','6.0.0-rc.8','6.0.0-rc.9','6.0.0-rc.10'},
            '6.0.0-rc.12': {'6.0.0-rc.1','6.0.0-rc.2','6.0.0-rc.3','6.0.0-rc.4','6.0.0-rc.5','6.0.0-rc.6','6.0.0-rc.7','6.0.0-rc.8','6.0.0-rc.9','6.0.0-rc.10','6.0.0-rc.11'},
            '6.0.0-rc.13': {'6.0.0-rc.1','6.0.0-rc.2','6.0.0-rc.3','6.0.0-rc.4','6.0.0-rc.5','6.0.0-rc.6','6.0.0-rc.7','6.0.0-rc.8','6.0.0-rc.9','6.0.0-rc.10','6.0.0-rc.11','6.0.0-rc.12'},
            '6.0.0-rc.15': {f'6.0.0-rc.{i}' for i in range(1,15)},
            '6.0.0-rc.16': {f'6.0.0-rc.{i}' for i in range(1,16)},
            '6.0.0-rc.17': {f'6.0.0-rc.{i}' for i in range(1,17)},
            '6.0.0-rc.18': {f'6.0.0-rc.{i}' for i in range(1,18)},
            '6.0.0-rc.19': {f'6.0.0-rc.{i}' for i in range(1,19)},
            '6.0.0-rc.20': {f'6.0.0-rc.{i}' for i in range(1,20)},
            '6.0.0-rc.21': {f'6.0.0-rc.{i}' for i in range(1,21)},
            '6.0.0-rc.22': {f'6.0.0-rc.{i}' for i in range(1,22)},
            '6.0.0-rc.23': {f'6.0.0-rc.{i}' for i in range(1,23)},
            '6.0.0-rc.24': {f'6.0.0-rc.{i}' for i in range(1,24)},
            '6.0.0-rc.25': {f'6.0.0-rc.{i}' for i in range(1,25)},
            '6.0.0-rc.26': {f'6.0.0-rc.{i}' for i in range(1,26)},
            '6.0.0-rc.27': {f'6.0.0-rc.{i}' for i in range(1,27)},
            '6.0.0-rc.28': {f'6.0.0-rc.{i}' for i in range(1,28)},
            '6.0.0-rc.29': {f'6.0.0-rc.{i}' for i in range(1,29)},
            '6.0.0-rc.30': {f'6.0.0-rc.{i}' for i in range(1,30)},
            '6.0.0-rc.31': {f'6.0.0-rc.{i}' for i in range(1,31)},
            '6.0.0-rc.32': {f'6.0.0-rc.{i}' for i in range(1,32)},
            '6.0.0-rc.33': {f'6.0.0-rc.{i}' for i in range(1,33)},
            '6.0.0-rc.34': {f'6.0.0-rc.{i}' for i in range(1,34)},
            '6.0.0-rc.35': {f'6.0.0-rc.{i}' for i in range(1,35)},
            '6.0.0-rc.14': {'6.0.0-rc.1','6.0.0-rc.2','6.0.0-rc.3','6.0.0-rc.4','6.0.0-rc.5','6.0.0-rc.6','6.0.0-rc.7','6.0.0-rc.8','6.0.0-rc.9','6.0.0-rc.10','6.0.0-rc.11','6.0.0-rc.12','6.0.0-rc.13'},
        }.get(expected_version, set()))
        if not isinstance(manifest,dict) or manifest.get('format')!=FORMAT or manifest.get('version') not in compatible:raise ValueError('Backup must use a supported Libra version')
        if manifest.get('database_bytes')!=data.file_size:raise ValueError('Backup size mismatch')
        with z.open(data) as src,dst.open('xb') as out:shutil.copyfileobj(src,out,1024*1024)
        if sha(dst)!=manifest.get('sha256'):raise ValueError('Backup checksum mismatch')
    with contextlib.closing(readonly(dst)) as c:check_db(c);schema(c)

def owned_servers(app):
    result=[]
    for p in Path('/proc').iterdir():
        if not p.name.isdigit():continue
        try:
            if p.stat().st_uid!=os.getuid():continue
            argv=[os.fsdecode(x) for x in (p/'cmdline').read_bytes().split(b'\0') if x]
            if len(argv)==3 and Path(argv[0]).name.startswith('python') and Path(argv[1]).resolve()==(app/'server.py').resolve() and argv[2]=='serve':result.append(int(p.name))
        except (OSError,ValueError):pass
    return result

def port_busy(conf):
    with socket.socket() as sock:
        sock.settimeout(.3)
        return sock.connect_ex(('127.0.0.1',conf['port']))==0

@contextlib.contextmanager
def maintenance(app,state,conf):
    with contextlib.ExitStack() as stack:
        lock=stack.enter_context((state/'launch.lock').open('a'))
        fcntl.flock(lock,fcntl.LOCK_EX)
        recovery.assert_idle(state)
        serve=stack.enter_context((state/'serve.lock').open('a'))
        try:fcntl.flock(serve,fcntl.LOCK_EX|fcntl.LOCK_NB)
        except BlockingIOError:raise ValueError('Close reader tabs and run library --stop first')
        recovery.exclusive_data(state,stack)
        if owned_servers(app) or port_busy(conf):raise ValueError('Server or port still active; close tabs and run library --stop')
        yield

def stop(app,state,conf):
    with (state/'launch.lock').open('a') as lock:
        fcntl.flock(lock,fcntl.LOCK_EX)
        pids=owned_servers(app)
        if len(pids)>1:raise ValueError('Multiple servers; inspect them manually')
        if pids:
            pid=pids[0]
            recovery.terminate_server(app,pid)
            for _ in range(100):
                if not owned_servers(app) and not port_busy(conf):break
                time.sleep(.1)
            else:raise ValueError('Server did not stop')
        elif port_busy(conf):raise ValueError('Unrelated service uses the library port')
    print('Library server stopped')

SIGNATURE_TABLES=('generated_outlines','outline_drafts','reader_regions','ocr_pages','reading_pace','study_entries','pdf_ink')

def indexed_signatures(c):
    result={}
    for ident,legacy,content_hash,mtime,size in c.execute('SELECT id,legacy,hash,mtime,size FROM items WHERE present=1 AND hash IS NOT NULL'):
        m=re.fullmatch(r'b:(\d+):(\d+)',legacy)
        if m and type(mtime) is int and type(size) is int and int(m[2])==size and re.fullmatch(r'[0-9a-f]{64}',content_hash):
            result[ident]=(content_hash,'stat:'+m[1]+':'+str(size)+':'+str(mtime))
    return result

def rebind_signatures(db,old):
    # The indexer's refresh retained an ID only after matching the file's SHA-256.
    # Only migrate the exact previously indexed signature. Never infer identity for
    # folder-only files or stale versions; conflicting rows abort staging.
    with contextlib.closing(sqlite3.connect(db)) as c:
        with c:
            c.execute('BEGIN IMMEDIATE')
            new=indexed_signatures(c);count=0
            for ident,(digest,before) in old.items():
                target=new.get(ident)
                if not target or target[0]!=digest or target[1]==before:continue
                for table in SIGNATURE_TABLES:
                    c.execute('UPDATE '+table+' SET signature=? WHERE book=? AND signature=?',(target[1],ident,before))
                    count+=c.execute('SELECT changes()').fetchone()[0]
            return count

def refresh_staged(app,db,root,mountpoint=recovery.AUTO_LIBRARY_MOUNT):
    mountpoint=recovery.library_mount(root,mountpoint)
    code="import server,sys,json;from pathlib import Path;server.DB=Path(sys.argv[1]);server.config=lambda:json.loads(sys.argv[2]);server.refresh()"
    subprocess.run([sys.executable,'-c',code,str(db),json.dumps({'base':str(root),'library_mount':mountpoint})],cwd=app,check=True)

def replace_data(app,state,cfg,source=None,new_root=None,expected_version=None):
    conf=read_config(cfg);db=state/'library.sqlite3'
    requested=Path(new_root if new_root is not None else conf['base']).expanduser().resolve()
    same=requested==Path(conf['base']).resolve()
    mountpoint=recovery.library_mount(requested,conf.get('library_mount',recovery.AUTO_LIBRARY_MOUNT) if same else recovery.AUTO_LIBRARY_MOUNT)
    root=root_path(requested,mountpoint=mountpoint)
    with maintenance(app,state,conf):
        if read_config(cfg)!=conf:raise ValueError('Configuration changed; retry')
        if expected_version is not None and version(state)!=expected_version:raise ValueError('Libra version changed; retry')
        recovery.library_mount(root,mountpoint)
        with tempfile.TemporaryDirectory(dir=state,prefix='.restore-') as tmp:
            tmp=Path(tmp);staged=tmp/'staged.sqlite3';prior=tmp/'prior.sqlite3'
            snapshot(db,prior)
            if source is not None:unpack(source,staged,version(state))
            else:snapshot(db,staged)
            with contextlib.closing(readonly(prior)) as old,contextlib.closing(readonly(staged)) as candidate:
                if schema(old)!=schema(candidate):raise ValueError('Database schema mismatch; restore into a matching Libra installation')
                signatures=indexed_signatures(candidate)
            refresh_staged(app,staged,root,mountpoint)
            rebound=rebind_signatures(staged,signatures)
            with contextlib.closing(readonly(staged)) as candidate:check_db(candidate)
            print('Rebound signature-bound records:',rebound)
            backup_dir=state/'backups';backup_dir.mkdir(mode=0o700,exist_ok=True)
            if backup_dir.is_symlink() or not backup_dir.is_dir():raise ValueError('Unsafe backup directory')
            recovery.sync_dir(state)
            name='before-restore-'+datetime.datetime.now().strftime('%Y%m%d-%H%M%S-%f')+'.libra.zip'
            export_archive(state,backup_dir/name)
            old_config=cfg.read_bytes()
            atomic(backup_dir/(name+'.config.json'),old_config)
            launcher=locations()[3]
            recovery.library_mount(root,mountpoint)
            recovery.begin(app,state,cfg,launcher,'restore')
            try:
                recovery.copy_db(staged,db)
                recovery.atomic(cfg,json_bytes({**conf,'base':str(root),'library_mount':mountpoint}))
            except BaseException:
                recovery.rollback(app,state,cfg,launcher)
                raise
            recovery.complete(state)
    print('User data restored.' if source else 'Library location changed.','\nLibrary:',root,'\nOriginal book files unchanged. Open: library')

def desktop_contents(launcher,app):
    return recovery.desktop_contents(launcher,app)


def desktop(launcher):
    state=locations()[1]
    with (state/'launch.lock').open('a') as lock:
        fcntl.flock(lock,fcntl.LOCK_EX)
        recovery.assert_idle(state)
        return _desktop(launcher)

def _desktop(launcher):
    directory=xdg('XDG_DATA_HOME','.local/share')/'applications';recovery.durable_mkdir(directory)
    target=directory/'libra-local.desktop'
    legacy,contents=desktop_contents(launcher,locations()[0])
    if target.is_symlink() or (target.exists() and not target.is_file()):raise ValueError('Unsafe desktop entry; not overwriting')
    if target.exists():
        previous=target.read_bytes()
        if previous==legacy:recovery.atomic(target,contents,0o644)
        elif previous!=contents:raise ValueError('Desktop entry already exists; not overwriting')
    else:
        # Publish a fully synced file without ever replacing an occupied path.
        with tempfile.NamedTemporaryFile(dir=directory,prefix='.libra-desktop-',delete=False) as f:
            temp=Path(f.name)
            try:
                os.fchmod(f.fileno(),0o644)
                f.write(contents);f.flush();os.fsync(f.fileno())
                os.link(temp,target)
                recovery.sync_dir(directory)
            finally:temp.unlink(missing_ok=True)
    # A previous attempt may have published the complete name but failed to
    # sync its directory. Every successful return must retry durability, even
    # when the existing managed entry already has the desired bytes.
    recovery.sync_file(target)
    recovery.sync_dir(directory)
    print('Desktop menu entry:',target)

def installed_receipt(app,state,launcher):
    receipt=state/'git-deployment.json'
    if any(p.is_symlink() for p in (app,state,launcher,receipt)) or not receipt.is_file():
        raise ValueError('Unsafe or missing installation receipt')
    r=json.loads(receipt.read_text())
    hashes=r.get('hashes')
    if not isinstance(hashes,dict) or not hashes:
        raise ValueError('Invalid receipt hashes')
    for name,digest in hashes.items():
        if not isinstance(name,str) or not re.fullmatch(r'[A-Za-z0-9_.-]+',name) or name in ('.','..'):
            raise ValueError('Unsafe receipt filename')
        path=app/name
        if not path.is_file() or path.is_symlink() or sha(path)!=digest:
            raise ValueError('Installed code modified or missing: '+name)
    if not launcher.is_file() or sha(launcher)!=r.get('launcher_hash'):
        raise ValueError('Installed launcher modified or missing')
    return r

def doctor(app,state,cfg,launcher):
    import importlib.util
    checks={}
    def check(name,fn,required=True):
        try:fn();checks[name]={'ok':True,'required':required}
        except (OSError,ValueError,TypeError,AttributeError,sqlite3.Error,RuntimeError) as e:
            checks[name]={'ok':False,'required':required,'detail':str(e)}
    def require(ok,message):
        if not ok:raise ValueError(message)
    check('installed_code',lambda:installed_receipt(app,state,launcher))
    def check_root():
        conf=read_config(cfg)
        return root_path(conf['base'],mountpoint=conf.get('library_mount',recovery.AUTO_LIBRARY_MOUNT))
    check('library_root',check_root)
    def db_check():
        db=state/'library.sqlite3'
        require(db.is_file() and not db.is_symlink(),'Missing or unsafe database')
        with contextlib.closing(readonly(db)) as c:
            require(c.execute('PRAGMA quick_check').fetchall()==[('ok',)],'SQLite quick_check failed')
    check('database',db_check)
    check('pdfjs',lambda:pdfjs_source(app/'pdfjs'))
    check('browser',lambda:require(any(shutil.which(x) for x in ('chromium','chromium-browser','google-chrome','google-chrome-stable','brave','brave-browser','brave-browser-stable','microsoft-edge','microsoft-edge-stable','vivaldi','vivaldi-stable')),'No supported Chromium executable'))
    check('xdg_open',lambda:require(shutil.which('xdg-open'),'xdg-open not installed'))
    check('tk',lambda:require(importlib.util.find_spec('tkinter'),'Python Tk not installed'),False)
    check('display',lambda:require(os.environ.get('DISPLAY') or os.environ.get('WAYLAND_DISPLAY'),'No graphical display detected'),False)
    check('pdf_text',lambda:require(shutil.which('pdftotext'),'Poppler pdftotext not installed'),False)
    check('ocr',lambda:require(shutil.which('tesseract'),'Tesseract not installed'),False)
    print(json.dumps(checks,ensure_ascii=False,indent=2))
    return all(v['ok'] for v in checks.values() if v['required'])

def retired_path(p):
    return p.with_name(p.name+'.libra-retired')

def retire(app,state,cfg,launcher,restore=False):
    # Same-filesystem renames, never recursive deletion. Preserve config, SQLite,
    # backups and all source books. Require an offline installation.
    conf=read_config(cfg)
    root_path(conf['base'],mountpoint=conf.get('library_mount',recovery.AUTO_LIBRARY_MOUNT))
    shortcut=xdg('XDG_DATA_HOME','.local/share')/'applications/libra-local.desktop'
    pairs=[(app,retired_path(app)),(launcher,retired_path(launcher))]
    if any(p.is_symlink() for p in (app,state,cfg,cfg.parent,launcher,*[b for _,b in pairs])):
        raise ValueError('Unsafe installation path')
    with recovery.move_lock(state), maintenance(app,state,conf):
        if read_config(cfg)!=conf:raise ValueError('Configuration changed; retry')
        if restore:
            stored_app,stored_launcher=[b for _,b in pairs]
            installed_receipt(stored_app,state,stored_launcher)
            if retired_path(shortcut).exists() or retired_path(shortcut).is_symlink():
                archived=retired_path(shortcut)
                if archived.is_symlink() or not archived.is_file():raise ValueError('Unsafe retired shortcut')
                if archived.read_bytes() not in recovery.desktop_contents(launcher,app,actual_app=stored_app):raise ValueError('Unrecognized retired desktop shortcut; not publishing')
                pairs.append((shortcut,archived))
        else:
            installed_receipt(app,state,launcher)
            if shortcut.is_file() and not shortcut.is_symlink():
                if shortcut.read_bytes() in desktop_contents(launcher,app):
                    pairs.append((shortcut,retired_path(shortcut)))
        recovery.begin_moves(app,state,cfg,launcher,'reactivate' if restore else 'retire',shortcut=len(pairs)==3)
        recovery.finish_moves(app,state,cfg,launcher)
    print('Libra reactivated' if restore else 'Libra removed from active installation; all data and code preserved.')
    if not restore:
        print('To reactivate: '+str(retired_path(app)/'lifecycle.py')+' --reactivate --yes (run with python3)')

def main():
    parser=argparse.ArgumentParser(description=__doc__)
    g=parser.add_mutually_exclusive_group(required=True)
    g.add_argument('--backup','--export',dest='backup')
    g.add_argument('--restore','--import',dest='restore')
    g.add_argument('--relocate')
    g.add_argument('--stop',action='store_true')
    g.add_argument('--desktop',action='store_true')
    g.add_argument('--doctor',action='store_true')
    g.add_argument('--uninstall',action='store_true')
    g.add_argument('--reactivate',action='store_true')
    parser.add_argument('--library-root')
    parser.add_argument('--yes',action='store_true',help='Confirm replacement of the current user database')
    a=parser.parse_args()
    app,state,cfg,launcher=locations()
    try:
        if not a.stop:recovery.assert_idle(state)
        if a.library_root is not None and not a.restore:raise ValueError('--library-root is only valid with --restore')
        if a.desktop:desktop(launcher);return
        if a.doctor:
            if not doctor(app,state,cfg,launcher):raise SystemExit(1)
            return
        if a.uninstall or a.reactivate:
            if not a.yes:raise ValueError('Close all Libra windows, run library --stop, then confirm with --yes')
            retire(app,state,cfg,launcher,restore=a.reactivate);return
        conf=read_config(cfg)
        if a.stop:stop(app,state,conf)
        elif a.backup:
            with (state/'launch.lock').open('a') as lock:
                fcntl.flock(lock,fcntl.LOCK_EX);recovery.assert_idle(state);export_archive(state,a.backup)
        else:
            if a.restore and not a.yes:raise ValueError('Restore replaces all current user data. Close tabs, back up, and pass --yes explicitly.')
            replace_data(app,state,cfg,a.restore,a.library_root if a.restore else a.relocate)
    except (OSError,ValueError,RuntimeError,sqlite3.Error,zipfile.BadZipFile,subprocess.CalledProcessError) as e:
        raise SystemExit('Libra: '+str(e))
if __name__=='__main__':main()
