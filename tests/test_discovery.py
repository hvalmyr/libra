import os
import pathlib
import subprocess
import sys
import tempfile
import unittest

ROOT=pathlib.Path(__file__).resolve().parents[1]

class Discovery(unittest.TestCase):
    def test_metadata_collections_index_notebook_and_refresh(self):
        with tempfile.TemporaryDirectory() as tmp:
            env={**os.environ,'XDG_STATE_HOME':str(pathlib.Path(tmp)/'state'),'XDG_CONFIG_HOME':str(pathlib.Path(tmp)/'config'),'PYTHONPATH':str(ROOT/'app'),'TEST_ROOT':tmp}
            code=r"""import server,library_features as f,os,json,base64,uuid
from pathlib import Path
root=Path(os.environ['TEST_ROOT'])
(root/'Books').mkdir();(root/'Courses').mkdir()
p=root/'Books/book.fb2'
source='<FictionBook><body><section><title><p>First</p></title><p>Первая глава — ёлка.</p></section><section><title><p>Second</p></title><p>Linear algebra is useful.</p></section></body></FictionBook>'
p.write_text(source)
course=root/'Courses/Art/Course';course.mkdir(parents=True)
lesson=course/'lesson.fb2';lesson.write_text(source.replace('Linear algebra is useful.','Course-only geometry material.'))
server.CONFIG.parent.mkdir(parents=True)
server.CONFIG.write_text(json.dumps({'base':str(root),'port':18764,'instance':'test'}))
try:
    server.refresh_catalog({'path':'/tmp'})
except ValueError:pass
else:raise AssertionError('refresh accepted user path')
assert server.refresh_catalog({})=={'ok':True}
with server.connect() as c:
    ident=c.execute('SELECT id FROM items WHERE path=?',('Books/book.fb2',)).fetchone()[0]
    group=f.collection_change(c,{'action':'create','name':'Учёба'})['id']
    c.execute('INSERT INTO progress VALUES(?,?,?)',(ident,'В процессе',json.dumps({'note':'keep','favorite':True})))
    data=f.metadata_change(c,{'id':ident,'metadata':{'title':'Моя книга','author':'Автор','year':'2026','tags':['Алгебра','алгебра','теория']},'collections':[group],'cover':base64.b64encode(b'\x89PNG\r\n\x1a\nfixture').decode()})
    assert data['record']['title']=='Моя книга' and data['record']['tags']==['Алгебра','теория']
    assert data['record']['customCover'] and data['groups'][0]['count']==1
with server.connect() as c:
    patched=f.metadata_change(c,{'id':ident,'patch':True,'metadata':{'publisher':'Local press'}})['record']
    assert patched['title']=='Моя книга' and patched['tags']==['Алгебра','теория']
    assert patched['collections']==[group] and patched['customCover']
    assert patched['publisher']=='Local press'
# All chosen items are changed together; the source files and other metadata are untouched.
with server.connect() as c:
    course_id=c.execute("SELECT id FROM items WHERE path=?",('Courses/Art/Course',)).fetchone()[0]
    other=f.enrich(c,json.loads(f.record(c,course_id)['payload']))
    batch={'items':[{'id':ident,'expected':{'language':''}},{'id':course_id,'expected':{'language':other.get('language','') or ''}}],'metadata':{'language':'ru'},'addTags':['Алгебра','Общее'],'addCollections':[group]}
    c.execute('BEGIN IMMEDIATE')
    records=f.bulk_metadata_change(c,batch)['records']
    assert all(r['language']=='ru' and 'Общее' in r['tags'] and group in r['collections'] for r in records)
    assert records[0]['title']=='Моя книга' and records[0]['publisher']=='Local press' and records[0]['customCover']
    assert records[0]['tags']==['Алгебра','теория','Общее']
with server.connect() as c:
    before=[f.overrides(c,i) for i in (ident,course_id)]
try:
    with server.connect() as c:
        c.execute('BEGIN IMMEDIATE')
        f.bulk_metadata_change(c,{**batch,'items':[{'id':ident,'expected':{'language':'ru'}},{'id':course_id,'expected':{'language':'stale'}}],'metadata':{'language':'en'}})
except ValueError:pass
else:raise AssertionError('stale batch accepted')
with server.connect() as c:
    assert before==[f.overrides(c,i) for i in (ident,course_id)]
    from unittest.mock import patch
    original=f.metadata_change
    def fail_second(conn,request):
        if request['id']==course_id:raise ValueError('injected failure')
        return original(conn,request)
try:
    with server.connect() as c,patch.object(f,'metadata_change',side_effect=fail_second):
        c.execute('BEGIN IMMEDIATE')
        f.bulk_metadata_change(c,{**batch,'items':[{'id':i,'expected':{'language':'ru'}} for i in (ident,course_id)],'metadata':{'language':'en'}})
except ValueError:pass
else:raise AssertionError('partial batch accepted')
with server.connect() as c:
    assert before==[f.overrides(c,i) for i in (ident,course_id)]
assert p.read_text()==source
assert server.cover_for(ident)[1]=='image/png'
assert server.ebook_state('Books/book.fb2')['title']=='Моя книга'
assert server.ebook_state('Books/book.fb2')['author']=='Автор'
with server.connect() as c:
    try:f.metadata_change(c,{'id':ident,'patch':True,'metadata':{'title':'Stale title'},'expected':{'title':'old title'}})
    except ValueError:pass
    else:raise AssertionError('stale inline metadata overwrote a newer edit')
    assert f.enrich(c,json.loads(f.record(c,ident)['payload']))['title']=='Моя книга'
with server.connect() as c:
    assert f.index_status(c)['pending']==[ident]
assert server.index_one({'id':ident})['status']=='ok'
with server.connect() as c:
    pending=f.index_status(c,root)['pending']
    assert len(pending)==1 and pending[0].startswith('file:'),pending
assert server.index_one({'id':pending[0]})['status']=='ok'
with server.connect() as c:
    assert f.search(c,'Course-only geometry',root)['hits'][0]['path']=='Courses/Art/Course/lesson.fb2'
    assert f.index_status(c,root)['indexed']==2
lesson.write_text(source.replace('Linear algebra is useful.','New lesson content.'))
with server.connect() as c:
    assert not f.search(c,'Course-only geometry',root)['hits']
    assert f.index_status(c,root)['pending']==pending
with server.connect() as c:
    assert f.index_status(c)['indexed']==1
    assert f.search(c,'ЕЛКА')['hits'][0]['unit']==0
    assert f.search(c,'linear algebra')['hits'][0]['unit']==1
    assert not f.search(c,"%' OR 1=1 --")['hits']
    assert f.search(c,'linear')['hits'][0]['title']=='Моя книга'
    assert f.index_status(c)['pending']==[]
annotation={'path':'Books/book.fb2','action':'put','id':str(uuid.uuid4()),'unit':0,'start':0,'end':5,'quote':'First','kind':'note','color':'mint','note':'Keep note'}
server.annotation_change(annotation)
server.ebook_bookmark({'path':'Books/book.fb2','chapter':1,'chapters':2,'offset':.25,'action':'put'})
assert server.bookmark_note_change({'path':'Books/book.fb2','unit':1,'note':'Read again'})['bookmarkNotes'][0]['note']=='Read again'
with server.connect() as c:
    records=f.notebook(c)
    assert {a['kind'] for a in records}=={'mark','note'}
    assert next(a for a in records if a['kind']=='mark')['note']=='Read again'
    assert all(a['title']=='Моя книга' for a in records)
    f.collection_change(c,{'action':'rename','id':group,'name':'Математика'})
    assert f.groups(c)[0]['name']=='Математика'
    try:f.metadata_change(c,{'id':ident,'metadata':{'title':'bad'},'collections':['missing']})
    except ValueError:pass
    else:raise AssertionError('unknown collection accepted')
p.rename(root/'Books/moved.fb2');server.refresh()
with server.connect() as c:
    data,_,state=server.load(c);r=next(x for x in data if x['path']=='Books/moved.fb2')
    assert r['id']==ident and r['title']=='Моя книга' and r['collections']==[group],r
    assert state['details'][ident]=={'note':'keep','favorite':True}
    assert f.search(c,'linear')['hits'][0]['path']=='Books/moved.fb2'
    assert f.notebook(c)[0]['path']=='Books/moved.fb2'
    assert next(a for a in f.notebook(c) if a['kind']=='mark')['note']=='Read again'
    f.collection_change(c,{'action':'delete','id':group})
    assert not f.groups(c)
    assert f.enrich(c,json.loads(f.record(c,ident)['payload']))['collections']==[]
    f.metadata_change(c,{'id':ident,'metadata':{'title':'Моя книга','tags':[]},'collections':[],'cover':''})
# Staged bookmark deletion cannot erase a note edited after the snapshot.
bookmark={'path':'Books/moved.fb2','chapter':1,'chapters':2,'offset':.25}
mark=server.ebook_state(bookmark['path'])['bookmarks'][0]
note=server.annotation_state(bookmark['path'])['bookmarkNotes'][0]
expected={'created':mark['created'],'note':{'note':note['note'],'updated':note['updated']}}
server.bookmark_note_change({'path':bookmark['path'],'unit':1,'offset':.25,'note':'Edited elsewhere'})
try:server.ebook_bookmark({**bookmark,'action':'remove','expected':expected})
except server.Conflict:pass
else:raise AssertionError('stale bookmark deletion accepted')
assert server.annotation_state(bookmark['path'])['bookmarkNotes'][0]['note']=='Edited elsewhere'
note=server.annotation_state(bookmark['path'])['bookmarkNotes'][0]
expected['note']={'note':note['note'],'updated':note['updated']}
assert server.ebook_bookmark({**bookmark,'action':'remove','expected':expected})['bookmarks']==[]
assert server.annotation_state(bookmark['path'])['bookmarkNotes']==[]
# Reader quick plan appends only the requested task and handles exact retries.
signature=f.file_signature((root/'Books/moved.fb2').stat())
request={'action':'add','path':'Books/moved.fb2','signature':signature,'requestId':'a'*32,'planId':'','planTitle':'Reading','title':'Read chapter','due':'2026-12-17','minutes':30,'unit':0}
assert server.reader_plan({'action':'list','path':request['path'],'signature':signature})=={'plans':[],'canCreate':True,'canAdd':True}
assert server.reader_plan(request)=={'ok':True,'plan':'Reading'}
assert server.reader_plan(request)=={'ok':True,'plan':'Reading','replayed':True}
for invalid in ({**request,'unit':99999},{**request,'title':'Different retry'},{**request,'signature':'stale'},{**request,'requestId':'b'*32,'title':'bad'+chr(0)+'text'}):
    try:server.reader_plan(invalid)
    except (ValueError,server.Conflict):pass
    else:raise AssertionError('invalid quick plan accepted')
with server.connect() as c:
    _,_,state=server.load(c)
    assert len(state['preferences']['plans'])==1 and len(state['preferences']['plans'][0]['tasks'])==1
    assert state['preferences']['plans'][0]['tasks'][0]['material']==ident
    assert state['details'][ident]=={'note':'keep','favorite':True}
# Exact retry does not increase the revision; a stale whole-state save cannot erase the new session.
rev=state['revision']
assert server.reader_plan(request)=={'ok':True,'plan':'Reading','replayed':True}
with server.connect() as c:assert server.load(c)[2]['revision']==rev
try:server.store({'revision':rev-1,'preferences':{},'statuses':{},'details':{}})
except server.Conflict:pass
else:raise AssertionError('stale full state save overwrote reader plan')
# A receipt survives later edits/deletion and never changes the revision on retry.
with server.connect() as c:_,_,st=server.load(c)
prefs=st['preferences'];prefs['plans'][0]['tasks'][0]['title']='Edited by user'
server.store({'revision':st['revision'],'preferences':prefs})
with server.connect() as c:_,_,st=server.load(c)
rev=st['revision']
assert server.reader_plan(request)=={'ok':True,'plan':'Reading','replayed':True}
with server.connect() as c:
    _,_,st=server.load(c)
    assert st['revision']==rev and st['preferences']['plans'][0]['tasks'][0]['title']=='Edited by user'
prefs=st['preferences'];prefs['plans'][0]['tasks']=[]
server.store({'revision':rev,'preferences':prefs})
with server.connect() as c:_,_,st=server.load(c)
assert server.reader_plan(request)=={'ok':True,'plan':'Reading','replayed':True}
with server.connect() as c:
    _,_,st2=server.load(c)
    assert st2==st and st2['preferences']['plans'][0]['tasks']==[]
prefs=st2['preferences'];prefs['plans']=[]
server.store({'revision':st2['revision'],'preferences':prefs})
with server.connect() as c:_,_,st=server.load(c)
assert server.reader_plan(request)=={'ok':True,'plan':'Reading','replayed':True}
with server.connect() as c:
    assert server.load(c)[2]==st and not st['preferences']['plans']
try:server.reader_plan({**request,'title':'Different retry'})
except server.Conflict:pass
else:raise AssertionError('changed request accepted after deletion')
# Concurrent same-key submissions acknowledge one commit; independent keys append.
from concurrent.futures import ThreadPoolExecutor
q={**request,'requestId':'d'*32}
with ThreadPoolExecutor(max_workers=2) as pool:
    results=list(pool.map(server.reader_plan,[q,q]))
    assert all(x['ok'] and x['plan']=='Reading' for x in results) and sum(x.get('replayed',False) for x in results)==1
with server.connect() as c:
    _,_,st=server.load(c)
    assert len(st['preferences']['plans'])==1 and len(st['preferences']['plans'][0]['tasks'])==1
    assert st['revision']==rev+3
    target=st['preferences']['plans'][0]['id'];base_rev=st['revision']
with ThreadPoolExecutor(max_workers=2) as pool:
    results=list(pool.map(server.reader_plan,[{**request,'requestId':key*32,'planId':target,'planTitle':''} for key in ('e','f')]))
    assert results==[{'ok':True,'plan':'Reading'}]*2
with server.connect() as c:
    _,_,st=server.load(c)
    assert len(st['preferences']['plans'][0]['tasks'])==3 and st['revision']==base_rev+2
    assert c.execute("SELECT count(*) FROM settings WHERE key LIKE 'reader-plan-request:%'").fetchone()[0]==4
    before=st
# A failed receipt insert must roll back both the task and revision.
with server.connect() as c:
    c.execute("CREATE TRIGGER reject_test_receipt BEFORE INSERT ON settings WHEN NEW.key='reader-plan-request:"+'1'*32+"' BEGIN SELECT RAISE(ABORT,'test receipt failure'); END")
try:
    try:server.reader_plan({**request,'requestId':'1'*32,'planId':target,'planTitle':''})
    except server.sqlite3.IntegrityError:pass
    else:raise AssertionError('receipt failure did not abort append')
    with server.connect() as c:assert server.load(c)[2]==before
finally:
    with server.connect() as c:c.execute('DROP TRIGGER reject_test_receipt')
try:server.reader_plan({**request,'requestId':'2'*32,'signature':'stale'})
except (ValueError,server.Conflict):pass
else:raise AssertionError('new request with stale signature accepted')
assert (root/'Books/moved.fb2').read_text()==source
assert server.cover_for(ident) is None
(root/'Books/moved.fb2').write_text(source.replace('Linear algebra','Geometry'))
server.refresh()
with server.connect() as c:
    assert not f.search(c,'linear')['hits']
    assert len(f.index_status(c)['pending'])==1
"""
            subprocess.run([sys.executable,'-c',code],env=env,check=True)

    def test_real_pdf_text_extraction(self):
        import shutil
        if not shutil.which('pdftotext'):
            self.skipTest('Poppler not installed')
        with tempfile.TemporaryDirectory() as tmp:
            p=pathlib.Path(tmp)/'fixture.pdf'
            content=b'BT /F1 14 Tf 40 700 Td (Linear algebra fixture) Tj ET'
            objs=[b'<< /Type /Catalog /Pages 2 0 R >>',
                  b'<< /Type /Pages /Kids [3 0 R] /Count 1 >>',
                  b'<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Resources << /Font << /F1 4 0 R >> >> /Contents 5 0 R >>',
                  b'<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>',
                  b'<< /Length '+str(len(content)).encode()+b' >>\nstream\n'+content+b'\nendstream']
            pdf=bytearray(b'%PDF-1.4\n');offsets=[0]
            for i,obj in enumerate(objs,1):
                offsets.append(len(pdf));pdf+=str(i).encode()+b' 0 obj\n'+obj+b'\nendobj\n'
            xref=len(pdf);pdf+=b'xref\n0 6\n0000000000 65535 f \n'
            for off in offsets[1:]:pdf+=f'{off:010d} 00000 n \n'.encode()
            pdf+=b'trailer\n<< /Size 6 /Root 1 0 R >>\nstartxref\n'+str(xref).encode()+b'\n%%EOF\n'
            p.write_bytes(pdf)
            env={**os.environ,'PYTHONPATH':str(ROOT/'app'),'PDF_FIXTURE':str(p)}
            subprocess.run([sys.executable,'-c',"import library_features as f,os; rows,limited=f.pdf_text(os.environ['PDF_FIXTURE']); assert not limited and len(rows)==1 and rows[0][0]==1 and 'Linear algebra fixture' in rows[0][1], rows"],env=env,check=True)
            if not shutil.which('pdfinfo'):self.skipTest('Poppler pdfinfo not installed')
            env.update(XDG_STATE_HOME=str(pathlib.Path(tmp)/'state'),XDG_CONFIG_HOME=str(pathlib.Path(tmp)/'config'))
            code=r"""import server,os,json,shutil
from pathlib import Path
from unittest.mock import patch
root=Path(os.environ['PDF_FIXTURE']).parent
(root/'Books').mkdir();(root/'Courses').mkdir()
p=root/'Books/fixture.pdf';shutil.copyfile(os.environ['PDF_FIXTURE'],p)
server.CONFIG.parent.mkdir(parents=True)
server.CONFIG.write_text(json.dumps({'base':str(root),'port':18764,'instance':'test'}))
server.refresh()
request={'action':'add','path':'Books/fixture.pdf','signature':server.features.file_signature(p.stat()),'requestId':'c'*32,'planId':'','planTitle':'PDF','title':'Read','due':'2026-12-17','minutes':20,'unit':1}
assert server.pdf_plan_page_count(p)==1
with server.connect() as c:
    row=c.execute('SELECT id,payload FROM items WHERE path=?',(request['path'],)).fetchone()
    rec=json.loads(row['payload']);rec.pop('pages',None)
    c.execute('UPDATE items SET payload=? WHERE id=?',(json.dumps(rec),row['id']))
    before=server.load(c)[2]
for bad in (2,100000):
    try:server.reader_plan({**request,'unit':bad})
    except ValueError:pass
    else:raise AssertionError('out-of-range PDF accepted with missing catalog count')
with server.connect() as c:
    rec['pages']='100000';c.execute('UPDATE items SET payload=? WHERE id=?',(json.dumps(rec),row['id']))
try:server.reader_plan({**request,'unit':100000})
except ValueError:pass
else:raise AssertionError('unverified catalog count accepted as real page count')
with patch.object(server.shutil,'which',return_value=None):
    try:server.reader_plan(request)
    except ValueError:pass
    else:raise AssertionError('unverified PDF accepted without pdfinfo')
with server.connect() as c:assert server.load(c)[2]==before
assert server.reader_plan(request)=={'ok':True,'plan':'PDF'}
with server.connect() as c:assert server.load(c)[2]['preferences']['plans'][0]['tasks'][0]['unit']==1
"""
            subprocess.run([sys.executable,'-c',code],env=env,check=True)
