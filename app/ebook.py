"""Bounded, local-only EPUB/FB2 conversion into an inert reading tree.

Never serve publication HTML, CSS, scripts or SVG as application content.
Only text, a fixed set of formatting elements and bounded raster images leave
this parser. Archive entries are read in memory, never extracted.
"""
import base64
import binascii
import html.entities
import posixpath
import re
import zipfile
from pathlib import Path
from urllib.parse import unquote, urlsplit
from xml.etree import ElementTree as ET

MAX_XML = 16 * 1024 * 1024
MAX_ARCHIVE_READ = 40 * 1024 * 1024
MAX_IMAGE = 2 * 1024 * 1024
MAX_IMAGES = 8 * 1024 * 1024
MAX_CHAPTERS = 2000
MAX_NODES = 150000
MAX_TEXT = 12 * 1024 * 1024
TAGS = frozenset("div section article p h1 h2 h3 h4 h5 h6 blockquote pre code em strong i b u s sub sup ul ol li dl dt dd table thead tbody tfoot tr th td br hr span figure figcaption".split())
DROP = frozenset("script style head link meta iframe object embed form input button select textarea svg math canvas audio video source noscript template binary".split())
FB_TAGS = {"title":"h2","subtitle":"h3","poem":"div","stanza":"div","v":"p","epigraph":"blockquote","cite":"blockquote","text-author":"p","empty-line":"br","strikethrough":"s","emphasis":"em"}

def ebook_path(path):
    return str(path).lower().endswith((".epub", ".fb2", ".fb2.zip"))

def local_name(tag):
    return tag.rsplit("}",1)[-1].lower() if isinstance(tag,str) else ""

def attr(node, key, default=""):
    return next((v for k,v in node.attrib.items() if local_name(k)==key),default)

def descendants(node, tag):
    return (e for e in node.iter() if local_name(e.tag)==tag)

def text_of(node):
    return " ".join(" ".join(node.itertext()).split()) if node is not None else ""

def parse_xml(data):
    if len(data)>MAX_XML: raise ValueError("Раздел книги слишком большой")
    if b"<!ENTITY" in data.replace(b"\0",b"").upper():
        raise ValueError("XML с объявлениями сущностей не поддерживается")
    try:
        return ET.fromstring(data)
    except ET.ParseError:
        # Some EPUB XHTML uses named HTML entities instead of XML entities.
        def substitute(m):
            name=m.group(1).decode("ascii")
            if name in ("amp","lt","gt","apos","quot"):return m.group(0)
            code=html.entities.name2codepoint.get(name)
            return ("&#%d;"%code).encode() if code else m.group(0)
        fixed=re.sub(rb"&([A-Za-z][A-Za-z0-9]{1,30});",substitute,data)
        try:return ET.fromstring(fixed)
        except ET.ParseError as exc:raise ValueError("Некорректный XML книги") from exc

def archive_ref(origin, href):
    try:u=urlsplit(href)
    except ValueError:return None
    if u.scheme or u.netloc or u.query:return None
    value=unquote(u.path)
    if not value or value.startswith("/") or "\\" in value or "\0" in value:return None
    result=posixpath.normpath(posixpath.join(posixpath.dirname(origin),value))
    if result in (".","..") or result.startswith("../"):return None
    return result

class Archive:
    def __init__(self,z):
        self.z=z; infos=z.infolist()
        if len(infos)>10000:raise ValueError("Слишком много файлов в книге")
        self.entries={i.filename:i for i in infos}
        if len(self.entries)!=len(infos):raise ValueError("Повторяющиеся имена в архиве")
        self.remaining=MAX_ARCHIVE_READ
    def read(self,name,limit=MAX_XML):
        info=self.entries.get(name)
        if info is None or info.is_dir():raise ValueError("Файл книги отсутствует")
        if info.flag_bits & 1:raise ValueError("Зашифрованные книги не поддерживаются")
        if info.file_size>limit or info.file_size>self.remaining:raise ValueError("Книга превышает лимит распаковки")
        with self.z.open(info) as f:data=f.read(limit+1)
        if len(data)>limit or len(data)!=info.file_size:raise ValueError("Некорректный размер файла книги")
        self.remaining-=len(data)
        return data

