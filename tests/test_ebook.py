import hashlib
import json
import os
import pathlib
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import unittest
import zipfile

ROOT=pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'app'))
import ebook

FB2='''<?xml version="1.0" encoding="utf-8"?>
<FictionBook xmlns="http://www.gribuser.ru/xml/fictionbook/2.0">
<description><title-info><author><first-name>Иван</first-name><last-name>Авторов</last-name></author><book-title>Тестовая книга</book-title></title-info></description>
<body><section><title><p>Первая глава</p></title><p>Привет, <emphasis>мир</emphasis>.</p></section>
<section><title><p>Вторая глава</p></title><p>Продолжение.</p></section></body></FictionBook>'''

def make_epub(path):
    with zipfile.ZipFile(path,'w') as z:
        z.writestr('mimetype','application/epub+zip')
        z.writestr('META-INF/container.xml','<container><rootfiles><rootfile full-path="OPS/package.opf"/></rootfiles></container>')
        z.writestr('OPS/package.opf','''<package xmlns:dc="http://purl.org/dc/elements/1.1/">
<metadata><dc:title>Fixture</dc:title><dc:creator>Author</dc:creator></metadata><manifest>
<item id="a" href="Text/first.xhtml" media-type="application/xhtml+xml"/>
<item id="b" href="Text/second.xhtml" media-type="application/xhtml+xml"/>
</manifest><spine><itemref idref="b"/><itemref idref="a"/></spine></package>''')
        z.writestr('OPS/Text/first.xhtml','<html xmlns="http://www.w3.org/1999/xhtml"><body><h1>First</h1><p>Hello &nbsp; <em>world</em>.</p></body></html>')
        z.writestr('OPS/Text/second.xhtml','''<html xmlns="http://www.w3.org/1999/xhtml"><body>
<h1>Second</h1><script>alert("UNSAFE_SCRIPT")</script><style>UNSAFE_STYLE</style>
<p onclick="UNSAFE_EVENT">Safe text <a href="https://invalid.example/">link text</a></p>
<img src="https://invalid.example/remote.png"/><img src="../Images/sample.png" alt="local"/>
</body></html>''')
        z.writestr('OPS/Images/sample.png',b'\x89PNG\r\n\x1a\nfixture')

