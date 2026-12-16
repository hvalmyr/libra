import json
import os
from pathlib import Path
import socket
import struct
import time
import contextlib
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

    def test_new_post_routes_require_origin_and_token(self):
        opener=urllib.request.build_opener(urllib.request.ProxyHandler({}))
        for path,handler in (('/api/catalog-refresh','refresh_catalog'),('/api/reader-plan','reader_plan')):
            with patch.object(server,handler,return_value={'ok':True}) as invoke:
                for headers in ({'Origin':'https://example.invalid','X-Library-Token':server.TOKEN},{'Origin':self.origin,'X-Library-Token':'wrong'}, {'X-Library-Token':server.TOKEN}):
                    req=urllib.request.Request(self.origin+path,method='POST',data=b'{}',headers={**headers,'Content-Type':'application/json'})
                    with self.assertRaises(urllib.error.HTTPError) as denied:opener.open(req,timeout=5)
                    self.assertEqual(denied.exception.code,403)
                invoke.assert_not_called()
                req=urllib.request.Request(self.origin+path,method='POST',data=b'{}',headers={'Origin':self.origin,'X-Library-Token':server.TOKEN,'Content-Type':'application/json'})
                with opener.open(req,timeout=5) as response:self.assertEqual(json.load(response),{'ok':True})
                invoke.assert_called_once_with({})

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
for method,path in [('GET','/health'),('GET','/'),('GET','/reader/catalog'),('GET','/ebook/state?path=Books/test.fb2'),('GET','/reader/state?path=Books/test.pdf'),('GET','/annotations/state'),('GET','/cover/fixture'),('HEAD','/reader/document?path=Books/test.pdf'),('POST','/api/data-settings'),('POST','/api/catalog-refresh'),('POST','/api/reader-plan')]:
    req=urllib.request.Request(origin+path,method=method,headers={'Origin':origin,'X-Library-Token':token,'Content-Type':'application/json'},data=b'{\"action\":\"info\"}' if method=='POST' else None)
    try:opener.open(req,timeout=5)
    except urllib.error.HTTPError as e:assert e.code==403,(path,e.code)
    else:raise AssertionError('Cross-UID request accepted: '+path)
