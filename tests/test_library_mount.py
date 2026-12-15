import os
from pathlib import Path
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
            raw=b'topology'
            stat=SimpleNamespace(st_dev=os.makedev(8,1))
            mounts={1:((8,1),Path('/'),Path('/')),2:((8,1),Path('/'),point)}
            with patch.object(recovery,'mountinfo_bytes',return_value=raw),patch.object(recovery,'parse_mountinfo',return_value=mounts):
                with patch.object(recovery,'mount_identity',return_value=(stat,2)):
                    self.assertEqual(recovery.library_mount(root),str(point))
                    self.assertEqual(recovery.library_mount(root,str(point)),str(point))
                with patch.object(recovery,'mount_identity',return_value=(stat,1)):
                    with self.assertRaisesRegex(ValueError,'not mounted'):
                        recovery.library_mount(root,str(point))
                    self.assertIsNone(recovery.library_mount(root,None))
                with self.assertRaisesRegex(ValueError,'Invalid library mount'):
                    recovery.library_mount(root,str(point/'other'))

    def test_legacy_unmounted_volume_refused(self):
        stat=SimpleNamespace(st_dev=os.makedev(8,1))
        with patch.object(recovery,'mountinfo_bytes',return_value=b'topology'),patch.object(recovery,'parse_mountinfo',return_value={1:((8,1),Path('/'),Path('/'))}),patch.object(recovery,'mount_identity',return_value=(stat,1)):
            with self.assertRaisesRegex(ValueError,'not mounted'):
                recovery.library_mount(Path('/mnt/libra-synthetic-unmounted-volume/library'))

    def test_topology_change_refused(self):
        with tempfile.TemporaryDirectory() as tmp:
            with patch.object(recovery,'mountinfo_bytes',side_effect=[b'first',b'second']),patch.object(recovery,'parse_mountinfo',return_value={}):
                with self.assertRaisesRegex(ValueError,'topology changed'):
                    recovery.library_mount(Path(tmp),None)