def raster_mime(data):
    if data.startswith(b"\x89PNG\r\n\x1a\n"):return "image/png"
    if data.startswith(b"\xff\xd8\xff"):return "image/jpeg"
    if data.startswith((b"GIF87a",b"GIF89a")):return "image/gif"
    if len(data)>=12 and data[:4]==b"RIFF" and data[8:12]==b"WEBP":return "image/webp"
    return None

class Converter:
    def __init__(self):
        self.nodes=0;self.text=0;self.images=0;self.origin=''
    def string(self,s):
        self.text+=len(s)
        if self.text>MAX_TEXT:raise ValueError("Слишком много текста в книге")
        return s
    def image(self,data,alt):
        if not data or len(data)>MAX_IMAGE or self.images+len(data)>MAX_IMAGES:return ["span",[self.string(alt or "[Иллюстрация недоступна]")]]
        mime=raster_mime(data)
        if not mime:return ["span",[self.string(alt or "[Иллюстрация недоступна]")]]
        self.images+=len(data)
        return ["img",["data:"+mime+";base64,"+base64.b64encode(data).decode("ascii"),alt[:300]]]
    def convert(self,node,image,fb=False,depth=0):
        self.nodes+=1
        if self.nodes>MAX_NODES or depth>64:raise ValueError("Слишком сложная структура книги")
        tag=local_name(node.tag)
        if tag in DROP:return None
        if tag in ("img","image"):
            alt=attr(node,"alt") or attr(node,"title")
            ref=attr(node,"href") if fb else attr(node,"src")
            return self.image(image(ref),alt)
        target=FB_TAGS.get(tag,tag) if fb else tag
        if target not in TAGS:target="div" if tag in ("body","section") else "span"
        if target in ("br","hr"):return [target,[]]
        children=[]
        if node.text:children.append(self.string(node.text))
        for child in node:
            item=self.convert(child,image,fb,depth+1)
            if item is not None:children.append(item)
            if child.tail:children.append(self.string(child.tail))
        meta={}
        ident=attr(node,"id") or (attr(node,"name") if tag=="a" else "")
        if ident and len(ident)<=512:meta["anchor"]=self.origin+"#"+ident
        if tag=="a":
            href=attr(node,"href")
            try:
                u=urlsplit(href)
                if href and not u.scheme and not u.netloc and not u.query and len(href)<=2048:
                    dest=archive_ref(self.origin,href) if u.path and not fb else self.origin if not u.path else None
                    if dest is not None:
                        meta["link"]=dest+"#"+unquote(u.fragment)
                        if 'noteref' in attr(node,'type').lower().split() or (fb and attr(node,'type').lower()=='note') or attr(node,'role').lower()=='doc-noteref':meta['note']=True
            except ValueError:pass
        return [target,children,meta] if meta else [target,children]

def tree_text(node):
    if isinstance(node,str):return node
    if node[0]=="img":return ""
    return " ".join(tree_text(x) for x in node[1])

def chapter(node,converter,image,fb=False,title=""):
    tree=converter.convert(node,image,fb)
    if tree is None:return None
    tags=("title","subtitle") if fb else ("h1","h2","h3","h4")
    heading=next((text_of(e) for e in node.iter() if local_name(e.tag) in tags and text_of(e)),"")
    weight=len(tree_text(tree).strip())
    if not weight and not any(local_name(e.tag) in ("image","img") for e in node.iter()):return None
    return {"title":(title or heading or "Раздел")[:250],"tree":tree,"weight":max(1,weight)}

