import os
import pathlib
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import unittest
import zipfile
import zlib

ROOT=pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'app'))
import ebook

def pdf_bytes(objects):
    pdf=bytearray(b'%PDF-1.4\n');offsets=[0]
    for i,obj in enumerate(objects,1):
        offsets.append(len(pdf));pdf+=str(i).encode()+b' 0 obj\n'+obj+b'\nendobj\n'
    xref=len(pdf);pdf+=f'xref\n0 {len(offsets)}\n0000000000 65535 f \n'.encode()
    for off in offsets[1:]:pdf+=f'{off:010d} 00000 n \n'.encode()
    pdf+=f'trailer\n<< /Size {len(offsets)} /Root 1 0 R >>\nstartxref\n{xref}\n%%EOF\n'.encode()
    return pdf

def stream(body,attrs=b''):
    return b'<< '+attrs+b' /Length '+str(len(body)).encode()+b' >>\nstream\n'+body+b'\nendstream'

class ReadingTools(unittest.TestCase):
    def execute(self,code,**extra):
        with tempfile.TemporaryDirectory() as tmp:
            env={**os.environ,'XDG_STATE_HOME':str(pathlib.Path(tmp)/'state'),'XDG_CONFIG_HOME':str(pathlib.Path(tmp)/'config'),'TEST_ROOT':tmp,'PYTHONPATH':str(ROOT/'app'),**extra}
            subprocess.run([sys.executable,'-c',code],env=env,check=True)

    def test_bookmark_migration_and_independent_comments(self):
        self.execute(r"""import server,sqlite3
from pathlib import Path
from unittest.mock import patch
server.STATE.mkdir(parents=True)
with sqlite3.connect(server.DB) as c:
    c.executescript('CREATE TABLE ebook_bookmarks(id TEXT,chapter INTEGER,offset REAL,created INTEGER,PRIMARY KEY(id,chapter));CREATE TABLE bookmark_notes(book TEXT,unit INTEGER,note TEXT,updated INTEGER,PRIMARY KEY(book,unit));')
    c.execute('INSERT INTO ebook_bookmarks VALUES(?,?,?,?)',('ebook-path:Books/a.fb2',0,.25,123))
    c.execute('INSERT INTO bookmark_notes VALUES(?,?,?,?)',('ebook-path:Books/a.fb2',0,'old note',456))
with patch.object(server,'reader_file',side_effect=lambda rel,ebook=False:(Path(rel),None)):
    key='ebook-path:Books/a.fb2'
    with server.connect() as c:
        assert server.ebook_marks(c,key)==[{'chapter':0,'offset':.25,'created':123}]
        assert server.bookmark_notes(c,key,True)==[{'unit':0,'offset':.25,'note':'old note','updated':456}]
    payload={'path':'Books/a.fb2','chapter':0,'chapters':2,'offset':.75,'action':'put'}
    assert len(server.ebook_bookmark(payload)['bookmarks'])==2
    assert len(server.ebook_bookmark(payload)['bookmarks'])==2
    notes=server.bookmark_note_change({'path':payload['path'],'unit':0,'offset':.75,'note':'second note'})['bookmarkNotes']
    assert [n['note'] for n in notes]==['old note','second note']
    try:server.bookmark_note_change({'path':payload['path'],'unit':0,'note':'ambiguous'})
    except ValueError:pass
    else:raise AssertionError('ambiguous bookmark edit')
    assert len(server.ebook_bookmark({**payload,'action':'remove','offset':.25})['bookmarks'])==1
    with server.connect() as c:
        assert server.ebook_marks(c,key)[0]['offset']==.75
        assert server.bookmark_notes(c,key,True)[0]['note']=='second note'
        assert len(server.ebook_marks(c,key))==1
""")

    def test_cross_page_annotation_is_one_record(self):
        self.execute(r"""import server,uuid
from pathlib import Path
from unittest.mock import patch
with patch.object(server,'reader_file',side_effect=lambda rel,ebook=False:(Path(rel),None)):
    seg=[{'unit':2,'start':7,'end':10,'quote':'end'},{'unit':3,'start':0,'end':5,'quote':'start'}]
    a={'path':'Books/a.pdf','action':'put','id':str(uuid.uuid4()),'unit':2,'start':7,'end':10,'quote':'end\nstart','segments':seg,'kind':'quote','color':'yellow','note':''}
    assert server.annotation_change(a)['annotations'][0]['segments']==seg
    assert len(server.annotation_change({**a,'kind':'note','note':'both pages'})['annotations'])==1
    assert server.annotation_state(a['path'])['annotations'][0]['quote']=='end\nstart'
    for changes in ({'segments':[seg[0],{**seg[1],'unit':4}]},{'segments':[seg[0],{**seg[1],'quote':'alter'}]},{'quote':'wrong'}):
        try:server.annotation_change({**a,**changes})
        except ValueError:pass
        else:raise AssertionError(changes)
    assert server.annotation_change({**a,'action':'remove'})['annotations']==[]
    with server.connect() as c:assert c.execute('SELECT count(*) FROM annotation_segments').fetchone()[0]==0
""")

    def test_epub_footnote_outside_spine_and_fb2_link(self):
        with tempfile.TemporaryDirectory() as tmp:
            p=pathlib.Path(tmp)/'book.epub'
            with zipfile.ZipFile(p,'w') as z:
                z.writestr('META-INF/container.xml','<container><rootfiles><rootfile full-path="OPS/book.opf"/></rootfiles></container>')
                z.writestr('OPS/book.opf','<package><manifest><item id="a" href="a.xhtml" media-type="application/xhtml+xml"/><item id="b" href="notes.xhtml" media-type="application/xhtml+xml"/></manifest><spine><itemref idref="a"/></spine></package>')
                z.writestr('OPS/a.xhtml','<html><body><p id="a">Text <a href="notes.xhtml#n">1</a><a href="https://invalid.example/">outside</a></p></body></html>')
                z.writestr('OPS/notes.xhtml','<html><body><p id="n">Footnote <a href="a.xhtml#a">back</a></p></body></html>')
            book=ebook.read_book(p)
            self.assertEqual(len(book['chapters']),2)
            def meta(v):
                if isinstance(v,str) or v[0]=='img':return []
                return ([v[2]] if len(v)>2 else [])+[m for n in v[1] for m in meta(n)]
            data=[m for ch in book['chapters'] for m in meta(ch['tree'])]
            self.assertIn({'link':'OPS/notes.xhtml#n'},data)
            self.assertIn({'anchor':'OPS/notes.xhtml#n'},data)
            self.assertNotIn('invalid.example',str(data))
            b=ebook.fb2(b'<FictionBook><body><section><p>Text <a href="#n">1</a></p></section></body><body><section id="n"><p>Footnote</p></section></body></FictionBook>')
            self.assertIn({'link':'#n'},meta(b['chapters'][0]['tree']))
            self.assertIn({'anchor':'#n'},meta(b['chapters'][1]['tree']))

    @unittest.skipUnless(shutil.which('pdftoppm') and shutil.which('tesseract') and shutil.which('pdftotext'),'Poppler and Tesseract required')
    def test_real_image_only_pdf_ocr_and_search(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=pathlib.Path(tmp);(root/'Books').mkdir();(root/'Courses').mkdir()
            vector=root/'vector.pdf';scan=root/'Books/scan.pdf'
            page=b'<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] '
            content=b'BT /F1 28 Tf 40 700 Td (Linear algebra fixture) Tj ET'
            common=[b'<< /Type /Catalog /Pages 2 0 R >>',b'<< /Type /Pages /Kids [3 0 R] /Count 1 >>']
            vector.write_bytes(pdf_bytes(common+[page+b'/Resources << /Font << /F1 4 0 R >> >> /Contents 5 0 R >>',b'<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>',stream(content)]))
            subprocess.run(['pdftoppm','-gray','-r','150','-singlefile',str(vector),str(root/'image')],check=True)
            pgm=(root/'image.pgm').read_bytes()
            # Poppler P5 output uses a fixed three-line header.
            magic,dimensions,maxval,raster=pgm.split(b'\n',3)
            self.assertEqual(magic,b'P5');self.assertEqual(maxval,b'255')
            w,h=map(int,dimensions.split())
            self.assertEqual(len(raster),w*h)
            attrs=f'/Type /XObject /Subtype /Image /Width {w} /Height {h} /ColorSpace /DeviceGray /BitsPerComponent 8 /Filter /FlateDecode'.encode()
            scan.write_bytes(pdf_bytes(common+[page+b'/Resources << /XObject << /Im 4 0 R >> >> /Contents 5 0 R >>',stream(zlib.compress(raster),attrs),stream(b'q 612 0 0 792 0 0 cm /Im Do Q')]))
            env={**os.environ,'XDG_STATE_HOME':str(root/'state'),'XDG_CONFIG_HOME':str(root/'config'),'TEST_ROOT':tmp,'PYTHONPATH':str(ROOT/'app')}
            code=r"""import server,library_features as f,os,json
from pathlib import Path
root=Path(os.environ['TEST_ROOT'])
server.CONFIG.parent.mkdir(parents=True);server.CONFIG.write_text(json.dumps({'base':str(root),'port':18764,'instance':'test'}))
server.refresh()
assert not any(t.strip() for _,t in f.pdf_text(root/'Books/scan.pdf')[0])
obj={'path':'Books/scan.pdf','page':1,'action':'recognize','language':'eng'}
assert server.ocr_page({**obj,'action':'cached'})['result'] is None
result=server.ocr_page(obj)
words=result['result']['words']
assert 'linear algebra fixture' in ' '.join(x['text'] for x in words).lower(),words
assert all(0<=x['x']<1 and 0<x['w']<=1 for x in words)
assert server.ocr_page({**obj,'action':'cached'})==result
assert server.ocr_search({'path':obj['path'],'query':'algebra'})['hits']['1']
with server.connect() as c:
    assert f.search(c,'algebra',root)['hits'][0]['ocr']
assert server.ocr_page({**obj,'action':'recognize','language':'rus'})==result
"""
            subprocess.run([sys.executable,'-c',code],env=env,check=True)

    def test_generated_outline_storage_and_invalidation(self):
        self.execute(r"""import server,os
from pathlib import Path
from unittest.mock import patch
p=Path(os.environ['TEST_ROOT'])/'book.pdf';p.write_bytes(b'PDF')
obj={'path':'Books/book.pdf','pages':10,'signature':server.features.file_signature(p.stat())}
with patch.object(server,'reader_file',return_value=(p,None)):
    assert server.generated_outline({**obj,'action':'get'})['entries'] is None
    entries=[{'title':' Chapter 2 ','page':5},{'title':'Chapter 1','page':1}]
    result=server.generated_outline({**obj,'action':'put','entries':entries})['entries']
    assert result==[{'title':'Chapter 1','page':1},{'title':'Chapter 2','page':5}]
    assert server.generated_outline({**obj,'action':'get'})['entries']==result
    for bad in ([{'title':'bad','page':11}],[{'title':'','page':1}],[{'title':'bad','page':True}]):
        try:server.generated_outline({**obj,'action':'put','entries':bad})
        except ValueError:pass
        else:raise AssertionError(bad)
    assert server.generated_outline({**obj,'action':'get'})['entries']==result
    richer=[{'title':'Section','page':5,'printed':'IV','level':2}]
    assert server.generated_outline({**obj,'action':'put','entries':richer})['entries']==richer
    p.write_bytes(b'Changed PDF')
    try:server.generated_outline({**obj,'action':'get'})
    except ValueError:pass
    else:raise AssertionError('stale signature accepted')
    obj['signature']=server.features.file_signature(p.stat())
    assert server.generated_outline({**obj,'action':'get'})['entries'] is None
    server.generated_outline({**obj,'action':'put','entries':result})
    assert server.generated_outline({**obj,'action':'remove'})['entries'] is None
""")

    @unittest.skipUnless(shutil.which('node'),'node required for printed contents parser')
    def test_printed_contents_parser(self):
        code=r"""const fs=require('node:fs'),vm=require('node:vm'),assert=require('node:assert/strict');
const s=fs.readFileSync('app/reader.mjs','utf8'),start=s.indexOf('function printedPage('),end=s.indexOf('let generatedEntries=',start);
assert(start>=0&&end>start);
vm.runInNewContext(s.slice(start,end)+`
const t=(text,x,right,y)=>({text,x,right,y,h:.012});
const rows=[
 t('Оглавление',.10,.25,.05),t('Предисловие',.05,.17,.12),t('V',.43,.44,.12),
 t('Часть I',.05,.17,.18),t('Глава I: Длинный',.08,.24,.22),
 t('заголовок',.08,.19,.24),t('34',.42,.44,.24),
 t('Диалог',.11,.20,.27),t('43',.42,.44,.27),
 t('Часть II',.55,.65,.07),t('Глава X',.55,.69,.12),t('272',.91,.94,.12),
 t('Глава XI',.55,.70,.18),t('318',.91,.94,.18),
 t('XVIII',.05,.08,.95),t('XIX',.91,.94,.95)
];
const r=contentsEntries(rows);
assert.deepEqual(JSON.parse(JSON.stringify(r.map(e=>[e.title,e.printed]))),[['Предисловие','V'],['Часть I',''],['Глава I: Длинный заголовок','34'],['Диалог','43'],['Часть II',''],['Глава X','272'],['Глава XI','318']]);
assert.equal(printedPage('XXVII').n,27);assert.equal(printedPage('IIII'),null);
assert.equal(mapPrintedPage('V',null,40,2,800),6);assert.equal(mapPrintedPage('34',null,40,2,800),73);
assert.equal(mapPrintedPage('1',null,null,null,800),null);
assert.equal(mapPrintedPage('I',['I','1'],null,null,2),1);
assert.equal(printedAnchor('3','38','arabic',800),36);
assert.equal(mapPrintedPage('34',null,printedAnchor('3','38','arabic',800),null,800),69);
assert.equal(mapPrintedPage('V',null,null,printedAnchor('V','6','roman',800),800),6);
assert.equal(printedAnchor('100','1','arabic',800),-98);
assert.equal(mapPrintedPage('101',null,-98,null,800),2);
assert.equal(printedAnchor('','','roman',800),null);
assert.throws(()=>printedAnchor('I','4','arabic',800));
assert.throws(()=>printedAnchor('3','','arabic',800));
assert.deepEqual(Array.from(parseContentsPages('18-19, 21',100)),[18,19,21]);assert.throws(()=>parseContentsPages('1-41',100));
`,{assert});
"""
        subprocess.run(['node','-e',code],cwd=ROOT,check=True)


    def test_ai_outline_compare_and_save(self):
        self.execute(r"""import server,os
from pathlib import Path
from unittest.mock import patch
p=Path(os.environ['TEST_ROOT'])/'book.pdf';p.write_bytes(b'PDF')
obj={'path':'Books/book.pdf','pages':10,'signature':server.features.file_signature(p.stat())}
first=[{'title':'Old','page':1,'level':0}]
second=[{'title':'New','page':2,'level':0}]
with patch.object(server,'reader_file',return_value=(p,None)):
    server.generated_outline({**obj,'action':'put','entries':first,'expected':None})
    try:server.generated_outline({**obj,'action':'put','entries':second,'expected':None})
    except ValueError:pass
    else:raise AssertionError('stale preview overwrote current outline')
    assert server.generated_outline({**obj,'action':'get'})['entries']==first
    assert server.generated_outline({**obj,'action':'put','entries':second,'expected':first})['entries']==second
""")


    def test_reader_statistics_intervals(self):
        self.execute(r"""import server,reading_stats,time,datetime
from pathlib import Path
from unittest.mock import patch
p=Path(server.STATE.parent)/'fixture.pdf';p.parent.mkdir(parents=True,exist_ok=True);p.write_bytes(b'PDF')
now=1764590400000
sig=server.features.file_signature(p.stat())
obj={'path':'Books/a.pdf','signature':sig,'action':'record'}
with patch.object(server,'reader_file',return_value=(p,None)),patch.object(server.time,'time',return_value=now/1000):
    def record(a,b,path='Books/a.pdf'):
        return server.reader_statistics({**obj,'path':path,'start_ms':now+a,'end_ms':now+b})['added_ms']
    assert record(-10000,-5000)==5000
    assert record(-10000,-5000)==0
    assert record(-7500,-2500)==2500
    assert record(-5000,0,'Books/b.pdf')==2500
    assert record(-15000,-10000)==5000
    a=server.reader_statistics({**obj,'action':'summary'})
    b=server.reader_statistics({**obj,'path':'Books/b.pdf','action':'summary'})
    assert a['total_ms']==12500 and a['today_ms']==12500 and len(a['days'])==28,a
    assert b['total_ms']==2500,b
    with server.connect() as c:
        rows=c.execute('SELECT start_ms,end_ms FROM reading_intervals ORDER BY start_ms').fetchall()
        assert len(rows)==2 and rows[0][1]==rows[1][0],rows
    for change in ({'start_ms':True},{'start_ms':now-200000},{'end_ms':now+10000},{'signature':'old'}):
        try:server.reader_statistics({**obj,'start_ms':now-1000,'end_ms':now,**change})
        except ValueError:pass
        else:raise AssertionError(change)
""",TZ='UTC')

    def test_reading_time_midnight(self):
        self.execute(r"""import server,reading_stats,datetime
mid=int(datetime.datetime(2026,12,15).timestamp()*1000)
with server.connect() as c:
    c.execute('BEGIN IMMEDIATE')
    reading_stats.record(c,'book',mid-5000,mid+5000)
    x=reading_stats.summary(c,'book',mid+10000)
    assert x['total_ms']==10000 and x['today_ms']==5000
    assert x['days'][-2]['ms']==5000 and x['days'][-1]['ms']==5000
""",TZ='UTC')

    @unittest.skipUnless(shutil.which('node'),'node required for reader clock')
    def test_reading_clock_pauses(self):
        code=r"""import assert from 'node:assert/strict';
import {ReadingClock} from './app/reading-stats.mjs';
const sent=[],c=new ReadingClock(p=>sent.push(p));
const tick=(active,t)=>c.sample(active,100000+t,t);
tick(true,0);tick(true,1000);tick(false,1500);tick(false,10000);
assert.deepEqual(sent,[{start_ms:100000,end_ms:101500}]);
tick(true,11000);tick(true,12000);tick(true,50000); // suspended: no bridging
assert.deepEqual(sent[1],{start_ms:111000,end_ms:112000});
tick(true,51000);tick(false,51500);
assert.deepEqual(sent[2],{start_ms:150000,end_ms:151500});
tick(true,60000);
for(let t=61000;t<=70000;t+=1000)tick(true,t);
assert.deepEqual(sent[3],{start_ms:160000,end_ms:170000});
tick(false,70500);
assert.deepEqual(sent[4],{start_ms:170000,end_ms:170500});
"""
        subprocess.run(['node','--input-type=module','-e',code],cwd=ROOT,check=True)


    def test_outline_draft_restore_conflict_apply(self):
        self.execute(r"""import server,os
from pathlib import Path
from unittest.mock import patch
p=Path(os.environ['TEST_ROOT'])/'book.pdf';p.write_bytes(b'PDF')
obj={'path':'Books/book.pdf','pages':10,'signature':server.features.file_signature(p.stat())}
entry={'title':'Chapter','page':4,'level':0}
mapping={'stage':'mapping','entries':[{'title':'Chapter','printed':'2','level':0}],'anchors':{'arabic':['2','4']},'message':'AI draft'}
editor={'stage':'editor','entries':[entry],'anchors':{},'message':'AI draft'}
with patch.object(server,'reader_file',return_value=(p,None)):
    def req(action,**extra):return server.generated_outline({**obj,'action':action,**extra})
    d=req('draft-put',draft_revision=None,expected=None,draft=mapping)['draft']
    assert req('get')['draft']==d and req('get')['entries'] is None
    d2=req('draft-put',draft_revision=d['revision'],draft=editor)['draft']
    assert d['revision']!=d2['revision']
    for action,extra in [('draft-put',{'draft_revision':d['revision'],'draft':mapping}),('draft-remove',{'draft_revision':d['revision']}),('put',{'draft_revision':d['revision'],'entries':[entry]})]:
        try:req(action,**extra)
        except server.Conflict:pass
        else:raise AssertionError(action)
    assert req('get')['draft']==d2
    req('put',entries=[{'title':'Other window','page':1}])
    try:req('put',entries=[entry],draft_revision=d2['revision'])
    except server.Conflict:pass
    else:raise AssertionError('stale base')
    assert req('get')['draft']==d2
    req('draft-remove',draft_revision=d2['revision'])
    base=req('get')['entries']
    d3=req('draft-put',draft_revision=None,expected=base,draft=editor)['draft']
    applied=req('put',entries=[entry],draft_revision=d3['revision'])
    assert applied['entries']==[entry] and applied['draft'] is None
    assert req('get')['draft'] is None
    for bad in ({**mapping,'anchors':{'x':['1','2']}},{**editor,'entries':[{'title':'x','level':True}]},{**editor,'entries':[{'title':'x'*251,'level':0}]}):
        try:req('draft-put',draft_revision=None,expected=[entry],draft=bad)
        except ValueError:pass
        else:raise AssertionError('bad draft accepted')
    assert p.read_bytes()==b'PDF'
""")


    @unittest.skipUnless(shutil.which('node'),'node required for contents search')
    def test_contents_search_candidates(self):
        code=r"""const fs=require('node:fs'),vm=require('node:vm'),assert=require('node:assert/strict');
const s=fs.readFileSync('app/reader.mjs','utf8'),start=s.indexOf('function printedPage('),end=s.indexOf('let generatedEntries=',start);
vm.runInNewContext(s.slice(start,end)+
String.raw`
const t=(text,x,right,y)=>({text,x,right,y,h:.012});
const rows=(heading,count,start=1)=>[...(heading?[t(heading,.1,.4,.05)]:[]),...Array.from({length:count},(_,i)=>[t('Topic '+String.fromCharCode(65+i),.08,.40,.12+i*.045),t(String(start+i*3),.87,.90,.12+i*.045)]).flat()];
assert.equal(contentsSearchPages(750).length,60);
assert.equal(contentsSearchPages(750)[40],731);
assert.equal(contentsSearchPages(12).length,12);
assert.equal(contentsSearchPages(1)[0],1);
const a=scoreContentsPage(rows('Содержание',6),750),b=scoreContentsPage(rows('',4,40),750),weak=scoreContentsPage(rows('',2,60),750);
assert(a.candidate&&a.heading&&a.numbered===6);
assert(b.candidate&&b.numbered===4);
assert(weak.continuation&&!weak.candidate);
assert(!scoreContentsPage(rows('Предметный указатель',8),750).candidate);
assert(!scoreContentsPage([t('Contents',.1,.4,.05)],750).candidate);
assert(!scoreContentsPage([t('Ordinary body sentence',.1,.6,.1)],750).candidate);
assert(scoreContentsPage([] ,750).empty);
const groups=groupContentsCandidates([{page:2,...a},{page:3,...b},{page:4,...weak},{page:6,...weak},{page:700,...a}]);
assert.equal(groups.length,2);
assert.deepEqual(Array.from(groups[0].pages,p=>p.page),[2,3,4]);
assert.deepEqual(Array.from(groups[1].pages,p=>p.page),[700]);
`,{assert});
"""
        subprocess.run(['node','-e',code],cwd=ROOT,check=True)


    @unittest.skipUnless(shutil.which('node'),'node required for destination checks')
    def test_outline_destination_evidence(self):
        code=r"""const fs=require('node:fs'),vm=require('node:vm'),assert=require('node:assert/strict');
const s=fs.readFileSync('app/reader.mjs','utf8'),start=s.indexOf('function printedPage('),end=s.indexOf('let generatedEntries=',start);
vm.runInNewContext(s.slice(start,end)+
String.raw`
const t=(text,x,right,y,h=.012)=>({text,x,right,y,h});
const body=t('Ordinary body sentence with more text.',.1,.8,.31);
const page=title=>destinationPageIndex([t(title,.1,.7,.14,.025),body],100);
const blank=destinationPageIndex([],100);
const toc=destinationPageIndex([t('Contents',.1,.4,.05),t('Chapter 1 Introduction',.1,.55,.13),t('1',.88,.9,.13),t('Chapter 2 Results',.1,.55,.18),t('7',.88,.9,.18)],100);
assert(toc.contents&&!toc.headings.has('chapter 1 introduction'));
assert.equal(normalizeDestinationTitle('ГЛАВА 1: Ёлка'),'глава 1 елка');
assert.notEqual(normalizeDestinationTitle('Chapter 1: x + y'),normalizeDestinationTitle('Chapter 1: x - y'));
const a=page('Chapter 1 Introduction'),b=page('Chapter 2 Results');
assert(a.headings.has('chapter 1 introduction'));
assert(!a.headings.has('introduction'));
const multi=destinationPageIndex([t('Глава 3',.1,.35,.1,.025),t('Теория множеств',.1,.65,.13,.025),body],100);
assert(multi.headings.has('глава 3 теория множеств'));
const idx=new Map([[1,a],[2,toc],[3,b],[4,blank],[5,page('Other heading')]]);
assert.equal(classifyDestination('Chapter 1: Introduction',1,5,idx).kind,'match');
const near=classifyDestination('Chapter 1 Introduction',2,5,idx);
assert.equal(near.kind,'near');assert.deepEqual(Array.from(near.matches),[1]);
idx.set(3,a);
assert.equal(classifyDestination('Chapter 1 Introduction',2,5,idx).kind,'ambiguous');
assert.equal(classifyDestination('Unknown',4,5,idx).kind,'unreadable');
assert.equal(classifyDestination('Unknown',2,5,idx).kind,'unmatched');
assert.equal(classifyDestination('Unknown',null,5,idx).kind,'invalid');
assert.deepEqual(Array.from(destinationWindow(1,2)),[1,2]);
assert.deepEqual(Array.from(destinationWindow(100,100)),[100,99,98]);
`,{assert});
"""
        subprocess.run(['node','-e',code],cwd=ROOT,check=True)


    @unittest.skipUnless(shutil.which('node'),'node required for jump history')
    def test_reader_jump_history(self):
        code=r"""import assert from 'node:assert/strict';
import {JumpHistory} from './app/reader-history.mjs';
let here=1,fail=false;
const h=new JumpHistory({capture:()=>here,restore:async n=>{if(fail)return false;here=n;return true},equal:(a,b)=>a===b,limit:2});
assert(await h.jump(()=>{here=5}));
assert(await h.jump(()=>{here=9}));
assert.deepEqual(h.back,[1,5]);
here=10; // reading between jumps is not a history entry
assert(await h.move('back'));assert.equal(here,5);
assert(await h.move('forward'));assert.equal(here,10);
assert(await h.move('back'));assert.equal(here,5);
assert(await h.jump(()=>{here=6}));assert.deepEqual(h.forward,[]);
assert.equal(await h.jump(()=>{}),false);
assert.equal(await h.jump(()=>false),false);
fail=true;assert.equal(await h.move('back'),false);assert.equal(here,6);
assert.deepEqual(h.back,[1,5]);fail=false;
assert(await h.jump(()=>{here=7}));assert.deepEqual(h.back,[5,6]);
let done;const pending=h.jump(()=>new Promise(r=>{done=r}));
assert.equal(await h.move('back'),false);here=8;done(true);assert(await pending);
assert.deepEqual(h.back,[6,7]);
"""
        subprocess.run(['node','--input-type=module','-e',code],cwd=ROOT,check=True)


    @unittest.skipUnless(shutil.which('node'),'node required')
    def test_reader_extra_geometry_and_estimate(self):
        code=r"""import assert from 'node:assert/strict';
import {normalizedRegion} from './app/reader-extras.mjs';
import {remainingEstimate,ReadingClock} from './app/reading-stats.mjs';
assert.deepEqual(normalizedRegion({x:90,y:100},{x:30,y:20},{left:10,top:0,width:100,height:200}),{x:.2,y:.1,w:.6000000000000001,h:.4});
assert.equal(normalizedRegion({x:1,y:1},{x:2,y:2},{left:0,top:0,width:100,height:100}),null);
assert.equal(remainingEstimate({ms:299999,moves:5,fraction:.1},.5),null);
assert.equal(remainingEstimate({ms:600000,moves:5,fraction:.1},.5),3000000);
const sent=[],clock=new ReadingClock(v=>sent.push(v)),m=f=>({fraction:f,maxStep:.03});
clock.sample(true,1000,0,m(.1));clock.sample(true,2000,1000,m(.12));clock.sample(false,3000,2000,null);
assert.equal(sent[0].pace_moves,1);assert(Math.abs(sent[0].pace_fraction-.02)<1e-8);
"""
        subprocess.run(['node','--input-type=module','-e',code],cwd=ROOT,check=True)


    def test_pdf_regions_signature_and_pace_dedup(self):
        self.execute(r"""import server,os
from pathlib import Path
from unittest.mock import patch
p=Path(os.environ['TEST_ROOT'])/'book.pdf';p.write_bytes(b'PDF')
sig=server.features.file_signature(p.stat())
obj={'path':'Books/book.pdf','pages':10,'signature':sig}
region={'id':'12345678-1234-1234-1234-123456789abc','page':4,'x':.2,'y':.3,'w':.4,'h':.5,'label':'Formula'}
now=1764590400000
with patch.object(server,'reader_file',return_value=(p,None)),patch.object(server.time,'time',return_value=now/1000):
    def req(action,**extra):return server.reader_regions({**obj,'action':action,**extra})['regions']
    assert req('get')==[]
    assert req('put',**region)==[region]
    assert req('get')==[region]
    for change in ({'w':.9},{'x':True},{'page':11},{'signature':'old'}):
        try:req('put',**{**region,**change})
        except ValueError:pass
        else:raise AssertionError(change)
    assert req('get')==[region]
    assert req('remove',id=region['id'])==[]
    sample={**obj,'action':'record','start_ms':now-10000,'end_ms':now,'pace_fraction':.05,'pace_moves':1}
    assert server.reader_statistics(sample)['added_ms']==10000
    assert server.reader_statistics(sample)['added_ms']==0
    pace=server.reader_statistics({**obj,'action':'summary'})['pace']
    assert pace=={'ms':10000,'fraction':.05,'moves':1},pace
    assert p.read_bytes()==b'PDF'
""")


    @unittest.skipUnless(shutil.which('node'),'node required')
    def test_study_latex_and_anki_export(self):
        code=r"""import assert from 'node:assert/strict';
import {textToLatex,ankiTSV} from './app/study-tools.mjs';
assert.equal(textToLatex('x² + α ≤ ∞').latex,'x^{2} + \\alpha  \\le  \\infty');
assert.equal(textToLatex('a₁₂').latex,'a_{12}');
assert(textToLatex('√x/y').warnings.length>=2);
const t=ankiTSV([{front:'A\tB "C"',back:'Line 1\nLine 2'}]);
assert(t.startsWith('#separator:Tab\n#html:false\n#columns:Front\tBack\n'));
assert(t.endsWith('"A\tB '+String.fromCharCode(34,34)+'C'+String.fromCharCode(34,34,34)+'\t"Line 1\nLine 2"\n'));
"""
        subprocess.run(['node','--input-type=module','-e',code],cwd=ROOT,check=True)

    def test_study_entries_and_links(self):
        self.execute(r"""import server,study_tools,os,uuid
from pathlib import Path
from unittest.mock import patch
p=Path(os.environ['TEST_ROOT'])/'book.pdf';p.write_bytes(b'PDF')
sig=server.features.file_signature(p.stat())
ident=str(uuid.uuid4());a=str(uuid.uuid4());b=str(uuid.uuid4())
with patch.object(server,'reader_file',return_value=(p,None)):
    obj={'path':'Books/book.pdf','signature':sig}
    def req(action,**extra):return server.study_request({**obj,'action':action,**extra})
    data={'id':ident,'kind':'card','unit':1,'source':'source','front':'Question','back':'Answer'}
    record=req('put',expected=None,**data)['entries'][0]
    assert record['front']=='Question' and record['signature']==sig
    try:req('put',expected=None,**data)
    except server.Conflict:pass
    else:raise AssertionError('stale overwrite')
    record=req('put',expected=record['revision'],**{**data,'back':'New answer'})['entries'][0]
    assert req('get')['entries']==[record]
    assert req('remove',expected=record['revision'],id=ident)['entries']==[]
    for i,rel in [(a,'Books/book.pdf'),(b,'Books/second.pdf')]:
        server.annotation_change({'path':rel,'action':'put','id':i,'unit':1,'start':0,'end':4,'quote':'test','kind':'note','color':'yellow','note':'note'})
    with server.connect() as c:
        c.execute('BEGIN IMMEDIATE')
        study_tools.change_link(c,'path:Books/book.pdf',a,'path:Books/second.pdf',b,'link')
        assert study_tools.links(c,'path:Books/book.pdf',a)=={('path:Books/second.pdf',b)}
        assert study_tools.links(c,'path:Books/second.pdf',b)=={('path:Books/book.pdf',a)}
        study_tools.change_link(c,'path:Books/second.pdf',b,'path:Books/book.pdf',a,'link')
        assert c.execute('SELECT count(*) FROM study_links').fetchone()[0]==1
    server.annotation_change({'path':'Books/book.pdf','action':'remove','id':a})
    with server.connect() as c:assert not study_tools.links(c,'path:Books/second.pdf',b)
    assert p.read_bytes()==b'PDF'
""")


    def test_pdf_ink_idempotency_and_signature(self):
        self.execute(r"""import server,os,uuid
from pathlib import Path
from unittest.mock import patch
p=Path(os.environ['TEST_ROOT'])/'book.pdf';p.write_bytes(b'PDF')
sig=server.features.file_signature(p.stat())
stroke={'id':str(uuid.uuid4()),'color':'#2255bb','width':.004,'points':[[.1,.2],[.3,.4]]}
obj={'path':'Books/book.pdf','pages':10,'page':3,'signature':sig}
with patch.object(server,'reader_file',return_value=(p,None)):
    def req(action,**extra):return server.reader_ink({**obj,'action':action,**extra})['strokes']
    assert req('get')==[]
    saved=req('put',**stroke)
    assert len(saved)==1 and saved[0]['points']==stroke['points']
    assert req('put',**stroke)==saved
    for change in ({'width':.8},{'points':[[True,0],[1,1]]},{'points':[[0,0],[1.1,1]]},{'color':'invalid'},{'page':11},{'signature':'old'},{'points':[[0,0],[.5,.5]]}):
        try:req('put',**{**stroke,**change})
        except ValueError:pass
        else:raise AssertionError(change)
    assert req('get',page=4)==[]
    assert req('get')==saved
    assert req('remove',id=stroke['id'])==[]
    assert p.read_bytes()==b'PDF'
""")

    @unittest.skipUnless(shutil.which('node'),'node required')
    def test_ink_normalized_coordinates(self):
        code=r"""import assert from 'node:assert/strict';
import {inkPoint} from './app/pdf-ink.mjs';
assert.deepEqual(inkPoint({left:10,top:20,width:100,height:200},60,70),[.5,.25]);
assert.deepEqual(inkPoint({left:10,top:20,width:100,height:200},-10,300),[0,1]);
assert.equal(inkPoint({left:0,top:0,width:0,height:0},1,1),null);
"""
        subprocess.run(['node','--input-type=module','-e',code],cwd=ROOT,check=True)
