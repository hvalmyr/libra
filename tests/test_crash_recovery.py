"""Fault-inject subprocess termination; never affect the real installation."""
import fcntl
import json
import os
from pathlib import Path
import shutil
import signal
import sqlite3
import subprocess
import sys
import tempfile
import time
import unittest

ROOT=Path(__file__).resolve().parents[1]


class CrashRecovery(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home=Path(tmp.name)
        self.root=self.home/'Library'
        (self.root/'Books').mkdir(parents=True)
        self.book=self.root/'Books/book.pdf'
        self.book.write_bytes(b'%PDF-1.4 fixture')
        self.pdf=self.home/'pdf'
        for name in ('build/pdf.mjs','build/pdf.worker.mjs','web/pdf_viewer.css'):
            p=self.pdf/name
            p.parent.mkdir(parents=True,exist_ok=True)
            p.write_text('fixture')
        self.env={**os.environ,'HOME':str(self.home),'XDG_DATA_HOME':str(self.home/'data'),'XDG_STATE_HOME':str(self.home/'state'),'XDG_CONFIG_HOME':str(self.home/'config'),'XDG_CACHE_HOME':str(self.home/'cache')}
        self.app=self.home/'data/library'
        self.state=self.home/'state/library'
        self.cfg=self.home/'config/library/config.json'
        self.db=self.state/'library.sqlite3'
        self.launcher=self.home/'.local/bin/library'
        self.pending=self.state/'pending-transaction'
        self.cmd(ROOT/'deploy.py','--install','--library-root',self.root,'--pdfjs-dir',self.pdf)
        with sqlite3.connect(self.db) as c:
            ident=c.execute('SELECT id FROM items').fetchone()[0]
            c.execute('INSERT INTO progress VALUES(?,?,?)',(ident,'В процессе','{}'))
        self.prior=self.cfg.read_bytes()

    def cmd(self,*args,ok=True,env=None):
        r=subprocess.run([sys.executable,*map(str,args)],env=env or self.env,capture_output=True,text=True,timeout=60)
        if ok:self.assertEqual(r.returncode,0,r.stdout+r.stderr)
        else:self.assertNotEqual(r.returncode,0,r.stdout+r.stderr)
        return r

    def cli(self,*args,**kw):
        return self.cmd(self.launcher,*args,**kw)

    def inject(self,code,*args,source=False):
        env={**self.env,'PYTHONPATH':str(ROOT/'app' if source else self.app)}
        r=self.cmd('-c',code,*args,ok=False,env=env)
        self.assertEqual(r.returncode,-signal.SIGKILL,r.stdout+r.stderr)

    def assert_prior(self):
        self.assertFalse(self.pending.exists())
        self.assertEqual(self.cfg.read_bytes(),self.prior)
        self.assertEqual(self.book.read_bytes(),b'%PDF-1.4 fixture')
        with sqlite3.connect(self.db) as c:
            self.assertEqual(c.execute('SELECT status FROM progress').fetchall(),[('В процессе',)])
            self.assertEqual(c.execute('PRAGMA integrity_check').fetchall(),[('ok',)])

    def test_interrupted_restore_and_recovery(self):
        new=self.home/'Other'
        (new/'Books').mkdir(parents=True)
        (new/'Courses').mkdir()
        shutil.copyfile(self.book,new/'Books/book.pdf')
        code="""import os,signal,sys,lifecycle,recovery
app,state,cfg,launcher=lifecycle.locations()
original=recovery.atomic
def crash(p,data,mode=0o600):
    if p==cfg:
        os.kill(os.getpid(),signal.SIGKILL)
    return original(p,data,mode)
recovery.atomic=crash
lifecycle.replace_data(app,state,cfg,new_root=sys.argv[1])
"""
        self.inject(code,new)
        self.assertTrue(self.pending.is_dir())
        self.cli('--serve-only',ok=False)
        self.cli('--backup',self.home/'unsafe.zip',ok=False)
        self.cmd(self.app/'server.py','refresh',ok=False)
        self.cmd(self.app/'server.py','serve',ok=False)
        self.cmd(ROOT/'deploy.py',ok=False)
        # Interrupted recovery is replayable using the unchanged journal.
        self.inject("""import os,signal,recovery
orig=recovery.atomic
def crash(*a,**kw):
    orig(*a,**kw)
    os.kill(os.getpid(),signal.SIGKILL)
recovery.atomic=crash
recovery.recover()
""")
        self.assertTrue(self.pending.is_dir())
        self.cli('--recover',ok=False)
        self.cli('--recover','--yes')
        self.assert_prior()

    def candidate(self):
        candidate=self.home/'candidate'
        candidate.mkdir()
        shutil.copytree(ROOT/'app',candidate/'app',ignore=shutil.ignore_patterns('__pycache__'))
        for name in ('deploy.py','launcher.py','VERSION','baseline-4.3.1.json','baseline-4.3.2-blobs.json'):
            shutil.copyfile(ROOT/name,candidate/name)
        modified=candidate/'app/core.js'
        modified.write_bytes(modified.read_bytes()+b'\n/* changed candidate */\n')
        return candidate

    def test_interrupted_update_and_corrupt_journal(self):
        candidate=self.candidate()
        receipt=self.state/'git-deployment.json'
        before=json.loads(receipt.read_text())
        before['repository']='/old/bundle'
        receipt.write_text(json.dumps(before))
        old=receipt.read_bytes()
        original=(self.app/'core.js').read_bytes()
        self.inject("""import os,signal,sys,runpy,recovery
from pathlib import Path
app,state,cfg,launcher=recovery.locations()
orig=recovery.atomic
def crash(p,data,mode=0o600):
    orig(p,data,mode)
    if p==app/'core.js':
        os.kill(os.getpid(),signal.SIGKILL)
recovery.atomic=crash
sys.argv=[sys.argv[1]]
runpy.run_path(sys.argv[0],run_name='__main__')
""",candidate/'deploy.py',source=True)
        self.assertTrue(self.pending.is_dir())
        self.assertNotEqual((self.app/'core.js').read_bytes(),original)
        helper=self.pending/'recover.py'
        original_helper=helper.read_bytes()
        helper.write_bytes(original_helper+b'\nraise SystemExit("corrupt")\n')
        refused=self.cli('--recover','--yes',ok=False)
        self.assertIn('checksum mismatch',refused.stderr)
        helper.write_bytes(original_helper)
        saved=self.pending/'config'
        data=saved.read_bytes()
        saved.write_bytes(data+b'corrupt')
        self.cli('--recover','--yes',ok=False)
        self.assertTrue(self.pending.is_dir())
        self.assertEqual(receipt.read_bytes(),old)
        saved.write_bytes(data)
        self.cmd(ROOT/'app/recovery.py','--recover','--yes')
        self.assertEqual(receipt.read_bytes(),old)
        self.assertEqual((self.app/'core.js').read_bytes(),original)
        self.assert_prior()
        self.cmd(ROOT/'deploy.py')

    def test_update_crash_after_receipt(self):
        candidate=self.candidate()
        receipt=self.state/'git-deployment.json'
        original=receipt.read_bytes()
        original_code=(self.app/'core.js').read_bytes()
        self.inject("""import os,signal,sys,runpy,recovery
app,state,cfg,launcher=recovery.locations()
orig=recovery.atomic
def crash(p,data,mode=0o600):
    orig(p,data,mode)
    if p==state/'git-deployment.json':
        os.kill(os.getpid(),signal.SIGKILL)
recovery.atomic=crash
sys.argv=[sys.argv[1]]
runpy.run_path(sys.argv[0],run_name='__main__')
""",candidate/'deploy.py',source=True)
        self.assertTrue(self.pending.is_dir())
        self.assertNotEqual(receipt.read_bytes(),original)
        self.assertNotEqual((self.app/'core.js').read_bytes(),original_code)
        self.cli('--recover','--yes')
        self.assertEqual(receipt.read_bytes(),original)
        self.assertEqual((self.app/'core.js').read_bytes(),original_code)
        self.assert_prior()

    def test_restore_crash_after_config(self):
        new=self.home/'Other'
        (new/'Books').mkdir(parents=True)
        (new/'Courses').mkdir()
        shutil.copyfile(self.book,new/'Books/book.pdf')
        self.inject("""import os,signal,sys,lifecycle,recovery
app,state,cfg,launcher=lifecycle.locations()
orig=recovery.atomic
def crash(p,data,mode=0o600):
    orig(p,data,mode)
    if p==cfg:
        os.kill(os.getpid(),signal.SIGKILL)
recovery.atomic=crash
lifecycle.replace_data(app,state,cfg,new_root=sys.argv[1])
""",new)
        self.assertEqual(json.loads(self.cfg.read_text())['base'],str(new))
        self.assertTrue(self.pending.is_dir())
        self.cli('--recover','--yes')
        self.assert_prior()

    def test_rollback_rejects_unsafe_sidecars_before_writing_config(self):
        new=self.home/'Other'
        (new/'Books').mkdir(parents=True)
        (new/'Courses').mkdir()
        shutil.copyfile(self.book,new/'Books/book.pdf')
        self.inject("""import os,signal,sys,lifecycle,recovery
app,state,cfg,launcher=lifecycle.locations()
orig=recovery.atomic
def crash(p,data,mode=0o600):
    orig(p,data,mode)
    if p==cfg:
        os.kill(os.getpid(),signal.SIGKILL)
recovery.atomic=crash
lifecycle.replace_data(app,state,cfg,new_root=sys.argv[1])
""",new)
        changed=self.cfg.read_bytes()
        self.assertNotEqual(changed,self.prior)
        # Work only in disposable fixture state, never the owner's files.
        sidecar=Path(str(self.db)+'-journal')
        self.assertFalse(sidecar.exists())
        sentinel=self.home/'sentinel'
        sentinel.write_bytes(b'leave untouched')
        sidecar.symlink_to(sentinel)
        try:
            self.cli('--recover','--yes',ok=False)
            self.assertEqual(self.cfg.read_bytes(),changed)
            self.assertTrue(self.pending.is_dir())
            self.assertEqual(sentinel.read_bytes(),b'leave untouched')
        finally:sidecar.unlink()
        self.cli('--recover','--yes')
        self.assert_prior()

    def test_retirement_and_reactivation_recover_every_rename(self):
        self.cli('--desktop')
        shortcut=self.home/'data/applications/libra-local.desktop'
        original=shortcut.read_bytes()
        marker=self.state.parent/'.libra-moves-pending.json'
        retired=self.app.with_name(self.app.name+'.libra-retired')
        retired_launcher=self.launcher.with_name(self.launcher.name+'.libra-retired')
        code="""import os,signal,sys,lifecycle
from pathlib import Path
original=Path.rename
count=0
def crash(a,b):
    global count
    result=original(a,b)
    if a.name.endswith('.libra-retired') or b.name.endswith('.libra-retired'):
        count+=1
        if count==int(sys.argv[1]):os.kill(os.getpid(),signal.SIGKILL)
    return result
Path.rename=crash
lifecycle.retire(*lifecycle.locations(),restore=sys.argv[2]=='yes')
"""
        for boundary in range(1,4):
            for restore in (False,True):
                with self.subTest(boundary=boundary,restore=restore):
                    self.inject(code,boundary,'yes' if restore else 'no',source=True)
                    self.assertTrue(marker.is_file())
                    if self.launcher.exists():self.cli('--serve-only',ok=False)
                    if boundary==1 and not restore:
                        # Both names occupied: recovery must not move any remaining member.
                        retired_launcher.write_bytes(b'collision')
                        try:
                            self.cmd(ROOT/'app/recovery.py','--recover','--yes',ok=False)
                            self.assertTrue(self.launcher.exists())
                            self.assertEqual(retired_launcher.read_bytes(),b'collision')
                            self.assertEqual(shortcut.read_bytes(),original)
                            self.assertTrue(marker.is_file())
                        finally:retired_launcher.unlink()
                    self.cmd(ROOT/'app/recovery.py','--recover','--yes')
                    self.assertFalse(marker.exists())
                    self.assertEqual(self.app.exists(),restore)
                    self.assertEqual(self.launcher.exists(),restore)
                    self.assertEqual(retired.exists(),not restore)
                    self.assertEqual(shortcut.exists(),restore)
                    if restore:self.assertEqual(shortcut.read_bytes(),original)
                    self.assert_prior()

    def test_rollback_bound_to_original_installation_and_legacy_refused(self):
        # A real rollback journal, with two disposable installations.
        (self.app/'ui.css').unlink() # simulate a file absent from the older installation
        self.inject("""import os,signal,recovery
app,state,cfg,launcher=recovery.locations()
recovery.begin(app,state,cfg,launcher,'update')
os.kill(os.getpid(),signal.SIGKILL)
""",source=True)
        other=self.home/'other-home'
        foreign_app=other/'data/library'
        foreign_config=other/'config/library/config.json'
        foreign_launcher=other/'.local/bin/library'
        shutil.copytree(self.app,foreign_app)
        foreign_config.parent.mkdir(parents=True)
        foreign_config.write_text(json.dumps({'base':str(self.root),'port':19371,'instance':'other-installation'}))
        foreign_launcher.parent.mkdir(parents=True)
        foreign_launcher.write_bytes(b'other launcher')
        # An absent-at-origin file must not be deleted in the other installation.
        (foreign_app/'ui.css').write_bytes(b'other optional file')
        protected=[foreign_config,foreign_launcher,foreign_app/'core.js',foreign_app/'server.py',foreign_app/'ui.css']
        protected[2].write_bytes(b'other core')
        before={p:p.read_bytes() for p in protected}
        env={**self.env,'HOME':str(other),'XDG_DATA_HOME':str(other/'data'),'XDG_CONFIG_HOME':str(other/'config')}
        journal_before=(self.pending/'manifest.json').read_bytes()
        for helper in (ROOT/'app/recovery.py',self.pending/'recover.py',self.launcher):
            with self.subTest(helper=helper.name):
                result=self.cmd(helper,'--recover','--yes',ok=False,env=env)
                self.assertIn('different installation locations',result.stderr)
                self.assertEqual(before,{p:p.read_bytes() for p in protected})
                self.assertEqual((self.pending/'manifest.json').read_bytes(),journal_before)
        manifest=self.pending/'manifest.json'
        old=json.loads(journal_before)
        old['format']=1;old.pop('location_digest')
        manifest.write_text(json.dumps(old))
        try:
            self.cmd(ROOT/'app/recovery.py','--recover','--yes',ok=False)
            self.cli('--recover','--yes',ok=False)
            self.assertTrue(self.pending.exists())
            self.assertEqual(self.cfg.read_bytes(),self.prior)
        finally:manifest.write_bytes(journal_before)
        self.cli('--recover','--yes')
        self.assert_prior()

    def test_archived_shortcut_must_match_known_managed_entry(self):
        self.cli('--desktop')
        shortcut=self.home/'data/applications/libra-local.desktop'
        original=shortcut.read_bytes()
        self.cli('--uninstall','--yes')
        retired=self.app.with_name(self.app.name+'.libra-retired')
        archived=shortcut.with_name(shortcut.name+'.libra-retired')
        archived.write_bytes(b'[Desktop Entry]\nType=Application\nName=Not Libra\nExec=/bin/false\n')
        marker=self.state.parent/'.libra-moves-pending.json'
        self.cmd(retired/'lifecycle.py','--reactivate','--yes',ok=False)
        self.assertTrue(retired.is_dir());self.assertFalse(self.app.exists())
        self.assertFalse(self.launcher.exists());self.assertFalse(shortcut.exists())
        self.assertFalse(marker.exists())
        self.assertIn(b'Not Libra',archived.read_bytes())
        archived.write_bytes(original)
        self.cmd(retired/'lifecycle.py','--reactivate','--yes')
        self.assertEqual(shortcut.read_bytes(),original)
        self.assert_prior()

    def test_desktop_publication_interrupted_before_and_after_link(self):
        shortcut=self.home/'data/applications/libra-local.desktop'
        code="""import os,sys,signal,lifecycle
original=os.link
def crash(a,b,*args,**kwargs):
    if str(b).endswith('/libra-local.desktop'):
        if sys.argv[1]=='after':original(a,b,*args,**kwargs)
        os.kill(os.getpid(),signal.SIGKILL)
    return original(a,b,*args,**kwargs)
os.link=crash
lifecycle.desktop(lifecycle.locations()[3])
"""
        self.inject(code,'before')
        self.assertFalse(shortcut.exists())
        self.cli('--desktop')
        expected=shortcut.read_bytes()
        shortcut.unlink()
        self.inject(code,'after')
        self.assertEqual(shortcut.read_bytes(),expected)
        self.cli('--desktop')
        self.assertEqual(shortcut.read_bytes(),expected)

    def test_direct_refresh_serializes_with_launch_lock(self):
        with (self.state/'launch.lock').open('a') as lock:
            fcntl.flock(lock,fcntl.LOCK_EX)
            result=self.cmd(self.app/'server.py','refresh',ok=False)
            self.assertIn('maintenance active',result.stderr)
        self.cmd(self.app/'server.py','refresh')

    def test_database_client_fences_maintenance(self):
        with (self.state/'data.lock').open('a') as lock:
            fcntl.flock(lock,fcntl.LOCK_SH)
            self.cli('--relocate',self.root,ok=False)
        self.assert_prior()

    def test_pidfd_identity_rejection(self):
        self.cmd('-c',"""import recovery,os,signal
from pathlib import Path
from unittest.mock import patch
with patch.object(recovery,'owned_pid',return_value=False),patch.object(signal,'pidfd_send_signal') as send:
    try:recovery.terminate_server(Path('/none'),os.getpid())
    except ValueError:pass
    else:raise AssertionError('unrelated process accepted')
    send.assert_not_called()
""",env={**self.env,'PYTHONPATH':str(self.app)})


if __name__=='__main__':
    unittest.main()
