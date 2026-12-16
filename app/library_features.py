"""Local catalog enrichment, notebook aggregation and bounded text indexing."""
import base64
import hashlib
import binascii
import json
import re
import selectors
import shutil
import subprocess
import time
import unicodedata
import uuid
from ebook import ebook_path, read_book, tree_text, raster_mime

SCHEMA = """
CREATE TABLE IF NOT EXISTS metadata_overrides(id TEXT PRIMARY KEY,payload TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS custom_covers(id TEXT PRIMARY KEY,mime TEXT NOT NULL,body BLOB NOT NULL);
CREATE TABLE IF NOT EXISTS collections(id TEXT PRIMARY KEY,name TEXT NOT NULL,name_key TEXT NOT NULL UNIQUE);
CREATE TABLE IF NOT EXISTS collection_members(collection_id TEXT NOT NULL,item_id TEXT NOT NULL,PRIMARY KEY(collection_id,item_id));
CREATE INDEX IF NOT EXISTS collection_member_item ON collection_members(item_id);
CREATE TABLE IF NOT EXISTS text_index(id TEXT PRIMARY KEY,hash TEXT NOT NULL,status TEXT NOT NULL,message TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS text_chunks(id TEXT NOT NULL,unit INTEGER NOT NULL,body TEXT NOT NULL,search TEXT NOT NULL,PRIMARY KEY(id,unit));
"""
MAX_COVER=4*1024*1024
MAX_TEXT=24*1024*1024
MAX_PDF_PAGES=5000

def norm(s):
    return unicodedata.normalize("NFKC",s).casefold().replace("ё","е")

def plain(s):
    return " ".join(s.split())

def clean_text(v,limit):
    if not isinstance(v,str) or len(v)>limit or "\0" in v:
        raise ValueError("Некорректный текст")
    v.encode("utf-8")
    return v.strip()

def record(c,ident):
    if not isinstance(ident,str) or len(ident)>100:
        raise ValueError("Некорректный материал")
    row=c.execute("SELECT * FROM items WHERE id=? AND present=1",(ident,)).fetchone()
    if not row:raise ValueError("Материал не найден")
    return row

def overrides(c,ident):
    row=c.execute("SELECT payload FROM metadata_overrides WHERE id=?",(ident,)).fetchone()
    return json.loads(row[0]) if row else {}

def enrich(c,rec):
    extra=overrides(c,rec["id"])
    rec.update(extra)
    rec["customCover"]=bool(c.execute("SELECT 1 FROM custom_covers WHERE id=?",(rec["id"],)).fetchone())
    rec["collections"]=[r[0] for r in c.execute("SELECT collection_id FROM collection_members WHERE item_id=? ORDER BY collection_id",(rec["id"],))]
    rec.setdefault("tags",[])
    return rec

def groups(c):
    return [dict(r) for r in c.execute("""SELECT g.id,g.name,count(i.id) AS count FROM collections g
        LEFT JOIN collection_members m ON m.collection_id=g.id
        LEFT JOIN items i ON i.id=m.item_id AND i.present=1 GROUP BY g.id ORDER BY g.name_key""")]

