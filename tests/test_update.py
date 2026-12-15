import importlib.util
import json
import pathlib
import subprocess
import tempfile
import unittest
from unittest.mock import patch

ROOT=pathlib.Path(__file__).resolve().parents[1]
spec=importlib.util.spec_from_file_location("launcher",ROOT/"launcher.py")
launcher=importlib.util.module_from_spec(spec)
spec.loader.exec_module(launcher)

class Update(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root=pathlib.Path(self.temp.name)
        self.repo=self.root/"repo";self.repo.mkdir()
        (self.repo/".git").mkdir()
        self.state=self.root/"state";self.state.mkdir()
        (self.state/"git-deployment.json").write_text(json.dumps({"repository":str(self.repo)}))
        self.branch="main";self.origin="git@github.com:hvalmyr/libra.git"
        self.dirty="";self.head="a"*40;self.target="b"*40
        self.calls=[]
    def output(self,args,**kw):
        cmd=args[3:]
        if cmd[0]=="symbolic-ref":return self.branch
        if cmd[0]=="remote":return self.origin
        if cmd[0]=="status":return self.dirty
        if cmd[0]=="rev-parse":return self.head if cmd[1]=="HEAD" else self.target
        raise AssertionError(args)
    def fake_run(self,args,**kw):
        self.calls.append(args)
        if args[0]=="git" and args[3]=="merge":self.head=self.target
    def invoke(self):
        with patch.object(launcher.subprocess,"check_output",side_effect=self.output),patch.object(launcher.subprocess,"run",side_effect=self.fake_run):
            launcher.update(self.state)
    def test_update(self):
        self.invoke()
        self.assertEqual([x[3] for x in self.calls[:-1]],["fetch","merge-base","merge"])
        self.assertEqual(self.calls[-1][1],str(self.repo/"deploy.py"))
    def test_dirty(self):
        self.dirty="?? local.txt"
        with self.assertRaises(SystemExit):self.invoke()
        self.assertFalse(self.calls)
    def test_wrong_branch(self):
        self.branch="work"
        with self.assertRaises(SystemExit):self.invoke()
        self.assertFalse(self.calls)
    def test_wrong_origin(self):
        self.origin="https://example.com/other.git"
        with self.assertRaises(SystemExit):self.invoke()
        self.assertFalse(self.calls)
    def test_fetch_failure(self):
        def fail(args,**kw):
            self.calls.append(args)
            raise subprocess.CalledProcessError(1,args)
        with patch.object(launcher.subprocess,"check_output",side_effect=self.output),patch.object(launcher.subprocess,"run",side_effect=fail):
            with self.assertRaises(subprocess.CalledProcessError):launcher.update(self.state)
        self.assertEqual(len(self.calls),1)
    def test_diverged(self):
        def fail(args,**kw):
            self.calls.append(args)
            if args[3]=="merge-base":raise subprocess.CalledProcessError(1,args)
        with patch.object(launcher.subprocess,"check_output",side_effect=self.output),patch.object(launcher.subprocess,"run",side_effect=fail):
            with self.assertRaises(subprocess.CalledProcessError):launcher.update(self.state)
        self.assertEqual([x[3] for x in self.calls],["fetch","merge-base"])
