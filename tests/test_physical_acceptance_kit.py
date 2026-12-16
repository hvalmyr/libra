import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'tools'))
import prepare_physical_acceptance as kit

class PhysicalKitTests(unittest.TestCase):
    def test_bad_zip_rejected_before_output(self):
        with tempfile.TemporaryDirectory() as name:
            root=Path(name)
            fake=root/'unverified.zip';fake.write_bytes(b'not an official ZIP')
            output=root/'output'
            commit='a'*40
            with patch.object(kit,'git',side_effect=[commit,'']),patch.object(kit.zipfile,'ZipFile',side_effect=AssertionError('unverified extraction')),patch.object(kit,'prepare',side_effect=AssertionError('unverified build')):
                with self.assertRaisesRegex(ValueError,'checksum mismatch'):
                    kit.prepare_kit(commit,fake,output)
            self.assertFalse(output.exists())

    def test_existing_and_repo_output_refused(self):
        with tempfile.TemporaryDirectory() as name:
            root=Path(name)
            existing=root/'existing';existing.mkdir()
            marker=existing/'marker';marker.write_text('preserve')
            with patch.object(kit,'git',return_value='') as git:
                git.side_effect=['a'*40,'']
                with self.assertRaisesRegex(ValueError,'already exists'):
                    kit.prepare_kit('a'*40,root/'missing.zip',existing)
                git.side_effect=['a'*40,'']
                with self.assertRaisesRegex(ValueError,'outside the repository'):
                    kit.prepare_kit('a'*40,root/'missing.zip',ROOT/'unsafe-output')
            self.assertEqual(marker.read_text(),'preserve')
            self.assertFalse((ROOT/'unsafe-output').exists())

    def test_wrong_commit_and_dirty_checkout_refused(self):
        with tempfile.TemporaryDirectory() as name:
            root=Path(name)
            with patch.object(kit,'git',return_value='b'*40):
                with self.assertRaisesRegex(ValueError,'exact checked-out commit'):
                    kit.prepare_kit('a'*40,root/'missing.zip',root/'out')
            with patch.object(kit,'git',side_effect=['a'*40,' M README.md']):
                with self.assertRaisesRegex(ValueError,'clean'):
                    kit.prepare_kit('a'*40,root/'missing.zip',root/'out')
            self.assertFalse((root/'out').exists())