print('Real foreign UID rejected on all eleven routes')
"""
        result=subprocess.run([sys.executable,'-c',code,self.origin,server.TOKEN],user=65534,group=65534,extra_groups=[],capture_output=True,text=True,timeout=30)
        self.assertEqual(result.returncode,0,result.stdout+result.stderr)
        self.assertIn('Real foreign UID rejected',result.stdout)

class SocketLifecycleTests(unittest.TestCase):
    def listener(self,stack):
        sock=stack.enter_context(socket.socket())
        sock.bind(('127.0.0.1',0));sock.listen()
        sock.settimeout(5)
        return sock

    def test_real_tuple_reuse_at_both_snapshot_boundaries(self):
        for boundary in (1,2):
            with self.subTest(boundary=boundary),contextlib.ExitStack() as stack:
                listener=self.listener(stack)
                client=stack.enter_context(socket.socket())
                client.connect(listener.getsockname())
                old=stack.enter_context(listener.accept()[0]);address=client.getsockname()
                self.assertEqual(server.tcp_peer_uid(old),os.geteuid())
                original=server.tcp_table
                count=0;replacement=None
                def swap():
                    nonlocal count,replacement
                    count+=1
                    if count==boundary:
                        client.setsockopt(socket.SOL_SOCKET,socket.SO_LINGER,struct.pack('ii',1,0))
                        client.close()
                        deadline=time.monotonic()+3
                        while old.getsockopt(socket.IPPROTO_TCP,socket.TCP_INFO,1)==b'\x01' and time.monotonic()<deadline:
                            time.sleep(.005)
                        self.assertNotEqual(old.getsockopt(socket.IPPROTO_TCP,socket.TCP_INFO,1),b'\x01')
                        new=stack.enter_context(socket.socket())
                        new.bind(address);new.connect(listener.getsockname())
                        replacement=stack.enter_context(listener.accept()[0])
                        self.assertEqual(replacement.getpeername(),address)
                        self.assertNotEqual(os.fstat(old.fileno()).st_ino,os.fstat(replacement.fileno()).st_ino)
                    return original()
                with patch.object(server,'tcp_table',side_effect=swap):
                    self.assertFalse(server.trusted_peer(old))
                self.assertIsNotNone(replacement)
                self.assertTrue(server.trusted_peer(replacement))

    def test_real_half_close_refused(self):
        with contextlib.ExitStack() as stack:
            listener=self.listener(stack)
            client=stack.enter_context(socket.socket())
            client.connect(listener.getsockname())
            accepted=stack.enter_context(listener.accept()[0])
            self.assertTrue(server.trusted_peer(accepted))
            client.shutdown(socket.SHUT_WR)
            accepted.settimeout(5)
            self.assertEqual(accepted.recv(1),b'')
            self.assertFalse(server.trusted_peer(accepted))

    def test_mapped_ipv6_is_explicitly_outside_ipv4_policy(self):
        with contextlib.ExitStack() as stack:
            listener=self.listener(stack)
            try:
                client=stack.enter_context(socket.socket(socket.AF_INET6))
                client.setsockopt(socket.IPPROTO_IPV6,socket.IPV6_V6ONLY,0)
                client.connect(('::ffff:127.0.0.1',listener.getsockname()[1]))
            except OSError as exc:
                if os.environ.get('LIBRA_REQUIRE_REAL_PEER_UID')=='1':self.fail(str(exc))
                self.skipTest('IPv4-mapped IPv6 unavailable')
            accepted=stack.enter_context(listener.accept()[0])
            self.assertFalse(server.trusted_peer(accepted))

    def test_accepted_inode_mismatch_and_second_snapshot_failure(self):
        with contextlib.ExitStack() as stack:
            listener=self.listener(stack)
            client=stack.enter_context(socket.socket())
            client.connect(listener.getsockname())
            accepted=stack.enter_context(listener.accept()[0])
            lines=server.tcp_table()
            own=(server.tcp_endpoint(accepted.getsockname()),server.tcp_endpoint(accepted.getpeername()))
            changed=[]
            for line in lines:
                fields=line.split()
                if tuple(fields[1:3])==own:
                    fields[9]=str(int(fields[9])+1);line=' '.join(fields)
                changed.append(line)
            for snapshots in ([changed],[lines,changed],[lines,OSError('second snapshot unavailable')]):
                with patch.object(server,'tcp_table',side_effect=snapshots):
                    self.assertFalse(server.trusted_peer(accepted))

    def test_identical_duplicate_requires_complete_fresh_proof(self):
        with contextlib.ExitStack() as stack:
            listener=self.listener(stack)
            client=stack.enter_context(socket.socket())
            client.connect(listener.getsockname())
            accepted=stack.enter_context(listener.accept()[0])
            own=(server.tcp_endpoint(accepted.getsockname()),server.tcp_endpoint(accepted.getpeername()))
            peer=own[::-1]
            lines=server.tcp_table()
            own_row=next(line for line in lines if tuple(line.split()[1:3])==own)
            peer_row=next(line for line in lines if tuple(line.split()[1:3])==peer)
            for snapshots in ([lines+[own_row],lines,lines],
                              [lines+[peer_row],lines,lines],
                              [lines,lines+[own_row],lines,lines],
                              [lines+[own_row,peer_row],lines,lines],
                              [lines,lines+[peer_row],lines,lines]):
                with self.subTest(reads=len(snapshots)),patch.object(server,'tcp_table',side_effect=snapshots) as read:
                    self.assertTrue(server.trusted_peer(accepted))
                    self.assertEqual(read.call_count,len(snapshots))
            # Persistent duplicates, missing rows, contradictory identities,
            # and failed revalidation must never be treated as authorization.
            contradictory=peer_row.split()
            contradictory[9]=str(int(contradictory[9])+1)
            missing=[line for line in lines if tuple(line.split()[1:3])!=peer]
            foreign=[line if tuple(line.split()[1:3])!=peer else
                     ' '.join(line.split()[:7]+[str(os.geteuid()+1)]+line.split()[8:])
                     for line in lines]
            foreign_row=next(line for line in foreign if tuple(line.split()[1:3])==peer)
            wrong_own=own_row.split();wrong_own[9]=str(int(wrong_own[9])+1)
            wrong_own=' '.join(wrong_own)
            wrong=[line if tuple(line.split()[1:3])!=own else wrong_own for line in lines]
            overlap=peer_row.split();overlap[9]=own_row.split()[9]
            overlap=' '.join(overlap)
            overlapping=[line if tuple(line.split()[1:3])!=peer else overlap for line in lines]
            for snapshots in ([lines+[own_row]]*3,
                              [foreign+[foreign_row]],
                              [wrong+[wrong_own]],
                              [overlapping+[overlap]],
                              [lines+[' '.join(contradictory)]],
                              [missing],
                              [lines+[own_row],missing],
                              [foreign]):
                with self.subTest(denied_reads=len(snapshots)),patch.object(server,'tcp_table',side_effect=snapshots) as read:
                    self.assertFalse(server.trusted_peer(accepted))
                    self.assertEqual(read.call_count,len(snapshots))

    def test_duplicate_never_masks_invalid_other_endpoint(self):
        with contextlib.ExitStack() as stack:
            listener=self.listener(stack)
            client=stack.enter_context(socket.socket())
            client.connect(listener.getsockname())
            accepted=stack.enter_context(listener.accept()[0])
            own=(server.tcp_endpoint(accepted.getsockname()),server.tcp_endpoint(accepted.getpeername()))
            peer=own[::-1]
            lines=server.tcp_table()
            own_row=next(line for line in lines if tuple(line.split()[1:3])==own)
            peer_row=next(line for line in lines if tuple(line.split()[1:3])==peer)
            def changed(row,index,value):
                fields=row.split();fields[index]=str(value);return ' '.join(fields)
            def replace(row,replacement):
                return [replacement if line==row else line for line in lines]
            wrong_peer=changed(peer_row,9,int(peer_row.split()[9])+1)
            bad_peer_cases={
                'foreign':replace(peer_row,changed(peer_row,7,os.geteuid()+1)),
                'overflow':replace(peer_row,changed(peer_row,7,Path('/proc/sys/kernel/overflowuid').read_text().strip())),
                'missing':[line for line in lines if line!=peer_row],
                'zero_inode':replace(peer_row,changed(peer_row,9,0)),
                'malformed_inode':replace(peer_row,changed(peer_row,9,'invalid')),
                'short_record':replace(peer_row,' '.join(peer_row.split()[:3])),
                'not_established':replace(peer_row,changed(peer_row,3,'08')),
                'contradictory_inode':lines+[wrong_peer],
                'overlap':replace(peer_row,changed(peer_row,9,own_row.split()[9])),
            }
            for name,bad in bad_peer_cases.items():
                for prefix in ([],[lines]):
                    # Supply a clean future proof: denial must occur without reading it.
                    with self.subTest(case=name,second=bool(prefix)),patch.object(server,'tcp_table',side_effect=prefix+[bad+[own_row],lines,lines]) as read:
                        self.assertFalse(server.trusted_peer(accepted))
                        self.assertEqual(read.call_count,len(prefix)+1)
            # Symmetric duplicate peer with contradictory accepted identity.
            wrong_own=changed(own_row,9,int(own_row.split()[9])+1)
            for prefix in ([],[lines]):
                with self.subTest(case='wrong_accepted',second=bool(prefix)),patch.object(server,'tcp_table',side_effect=prefix+[replace(own_row,wrong_own)+[peer_row],lines,lines]) as read:
                    self.assertFalse(server.trusted_peer(accepted))
                    self.assertEqual(read.call_count,len(prefix)+1)
            # A different valid-looking peer inode across snapshots is a veto,
            # including after a duplicated snapshot has been discarded.
            changed_peer=replace(peer_row,wrong_peer)
            for first in (lines,lines+[own_row]):
                with self.subTest(case='changed_peer',duplicate=first!=lines),patch.object(server,'tcp_table',side_effect=[first,changed_peer,lines,lines]) as read:
                    self.assertFalse(server.trusted_peer(accepted))
                    self.assertEqual(read.call_count,2)
            with patch.object(server,'tcp_table',side_effect=[lines,lines+[peer_row]]*3) as read:
                self.assertFalse(server.trusted_peer(accepted))
                self.assertEqual(read.call_count,6)

    def test_duplicate_retry_refuses_disconnected_original_descriptor(self):
        with contextlib.ExitStack() as stack:
            listener=self.listener(stack)
            client=stack.enter_context(socket.socket())
            client.connect(listener.getsockname())
            accepted=stack.enter_context(listener.accept()[0])
            own=(server.tcp_endpoint(accepted.getsockname()),server.tcp_endpoint(accepted.getpeername()))
            lines=server.tcp_table()
            row=next(line for line in lines if tuple(line.split()[1:3])==own)
            def duplicate_then_close():
                client.shutdown(socket.SHUT_WR)
                accepted.settimeout(5)
                self.assertEqual(accepted.recv(1),b'')
                return lines+[row]
            with patch.object(server,'tcp_table',side_effect=duplicate_then_close) as read:
                self.assertFalse(server.trusted_peer(accepted))
                self.assertEqual(read.call_count,1)

    def test_nonprivileged_server_and_foreign_uid(self):
        if os.geteuid()!=0:
            if os.environ.get('LIBRA_REQUIRE_REAL_PEER_UID')=='1':self.fail('Separate UID requires root')
            self.skipTest('Separate UIDs require root')
        # A fresh listener is created after dropping privileges; do not
        # inherit a root-created socket. Only synthetic health is served.
        code="""import json,sys,server
