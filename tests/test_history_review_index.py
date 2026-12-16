import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

TOOL=Path(__file__).resolve().parents[1]/'tools/audit_history.py'

class HistoryReviewIndex(unittest.TestCase):
    def test_private_index_and_no_values(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);repo=root/'repo';repo.mkdir()
            env={**os.environ,'GIT_AUTHOR_NAME':'Fixture','GIT_COMMITTER_NAME':'Fixture',
                 'GIT_AUTHOR_EMAIL':'fixture@example.invalid','GIT_COMMITTER_EMAIL':'fixture@example.invalid'}
            def git(*args):
                return subprocess.check_output(['git','-C',str(repo),*args],env=env,text=True).strip()
            git('init','-q')
            private_path='/'+'home/'+'fixture-person/'+'book'
            (repo/'example.txt').write_text(private_path)
            git('add','example.txt');git('commit','-qm','fixture')
            index=root/'review.json'
            def scan(path):
                return subprocess.run([sys.executable,str(TOOL),'--review-index',str(path)],cwd=repo,capture_output=True,text=True)
            result=scan(index)
            self.assertEqual(result.returncode,0,result.stderr)
            raw=index.read_text()
            self.assertNotIn(private_path,raw)
            self.assertNotIn('fixture@example.invalid',raw)
            self.assertEqual(index.stat().st_mode & 0o777,0o600)
            report=json.loads(raw)
            self.assertEqual(report['head'],git('rev-parse','HEAD'))
            categories={c for item in report['candidates'] for c in item['categories']}
            self.assertTrue({'personal_path_candidate','author_email_other','committer_email_other'}<=categories)
            self.assertNotEqual(scan(index).returncode,0)
            self.assertEqual(index.read_text(),raw)
            self.assertNotEqual(scan(repo/'review.json').returncode,0)
            self.assertFalse((repo/'review.json').exists())
