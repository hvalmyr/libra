import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

SCRIPT=Path(__file__).resolve().parents[1]/'tools/audit_history.py'

class HistoryAuditTests(unittest.TestCase):
    def test_same_blob_all_names_and_historical_rename(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)
            def git(*args):
                return subprocess.check_output(['git',*args],cwd=root,stderr=subprocess.DEVNULL)
            git('init','-q')
            git('config','user.name','Synthetic')
            git('config','user.email','synthetic@users.noreply.github.com')
            (root/'aaa.txt').write_text('identical synthetic content')
            git('add','.');git('commit','-qm','initial')
            (root/'Books').mkdir()
            (root/'Books'/'private\nname.pdf').write_bytes((root/'aaa.txt').read_bytes())
            (root/'config.json').write_bytes((root/'aaa.txt').read_bytes())
            git('add','.');git('commit','-qm','aliases')
            git('rm','-q','config.json','Books/private\nname.pdf');git('commit','-qm','remove')
            result=subprocess.run([sys.executable,str(SCRIPT),'--check'],cwd=root,capture_output=True,text=True)
            self.assertEqual(result.returncode,1,result.stderr)
            report=json.loads(result.stdout)
            self.assertEqual(report['sensitive_path_candidates'],1)
            self.assertEqual(report['sensitive_path_occurrences'],2)
            self.assertNotIn('name.pdf',result.stdout)
            self.assertNotIn('identical synthetic content',result.stdout)

    def test_clean_history_passes(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)
            subprocess.run(['git','init','-q'],cwd=root,check=True)
            subprocess.run(['git','-c','user.name=Synthetic','-c','user.email=synthetic@users.noreply.github.com','commit','--allow-empty','-qm','clean'],cwd=root,check=True)
            result=subprocess.run([sys.executable,str(SCRIPT),'--check'],cwd=root,capture_output=True,text=True)
            self.assertEqual(result.returncode,0,result.stderr)
            self.assertEqual(json.loads(result.stdout)['sensitive_path_candidates'],0)
