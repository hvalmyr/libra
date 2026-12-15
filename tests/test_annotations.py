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
    expected={k:new[k] for k in ('kind','color','note','updated')}
    edited=server.annotation_change(dict(path=base['path'],id=base['id'],action='edit',expected=expected,kind='note',color='blue',note='revised'))['annotations'][0]
    assert edited['note']=='revised' and edited['color']=='blue' and edited['created']==new['created'] and edited['updated']>new['updated']
    assert all(edited[k]==new[k] for k in ('unit','start','end','quote'))
    try:server.annotation_change(dict(path=base['path'],id=base['id'],action='edit',expected=expected,kind='note',color='mint',note='stale'))
    except ValueError:pass
    else:raise AssertionError('stale edit accepted')
    other={**base,'path':'Books/a.fb2','unit':0}
    assert len(server.annotation_change(other)['annotations'])==1
    try:server.annotation_change({**base,'action':'remove','expected':expected})
    except server.Conflict:pass
    else:raise AssertionError('stale deletion accepted')
    assert server.annotation_state(base['path'])['annotations']==[edited]
    target={**base,'id':'22345678-1234-1234-1234-123456789abc','unit':2}
    server.annotation_change(target)
    with server.connect() as c:
        server.study_tools.change_link(c,'path:Books/a.pdf',base['id'],'path:Books/a.pdf',target['id'],'link')
    remaining=server.annotation_change({**base,'action':'remove','expected':{k:edited[k] for k in ('kind','color','note','updated')}})['annotations']
    assert len(remaining)==1 and remaining[0]['id']==target['id']
    with server.connect() as c:
        assert not server.study_tools.links(c,'path:Books/a.pdf',target['id'])
    server.annotation_change({**target,'action':'remove'})
    assert len(server.annotation_state('Books/a.fb2')['annotations'])==1
    try:server.annotation_change(dict(path=base['path'],id=base['id'],action='edit',expected={k:edited[k] for k in ('kind','color','note','updated')},kind='note',color='blue',note='resurrect'))
    except ValueError:pass
    else:raise AssertionError('deleted annotation recreated')
    assert server.annotation_state(base['path'])['annotations']==[]
"""
            subprocess.run([sys.executable,'-c',code],env=env,check=True)