def metadata_change(c,obj):
    ident=obj.get("id")
    row=record(c,ident)
    original=json.loads(row["payload"])
    patch=obj.get("patch",False)
    if type(patch) is not bool:raise ValueError("Некорректное действие")
    values=obj.get("metadata",{} if patch else None)
    if not isinstance(values,dict):raise ValueError("Некорректные метаданные")
    allowed={"title":500,"author":500,"year":32,"publisher":300,"language":80,"description":5000}
    if set(values)-set(allowed)-{"tags"}:raise ValueError("Неизвестное поле")
    if "expected" in obj:
        expected=obj["expected"]
        if not patch or not isinstance(expected,dict) or set(expected)!=set(values):raise ValueError("Некорректный снимок метаданных")
        current={**original,**overrides(c,ident)}
        for k,v in expected.items():
            if v!=(current.get(k) or ([] if k=="tags" else "")):
                raise ValueError("Метаданные изменились в другом окне. Скачай черновик и обнови библиотеку.")
    result=overrides(c,ident) if patch else {}
    result.update({k:clean_text(v,allowed[k]) for k,v in values.items() if k in allowed})
    if "title" in result and not result["title"]:raise ValueError("Название не может быть пустым")
    tags=values.get("tags",result.get("tags",[]) if patch else [])
    if not isinstance(tags,list) or len(tags)>30:raise ValueError("Максимум 30 тегов")
    unique={}
    for t in tags:
        t=clean_text(t,80)
        if t:unique.setdefault(norm(t),t)
    result["tags"]=list(unique.values())
    members=obj.get("collections",[r[0] for r in c.execute("SELECT collection_id FROM collection_members WHERE item_id=?",(ident,))] if patch else [])
    if not isinstance(members,list) or len(members)>100 or any(not isinstance(x,str) for x in members):
        raise ValueError("Некорректные коллекции")
    members=set(members)
    if not members.issubset({r[0] for r in c.execute("SELECT id FROM collections")}):
        raise ValueError("Коллекция не найдена")
    cover=obj.get("cover",None)
    if cover is not None:
        if cover=="":
            c.execute("DELETE FROM custom_covers WHERE id=?",(ident,))
        else:
            if not isinstance(cover,str) or len(cover)>MAX_COVER*4//3+8:raise ValueError("Обложка слишком большая")
            try:body=base64.b64decode(cover,validate=True)
            except (ValueError,binascii.Error):raise ValueError("Некорректное изображение")
            mime=raster_mime(body)
            if not mime or len(body)>MAX_COVER:raise ValueError("Выберите JPEG, PNG, GIF или WebP до 4 МиБ")
            c.execute("INSERT INTO custom_covers VALUES(?,?,?) ON CONFLICT(id) DO UPDATE SET mime=excluded.mime,body=excluded.body",(ident,mime,body))
    c.execute("INSERT INTO metadata_overrides VALUES(?,?) ON CONFLICT(id) DO UPDATE SET payload=excluded.payload",(ident,json.dumps(result,ensure_ascii=False)))
    c.execute("DELETE FROM collection_members WHERE item_id=?",(ident,))
    c.executemany("INSERT INTO collection_members VALUES(?,?)",[(g,ident) for g in members])
    return {"record":enrich(c,original),"groups":groups(c)}

def bulk_metadata_change(c,obj):
    """Atomic caller transaction; optimistic checks apply only to fields being changed."""
    if set(obj)!={"items","metadata","addTags","addCollections"}:raise ValueError("Некорректный пакет")
    items,values,tags,members=(obj[k] for k in ("items","metadata","addTags","addCollections"))
    if not isinstance(items,list) or not 1<=len(items)<=200:raise ValueError("Выберите от 1 до 200 материалов")
    allowed={"author":500,"year":32,"publisher":300,"language":80}
    if not isinstance(values,dict) or set(values)-set(allowed):raise ValueError("Неизвестное поле")
    values={k:clean_text(v,allowed[k]) for k,v in values.items()}
    if not isinstance(tags,list) or len(tags)>30:raise ValueError("Максимум 30 тегов")
    tags=[clean_text(t,80) for t in tags]
    tags=[t for t in tags if t]
    if not isinstance(members,list) or len(members)>100 or any(not isinstance(x,str) for x in members):raise ValueError("Некорректные коллекции")
    if not (values or tags or members):raise ValueError("Нет изменений")
    if not set(members).issubset({r[0] for r in c.execute("SELECT id FROM collections")}):raise ValueError("Коллекция не найдена")
    seen=set();patches=[]
    for item in items:
        if not isinstance(item,dict) or set(item)!={"id","expected"}:raise ValueError("Некорректный материал")
        ident=item["id"];row=record(c,ident)
        if ident in seen:raise ValueError("Повтор материала")
        seen.add(ident)
        current=enrich(c,json.loads(row["payload"]))
        expected=item["expected"]
        if not isinstance(expected,dict) or expected!={k:current.get(k,"") or "" for k in values}:
            raise ValueError("Метаданные изменились. Обновите библиотеку и повторите выбор.")
        patch={"id":ident,"patch":True,"metadata":dict(values)}
        if tags:
            combined={}
            for t in current.get("tags",[])+tags:combined.setdefault(norm(t),t)
            if len(combined)>30:raise ValueError("У материала будет более 30 тегов")
            patch["metadata"]["tags"]=list(combined.values())
        if members:patch["collections"]=sorted(set(current["collections"])|set(members))
        patches.append(patch)
    records=[metadata_change(c,p)["record"] for p in patches]
    return {"records":records,"groups":groups(c)}