def epub(z):
    archive=Archive(z)
    container=parse_xml(archive.read("META-INF/container.xml"))
    rootfile=next(descendants(container,"rootfile"),None)
    opf=attr(rootfile,"full-path") if rootfile is not None else ""
    if not opf or archive_ref("",opf)!=opf:raise ValueError("Некорректный EPUB container")
    package=parse_xml(archive.read(opf))
    manifest=next(descendants(package,"manifest"),None);spine=next(descendants(package,"spine"),None)
    if manifest is None or spine is None:raise ValueError("EPUB без списка разделов")
    entries={attr(x,"id"):(archive_ref(opf,attr(x,"href")),attr(x,"media-type")) for x in manifest if local_name(x.tag)=="item"}
    sequence=[entries.get(attr(x,"idref")) for x in spine if local_name(x.tag)=="itemref"]
    if len(sequence)>MAX_CHAPTERS:raise ValueError("Слишком много разделов")
    converter=Converter();chapters=[];seen=set()
    readable={name for name,mime in entries.values() if name and mime in ("application/xhtml+xml","text/html")}
    def append_chapter(name):
        if name in seen or name not in readable:return
        if len(seen)>=MAX_CHAPTERS:raise ValueError("Слишком много разделов")
        seen.add(name);converter.origin=name;root=parse_xml(archive.read(name))
        body=next(descendants(root,"body"),None)
        if body is None:return
        def image(ref):
            path=archive_ref(name,ref)
            if path is None or path not in archive.entries or archive.entries[path].file_size>MAX_IMAGE:return None
            try:return archive.read(path,MAX_IMAGE)
            except (ValueError,RuntimeError,zipfile.BadZipFile):return None
        heading=next((text_of(e) for e in body.iter() if local_name(e.tag) in ("h1","h2","h3","h4") and text_of(e)),"")
        value=chapter(body,converter,image,title=heading or text_of(next(descendants(root,"title"),None)) or "Раздел "+str(len(chapters)+1))
        if value:value['source']=name;chapters.append(value)
    for entry in sequence:
        if entry:append_chapter(entry[0])
    # Some EPUB footnotes live in manifest XHTML outside the reading spine.
    # Follow only local references to manifest documents; no network or new file access.
    def targets(tree):
        if isinstance(tree,str) or tree[0]=="img":return
        if len(tree)>2 and "link" in tree[2]:yield tree[2]["link"].rsplit("#",1)[0]
        for child in tree[1]:yield from targets(child)
    i=0
    while i<len(chapters):
        for name in targets(chapters[i]["tree"]):append_chapter(name)
        i+=1
    return {"title":text_of(next(descendants(package,"title"),None))[:300],"author":text_of(next(descendants(package,"creator"),None))[:300],"chapters":chapters}

def fb2(data):
    root=parse_xml(data)
    if local_name(root.tag)!="fictionbook":raise ValueError("Некорректный FB2")
    description=next(descendants(root,"title-info"),None)
    title=text_of(next(descendants(description,"book-title"),None)) if description is not None else ""
    authors=[text_of(a) for a in descendants(description,"author")] if description is not None else []
    binaries={attr(e,"id"):e for e in root if local_name(e.tag)=="binary"}
    def image(ref):
        e=binaries.get(ref[1:]) if ref.startswith("#") else None
        if e is None:return None
        raw="".join((e.text or "").split())
        if len(raw)>MAX_IMAGE*4//3+8:return None
        try:return base64.b64decode(raw,validate=True)
        except (ValueError,binascii.Error):return None
    converter=Converter();chapters=[]
    for body in (e for e in root if local_name(e.tag)=="body"):
        sections=[e for e in body if local_name(e.tag)=="section"] or [body]
        for sec in sections:
            if len(chapters)>=MAX_CHAPTERS:raise ValueError("Слишком много разделов")
            value=chapter(sec,converter,image,True)
            if value:
                if value["title"]=="Раздел":value["title"]+=" "+str(len(chapters)+1)
                chapters.append(value)
    return {"title":title[:300],"author":", ".join(authors)[:300],"chapters":chapters}

def read_book(path):
    path=Path(path);name=path.name.lower()
    try:
        if name.endswith(".epub"):
            with zipfile.ZipFile(path) as z:result=epub(z)
        elif name.endswith(".fb2.zip"):
            with zipfile.ZipFile(path) as z:
                archive=Archive(z);files=[n for n in archive.entries if n.lower().endswith(".fb2")]
                if len(files)!=1:raise ValueError("В архиве должен быть один FB2")
                result=fb2(archive.read(files[0]))
        elif name.endswith(".fb2"):
            with path.open("rb") as f:result=fb2(f.read(MAX_XML+1))
        else:raise ValueError("Формат не поддерживается")
    except (zipfile.BadZipFile,RuntimeError,NotImplementedError) as exc:raise ValueError("Повреждённая или защищённая книга") from exc
    if not result["chapters"]:raise ValueError("В книге не найден читаемый текст")
    return result
