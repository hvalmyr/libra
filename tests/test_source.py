import pathlib, unittest, shutil, subprocess, tempfile, os, json, sys, sqlite3
ROOT=pathlib.Path(__file__).resolve().parents[1]
class Smoke(unittest.TestCase):
    def test_server_release_version_matches_package(self):
        import ast, re
        tree=ast.parse((ROOT/'app/server.py').read_text())
        versions={node.value for node in ast.walk(tree)
                  if isinstance(node,ast.Constant) and isinstance(node.value,str)
                  and re.fullmatch(r'6\.0\.0-rc\.\d+',node.value)}
        self.assertEqual(versions,{(ROOT/'VERSION').read_text().strip()})
    def test_python(self):
        for p in [ROOT/'deploy.py',ROOT/'launcher.py',ROOT/'setup_gui.py',ROOT/'tools/build_bundle.py',* (ROOT/'app').glob('*.py')]:compile(p.read_bytes(),str(p),'exec')
    @unittest.skipUnless(shutil.which('node'),'node required for JS syntax checks')
    def test_javascript(self):
        for p in [*(ROOT/'app').glob('*.js'),*(ROOT/'app').glob('*.mjs')]:subprocess.run(['node','--check',str(p)],check=True)
    @unittest.skipUnless(shutil.which('node'),'node required for section persistence tests')
    def test_last_section_persistence(self):
        source=(ROOT/'app/core.js').read_text()
        functions=source[source.index("const sectionKey="):source.index("function setMode(")]
        code="""const assert=require('node:assert/strict');
const modes=[['dashboard'],['all'],['planner']];
const discoveryModes=['notebook'];
let saved=null,blocked=false;
const localStorage={getItem(){if(blocked)throw Error('disabled');return saved},setItem(k,v){if(blocked)throw Error('disabled');saved=v}};
"""+functions+"""
assert.equal(restoreSection(),'dashboard');
rememberSection('planner');assert.equal(restoreSection(),'planner');
rememberSection('notebook');assert.equal(restoreSection(),'notebook');
rememberSection('invalid');assert.equal(restoreSection(),'notebook');
saved='invalid';assert.equal(restoreSection(),'dashboard');
blocked=true;rememberSection('planner');assert.equal(restoreSection(),'dashboard');
"""
        subprocess.run(['node','-e',code],check=True)
    def test_adopt_existing(self):
        with tempfile.TemporaryDirectory() as tmp:
            home=pathlib.Path(tmp);app=home/'data/library';state=home/'state/library';cfg=home/'config/library';app.mkdir(parents=True);state.mkdir(parents=True);cfg.mkdir(parents=True)
            for p in (ROOT/'app').iterdir():
                if p.is_file():shutil.copy2(p,app/p.name)
            for name in ['build/pdf.mjs','build/pdf.worker.mjs','web/pdf_viewer.css']:
                p=app/'pdfjs'/name;p.parent.mkdir(parents=True,exist_ok=True);p.touch()
            (cfg/'config.json').write_text(json.dumps({'port':18764,'instance':'test','base':str(home)}))
            with sqlite3.connect(state/'library.sqlite3') as c:c.execute('create table sentinel(value text)');c.execute("insert into sentinel values('preserved')")
            env={**os.environ,'HOME':str(home),'XDG_DATA_HOME':str(home/'data'),'XDG_STATE_HOME':str(home/'state'),'XDG_CONFIG_HOME':str(home/'config')}
            subprocess.run([sys.executable,str(ROOT/'deploy.py')],env=env,check=True)
            self.assertEqual(json.loads((state/'git-deployment.json').read_text())['version'],(ROOT/'VERSION').read_text().strip())
            installed=home/'.local/bin/library'
            self.assertEqual(installed.read_bytes(),(ROOT/'launcher.py').read_bytes())
            self.assertTrue(os.access(installed,os.X_OK))
            self.assertEqual(json.loads((state/'git-deployment.json').read_text())['repository'],str(ROOT))
            with sqlite3.connect(state/'library.sqlite3') as c:self.assertEqual(c.execute('select value from sentinel').fetchone()[0],'preserved')
            (app/'core.js').write_text('local edit')
            r=subprocess.run([sys.executable,str(ROOT/'deploy.py')],env=env,capture_output=True)
            self.assertNotEqual(r.returncode,0);self.assertEqual((app/'core.js').read_text(),'local edit')
if __name__=='__main__':unittest.main()
