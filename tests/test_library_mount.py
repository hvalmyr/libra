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


    def test_nsfs_root_grammar_and_mountpoint_validation(self):
        ordinary=b'1 0 8:1 / / rw - ext4 /dev/fixture rw\n'
        def ns(root=b'net:[4026532936]',point=b'/run/docker/netns/test',kind=b'nsfs'):
            return b'2 1 0:4 '+root+b' '+point+b' rw - '+kind+b' nsfs rw\n'
        for root in (b'net:[4026532936]',b'mnt:[123]',b'pid:[7]',b'time:[8]',b'/net:[42]',b'/'):
            parsed=recovery.parse_mountinfo(ordinary+ns(root))
            self.assertEqual(len(parsed),2)
            self.assertEqual(parsed[1][1],Path('/'))
            self.assertIsInstance(parsed[2][1],recovery.NamespaceRoot)
            self.assertEqual(parsed[2][1].value,os.fsdecode(root))
            self.assertEqual(parsed[2][2],Path('/run/docker/netns/test'))
        for invalid in (
            ns(kind=b'ext4'),ns(b'net:[x]'),ns(b'net:[1]/child'),
            ns(b'unknown:[1]'),ns(b'../net:[1]'),ns(b'/x/../y'),
            ns(b'net:[1]',b'net:[2]'),ns(b'net:[1]',b'/run/../tmp'),
            ns(b'net:[1]',b'/run/bad\\777'),ns()+ns(),
        ):
            with self.subTest(invalid=invalid):
                with self.assertRaises(ValueError):recovery.parse_mountinfo(ordinary+invalid)
        parsed=recovery.parse_mountinfo(ordinary+ns(point=b'/run/with\\040space'))
        self.assertEqual(parsed[2][2],Path('/run/with space'))

    def test_nsfs_unrelated_positive_and_intersection_negative(self):
        with tempfile.TemporaryDirectory() as tmp:
            t=Path(tmp);a=t/'app';b=t/'state';a.mkdir();b.mkdir()
            ns=a/'namespace';ns.touch()
            ordinary=b'1 0 8:1 / / rw - ext4 /dev/fixture rw\n'
            def line(point):
                return b'2 1 0:4 net:[123] '+os.fsencode(point)+b' rw - nsfs nsfs rw\n'
            def identity(p):
                return SimpleNamespace(st_dev=os.makedev(8,1),st_ino=p.stat().st_ino),1
            with patch.object(recovery,'mount_identity',side_effect=identity):
                with patch.object(recovery,'mountinfo_bytes',return_value=ordinary+line(Path('/run/docker/netns/test'))):
                    recovery.require_disjoint((a,b),moving=True)
                    recovery.require_disjoint((a,b))
                    self.assertIsNone(recovery.library_mount(a,None))
                    with self.assertRaisesRegex(ValueError,'Overlapping'):
                        recovery.require_disjoint((a,a/'new'))
                # Covered entries are still retained and refuse even if
                # descriptor evidence reports only the ordinary filesystem.
                with patch.object(recovery,'mountinfo_bytes',return_value=ordinary+line(ns)):
                    for moving in (False,True):
                        for target in (a,ns,ns/'missing'):
                            with self.assertRaisesRegex(ValueError,'Non-spatial'):
                                recovery.require_disjoint((target,b),moving=moving)
                    with self.assertRaisesRegex(ValueError,'Non-spatial'):
                        recovery.library_mount(a,None)
                    recovery.require_disjoint((b,t/'safe'),moving=True)
                with patch.object(recovery,'mountinfo_bytes',side_effect=[ordinary+line(Path('/run/docker/netns/test')),ordinary]):
                    with self.assertRaisesRegex(ValueError,'topology changed'):
                        recovery.library_mount(a,None)

    def test_nsfs_descriptor_cannot_supply_spatial_coordinate(self):
        with tempfile.TemporaryDirectory() as tmp:
            t=Path(tmp);a=t/'app';b=t/'state';a.mkdir();b.mkdir()
            raw=b'1 0 8:1 / / rw - ext4 /dev/fixture rw\n2 1 0:4 net:[123] /unrelated/ns rw - nsfs nsfs rw\n'
            stat=SimpleNamespace(st_dev=os.makedev(0,4),st_ino=123)
            with patch.object(recovery,'mountinfo_bytes',return_value=raw),patch.object(recovery,'mount_identity',return_value=(stat,2)):
                with self.assertRaisesRegex(ValueError,'Non-spatial'):
                    recovery.require_disjoint((a,b))
                with self.assertRaisesRegex(ValueError,'Non-spatial'):
                    recovery.library_mount(a,None)

    def test_real_namespace_file_mounts(self):
        required=os.environ.get('LIBRA_REQUIRE_REAL_MOUNTS')=='1'
        def unavailable(message):
            if required:self.fail(message)
            self.skipTest(message)
        if not all(shutil.which(x) for x in ('unshare','mount','umount')):
            unavailable('Linux mount tools unavailable')
        prefix=['unshare']
        if os.geteuid()!=0:prefix+=['--user','--map-root-user']
        prefix+=['--mount','--propagation','private']
        probe=subprocess.run([*prefix,'true'],capture_output=True,text=True,timeout=10)
        if probe.returncode:unavailable('Private mount namespace unavailable: '+probe.stderr)
        code=r"""
import os, subprocess, sys, tempfile
from pathlib import Path
from unittest.mock import patch
sys.path.insert(0,sys.argv[1])
import recovery, lifecycle, server
def run(*a):subprocess.run(a,check=True)
def refuse(fn,phrase):
    try:fn()
    except ValueError as exc:assert phrase in str(exc),str(exc)
    else:raise AssertionError('unsafe nsfs mount accepted')
with tempfile.TemporaryDirectory() as tmp:
    t=Path(tmp);app=t/'app';state=t/'state';library=t/'library';outside=t/'outside'
    for p in (app,state,library/'Books',library/'Courses',outside):p.mkdir(parents=True)
    source=Path('/proc')/str(os.getpid())/'ns/net'
    mounted=[]
    def bind(target):
        target.touch()
        run('mount','--bind',str(source),str(target));mounted.append(target)
        records=recovery.parse_mountinfo(recovery.mountinfo_bytes())
        st,mid=recovery.mount_identity(target)
        device,root,point=records[mid]
        assert isinstance(root,recovery.NamespaceRoot),(root,point)
        assert point==target and device==(os.major(st.st_dev),os.minor(st.st_dev))
        print('Actual nsfs root:',root.value,flush=True)
        return mid
    try:
        # Docker-like unrelated file mount: normal preflight remains usable.
        bind(outside/'netns')
        recovery.require_disjoint((app,state,library),moving=True)
        recovery.library_mount(library)
        with patch.object(lifecycle,'locations',return_value=(app,state,t/'config/config.json',t/'bin/library')):
            assert lifecycle.root_path(library)==library
        # A namespace mount inside a protected installation directory must
        # refuse before taking any mutation lock or publishing a journal.
        ns_id=bind(app/'netns')
        for moving in (False,True):
            refuse(lambda:recovery.require_disjoint((app,state),moving=moving),'Non-spatial')
        with patch.object(lifecycle,'locations',return_value=(app,state,t/'config/config.json',t/'bin/library')),patch.object(recovery,'move_lock',side_effect=AssertionError('reached mutation')):
            refuse(lambda:lifecycle.install(Path(sys.argv[1]).parent,recovery.APP_NAMES,library,t/'pdfjs'),'Non-spatial')
        assert not recovery.move_marker(state).exists()
        assert not (state.parent/'.libra-moves.lock').exists()
        assert not list(t.glob('.libra-stage-*'))
        # Cover the entire app directory with an ordinary bind mount. The
        # old nsfs entry must remain in mountinfo even though a descriptor
        # for the same pathname now resolves to an ordinary file.
        cover=outside/'cover';cover.mkdir();(cover/'netns').touch()
        run('mount','--bind',str(cover),str(app));mounted.append(app)
        records=recovery.parse_mountinfo(recovery.mountinfo_bytes())
        assert ns_id in records and records[ns_id][2]==app/'netns'
        assert isinstance(records[ns_id][1],recovery.NamespaceRoot)
        st,visible_id=recovery.mount_identity(app/'netns')
        assert visible_id!=ns_id
        device,visible_root,point=records[visible_id]
        assert not isinstance(visible_root,recovery.NamespaceRoot)
        assert point==app and device==(os.major(st.st_dev),os.minor(st.st_dev))
        for moving in (False,True):
            refuse(lambda:recovery.require_disjoint((app,state),moving=moving),'Non-spatial')
        refuse(lambda:recovery.library_mount(app),'Non-spatial')
        with patch.object(lifecycle,'locations',return_value=(app,state,t/'config/config.json',t/'bin/library')),patch.object(recovery,'move_lock',side_effect=AssertionError('reached mutation')):
            refuse(lambda:lifecycle.install(Path(sys.argv[1]).parent,recovery.APP_NAMES,library,t/'pdfjs'),'Non-spatial')
        assert not recovery.move_marker(state).exists()
        assert not (state.parent/'.libra-moves.lock').exists()
        run('umount',str(app));mounted.remove(app)
        # A namespace file under Books must not pass library access.
        bind(library/'Books'/'netns')
        with patch.object(server,'config',return_value={'base':str(library)}):
            refuse(server.base,'Non-spatial')
        refuse(lambda:recovery.library_mount(library),'Non-spatial')
        recovery.require_disjoint((state,t/'other'),moving=True)
    finally:
        for target in reversed(mounted):run('umount',str(target))
"""
        r=subprocess.run([*prefix,sys.executable,'-c',code,str(Path(recovery.__file__).parent)],capture_output=True,text=True,timeout=60)
        # Unlike a synthetic fixture, this exercises actual nsfs descriptors.
        if r.returncode and not required and ('permission denied' in r.stderr.lower() or 'operation not permitted' in r.stderr.lower()):
            unavailable(r.stderr)
        self.assertEqual(r.returncode,0,r.stdout+r.stderr)
        self.assertIn('Actual nsfs root:',r.stdout)
        print(r.stdout.strip())
