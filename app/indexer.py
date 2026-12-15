#!/usr/bin/env python3
"""Read-only scan of Books and Courses. Outputs a local searchable HTML catalog."""
import argparse
import csv
import json
import os
import tempfile
from pathlib import Path

MARKER = '<!-- local-library-catalog-v1 -->'
EXT = {'.pdf','.djvu','.epub','.fb2','.mobi','.azw','.azw3','.doc','.docx','.rtf','.html','.zip','.cbz','.cbr'}

def scan(base, plan):
    info = {}
    if plan and plan.is_file():
        with plan.open(encoding='utf-8-sig', newline='') as f:
            for row in csv.DictReader(f, delimiter='\t'):
                path = row['Proposed path'] if row['Status']=='RENAME' else row['Old path']
                info[path] = row
    entries = []
    def walk(root):
        if not root.exists(): return
        for path, dirs, files in os.walk(root, followlinks=False, onerror=lambda e: (_ for _ in ()).throw(e)):
            dirs[:] = sorted(d for d in dirs if not (Path(path)/d).is_symlink())
            for name in sorted(files):
                p = Path(path)/name
                if p.is_file() and not p.is_symlink():
                    yield p
    def add_book(p):
        rel = p.relative_to(base)
        size = p.stat().st_size
        row = info.get(str(rel), {})
        if row.get('Bytes') != str(size): row = {}
        stem = p.name[:-8] if p.name.lower().endswith('.fb2.zip') else p.stem
        author, sep, title = stem.partition(' - ') if row.get('Status')=='RENAME' else ('','','')
        if not sep: author, title = '', stem
        entries.append(dict(id=f'b:{p.stat().st_ino}:{size}',kind='Book' if rel.parts[0]=='Books' else 'Course book',title=title,author=author,category=rel.parts[1] if len(rel.parts)>2 else 'Unsorted',subject='/'.join(rel.parts[2:-1]),path=str(rel),url=p.as_uri(),size=size,pages=row.get('Pages',''),review=row.get('Status')!='RENAME'))
    for p in walk(base/'Books'):
        rel = p.relative_to(base/'Books')
        if 'CD' not in rel.parts and 'Inbox' not in rel.parts and p.suffix.lower() in EXT:
            add_book(p)
    courses = base/'Courses'
    for p in walk(courses/'University'):
        if 'Books' in p.relative_to(courses/'University').parts and p.suffix.lower() in EXT:
            add_book(p)
    for cat in sorted(courses.iterdir()):
        if not cat.is_dir() or cat.is_symlink(): continue
        groups = [cat]
        if cat.name=='University': groups = sorted(p for p in cat.iterdir() if p.is_dir() and not p.is_symlink())
        for group in groups:
            for p in sorted(group.iterdir()):
                if not p.is_dir() or p.is_symlink(): continue
                files = list(walk(p)); size = sum(f.stat().st_size for f in files)
                entries.append(dict(id=f'c:{p.stat().st_ino}',kind='Course',title=p.name,author='',category=cat.name,subject=group.name if group!=cat else '',path=str(p.relative_to(base)),url=p.as_uri(),size=size,pages='',review=False,count=len(files)))
    return sorted(entries,key=lambda r:(r['kind'],r['category'],r['title'].casefold()))


def scan_folders(base):
    result = []
    def walk_error(exc):
        raise exc
    for name in ('Books', 'Courses'):
        root = base / name
        for path, dirs, files in os.walk(root, followlinks=False, onerror=walk_error):
            p = Path(path)
            dirs[:] = sorted(d for d in dirs if not (p / d).is_symlink())
            result.append(dict(path=str(p.relative_to(base)), name=p.name, folder=True, url=p.as_uri(), count=len(dirs)+sum((p/f).is_file() and not (p/f).is_symlink() for f in files)))
            for f in sorted(files):
                q = p / f
                if q.is_file() and not q.is_symlink():
                    result.append(dict(path=str(q.relative_to(base)), name=q.name, folder=False, url=q.as_uri(), size=q.stat().st_size))
    return result


def main():
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--base',type=Path,default=Path('/mnt/D/LinuxData'))
    ap.add_argument('--output',type=Path,default=Path(__file__).resolve().with_name('catalog.html'))
    ap.add_argument('--plan',type=Path,default=Path(__file__).resolve().with_name('library-rename-plan.tsv'))
    a=ap.parse_args();base=a.base.resolve();out=a.output.expanduser().absolute()
    if base==Path('/mnt/D/LinuxData') and not os.path.ismount('/mnt/D'): raise SystemExit('D is not mounted')
    for n in ('Books','Courses'):
        if not (base/n).is_dir() or (base/n).is_symlink(): raise SystemExit(f'Missing or unsafe: {base/n}')
    if out.is_symlink() or (out.exists() and MARKER not in out.read_text(encoding='utf-8')[:300]): raise SystemExit('Refusing to overwrite unrelated file')
    if any(out.is_relative_to(base/n) for n in ('Books','Courses')): raise SystemExit('Choose output outside libraries')
    entries=scan(base,a.plan)
    payload=json.dumps(entries,ensure_ascii=False).replace('<','\\u003c').replace('>','\\u003e').replace('&','\\u0026')
    folders=scan_folders(base)
    folder_payload=json.dumps(folders,ensure_ascii=False).replace('<','\\u003c').replace('>','\\u003e').replace('&','\\u0026')
    template=Path(__file__).resolve().with_name('template.html').read_text(encoding='utf-8')
    assert template.count('__DATA__')==1 and template.count('__FOLDERS__')==1
    import re
    html=re.sub(r'__DATA__|__FOLDERS__',lambda m: payload if m.group()=='__DATA__' else folder_payload,template)
    out.parent.mkdir(parents=True,exist_ok=True)
    with tempfile.NamedTemporaryFile('w',encoding='utf-8',dir=out.parent,delete=False) as f:
        f.write(html);tmp=Path(f.name)
    try: os.replace(tmp,out)
    finally: tmp.unlink(missing_ok=True)
    print('Books and course books:',sum(r['kind']!='Course' for r in entries))
    print('Courses:',sum(r['kind']=='Course' for r in entries))
    print('Folder view:',sum(not r['folder'] for r in folders),'files;',sum(r['folder'] for r in folders),'folders')
    print('Catalog:',out)
    print('Library files unchanged')

if __name__=='__main__': main()