class EbookTests(unittest.TestCase):
    def test_epub_spine_formatting_and_inert_content(self):
        with tempfile.TemporaryDirectory() as tmp:
            p=pathlib.Path(tmp)/'book.epub';make_epub(p)
            book=ebook.read_book(p)
            self.assertEqual(book['title'],'Fixture')
            self.assertEqual(book['author'],'Author')
            self.assertEqual([x['title'] for x in book['chapters']],['Second','First'])
            value=json.dumps(book,ensure_ascii=False)
            self.assertIn('Safe text',value)
            self.assertIn('data:image/png;base64,',value)
            self.assertIn('"em"',value)
            self.assertNotIn('UNSAFE_',value)
            self.assertNotIn('invalid.example',value)
            self.assertGreater(book['chapters'][0]['weight'],0)

    def test_fb2_and_zip(self):
        with tempfile.TemporaryDirectory() as tmp:
            p=pathlib.Path(tmp)/'book.fb2';p.write_text(FB2,encoding='utf-8')
            z=pathlib.Path(tmp)/'book.fb2.zip'
            with zipfile.ZipFile(z,'w') as f:f.writestr('book.fb2',FB2.encode())
            plain=ebook.read_book(p);packed=ebook.read_book(z)
            self.assertEqual(plain,packed)
            self.assertEqual(plain['title'],'Тестовая книга')
            self.assertEqual([c['title'] for c in plain['chapters']],['Первая глава','Вторая глава'])
            self.assertIn('мир',ebook.tree_text(plain['chapters'][0]['tree']))

    def test_unsafe_references_entities_and_bounds(self):
        self.assertIsNone(ebook.archive_ref('OPS/book.opf','../../etc/passwd'))
        self.assertIsNone(ebook.archive_ref('OPS/book.opf','%2e%2e/%2e%2e/etc/passwd'))
        self.assertIsNone(ebook.archive_ref('OPS/book.opf','https://invalid.example/x'))
        self.assertEqual(ebook.archive_ref('OPS/Text/ch.xhtml','../Images/a.png'),'OPS/Images/a.png')
        with self.assertRaises(ValueError):ebook.parse_xml(b'<!DOCTYPE x [<!ENTITY e "bad">]><x>&e;</x>')
        with tempfile.TemporaryDirectory() as tmp:
            p=pathlib.Path(tmp)/'bad.fb2.zip'
            with zipfile.ZipFile(p,'w') as z:
                z.writestr('a.fb2',FB2);z.writestr('b.fb2',FB2)
            with self.assertRaises(ValueError):ebook.read_book(p)

    def test_http_and_persistence(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=pathlib.Path(tmp);(root/'Books').mkdir();(root/'Courses').mkdir()
            (root/'Books/book.fb2').write_text(FB2,encoding='utf-8')
            make_epub(root/'Books/book.epub')
            env={**os.environ,'XDG_STATE_HOME':str(root/'state'),'XDG_CONFIG_HOME':str(root/'config'),'PYTHONPATH':str(ROOT/'app'),'TEST_ROOT':tmp}
            code=r"""import json,os,threading,urllib.request,urllib.error,server
from pathlib import Path
from http.server import ThreadingHTTPServer
root=Path(os.environ['TEST_ROOT'])
http=ThreadingHTTPServer(('127.0.0.1',0),server.Handler)
port=http.server_address[1];url=f'http://127.0.0.1:{port}'
server.CONFIG.parent.mkdir(parents=True)
server.CONFIG.write_text(json.dumps({'base':str(root),'port':port,'instance':'test'}))
server.refresh()
threading.Thread(target=http.serve_forever,daemon=True).start()
opener=urllib.request.build_opener(urllib.request.ProxyHandler({}))
def request(route,payload=None,token=None,origin=None):
    if payload is None:return opener.open(url+route)
    return opener.open(urllib.request.Request(url+route,data=json.dumps(payload).encode(),headers={'Content-Type':'application/json','Origin':origin or url,'X-Library-Token':token or ''}))
try:
    path='Books/book.fb2'
    q='/ebook/state?path=Books%2Fbook.fb2'
    with request('/ebook?path=Books%2Fbook.fb2') as r:
        html=r.read()
        assert 'Либра.'.encode() in html and b'workspaceTabs' in html
        assert "script-src 'self'" in r.headers['Content-Security-Policy'] and r.headers['X-Frame-Options']=='DENY'
    with opener.open(urllib.request.Request(url+'/ebook?path=Books%2Fbook.fb2&workspace=1',headers={'Sec-Fetch-Site':'same-origin'})) as r:
        assert b'id="text"' in r.read() and r.headers['X-Frame-Options']=='SAMEORIGIN'
    with request(q) as r:b=json.load(r)
    assert b['title']=='Тестовая книга' and len(b['chapters'])==2 and b['tracked']
    with request('/api/data-settings',{'action':'info'},b['token']) as r:
        info=json.load(r);assert info['base']==str(root) and isinstance(info['desktop'],bool)
    for payload in ({'action':'restore','path':'/tmp/untrusted.zip'},{'action':'stop'},{'action':[]},{}):
        try:request('/api/data-settings',payload,b['token'])
        except urllib.error.HTTPError as e:assert e.code==400
        else:raise AssertionError('invalid data action accepted')
    try:request('/api/data-settings',{'action':'info'},'wrong')
    except urllib.error.HTTPError as e:assert e.code==403
    else:raise AssertionError('unauthorized data settings')
    import time
    end=int(time.time()*1000)
    reading={'path':path,'signature':b['sourceSignature'],'action':'record','start_ms':end-2000,'end_ms':end}
    with request('/api/reading-stats',reading,b['token']) as r:assert json.load(r)['added_ms']==2000
    with request('/api/reading-stats',reading,b['token']) as r:assert json.load(r)['added_ms']==0
    with request('/api/reading-stats',{**reading,'action':'summary'},b['token']) as r:assert json.load(r)['total_ms']==2000
    try:request('/api/reading-stats',reading,'wrong')
    except urllib.error.HTTPError as e:assert e.code==403
    else:raise AssertionError('unauthorized reading stats')
    with server.connect() as c:
        ident=c.execute('SELECT id FROM items WHERE path=?',(path,)).fetchone()[0]
        c.execute('INSERT INTO progress VALUES(?,?,?)',(ident,'Не начато',json.dumps({'favorite':True,'note':'keep'})))
    payload={'path':path,'chapter':1,'chapters':2,'offset':.25,'progress':72.5,'status':'В процессе'}
    with request('/api/ebook-position',payload,b['token']) as r:assert json.load(r)['status']=='В процессе'
    with request('/api/ebook-bookmark',{**payload,'action':'put'},b['token']) as r:assert [(x['chapter'],x['offset']) for x in json.load(r)['bookmarks']]==[(1,.25)]
    with request(q) as r:s=json.load(r)
    assert s['position']=={'chapter':1,'offset':.25,'progress':72.5},s
    with server.connect() as c:
        data,_,state=server.load(c)
        record=next(x for x in data if x['path']==path)
        assert record['ebookProgress']==72.5 and 'readerPage' not in record
        assert state['details'][ident]['favorite'] and state['details'][ident]['note']=='keep'
    with request('/reader/catalog') as r:
        catalog=json.load(r)
        assert any(x['path']==path and x['chapter']==1 for x in catalog)
        assert any(x['path']=='Books/book.epub' for x in catalog)
    try:request('/api/ebook-position',payload,b['token'],origin='https://invalid.example')
    except urllib.error.HTTPError as e:assert e.code==403
    else:raise AssertionError('cross-origin write accepted')
    for bad in ({**payload,'offset':2},{**payload,'chapter':2},{**payload,'progress':101}):
        try:request('/api/ebook-position',bad,b['token'])
        except urllib.error.HTTPError as e:assert e.code==400
        else:raise AssertionError('invalid position accepted')
    with request('/api/ebook-bookmark',{**payload,'action':'remove'},b['token']) as r:assert json.load(r)['bookmarks']==[]
    assert server.valid_zoom('137') and server.valid_zoom('page')
    assert not server.valid_zoom('501') and not server.valid_zoom('100.1')
finally:
    http.shutdown();http.server_close()
"""
            subprocess.run([sys.executable,'-c',code],env=env,check=True)

    def test_deploy_adds_reader_files_and_keeps_database(self):
        with tempfile.TemporaryDirectory() as tmp:
            home=pathlib.Path(tmp);app=home/'data/library';state=home/'state/library';cfg=home/'config/library'
            app.mkdir(parents=True);state.mkdir(parents=True);cfg.mkdir(parents=True)
            names=('server.py','indexer.py','reader.html','reader.css','reader.mjs','template-v3.html','styles.css','core.js','views.js')
            for n in names:shutil.copy2(ROOT/'app'/n,app/n)
            with (app/'server.py').open('a') as f:f.write('\n# simulated installed 4.3.x code\n')
            old={n:hashlib.sha256((app/n).read_bytes()).hexdigest() for n in names}
            (state/'git-deployment.json').write_text(json.dumps({'version':'4.3.5','hashes':old,'repository':str(ROOT)}))
            for n in ['build/pdf.mjs','build/pdf.worker.mjs','web/pdf_viewer.css']:
                p=app/'pdfjs'/n;p.parent.mkdir(parents=True,exist_ok=True);p.touch()
            (cfg/'config.json').write_text(json.dumps({'port':18764,'instance':'test','base':str(home)}))
            with sqlite3.connect(state/'library.sqlite3') as c:
                c.execute('CREATE TABLE sentinel(value TEXT)');c.execute("INSERT INTO sentinel VALUES('preserved')")
            env={**os.environ,'HOME':str(home),'XDG_DATA_HOME':str(home/'data'),'XDG_STATE_HOME':str(home/'state'),'XDG_CONFIG_HOME':str(home/'config')}
            subprocess.run([sys.executable,str(ROOT/'deploy.py')],env=env,check=True)
            for n in ('ebook.py','ebook.html','ebook.mjs','annotations.mjs','library_features.py'):
                self.assertEqual((app/n).read_bytes(),(ROOT/'app'/n).read_bytes())
            with sqlite3.connect(state/'library.sqlite3') as c:
                self.assertEqual(c.execute('SELECT value FROM sentinel').fetchone()[0],'preserved')
                self.assertEqual(c.execute('SELECT count(*) FROM ebook_positions').fetchone()[0],0)
            receipt=json.loads((state/'git-deployment.json').read_text())
            self.assertEqual(receipt['version'],(ROOT/'VERSION').read_text().strip())
            self.assertIn('ebook.py',receipt['hashes'])
            backups=list((state/'backups').glob('git-*'))
            self.assertEqual(len(backups),1)
            self.assertFalse((backups[0]/'ebook.py').exists())
            self.assertEqual(hashlib.sha256((backups[0]/'server.py').read_bytes()).hexdigest(),old['server.py'])
