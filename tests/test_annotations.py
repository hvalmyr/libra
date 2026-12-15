import os
import pathlib
import subprocess
import sys
import tempfile
import unittest

ROOT=pathlib.Path(__file__).resolve().parents[1]
class Annotations(unittest.TestCase):
    def test_isolation_validation_and_persistence(self):
        with tempfile.TemporaryDirectory() as tmp:
            env={**os.environ,'XDG_STATE_HOME':tmp,'PYTHONPATH':str(ROOT/'app')}
            code="""import server
from pathlib import Path
from unittest.mock import patch
def fake(rel,ebook=False):return Path(rel),None
with patch.object(server,'reader_file',side_effect=fake):
    base=dict(path='Books/a.pdf',action='put',id='12345678-1234-1234-1234-123456789abc',unit=1,start=10,end=14,quote='a😀b',kind='quote',color='yellow',note='')
    result=server.annotation_change(base)['annotations']
    assert len(result)==1 and result[0]['quote']=='a😀b'
    assert server.annotation_state('Books/a.pdf')['annotations']==result
    assert server.annotation_state('Books/b.pdf')['annotations']==[]
    new=server.annotation_change({**base,'kind':'note','note':'comment','color':'mint'})['annotations'][0]
    assert new['note']=='comment' and new['color']=='mint' and new['created']==result[0]['created']
    for changes in ({'start':11},{'quote':'abcd'},{'color':'pink'},{'unit':0},{'kind':'quote','note':'bad'},{'note':'x'*10001},{'start':True}):
        try:server.annotation_change({**base,**changes})
        except ValueError:pass
        else:raise AssertionError(changes)
    other={**base,'path':'Books/a.fb2','unit':0}
    assert len(server.annotation_change(other)['annotations'])==1
    assert server.annotation_change({**base,'action':'remove'})['annotations']==[]
    assert len(server.annotation_state('Books/a.fb2')['annotations'])==1
"""
            subprocess.run([sys.executable,'-c',code],env=env,check=True)