def collection_change(c,obj):
    action=obj.get("action");ident=obj.get("id")
    if action not in ("create","rename","delete"):raise ValueError("Некорректное действие")
    if action!="create" and (not isinstance(ident,str) or not c.execute("SELECT 1 FROM collections WHERE id=?",(ident,)).fetchone()):
        raise ValueError("Коллекция не найдена")
    if action=="delete":
        c.execute("DELETE FROM collection_members WHERE collection_id=?",(ident,))
        c.execute("DELETE FROM collections WHERE id=?",(ident,))
    else:
        name=clean_text(obj.get("name"),120)
        if not name:raise ValueError("Введите название")
        key=norm(name)
        if c.execute("SELECT 1 FROM collections WHERE name_key=? AND id<>?",(key,ident or "")).fetchone():
            raise ValueError("Такая коллекция уже существует")
        if action=="create":
            if c.execute("SELECT count(*) FROM collections").fetchone()[0]>=100:raise ValueError("Максимум 100 коллекций")
            ident=str(uuid.uuid4())
            c.execute("INSERT INTO collections VALUES(?,?,?)",(ident,name,key))
        else:c.execute("UPDATE collections SET name=?,name_key=? WHERE id=?",(name,key,ident))
    return {"id":ident,"groups":groups(c)}

def notebook(c):
    # Include indexed books and path-based annotations made from the folder view.
    items={}
    for row in c.execute("SELECT id,path,payload FROM items WHERE present=1"):
        rec=json.loads(row["payload"])
        if rec.get("kind")=="Course":continue
        rec.update(overrides(c,row["id"]))
        items[row["id"]]={"path":row["path"],"title":rec["title"],"author":rec.get("author","")}
    for row in c.execute("SELECT path,payload FROM folders"):
        rel=row["path"]
        if rel.lower().endswith(".pdf") or ebook_path(rel):
            key=("ebook-path:" if ebook_path(rel) else "path:")+rel
            items[key]={"path":rel,"title":rel.rsplit("/",1)[-1],"author":""}
    result=[]
    segments={(r["book"],r["id"]):json.loads(r["segments"]) for r in c.execute("SELECT * FROM annotation_segments")}
    for row in c.execute("SELECT * FROM annotations ORDER BY updated DESC LIMIT 10000"):
        if row["book"] in items:
            entry={**items[row["book"]],**dict(row)}
            if (row["book"],row["id"]) in segments:entry["segments"]=segments[row["book"],row["id"]]
            result.append(entry)
    notes={(r["book"],r["unit"]):dict(r) for r in c.execute("SELECT * FROM bookmark_notes")}
    for row in c.execute("SELECT * FROM reader_bookmarks ORDER BY created DESC LIMIT 10000"):
        if row["id"] in items:result.append({**items[row["id"]],"kind":"mark","unit":row["page"],"updated":row["created"],"offset":0,"note":notes.get((row["id"],row["page"]),{}).get("note","")})
    for row in c.execute("SELECT * FROM ebook_marks_v2 ORDER BY created DESC LIMIT 10000"):
        if row["id"] in items:result.append({**items[row["id"]],"kind":"mark","unit":row["chapter"],"updated":row["created"],"offset":row["position"]/1000000,"note":row["note"]})
    return sorted(result,key=lambda r:r["updated"],reverse=True)

def supported(rel):
    return rel.lower().endswith(".pdf") or ebook_path(rel)

def file_signature(st):
    return "stat:"+str(st.st_ino)+":"+str(st.st_size)+":"+str(st.st_mtime_ns)

def sources(c,root=None):
    rows=[]
    known=set()
    for r in c.execute("SELECT id,path,hash,size,mtime,payload FROM items WHERE present=1"):
        if not r["hash"] or not supported(r["path"]):continue
        known.add(r["path"]);meta=json.loads(r["payload"]);meta.update(overrides(c,r["id"]))
        rows.append(dict(id=r["id"],path=r["path"],hash=r["hash"],size=r["size"],mtime=r["mtime"],
                         title=meta["title"],author=meta.get("author",""),tracked=True))
    if root is not None:
        for r in c.execute("SELECT path,payload FROM folders"):
            rel=r["path"]
            if rel in known or not supported(rel):continue
            meta=json.loads(r["payload"])
            if meta.get("folder"):continue
            p=root/rel
            try:
                if p.resolve()!=p or not p.is_file() or not any(p.is_relative_to(root/n) for n in ("Books","Courses")):continue
                st=p.stat()
            except OSError:continue
            rows.append(dict(id="file:"+hashlib.sha256(rel.encode("utf-8")).hexdigest(),path=rel,hash=file_signature(st),size=st.st_size,mtime=st.st_mtime_ns,title=meta.get("name",p.name),author="",tracked=False))
    return rows

def index_status(c,root=None):
    previous={r["id"]:dict(r) for r in c.execute("SELECT * FROM text_index")}
    rows=sources(c,root)
    for r in rows:
        old=previous.get(r["id"])
        r.update(status=old["status"] if old and old["hash"]==r["hash"] else None,
                 message=old["message"] if old and old["hash"]==r["hash"] else "")
    return {"total":len(rows),"done":sum(r["status"] is not None for r in rows),
            "indexed":sum(r["status"] in ("ok","limited") for r in rows),
            "issues":[{"path":r["path"],"message":r["message"],"status":r["status"]} for r in rows if r["status"] in ("error","empty","limited")],
            "pending":[r["id"] for r in rows if r["status"] is None],
            "retry":[r["id"] for r in rows if r["status"]=="error"]}