from http.server import ThreadingHTTPServer
http=ThreadingHTTPServer(('127.0.0.1',0),server.Handler)
port=http.server_address[1]
server.config=lambda:{'port':port,'instance':'nonprivileged-fixture'}
print(port,flush=True)
http.serve_forever()
"""
        env={**os.environ,'PYTHONPATH':str(ROOT/'app'),'PYTHONDONTWRITEBYTECODE':'1'}
        with subprocess.Popen([sys.executable,'-c',code],user=1001,group=1001,extra_groups=[],env=env,stdout=subprocess.PIPE,stderr=subprocess.PIPE,text=True) as proc:
            try:
                import select
                self.assertTrue(select.select([proc.stdout],[],[],10)[0],'server readiness timeout')
                port=int(proc.stdout.readline())
                request="""import sys,urllib.request,urllib.error
opener=urllib.request.build_opener(urllib.request.ProxyHandler({}))
for _ in range(10):
    try:
        with opener.open(sys.argv[1],timeout=5) as r:status=r.status
    except urllib.error.HTTPError as e:status=e.code
    assert status==int(sys.argv[2]),status
"""
                for uid,status in ((1001,200),(1002,403),(65534,403)):
                    result=subprocess.run([sys.executable,'-c',request,f'http://127.0.0.1:{port}/health',str(status)],user=uid,group=uid,extra_groups=[],capture_output=True,text=True,timeout=60)
                    self.assertEqual(result.returncode,0,result.stdout+result.stderr)
            finally:
                proc.terminate();proc.wait(timeout=10)

class ArchivePolicyTests(unittest.TestCase):
    def test_known_versions_only(self):
        import lifecycle
        self.assertEqual(lifecycle.compatible_archive_versions('6.0.0-rc.1'),{'6.0.0-rc.1'})
        self.assertEqual(len(lifecycle.compatible_archive_versions('6.0.0-rc.36')),36)
        self.assertNotIn('6.0.0',lifecycle.compatible_archive_versions('6.0.0-rc.36'))
        self.assertEqual(len(lifecycle.compatible_archive_versions('6.0.0-rc.37')),37)
        self.assertNotIn('6.0.0-rc.37',lifecycle.compatible_archive_versions('6.0.0-rc.36'))
        self.assertIn('6.0.0-rc.37',lifecycle.compatible_archive_versions('6.0.0'))
        self.assertEqual(len(lifecycle.compatible_archive_versions('6.0.0')),38)
        for version in ('6.0.0-rc.0','6.0.0-rc.38','6.0.1','7.0.0',None):
            with self.assertRaises(ValueError):lifecycle.compatible_archive_versions(version)
