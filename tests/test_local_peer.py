import json
import os
from pathlib import Path
import socket
import subprocess
import sys
import threading
import unittest
from unittest.mock import patch
from http.server import ThreadingHTTPServer
import urllib.request
import urllib.error

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'app'))
import server

class LocalPeerTests(unittest.TestCase):
    def setUp(self):
        self.http=ThreadingHTTPServer(('127.0.0.1',0),server.Handler)
        self.port=self.http.server_address[1]
        self.origin=f'http://127.0.0.1:{self.port}'
        self.stack=patch.object(server,'config',return_value={'port':self.port,'instance':'synthetic'})
        self.stack.start()
        self.thread=threading.Thread(target=self.http.serve_forever,daemon=True)
        self.thread.start()
        self.addCleanup(self.stack.stop)
        self.addCleanup(self.http.server_close)
        self.addCleanup(self.http.shutdown)

    def test_same_uid_and_fail_closed(self):
        opener=urllib.request.build_opener(urllib.request.ProxyHandler({}))
        with opener.open(self.origin+'/health',timeout=5) as r:
            self.assertEqual(json.load(r)['instance'],'synthetic')
        for error in (OSError('unavailable'),ValueError('ambiguous')):
            with patch.object(server,'tcp_peer_uid',side_effect=error):
                with self.assertRaises(urllib.error.HTTPError) as denied:
                    opener.open(self.origin+'/health',timeout=5)
                self.assertEqual(denied.exception.code,403)
        with patch.object(server,'tcp_peer_uid',return_value=os.geteuid()+1):
            with self.assertRaises(urllib.error.HTTPError) as denied:
                opener.open(self.origin+'/health',timeout=5)
            self.assertEqual(denied.exception.code,403)

    def test_real_other_uid(self):
        if os.geteuid()!=0:
            if os.environ.get('LIBRA_REQUIRE_REAL_PEER_UID')=='1':self.fail('Cross-UID test requires root')
            self.skipTest('Separate real UID requires root')
        # Give the unrelated user even a valid Origin and CSRF token. The
        # kernel peer identity must reject every route before data access.
        code="""import json,sys,urllib.request,urllib.error,os
origin,token=sys.argv[1:]
assert os.geteuid()==65534
opener=urllib.request.build_opener(urllib.request.ProxyHandler({}))
for method,path in [('GET','/health'),('GET','/'),('GET','/reader/catalog'),('GET','/ebook/state?path=Books/test.fb2'),('GET','/reader/state?path=Books/test.pdf'),('GET','/annotations/state'),('GET','/cover/fixture'),('HEAD','/reader/document?path=Books/test.pdf'),('POST','/api/data-settings')]:
    req=urllib.request.Request(origin+path,method=method,headers={'Origin':origin,'X-Library-Token':token,'Content-Type':'application/json'},data=b'{\"action\":\"info\"}' if method=='POST' else None)
    try:opener.open(req,timeout=5)
    except urllib.error.HTTPError as e:assert e.code==403,(path,e.code)
    else:raise AssertionError('Cross-UID request accepted: '+path)
print('Real foreign UID rejected on all nine routes')
"""
        result=subprocess.run([sys.executable,'-c',code,self.origin,server.TOKEN],user=65534,group=65534,extra_groups=[],capture_output=True,text=True,timeout=30)
        self.assertEqual(result.returncode,0,result.stdout+result.stderr)
        self.assertIn('Real foreign UID rejected',result.stdout)

class ArchivePolicyTests(unittest.TestCase):
    def test_known_versions_only(self):
        import lifecycle
        self.assertEqual(lifecycle.compatible_archive_versions('6.0.0-rc.1'),{'6.0.0-rc.1'})
        self.assertEqual(len(lifecycle.compatible_archive_versions('6.0.0-rc.36')),36)
        self.assertNotIn('6.0.0',lifecycle.compatible_archive_versions('6.0.0-rc.36'))
        self.assertIn('6.0.0-rc.36',lifecycle.compatible_archive_versions('6.0.0'))
        self.assertEqual(len(lifecycle.compatible_archive_versions('6.0.0')),37)
        for version in ('6.0.0-rc.0','6.0.0-rc.37','6.0.1','7.0.0',None):
            with self.assertRaises(ValueError):lifecycle.compatible_archive_versions(version)