def pdf_text(p):
    tool=shutil.which("pdftotext")
    if not tool:raise ValueError("Установите Poppler (pdftotext)")
    proc=subprocess.Popen([tool,"-f","1","-l",str(MAX_PDF_PAGES),"-enc","UTF-8",str(p),"-"],stdout=subprocess.PIPE,stderr=subprocess.DEVNULL)
    buf=bytearray();deadline=time.monotonic()+60
    try:
        with selectors.DefaultSelector() as sel:
            sel.register(proc.stdout,selectors.EVENT_READ)
            while True:
                left=deadline-time.monotonic()
                if left<=0 or not sel.select(left):raise ValueError("Истекло время извлечения текста")
                chunk=proc.stdout.read1(65536)
                if not chunk:break
                buf.extend(chunk)
                if len(buf)>MAX_TEXT:raise ValueError("Текст превышает лимит 24 МиБ")
        if proc.wait(timeout=max(.1,deadline-time.monotonic())):raise ValueError("Не удалось извлечь PDF-текст")
    finally:
        if proc.poll() is None:proc.kill();proc.wait()
        proc.stdout.close()
    pages=buf.decode("utf-8",errors="replace").split("\f")
    if pages and not pages[-1].strip():pages.pop()
    return list(enumerate(pages,1)),len(pages)>=MAX_PDF_PAGES

def extract(p):
    if ebook_path(p):
        return [(i,tree_text(ch["tree"])) for i,ch in enumerate(read_book(p)["chapters"])],False
    return pdf_text(p)

def search(c,query,root=None):
    query=clean_text(query,300)
    needle=norm(plain(query))
    if len(needle)<2:raise ValueError("Введите хотя бы два символа")
    c.execute("CREATE TEMP TABLE IF NOT EXISTS active_search_sources(id TEXT PRIMARY KEY,hash TEXT,path TEXT,title TEXT,author TEXT)")
    c.execute("DELETE FROM active_search_sources")
    catalog=sources(c,root)
    c.executemany("INSERT INTO active_search_sources VALUES(?,?,?,?,?)",[(r["id"],r["hash"],r["path"],r["title"],r["author"]) for r in catalog])
    rows=c.execute("""SELECT i.path,i.title,i.author,x.unit,x.body,x.search FROM text_chunks x
        JOIN active_search_sources i ON i.id=x.id JOIN text_index t ON t.id=i.id AND t.hash=i.hash
        WHERE instr(x.search,?)>0 ORDER BY i.path,x.unit LIMIT 101""",(needle,))
    hits=[]
    for row in rows:
        at=row["search"].find(needle);body=row["body"]
        if len(row["search"])!=len(body):body=row["search"]
        hits.append({"path":row["path"],"title":row["title"],"author":row["author"],"unit":row["unit"],
            "snippet":("…" if at>70 else "")+body[max(0,at-70):at+len(needle)+130]+("…" if at+len(needle)+130<len(body) else "")})
    if root is not None and len(hits)<=100:
        # OCR text is page-local and valid only for the exact source signature.
        seen={(h["path"],h["unit"]) for h in hits}
        indexed={r["book"] for r in c.execute("SELECT DISTINCT book FROM ocr_pages")}
        for rec in catalog:
            if len(hits)>100:break
            key=rec["id"] if rec["tracked"] else "path:"+rec["path"]
            if key not in indexed or not rec["path"].lower().endswith(".pdf"):continue
            p=root/rec["path"]
            try:
                if p.resolve()!=p or not p.is_file():continue
                signature=file_signature(p.stat())
            except OSError:continue
            for row in c.execute("SELECT page,payload FROM ocr_pages WHERE book=? AND signature=? ORDER BY page",(key,signature)):
                if (rec["path"],row["page"]) in seen:continue
                body=" ".join(w["text"] for w in json.loads(row["payload"])["words"])
                search_body=norm(body);at=search_body.find(needle)
                if at<0:continue
                if len(search_body)!=len(body):body=search_body
                hits.append({"path":rec["path"],"title":rec["title"],"author":rec["author"],"unit":row["page"],"snippet":("…" if at>70 else "")+body[max(0,at-70):at+len(needle)+130],"ocr":True})
                if len(hits)>100:break
    return {"hits":hits[:100],"more":len(hits)>100}
