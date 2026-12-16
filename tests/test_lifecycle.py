import json, os, pathlib, shutil, sqlite3, subprocess, sys, tempfile, unittest, zipfile
ROOT=pathlib.Path(__file__).resolve().parents[1]

class Lifecycle(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.home=pathlib.Path(self.temp.name)
        self.env={**os.environ,'HOME':str(self.home),'XDG_DATA_HOME':str(self.home/'data'),'XDG_STATE_HOME':str(self.home/'state'),'XDG_CONFIG_HOME':str(self.home/'config')}
        self.root=self.home/'Library';(self.root/'Books').mkdir(parents=True)
        self.book=self.root/'Books/book.pdf';self.book.write_bytes(b'%PDF-1.4 fixture')
        self.pdfjs=self.home/'pdfjs-dist'
        for name in ('build/pdf.mjs','build/pdf.worker.mjs','web/pdf_viewer.css'):
            p=self.pdfjs/name;p.parent.mkdir(parents=True,exist_ok=True);p.write_text('fixture')
        self.app=self.home/'data/library';self.state=self.home/'state/library'
        self.db=self.state/'library.sqlite3';self.cfg=self.home/'config/library/config.json'
        self.launcher=self.home/'.local/bin/library'
    def run_cmd(self,*args,ok=True,**kw):
        r=subprocess.run([sys.executable,*map(str,args)],env=self.env,capture_output=True,text=True,**kw)
        if ok:self.assertEqual(r.returncode,0,r.stdout+r.stderr)
        else:self.assertNotEqual(r.returncode,0,r.stdout+r.stderr)
        return r
    def install(self):
        self.run_cmd(ROOT/'deploy.py','--install','--library-root',self.root,'--pdfjs-dir',self.pdfjs)
    def cli(self,*args,**kw):
        return self.run_cmd(self.launcher,*args,**kw)
    def seed(self):
        st=self.book.stat();sig=f'stat:{st.st_ino}:{st.st_size}:{st.st_mtime_ns}'
        with sqlite3.connect(self.db) as c:
            ident=c.execute('SELECT id FROM items WHERE path=?',('Books/book.pdf',)).fetchone()[0]
            c.execute('INSERT INTO progress VALUES(?,?,?)',(ident,'В процессе','{}'))
            c.execute('INSERT INTO generated_outlines VALUES(?,?,?,?)',(ident,sig,10,'[{"title":"Chapter","page":2,"level":0}]'))
            c.execute('INSERT INTO pdf_ink VALUES(?,?,?,?,?,?,?,?)',(ident,sig,2,'12345678-1234-1234-1234-123456789abc','#2255bb',.004,'[[0.1,0.2],[0.3,0.4]]',1))
        return ident,sig
    def test_clean_install_and_update_compatibility(self):
        self.install()
        self.assertEqual(self.book.read_bytes(),b'%PDF-1.4 fixture')
        self.assertTrue((self.root/'Courses').is_dir())
        self.assertTrue(os.access(self.launcher,os.X_OK))
        self.assertEqual(json.loads(self.cfg.read_text())['base'],str(self.root))
        self.assertEqual(json.loads((self.state/'git-deployment.json').read_text())['version'],(ROOT/'VERSION').read_text().strip())
        self.cli('--desktop')
        self.assertTrue((self.home/'data/applications/libra-local.desktop').is_file())
        self.run_cmd(ROOT/'deploy.py')
        self.run_cmd(ROOT/'deploy.py','--install','--library-root',self.root,'--pdfjs-dir',self.pdfjs,ok=False)
        self.assertEqual(self.book.read_bytes(),b'%PDF-1.4 fixture')
    def test_desktop_shortcut_migration_and_custom_protection(self):
        self.install()
        self.cli('--desktop')
        target=self.home/'data/applications/libra-local.desktop'
        current=target.read_text()
        self.assertIn('StartupWMClass=127.0.0.1_libra-desktop',current)
        self.assertIn('Icon='+str(self.app/'libra.svg'),current)
        self.assertTrue((self.app/'libra.svg').is_file())
        legacy=current.split('Icon=')[0]+'Icon=accessories-dictionary\n'
        target.write_text(legacy)
        self.cli('--desktop')
        self.assertEqual(target.read_text(),current)
        self.cli('--desktop')
        self.assertEqual(target.read_text(),current)
        target.write_text('custom launcher')
        self.cli('--desktop',ok=False)
        self.assertEqual(target.read_text(),'custom launcher')

    def test_install_refuses_physical_path_overlaps_before_publication(self):
        # Distinct spellings of the same (or nested) destination must never
        # create the lifecycle journal or any active installation member.
        shared=self.home/'shared';shared.mkdir()
        (shared/'sub').mkdir()
        alias=self.home/'alias';alias.symlink_to(shared,target_is_directory=True)
        for data,state,config in (
            (alias/'sub',shared/'sub',self.home/'config'),
            (shared/'sub'/'..',shared,self.home/'config'),
            (self.home/'data',alias/'sub',shared/'sub'),
            (shared,alias/'sub'/'..'/'library'/'nested',self.home/'config'),
            (shared,shared/'library'/'nested',self.home/'config'),
        ):
            with self.subTest(data=data,state=state,config=config):
                env={**self.env,'XDG_DATA_HOME':str(data),'XDG_STATE_HOME':str(state),'XDG_CONFIG_HOME':str(config)}
                before=sorted(str(p.relative_to(self.home)) for p in self.home.rglob('*'))
                r=subprocess.run([sys.executable,str(ROOT/'deploy.py'),'--install','--library-root',str(self.root),'--pdfjs-dir',str(self.pdfjs)],env=env,capture_output=True,text=True,timeout=60)
                self.assertNotEqual(r.returncode,0,r.stdout+r.stderr)
                self.assertIn('Overlapping installation paths',r.stderr)
                self.assertEqual(before,sorted(str(p.relative_to(self.home)) for p in self.home.rglob('*')))
                self.assertFalse(self.launcher.exists())
                self.assertEqual(self.book.read_bytes(),b'%PDF-1.4 fixture')
        # Independently exercise the move planner used by publication and
        # replay, bypassing the installer preflight. It too must refuse.
        self.run_cmd('-c',"""import sys
from pathlib import Path
sys.path.insert(0,str(Path(sys.argv[1])/'app'))
import recovery
home=Path(sys.argv[2]);shared=home/'shared';alias=home/'alias'
app=alias/'sub/library';state=shared/'sub/library'
config=home/'config/library/config.json';launcher=home/'.local/bin/library'
try:recovery.move_pairs(app,state,config,launcher,'install','a'*32)
except ValueError as exc:assert 'Overlapping lifecycle paths' in str(exc)
else:raise AssertionError('move planner accepted duplicate physical targets')
""",ROOT,self.home)
        # A nonoverlapping layout below the same physical ancestor is allowed.
        env={**self.env,'XDG_DATA_HOME':str(shared/'data'),'XDG_STATE_HOME':str(shared/'state'),'XDG_CONFIG_HOME':str(shared/'config')}
        r=subprocess.run([sys.executable,str(ROOT/'deploy.py'),'--install','--library-root',str(self.root),'--pdfjs-dir',str(self.pdfjs)],env=env,capture_output=True,text=True,timeout=60)
        self.assertEqual(r.returncode,0,r.stdout+r.stderr)
        self.assertTrue((shared/'state/library/library.sqlite3').is_file())
        self.assertFalse((shared/'state/.libra-moves-pending.json').exists())
        self.assertEqual(self.book.read_bytes(),b'%PDF-1.4 fixture')

    def test_desktop_retry_repeats_failed_directory_sync(self):
        self.install()
        self.run_cmd('-c',"""import lifecycle,recovery
from unittest.mock import patch
app,state,cfg,launcher=lifecycle.locations()
directory=app.parent/'applications'
target=directory/'libra-local.desktop'
original=recovery.sync_dir
def fail_after_publication(p):
    if p==directory and target.exists():raise OSError('injected directory fsync failure')
    original(p)
for attempt in range(2):
    with patch.object(recovery,'sync_dir',side_effect=fail_after_publication):
        try:lifecycle.desktop(launcher)
        except OSError as exc:assert 'injected directory fsync failure' in str(exc)
        else:raise AssertionError('reported success before durable publication')
    assert target.read_bytes()==lifecycle.desktop_contents(launcher,app)[1]
    if attempt==0:identity=target.stat().st_ino
    else:assert target.stat().st_ino==identity
synced=[]
def record(p):
    original(p);synced.append(p)
with patch.object(recovery,'sync_dir',side_effect=record):
    lifecycle.desktop(launcher)
assert directory in synced
assert target.stat().st_ino==identity
assert target.read_bytes()==lifecycle.desktop_contents(launcher,app)[1]
""",cwd=self.app)

    def test_mountinfo_projection_and_fail_closed_preflight(self):
        # Model distinct namespace ancestors of a nested bind with real
        # directory inodes but a controlled mount namespace description.
        self.run_cmd('-c',"""import os,sys
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch
sys.path.insert(0,str(Path(sys.argv[1])/'app'))
import recovery,lifecycle
home=Path(sys.argv[2])
data=home/'mount-data';data.mkdir()
alias=home/'mount alias';alias.mkdir()
safe=home/'safe-alias';safe.mkdir()
app=data/'library'
device=os.makedev(8,1)
def field(p):
    return os.fsencode(p).replace(bytes([92]),bytes([92])+b'134').replace(b' ',bytes([92])+b'040')
def line(mid,root,point):
    return (str(mid).encode()+b' 1 8:1 '+field(root)+b' '+field(point)+b' rw - ext4 /dev/fixture rw'+bytes([10]))
raw=line(1,Path('/'),Path('/'))+line(2,app/'nested/deep',alias)+line(3,home/'other-physical-tree',safe)
def identity(p):
    info=p.stat()
    mid=2 if p.is_relative_to(alias) else 3 if p.is_relative_to(safe) else 1
    return SimpleNamespace(st_dev=device,st_ino=info.st_ino),mid
def refuse(fn,phrase):
    try:fn()
    except ValueError as exc:assert phrase in str(exc),str(exc)
    else:raise AssertionError('unsafe mount topology accepted')
assert recovery.parse_mountinfo(raw)[2][2]==alias
with patch.object(recovery,'mountinfo_bytes',return_value=raw),patch.object(recovery,'mount_identity',side_effect=identity):
    for paths in ((app,alias/'library'),(alias/'library',app)):
        refuse(lambda:recovery.require_disjoint(paths),'Overlapping installation paths')
    recovery.require_disjoint((app,safe/'library'))
    refuse(lambda:recovery.require_disjoint((alias,app),moving=True),'mountpoint')
    refuse(lambda:recovery.move_pairs(app,alias/'library',home/'config/library/config.json',home/'.local/bin/library','install','a'*32),'Overlapping lifecycle paths')
    with patch.object(lifecycle,'locations',return_value=(app,alias/'library',home/'config/library/config.json',home/'.local/bin/library')),patch.object(recovery,'move_lock',side_effect=AssertionError('preflight reached mutation')):
        refuse(lambda:lifecycle.install(Path(sys.argv[1]),recovery.APP_NAMES,home/'Library',home/'pdfjs-dist'),'Overlapping installation paths')
    assert not app.exists()
    assert not (alias/recovery.MOVE_PENDING).exists()
# Every unavailable or inconsistent source of mount evidence must refuse.
for bad in (b'',b'invalid',raw+line(2,Path('/'),alias)):
    with patch.object(recovery,'mountinfo_bytes',return_value=bad):
        refuse(lambda:recovery.require_disjoint((app,safe/'library')),'Cannot prove disjoint')
with patch.object(recovery,'mountinfo_bytes',side_effect=OSError('unavailable')):
    refuse(lambda:recovery.require_disjoint((app,safe/'library')),'Cannot prove disjoint')
with patch.object(recovery,'mountinfo_bytes',return_value=raw),patch.object(recovery,'mount_identity',side_effect=lambda p:(identity(p)[0],999)):
    refuse(lambda:recovery.require_disjoint((app,safe/'library')),'Cannot prove disjoint')
with patch.object(recovery,'mountinfo_bytes',return_value=raw),patch.object(recovery,'mount_identity',side_effect=lambda p:(SimpleNamespace(st_dev=os.makedev(8,2),st_ino=1),1)):
    refuse(lambda:recovery.require_disjoint((app,safe/'library')),'Cannot prove disjoint')
with patch.object(recovery,'mountinfo_bytes',side_effect=(raw,raw+line(4,Path('/'),home/'new-mount'))),patch.object(recovery,'mount_identity',side_effect=identity):
    refuse(lambda:recovery.require_disjoint((app,safe/'library')),'Mount topology changed')
# A missing fdinfo is an evidence failure, not a missing path.
with patch.object(recovery,'mountinfo_bytes',return_value=raw),patch.object(recovery,'mount_identity',side_effect=ValueError('Cannot read descriptor mount ID')):
    refuse(lambda:recovery.require_disjoint((app,safe/'library')),'Cannot prove disjoint')
""",ROOT,self.home)

    def test_real_static_bind_mount_private_namespace(self):
        # The deterministic topology test above is mandatory. This additional
        # integration test uses real mountinfo/fdinfo only in a private namespace.
        required=os.environ.get('LIBRA_REQUIRE_REAL_MOUNTS')=='1'
        def unavailable(message):
            if required:self.fail(message)
            self.skipTest(message)
        unshare=shutil.which('unshare');mount=shutil.which('mount')
        if not unshare or not mount or not shutil.which('umount'):
            unavailable('Linux namespace tools unavailable')
        prefix=[unshare]
        if os.geteuid()!=0:prefix+=['--user','--map-root-user']
        prefix+=['--mount','--propagation','private']
        probe=subprocess.run([*prefix,'true'],capture_output=True,text=True,timeout=10)
        if probe.returncode:
            unavailable('Private mount namespace unavailable: '+probe.stderr.strip())
        code="""import os,sys,subprocess
from pathlib import Path
sys.path.insert(0,str(Path(sys.argv[1])/'app'))
import recovery,lifecycle
home=Path(sys.argv[2])
data=home/'bind-data';app=data/'library'
source=app/'nested/deep';source.mkdir(parents=True)
other=home/'bind-other';other.mkdir()
alias=home/'bind alias';alias.mkdir()
safe=home/'bind safe';safe.mkdir()
mounts=[]
try:
    for src,dst in ((source,alias),(other,safe)):
        r=subprocess.run(['mount','--bind',str(src),str(dst)],capture_output=True,text=True)
        if r.returncode:
            if 'permission denied' in r.stderr.lower() or 'operation not permitted' in r.stderr.lower():
                print(r.stderr);sys.exit(77)
            raise RuntimeError(r.stderr)
        mounts.append(dst)
    def refuse(fn,phrase):
        try:fn()
        except ValueError as exc:assert phrase in str(exc),str(exc)
        else:raise AssertionError('physical bind overlap accepted')
    for paths in ((app,alias/'library'),(alias/'library',app)):
        refuse(lambda:recovery.require_disjoint(paths,moving=True),'Overlapping installation paths')
    recovery.require_disjoint((app,safe/'library',other/'sibling'),moving=True)
    refuse(lambda:recovery.require_disjoint((alias,app),moving=True),'mountpoint')
    refuse(lambda:recovery.move_pairs(app,alias/'library',home/'config/library/config.json',home/'.local/bin/library','install','a'*32),'Overlapping lifecycle paths')
    os.environ['XDG_DATA_HOME']=str(data)
    os.environ['XDG_STATE_HOME']=str(alias)
    refuse(lambda:lifecycle.install(Path(sys.argv[1]),recovery.APP_NAMES,home/'Library',home/'pdfjs-dist'),'Overlapping installation paths')
    assert not (alias/recovery.MOVE_PENDING).exists()
    assert not (alias/'library').exists()
    assert not list(data.glob('.libra-stage-*'))
finally:
    for dst in reversed(mounts):subprocess.run(['umount',str(dst)],check=True)
"""
        r=subprocess.run([*prefix,sys.executable,'-c',code,str(ROOT),str(self.home)],env=self.env,capture_output=True,text=True,timeout=60)
        if r.returncode==77:unavailable('Bind mount not permitted in private namespace: '+r.stdout.strip())
        self.assertEqual(r.returncode,0,r.stdout+r.stderr)
        self.assertEqual(self.book.read_bytes(),b'%PDF-1.4 fixture')

    def test_durable_mkdir_retries_all_parent_syncs(self):
        self.run_cmd('-c',"""import sys
from pathlib import Path
from unittest.mock import patch
sys.path.insert(0,str(Path(sys.argv[1])/'app'))
import recovery
base=Path(sys.argv[2])/'mkdir-retry';base.mkdir()
parent=base/'parent';leaf=parent/'leaf'
original=recovery.sync_dir
def fail_at(directory,child):
    def sync(p):
        if p==directory and child.is_dir():raise OSError('injected parent fsync')
        original(p)
    for attempt in range(2):
        with patch.object(recovery,'sync_dir',side_effect=sync):
            try:recovery.durable_mkdir(leaf)
            except OSError as exc:assert 'injected parent fsync' in str(exc)
            else:raise AssertionError('mkdir reported success without durable parent')
        assert child.is_dir()
        if attempt==0:identity=child.stat().st_ino
        else:assert child.stat().st_ino==identity
fail_at(base,parent)
assert not leaf.exists()
fail_at(parent,leaf)
identities=[p.stat().st_ino for p in (parent,leaf)]
modes=[p.stat().st_mode for p in (base,parent,leaf)]
synced=[]
def record(p):
    original(p);synced.append(p)
with patch.object(recovery,'sync_dir',side_effect=record):
    recovery.durable_mkdir(leaf)
assert base in synced and parent in synced
assert [p.stat().st_ino for p in (parent,leaf)]==identities
assert [p.stat().st_mode for p in (base,parent,leaf)]==modes
""",ROOT,self.home)

    def test_real_local_server_desktop_route_and_status(self):
        import urllib.request
        self.install()
        self.cli('--status',ok=False)
        self.addCleanup(self.cli,'--stop')
        self.cli('--serve-only')
        self.cli('--status')
        self.cli('--serve-only')
        conf=json.loads(self.cfg.read_text())
        origin='http://127.0.0.1:'+str(conf['port'])
        opener=urllib.request.build_opener(urllib.request.ProxyHandler({}))
        with opener.open(origin+'/libra-desktop',timeout=5) as r:
            html=r.read().decode()
            self.assertIn('libra-last-section-v1',html)
            self.assertIn('href="/libra.svg"',html)
        with opener.open(origin+'/libra.svg',timeout=5) as r:
            self.assertEqual(r.headers.get_content_type(),'image/svg+xml')
            self.assertEqual(r.read(),(self.app/'libra.svg').read_bytes())
        with opener.open(origin+'/health',timeout=5) as r:
            self.assertEqual(json.load(r)['version'],(ROOT/'VERSION').read_text().strip())
        self.cli('--stop')
        self.cli('--status',ok=False)

    def test_doctor_and_reversible_uninstall(self):
        self.install();self.seed();self.cli('--desktop')
        # Browser availability is environment-dependent; inspect the JSON report.
        result=subprocess.run([sys.executable,str(self.launcher),'--doctor'],env=self.env,capture_output=True,text=True)
        checks=json.loads(result.stdout)
        for key in ('installed_code','library_root','database','pdfjs'):self.assertTrue(checks[key]['ok'])
        shortcut=self.home/'data/applications/libra-local.desktop'
        original=shortcut.read_bytes()
        self.cli('--uninstall',ok=False)
        self.assertTrue(self.launcher.exists())
        collision=self.app.with_name('library.libra-retired');collision.mkdir()
        self.cli('--uninstall','--yes',ok=False)
        self.assertTrue(self.launcher.exists());collision.rmdir()
        self.cli('--uninstall','--yes')
        self.assertFalse(self.app.exists());self.assertFalse(self.launcher.exists());self.assertFalse(shortcut.exists())
        self.assertTrue(self.db.is_file());self.assertTrue(self.cfg.is_file())
        self.assertEqual(self.book.read_bytes(),b'%PDF-1.4 fixture')
        self.run_cmd(collision/'lifecycle.py','--reactivate','--yes')
        self.assertTrue(self.launcher.is_file());self.assertEqual(shortcut.read_bytes(),original)
        with sqlite3.connect(self.db) as c:self.assertEqual(c.execute('SELECT count(*) FROM pdf_ink').fetchone()[0],1)
        shortcut.write_text('custom')
        self.cli('--uninstall','--yes')
        self.assertEqual(shortcut.read_text(),'custom')
        self.run_cmd(collision/'lifecycle.py','--reactivate','--yes')
        self.assertEqual(shortcut.read_text(),'custom')
        (self.app/'core.js').write_text('modified')
        self.cli('--uninstall','--yes',ok=False)
        self.assertTrue(self.launcher.exists())

    def test_deploy_refuses_active_server_lock_when_repair_needed(self):
        import fcntl
        self.install()
        receipt=self.state/'git-deployment.json'
        old=json.loads(receipt.read_text());old['repository']='/old/bundle'
        receipt.write_text(json.dumps(old))
        before=receipt.read_bytes()
        with (self.state/'serve.lock').open('a') as lock:
            fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
            self.run_cmd(ROOT/'deploy.py',ok=False)
        self.assertEqual(receipt.read_bytes(),before)
        self.run_cmd(ROOT/'deploy.py')
        self.assertEqual(json.loads(receipt.read_text())['repository'],str(ROOT))

    def test_deploy_requires_explicit_offline_shutdown(self):
        self.install()
        receipt=self.state/'git-deployment.json'
        old=json.loads(receipt.read_text());old['repository']='/old/bundle'
        receipt.write_text(json.dumps(old))
        before=receipt.read_bytes()
        self.cli('--serve-only')
        self.addCleanup(self.cli,'--stop')
        result=self.run_cmd(ROOT/'deploy.py',ok=False)
        self.assertIn('No server was stopped',result.stderr)
        self.cli('--status')
        self.assertEqual(receipt.read_bytes(),before)
        self.assertFalse((self.state/'pending-transaction').exists())
        self.cli('--stop')
        self.run_cmd(ROOT/'deploy.py')
        self.assertEqual(json.loads(receipt.read_text())['repository'],str(ROOT))

    def test_export_syncs_directory_before_success(self):
        self.install();self.seed()
        self.run_cmd('-c',"""import lifecycle,recovery,sys
from pathlib import Path
from unittest.mock import patch
app,state,cfg,launcher=lifecycle.locations()
output=Path(sys.argv[1]);original=recovery.sync_dir;called=[]
def sync(p):
    if p==output.parent and output.exists():
        called.append(p)
    original(p)
with patch.object(recovery,'sync_dir',side_effect=sync):
    lifecycle.export_archive(state,output)
assert called,'archive directory not synced after publication'
""",self.home/'synced.libra.zip',cwd=self.app)
        self.assertTrue((self.home/'synced.libra.zip').is_file())

    def test_official_viewer_stylesheet_name(self):
        import urllib.request
        original=self.pdfjs/'web/pdf_viewer.css'
        modern=original.with_name('viewer.css')
        original.rename(modern)
        self.install()
        self.run_cmd(ROOT/'deploy.py')
        self.addCleanup(self.cli,'--stop')
        self.cli('--serve-only')
        conf=json.loads(self.cfg.read_text())
        opener=urllib.request.build_opener(urllib.request.ProxyHandler({}))
        with opener.open('http://127.0.0.1:'+str(conf['port'])+'/pdfjs/web/pdf_viewer.css',timeout=5) as r:
            self.assertEqual(r.headers.get_content_type(),'text/css')
            self.assertEqual(r.read(),modern.read_bytes())
        self.cli('--stop')

    def test_initial_install_recovers_each_publication_boundary(self):
        import signal
        code="""import os,sys,signal,runpy
from pathlib import Path
original=Path.rename
boundary=int(sys.argv[1])
count=0
def crash(a,b):
    global count
    result=original(a,b)
    if a.name.startswith('.libra-stage-'):
        count+=1
        if count==boundary:os.kill(os.getpid(),signal.SIGKILL)
    return result
Path.rename=crash
sys.argv=sys.argv[2:]
runpy.run_path(sys.argv[0],run_name='__main__')
"""
        for boundary in range(1,5):
            with self.subTest(boundary=boundary), tempfile.TemporaryDirectory() as tmp:
                home=pathlib.Path(tmp)
                env={**self.env,'HOME':str(home),'XDG_DATA_HOME':str(home/'data'),'XDG_STATE_HOME':str(home/'state'),'XDG_CONFIG_HOME':str(home/'config')}
                app=home/'data/library';state=home/'state/library';launcher=home/'.local/bin/library'
                marker=state.parent/'.libra-moves-pending.json'
                args=[sys.executable,'-c',code,str(boundary),str(ROOT/'deploy.py'),'--install','--library-root',str(self.root),'--pdfjs-dir',str(self.pdfjs)]
                failed=subprocess.run(args,env=env,capture_output=True,text=True,timeout=60)
                self.assertEqual(failed.returncode,-signal.SIGKILL,failed.stdout+failed.stderr)
                self.assertTrue(marker.is_file())
                if launcher.exists():
                    denied=subprocess.run([sys.executable,str(launcher),'--serve-only'],env=env,capture_output=True,text=True,timeout=20)
                    self.assertNotEqual(denied.returncode,0)
                if boundary==1:
                    token=json.loads(marker.read_text())['token']
                    staged_cfg=home/'config'/('.libra-stage-'+token+'-config')/'config.json'
                    staged_db=home/'state'/('.libra-stage-'+token+'-state')/'library.sqlite3'
                    def refused():
                        journal=marker.read_bytes()
                        result=subprocess.run([sys.executable,str(ROOT/'app/recovery.py'),'--recover','--yes'],env=env,capture_output=True,text=True,timeout=60)
                        self.assertNotEqual(result.returncode,0,result.stdout+result.stderr)
                        self.assertEqual(marker.read_bytes(),journal)
                        self.assertFalse(state.exists());self.assertFalse(launcher.exists())
                        self.assertFalse((home/'config/library').exists())
                    # Independent changes that remain structurally valid, not just truncation.
                    for member in (app/'core.js',app/'pdfjs/build/pdf.mjs',app/'pdfjs/build/pdf.worker.mjs',app/'pdfjs/web/pdf_viewer.css',staged_cfg,staged_db):
                        with self.subTest(member=member.name):
                            original=member.read_bytes()
                            if member==staged_cfg:
                                changed=json.loads(original);changed['instance']='different-valid-instance';member.write_text(json.dumps(changed))
                            elif member==staged_db:
                                with sqlite3.connect(member) as c:
                                    c.execute('UPDATE items SET payload=?',(json.dumps({'title':'changed'}),))
                                    self.assertEqual(c.execute('PRAGMA integrity_check').fetchall(),[('ok',)])
                            else:member.write_bytes(original+b' altered')
                            refused()
                            member.write_bytes(original)
                    added=app/'pdfjs/build/unexpected.mjs'
                    added.write_bytes(b'additional asset');refused();added.unlink()
                    member=app/'pdfjs/build/pdf.mjs'
                    original=member.read_bytes();mode=member.stat().st_mode & 0o777
                    member.unlink();refused()
                    member.write_bytes(original);member.chmod(mode)
                recovered=subprocess.run([sys.executable,str(ROOT/'app/recovery.py'),'--recover','--yes'],env=env,capture_output=True,text=True,timeout=60)
                self.assertEqual(recovered.returncode,0,recovered.stdout+recovered.stderr)
                self.assertFalse(marker.exists());self.assertTrue(app.is_dir());self.assertTrue(os.access(launcher,os.X_OK))
                with sqlite3.connect(state/'library.sqlite3') as c:
                    self.assertEqual(c.execute('PRAGMA integrity_check').fetchall(),[('ok',)])
                    self.assertEqual(c.execute('SELECT path FROM items').fetchall(),[('Books/book.pdf',)])
                self.assertEqual(self.book.read_bytes(),b'%PDF-1.4 fixture')

    def test_initial_install_interrupted_before_journal_is_retryable(self):
        import signal
        code="""import os,signal,sys,runpy
from pathlib import Path
sys.path.insert(0,str(Path(sys.argv[1]).parent/'app'))
import recovery
def crash(*a,**kw):os.kill(os.getpid(),signal.SIGKILL)
recovery.begin_moves=crash
sys.argv=sys.argv[1:]
runpy.run_path(sys.argv[0],run_name='__main__')
"""
        r=self.run_cmd('-c',code,ROOT/'deploy.py','--install','--library-root',self.root,'--pdfjs-dir',self.pdfjs,ok=False)
        self.assertEqual(r.returncode,-signal.SIGKILL,r.stdout+r.stderr)
        self.assertFalse(self.app.exists());self.assertFalse(self.state.exists());self.assertFalse(self.launcher.exists())
        self.assertFalse((self.state.parent/'.libra-moves-pending.json').exists())
        self.install()
        self.assertTrue(self.launcher.is_file())
        self.assertEqual(self.book.read_bytes(),b'%PDF-1.4 fixture')

    def test_invalid_pdfjs_leaves_installation_absent(self):
        (self.pdfjs/'build/pdf.mjs').unlink()
        self.run_cmd(ROOT/'deploy.py','--install','--library-root',self.root,'--pdfjs-dir',self.pdfjs,ok=False)
        self.assertFalse(self.app.exists());self.assertFalse(self.state.exists())
        self.assertEqual(self.book.read_bytes(),b'%PDF-1.4 fixture')
    def test_restore_copies_and_rebinds_verified_content(self):
        self.install();ident,old_sig=self.seed()
        archive=self.home/'transfer.libra.zip'
        self.cli('--export',archive)
        self.assertEqual(archive.stat().st_mode&0o777,0o600)
        self.cli('--backup',archive,ok=False)
        with zipfile.ZipFile(archive) as z:self.assertEqual(set(z.namelist()),{'manifest.json','library.sqlite3'})
        dest=self.home/'Other';shutil.copytree(self.root,dest)
        with sqlite3.connect(self.db) as c:c.execute('DELETE FROM generated_outlines');c.execute('DELETE FROM pdf_ink');c.execute('DELETE FROM progress')
        self.cli('--import',archive,'--library-root',dest,ok=False)
        self.cli('--import',archive,'--library-root',dest,'--yes')
        st=(dest/'Books/book.pdf').stat();new_sig=f'stat:{st.st_ino}:{st.st_size}:{st.st_mtime_ns}'
        self.assertNotEqual(old_sig,new_sig)
        self.assertEqual(json.loads(self.cfg.read_text())['base'],str(dest))
        with sqlite3.connect(self.db) as c:
            self.assertEqual(c.execute('SELECT id FROM items WHERE present=1').fetchone()[0],ident)
            self.assertEqual(c.execute('SELECT signature FROM generated_outlines').fetchone()[0],new_sig)
            self.assertEqual(c.execute('SELECT signature FROM pdf_ink').fetchone()[0],new_sig)
            self.assertEqual(c.execute('SELECT status FROM progress').fetchone()[0],'В процессе')
        self.assertTrue(list((self.state/'backups').glob('before-restore-*.libra.zip')))
        self.assertEqual(self.book.read_bytes(),(dest/'Books/book.pdf').read_bytes())
        self.cli('--relocate',self.root)
        with sqlite3.connect(self.db) as c:self.assertEqual(c.execute('SELECT signature FROM pdf_ink').fetchone()[0],old_sig)
    def test_corruption_and_active_server_lock_refused(self):
        import fcntl
        self.install();self.seed();archive=self.home/'backup.zip';self.cli('--backup',archive)
        config=self.cfg.read_bytes()
        with zipfile.ZipFile(archive) as src:
            manifest=src.read('manifest.json');data=src.read('library.sqlite3')
        bad=self.home/'bad.zip'
        with zipfile.ZipFile(bad,'w') as z:z.writestr('manifest.json',manifest);z.writestr('library.sqlite3',data[:-1]+bytes([data[-1]^1]))
        self.cli('--restore',bad,'--yes',ok=False)
        with (self.state/'serve.lock').open('a') as lock:
            fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
            self.cli('--restore',archive,'--yes',ok=False)
        self.assertEqual(self.cfg.read_bytes(),config)
        with sqlite3.connect(self.db) as c:self.assertEqual(c.execute('SELECT count(*) FROM pdf_ink').fetchone()[0],1)


    def test_offline_bundle_install(self):
        import hashlib,tarfile
        bundle=self.home/'libra-test.tar.gz'
        builder=ROOT/'tools/build_bundle.py'
        self.run_cmd(builder,'--pdfjs-dir',self.pdfjs,'--output',bundle,ok=False)
        self.assertFalse(bundle.exists())
        (self.pdfjs/'LICENSE').write_text('Synthetic license fixture; not a PDF.js distribution')
        self.run_cmd(builder,'--pdfjs-dir',self.pdfjs,'--output',bundle)
        # Input content is identical, but the vendor mtimes and output
        # filenames differ. The complete compressed archive must match.
        for p in self.pdfjs.rglob('*'):
            os.utime(p,(123456789,123456789))
        second=self.home/'second-build.tar.gz'
        self.run_cmd(builder,'--pdfjs-dir',self.pdfjs,'--output',second)
        self.assertEqual(hashlib.sha256(bundle.read_bytes()).digest(),hashlib.sha256(second.read_bytes()).digest())
        self.run_cmd(builder,'--pdfjs-dir',self.pdfjs,'--output',bundle,ok=False)
        extracted=self.home/'extracted';extracted.mkdir()
        with tarfile.open(bundle) as archive:
            members=archive.getmembers()
            self.assertTrue(all(m.isfile() or m.isdir() for m in members))
            self.assertTrue(all(not pathlib.PurePosixPath(m.name).is_absolute() and '..' not in pathlib.PurePosixPath(m.name).parts for m in members))
            self.assertFalse(any('/.git/' in m.name or m.name.endswith('.sqlite3') or m.name.endswith('/config.json') for m in members))
            archive.extractall(extracted,filter='data')
        release=next(extracted.iterdir())
        manifest=json.loads((release/'bundle-manifest.json').read_text())
        self.assertEqual(manifest['version'],(ROOT/'VERSION').read_text().strip())
        for name,digest in manifest['files'].items():self.assertEqual(hashlib.sha256((release/name).read_bytes()).hexdigest(),digest)
        for notice in ('LICENSE','docs/third-party.md'):
            self.assertIn(notice,manifest['files'])
            member=release/notice;original=member.read_bytes()
            self.assertTrue(original)
            self.assertEqual(original,(ROOT/notice).read_bytes())
            member.unlink()
            self.run_cmd(release/'deploy.py','--install','--library-root',self.root,'--pdfjs-dir',release/'vendor/pdfjs',ok=False)
            self.assertFalse(self.app.exists())
            member.write_bytes(original+b'corrupted')
            self.run_cmd(release/'deploy.py','--install','--library-root',self.root,'--pdfjs-dir',release/'vendor/pdfjs',ok=False)
            self.assertFalse(self.app.exists())
            member.write_bytes(original)
        self.assertTrue(os.access(release/'install.sh',os.X_OK))
        self.assertFalse((release/'.git').exists())
        member=release/'vendor/pdfjs/build/pdf.mjs'
        original=member.read_bytes();member.write_bytes(original+b'corrupted')
        self.run_cmd(release/'deploy.py','--install','--library-root',self.root,'--pdfjs-dir',release/'vendor/pdfjs',ok=False)
        self.assertFalse(self.app.exists())
        member.write_bytes(original)
        manifest_path=release/'bundle-manifest.json';saved=manifest_path.read_bytes()
        manifest_path.unlink()
        self.run_cmd(release/'deploy.py','--install','--library-root',self.root,'--pdfjs-dir',release/'vendor/pdfjs',ok=False)
        self.assertFalse(self.app.exists());manifest_path.write_bytes(saved)
        self.run_cmd(release/'deploy.py','--install','--library-root',self.root,'--pdfjs-dir',release/'vendor/pdfjs')
        self.assertEqual((self.app/'pdfjs/LICENSE').read_text(),(self.pdfjs/'LICENSE').read_text())
        self.assertEqual(self.book.read_bytes(),b'%PDF-1.4 fixture')
        self.run_cmd(release/'deploy.py')
        self.cli('--update',ok=False)

    def test_earlier_rc_archives_compatible_with_current(self):
        self.install();self.seed()
        receipt=self.state/'git-deployment.json'
        current=receipt.read_text()
        for prior in ('6.0.0-rc.1','6.0.0-rc.2','6.0.0-rc.3','6.0.0-rc.4','6.0.0-rc.5','6.0.0-rc.6','6.0.0-rc.7','6.0.0-rc.8','6.0.0-rc.9','6.0.0-rc.10','6.0.0-rc.11','6.0.0-rc.12','6.0.0-rc.13','6.0.0-rc.14','6.0.0-rc.15','6.0.0-rc.16','6.0.0-rc.17','6.0.0-rc.18','6.0.0-rc.19','6.0.0-rc.20','6.0.0-rc.21','6.0.0-rc.22','6.0.0-rc.23','6.0.0-rc.24','6.0.0-rc.25','6.0.0-rc.26','6.0.0-rc.27','6.0.0-rc.28','6.0.0-rc.29','6.0.0-rc.30','6.0.0-rc.31','6.0.0-rc.32','6.0.0-rc.33','6.0.0-rc.34','6.0.0-rc.35','6.0.0-rc.36','6.0.0-rc.37'):
            with self.subTest(prior=prior):
                old=json.loads(current);old['version']=prior;receipt.write_text(json.dumps(old))
                archive=self.home/(prior+'.zip');self.cli('--backup',archive)
                receipt.write_text(current)
                with sqlite3.connect(self.db) as c:c.execute('DELETE FROM pdf_ink')
                self.cli('--restore',archive,'--yes')
                with sqlite3.connect(self.db) as c:self.assertEqual(c.execute('SELECT count(*) FROM pdf_ink').fetchone()[0],1)


    def test_graphical_operations_headless(self):
        self.install();self.seed()
        code=r"""import lifecycle,maintenance_gui as gui,sys
from pathlib import Path
from unittest.mock import patch
app,state,cfg,_=lifecycle.locations()
version=lifecycle.version(state)
archive=Path(sys.argv[1])
root=lifecycle.read_config(cfg)['base']
assert gui.execute('backup',archive,root,version)==str(archive)
with patch.object(lifecycle,'stop') as stop:
    for action,source,confirmed in [('restore',archive,False),('restore',archive.with_name('missing.zip'),True),('relocate','',False)]:
        try:gui.execute(action,source,root,version,confirmed)
        except (ValueError,OSError):pass
        else:raise AssertionError('Unsafe action accepted')
    stop.assert_not_called()
try:gui.execute('stop','',root,version,True)
except ValueError:pass
else:raise AssertionError('invalid action accepted')
gui.execute('restore',archive,root,version,True)
"""
        env={**self.env,'PYTHONPATH':str(self.app)}
        archive=self.home/'gui-backup.zip'
        result=subprocess.run([sys.executable,'-c',code,str(archive)],env=env,capture_output=True,text=True)
        self.assertEqual(result.returncode,0,result.stdout+result.stderr)
        self.assertTrue(archive.is_file())
        with sqlite3.connect(self.db) as c:self.assertEqual(c.execute('SELECT count(*) FROM pdf_ink').fetchone()[0],1)
