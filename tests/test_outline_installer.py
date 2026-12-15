import importlib.util
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest

spec=importlib.util.spec_from_file_location("outline_installer",Path(__file__).resolve().parents[1]/"tools/install_outline_engines.py")
installer=importlib.util.module_from_spec(spec)
spec.loader.exec_module(installer)

@unittest.skipUnless(shutil.which("git"),"git required")
class OutlineInstallerTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root=Path(self.tmp.name)
        self.origin=self.root/"origin"
        subprocess.run(["git","init","-q",str(self.origin)],check=True)
        (self.origin/"example.txt").write_text("original")
        subprocess.run(["git","-C",str(self.origin),"add","."],check=True)
        subprocess.run(["git","-C",str(self.origin),"-c","user.name=Test","-c","user.email=test@example.invalid","commit","-qm","fixture"],check=True)
        self.sha=installer.git_output(self.origin,"rev-parse","HEAD")
        self.target=self.root/"clone"
    def prepare(self,recover=False):
        installer.prepare_source(self.target,str(self.origin),self.sha,recover)
    def test_normal_clone(self):
        self.prepare()
        self.assertEqual((self.target/"example.txt").read_text(),"original")
        self.assertEqual(installer.git_output(self.target,"status","--porcelain"),"")
    def test_recover_empty_clone(self):
        subprocess.run(["git","clone","-q","--no-checkout",str(self.origin),str(self.target)],check=True)
        with self.assertRaises(RuntimeError):self.prepare()
        self.prepare(True)
        self.assertEqual((self.target/"example.txt").read_text(),"original")
    def test_dirty_clone_not_overwritten(self):
        self.prepare()
        (self.target/"example.txt").write_text("changed")
        with self.assertRaises(RuntimeError):self.prepare(True)
        self.assertEqual((self.target/"example.txt").read_text(),"changed")
    def test_empty_index_with_untracked_file_not_overwritten(self):
        subprocess.run(["git","clone","-q","--no-checkout",str(self.origin),str(self.target)],check=True)
        (self.target/"personal.txt").write_text("keep")
        with self.assertRaises(RuntimeError):self.prepare(True)
        self.assertEqual((self.target/"personal.txt").read_text(),"keep")
