import os
from pathlib import Path
import shutil
import subprocess
from types import SimpleNamespace
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'app'))
import recovery

class LibraryMountTests(unittest.TestCase):
    def test_explicit_mount_missing_or_present(self):
        with tempfile.TemporaryDirectory() as tmp:
            point=Path(tmp)/'volume';root=point/'library';root.mkdir(parents=True)
            stat=SimpleNamespace(st_dev=os.makedev(8,1))
            mounts={1:((8,1),Path('/'),Path('/')),2:((8,1),Path('/'),point)}
            def identity(p):return stat,2 if p.is_relative_to(point) else 1
            with patch.object(recovery,'mountinfo_bytes',return_value=b'topology'),patch.object(recovery,'parse_mountinfo',return_value=mounts),patch.object(recovery,'mount_identity',side_effect=identity):
                self.assertEqual(recovery.library_mount(root),str(point))
                self.assertEqual(recovery.library_mount(root,str(point)),str(point))
                self.assertEqual(recovery.library_mount(root/'not-created',str(point)),str(point))
                with self.assertRaisesRegex(ValueError,'unexpected visible mount'):
                    recovery.library_mount(root,None)
                with self.assertRaisesRegex(ValueError,'Invalid library mount'):
                    recovery.library_mount(root,str(point/'other'))
            with patch.object(recovery,'mountinfo_bytes',return_value=b'topology'),patch.object(recovery,'parse_mountinfo',return_value={1:mounts[1]}),patch.object(recovery,'mount_identity',return_value=(stat,1)):
                with self.assertRaisesRegex(ValueError,'not mounted'):
                    recovery.library_mount(root,str(point))
                self.assertIsNone(recovery.library_mount(root,None))

    def test_legacy_unmounted_volume_refused_even_under_parent_mount(self):
        stat=SimpleNamespace(st_dev=os.makedev(8,1))
        root=Path('/mnt/libra-synthetic-unmounted-volume/library')
        for point in (Path('/'),Path('/mnt')):
            mounts={1:((8,1),Path('/'),point)}
            def identity(p):
                if p!=root:raise AssertionError(p)
                return stat,1
            with patch.object(recovery,'mountinfo_bytes',return_value=b'topology'),patch.object(recovery,'parse_mountinfo',return_value=mounts),patch.object(recovery,'mount_identity',side_effect=identity):
                with self.assertRaisesRegex(ValueError,'not mounted'):
                    recovery.library_mount(root)
                with self.assertRaisesRegex(ValueError,'not mounted'):
                    recovery.library_mount(root,None)
                if point==Path('/mnt'):
                    with self.assertRaisesRegex(ValueError,'not mounted'):
                        recovery.library_mount(root,str(point))

    def test_root_overmount_same_device_refused(self):
        with tempfile.TemporaryDirectory() as tmp:
            point=Path(tmp)/'volume';root=point/'library';root.mkdir(parents=True)
            stat=SimpleNamespace(st_dev=os.makedev(8,1))
            mounts={1:((8,1),Path('/'),Path('/')),2:((8,1),Path('/volume'),point),3:((8,1),Path('/foreign'),root)}
            def identity(p):return stat,3 if p.is_relative_to(root) else 2 if p.is_relative_to(point) else 1
            with patch.object(recovery,'mountinfo_bytes',return_value=b'topology'),patch.object(recovery,'parse_mountinfo',return_value=mounts),patch.object(recovery,'mount_identity',side_effect=identity):
                for setting in (str(point),None):
                    with self.assertRaisesRegex(ValueError,'unexpected visible mount'):
                        recovery.library_mount(root,setting)

    def test_topology_change_refused(self):
        with tempfile.TemporaryDirectory() as tmp:
            stat=SimpleNamespace(st_dev=os.makedev(8,1))
            with patch.object(recovery,'mountinfo_bytes',side_effect=[b'first',b'second']),patch.object(recovery,'parse_mountinfo',return_value={1:((8,1),Path('/'),Path('/'))}),patch.object(recovery,'mount_identity',return_value=(stat,1)):
                with self.assertRaisesRegex(ValueError,'topology changed'):
                    recovery.library_mount(Path(tmp),None)

    def test_missing_mount_evidence_refused(self):
        with tempfile.TemporaryDirectory() as tmp:
            with patch.object(recovery,'mount_identity',side_effect=ValueError('Cannot read descriptor mount ID')):
                with self.assertRaisesRegex(ValueError,'descriptor mount ID'):
                    recovery.library_mount(Path(tmp),None)

    def test_real_nested_bind_mounts(self):
        # Normal unprivileged runs may skip; CI additionally invokes this
        # exact test with sudo in a private namespace, and skipping is fatal.
        unshare=shutil.which('unshare')
        required=os.environ.get('LIBRA_REQUIRE_REAL_MOUNTS')=='1'
        def unavailable(message):
            if required:self.fail(message)
            self.skipTest(message)
        if not unshare or not shutil.which('mount') or not shutil.which('umount'):
            unavailable('Linux mount tools unavailable')
        prefix=[unshare]
        if os.geteuid()!=0:prefix+=['--user','--map-root-user']
        prefix+=['--mount','--propagation','private']
        probe=subprocess.run([*prefix,'true'],capture_output=True,text=True)
        if probe.returncode:unavailable('Private mount namespace unavailable: '+probe.stderr)
        code=r"""
import json, os, subprocess, sys, tempfile
from pathlib import Path
sys.path.insert(0,sys.argv[1])
import recovery, server
from unittest.mock import patch
def run(*a):subprocess.run(a,check=True)
def refuse(fn):
    try:fn()
    except ValueError:return
    raise AssertionError('unsafe mount accepted')
with tempfile.TemporaryDirectory() as tmp:
    t=Path(tmp)
    parent=t/'parent';volume=t/'volume';foreign=t/'foreign'
    for p in (parent/'volume'/'library',volume/'library',foreign):p.mkdir(parents=True)
    (parent/'volume'/'library'/'wrong.txt').write_text('fallback')
    (volume/'library'/'right.txt').write_text('correct')
    (foreign/'wrong.txt').write_text('overmount')
    mounted=[]
    def bind(src,dst):
        run('mount','--bind',str(src),str(dst));mounted.append(dst)
    def unmount(dst):
        run('umount',str(dst));mounted.remove(dst)
    try:
        # /mnt is private to this namespace; no host mounts are modified.
        bind(parent,Path('/mnt'))
        point=Path('/mnt/volume');root=point/'library'
        bind(volume,point)
        assert recovery.library_mount(root)==str(point)
        assert recovery.library_mount(root,str(point))==str(point)
        assert recovery.library_mount(root/'new',str(point))==str(point)
        with patch.object(server,'config',return_value={'base':str(root),'library_mount':str(point)}):
            assert (server.base()/'right.txt').is_file()
            bind(foreign,root)
            refuse(server.base)
            refuse(lambda:recovery.library_mount(root))
            refuse(lambda:recovery.library_mount(root,None))
            unmount(root)
            assert server.base()==root
        unmount(point)
        # Parent still mounted, with a plausible fallback directory.
        assert (root/'wrong.txt').is_file()
        for setting in ({},{'library_mount':str(point)},{'library_mount':'/mnt'},{'library_mount':None}):
            with patch.object(server,'config',return_value={'base':str(root),**setting}):
                refuse(server.base)
        bind(volume,point)
        assert recovery.library_mount(root)==str(point)
        assert (root/'right.txt').is_file()
    finally:
        for dst in reversed(mounted):run('umount',str(dst))
"""
        r=subprocess.run([*prefix,sys.executable,'-c',code,str(Path(recovery.__file__).parent)],capture_output=True,text=True,timeout=60)
        self.assertEqual(r.returncode,0,r.stdout+r.stderr)
