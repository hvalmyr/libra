import pathlib,sys,unittest,tempfile,os,json,subprocess
ROOT=pathlib.Path(__file__).resolve().parents[1]
class Cards(unittest.TestCase):
    def test_isolated_card_update(self):
        with tempfile.TemporaryDirectory() as tmp:
            env={**os.environ,'XDG_STATE_HOME':tmp,'PYTHONPATH':str(ROOT/'app')}
            code="""import server,json
with server.connect() as c:
    c.execute("INSERT INTO items VALUES(?,?,?,?,?,?,?,1)",('id','Books/test.pdf','old',None,1,1,'{}'))
    c.execute("INSERT INTO progress VALUES(?,?,?)",('id','В процессе',json.dumps({'note':'keep','page':12})))
a=server.card_update({'id':'id','field':'favorite','value':True})
assert a['detail']=={'note':'keep','page':12,'favorite':True}
b=server.card_update({'id':'id','field':'status','value':'Отложено'})
assert b['detail']==a['detail'] and b['status']=='Отложено'
assert b['previousRevision']==a['revision']
c=server.card_update({'id':'id','field':'favorite','value':False})
assert c['detail']['favorite'] is False
for bad in ({'id':'id','field':'favorite','value':1},{'id':'missing','field':'favorite','value':True},{'id':'id','field':'status','value':'bad'}):
    try:server.card_update(bad)
    except ValueError:pass
    else:raise AssertionError(bad)
with server.connect() as db:
    row=db.execute('SELECT detail FROM progress WHERE id=?',('id',)).fetchone()
    assert json.loads(row[0])==c['detail']
"""
            subprocess.run([sys.executable,'-c',code],env=env,check=True)
    def test_reader_source(self):
        js=(ROOT/'app/reader.mjs').read_text()
        self.assertIn("style.width=(n/doc.numPages*100)",js)
        self.assertNotIn("prompt('Название закладки",js)
        self.assertIn("mark?'remove':'put',''",js)
