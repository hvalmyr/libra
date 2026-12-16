import json
import errno
import io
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
from concurrent.futures import ThreadPoolExecutor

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

    def test_invalid_host_never_reaches_peer_check(self):
        opener=urllib.request.build_opener(urllib.request.ProxyHandler({}))
        request=urllib.request.Request(self.origin+'/health',headers={'Host':'localhost'})
        with patch.object(server,'tcp_peer_uid') as peer:
            with self.assertRaises(urllib.error.HTTPError) as denied:
                opener.open(request,timeout=5)
            self.assertEqual(denied.exception.code,403)
            peer.assert_not_called()

    def test_concurrent_same_uid_health(self):
        # Keep the application handler and ownership checks intact. Raise
        # only the disposable listener's accept queue to isolate guard behavior.
        class StressHTTP(ThreadingHTTPServer):
            request_queue_size=128
        with StressHTTP(('127.0.0.1',0),server.Handler) as http:
            port=http.server_address[1]
            thread=threading.Thread(target=http.serve_forever,daemon=True)
            with patch.object(server,'config',return_value={'port':port,'instance':'concurrency-fixture'}):
                thread.start()
                try:
                    def request(_):
                        opener=urllib.request.build_opener(urllib.request.ProxyHandler({}))
                        with opener.open(f'http://127.0.0.1:{port}/health',timeout=15) as result:
                            return result.status,json.load(result)['instance']
                    with ThreadPoolExecutor(max_workers=24) as pool:
                        results=list(pool.map(request,range(300)))
                    self.assertEqual(results,[(200,'concurrency-fixture')]*300)
                finally:
                    http.shutdown();thread.join(timeout=5)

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

@patch.object(server,'tcp_peer_uid',new=server.procfs_peer_uid)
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

class InetDiagStartupTests(unittest.TestCase):
    def test_real_preflight(self):
        server.check_inet_diag()

    def test_preflight_failure_is_redacted_and_no_fallback(self):
        for error,reason in ((OSError(errno.ENOENT,'PRIVATE test path'),'errno=2'),
                             (ValueError('PRIVATE cookie'),'unverified'),
                             (OSError(errno.EPERM,'PRIVATE path'),'errno=1')):
            with self.subTest(reason=reason),patch.object(server,'tcp_peer_uid',side_effect=error) as proof,patch.object(server,'procfs_peer_uid') as fallback,contextlib.redirect_stderr(io.StringIO()) as stderr:
                with self.assertRaises(SystemExit) as caught:server.check_inet_diag()
                self.assertEqual(caught.exception.code,78)
                proof.assert_called_once()
                fallback.assert_not_called()
                self.assertIn('ownership-proof; '+reason,stderr.getvalue())
                self.assertNotIn('PRIVATE',stderr.getvalue())

    def test_ambiguous_uid_fails_before_socket_creation(self):
        with patch.object(server,'peer_owner',side_effect=ValueError('PRIVATE UID')),patch.object(server.socket,'socket') as sock,contextlib.redirect_stderr(io.StringIO()) as stderr:
            with self.assertRaises(SystemExit) as caught:server.check_inet_diag()
            self.assertEqual(caught.exception.code,78)
            sock.assert_not_called()
            self.assertIn('uid; unverified',stderr.getvalue())

    def test_server_aborts_before_state_access_or_http_bind(self):
        with patch.object(sys,'argv',['server.py','serve']),patch.object(server,'check_inet_diag',side_effect=SystemExit(78)),patch.object(server.recovery,'assert_idle') as idle,patch.object(server,'connect') as db,patch.object(server,'ThreadingHTTPServer') as http:
            with self.assertRaises(SystemExit) as caught:server.main()
            self.assertEqual(caught.exception.code,78)
            idle.assert_not_called()
            db.assert_not_called()
            http.assert_not_called()

    def test_diagnostic_command_does_not_read_config_or_database(self):
        with patch.object(sys,'argv',['server.py','check-inet-diag']),patch.object(server,'check_inet_diag') as check,patch.object(server,'config') as config,patch.object(server,'connect') as db,patch.object(server,'ThreadingHTTPServer') as http,contextlib.redirect_stdout(io.StringIO()) as stdout:
            server.main()
            check.assert_called_once_with()
            config.assert_not_called()
            db.assert_not_called()
            http.assert_not_called()
            self.assertIn('compatibility check passed',stdout.getvalue())

class InetDiagTests(unittest.TestCase):
    def pair(self,stack):
        listener=stack.enter_context(socket.socket())
        listener.bind(('127.0.0.1',0));listener.listen()
        listener.settimeout(5)
        client=stack.enter_context(socket.socket())
        client.connect(listener.getsockname())
        accepted=stack.enter_context(listener.accept()[0])
        return listener,client,accepted

    def test_exact_kernel_identity_and_half_close(self):
        with contextlib.ExitStack() as stack:
            _,client,accepted=self.pair(stack)
            for sock in (client,accepted):
                expected=(os.geteuid(),os.fstat(sock.fileno()).st_ino,server.diag_socket_cookie(sock))
                self.assertEqual(server.inet_diag_query(sock.getsockname(),sock.getpeername(),expected[2]),expected)
            self.assertTrue(server.trusted_peer(accepted))
            client.shutdown(socket.SHUT_WR)
            accepted.settimeout(5)
            self.assertEqual(accepted.recv(1),b'')
            self.assertFalse(server.trusted_peer(accepted))

    def test_real_tuple_reuse_at_every_query_boundary(self):
        for boundary in (1,2,3,4):
            with self.subTest(boundary=boundary),contextlib.ExitStack() as stack:
                listener,client,old=self.pair(stack)
                address=client.getsockname()
                original=server.inet_diag_query
                count=0;replacement=None
                def swap(*args):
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
                        self.assertNotEqual(server.diag_socket_cookie(old),server.diag_socket_cookie(replacement))
                    return original(*args)
                with patch.object(server,'inet_diag_query',side_effect=swap):
                    self.assertFalse(server.trusted_peer(old))
                self.assertIsNotNone(replacement)
                self.assertTrue(server.trusted_peer(replacement))

    def test_failed_or_changed_evidence_never_falls_back(self):
        with contextlib.ExitStack() as stack:
            _,client,accepted=self.pair(stack)
            own=(os.geteuid(),os.fstat(accepted.fileno()).st_ino,server.diag_socket_cookie(accepted))
            peer=(os.geteuid(),os.fstat(client.fileno()).st_ino,server.diag_socket_cookie(client))
            good=[own,peer,peer,own]
            for i in range(4):
                record=good[i]
                for bad in (OSError('unavailable'),ValueError('bad reply'),
                            (record[0]+1,record[1],record[2]),
                            (record[0],record[1]+1,record[2]),
                            (record[0],record[1],b'12345678')):
                    # The first peer observation has no prior inode/cookie
                    # to compare; the following exact read must reject changes.
                    seq=good.copy();seq[i]=bad
                    with self.subTest(index=i,kind=type(bad).__name__),patch.object(server,'inet_diag_query',side_effect=seq),patch.object(server,'procfs_peer_uid') as fallback:
                        self.assertFalse(server.trusted_peer(accepted))
                        fallback.assert_not_called()
            for bad in ((peer[0],own[1],peer[2]),(peer[0],peer[1],own[2])):
                with patch.object(server,'inet_diag_query',side_effect=[own,bad,peer,own]):
                    self.assertFalse(server.trusted_peer(accepted))

    def test_reply_framing_and_identity_fail_closed(self):
        ep=server.diag_endpoints(('127.0.0.1',12345),('127.0.0.1',23456))
        cookie=b'12345678'
        msg=bytes((2,1,0,0))+ep+bytes(4)+cookie+bytes(12)+struct.pack('=II',1001,123)
        def packet(payload=msg,kind=20,fl=0,seq=1,dest=1234):
            return struct.pack('=IHHII',16+len(payload),kind,fl,seq,dest)+payload
        good=packet()
        def parse(data=good,flags=0,sender=(0,0),wanted=cookie):
            return server.diag_reply(data,flags,sender,1234,ep,wanted)
        self.assertEqual(parse(),(1001,123,cookie))
        self.assertEqual(parse(packet(msg+struct.pack('=HHI',8,99,0))),(1001,123,cookie))
        malformed=[good[:10],good[:-1],good+good,packet(kind=2),packet(kind=3),
                   packet(fl=2),packet(seq=2),packet(dest=99),
                   packet(bytes((10,1))+msg[2:]),packet(bytes((2,8))+msg[2:]),
                   packet(msg[:4]+bytes(36)+msg[40:]),
                   packet(msg[:40]+struct.pack('=I',1)+msg[44:]),
                   packet(msg[:44]+b'87654321'+msg[52:]),
                   packet(msg[:44]+server.DIAG_NO_COOKIE+msg[52:]),
                   packet(msg[:68]+bytes(4)),packet(msg+bytes(4)),
                   packet(msg+struct.pack('=HH',8,1))]
        for i,bad in enumerate(malformed):
            with self.subTest(case=i),self.assertRaises(ValueError):parse(bad)
        for flags,sender in ((socket.MSG_TRUNC,(0,0)),(socket.MSG_CTRUNC,(0,0)),(0,(99,0))):
            with self.assertRaises(ValueError):parse(flags=flags,sender=sender)

    def test_cookie_width_and_sentinel(self):
        class FakeSocket:
            def __init__(self,value):self.value=value
            def getsockopt(self,*args):return self.value
        for raw in (b'',bytes(7),bytes(9),bytes([255])*8):
            with self.assertRaises(ValueError):server.diag_socket_cookie(FakeSocket(raw))
        self.assertEqual(server.diag_socket_cookie(FakeSocket(struct.pack('=Q',0x1234567887654321))),
                         struct.pack('=II',0x87654321,0x12345678))

    def test_uid_guard_no_netlink_when_ambiguous(self):
        overflow=int(Path('/proc/sys/kernel/overflowuid').read_text())
        with patch.object(server.os,'getuid',return_value=overflow),patch.object(server.os,'geteuid',return_value=overflow),patch.object(server,'inet_diag_query') as query:
            self.assertFalse(server.trusted_peer(None))
            query.assert_not_called()
        with patch.object(server.os,'getuid',return_value=1001),patch.object(server.os,'geteuid',return_value=1002),patch.object(server,'inet_diag_query') as query:
            self.assertFalse(server.trusted_peer(None))
            query.assert_not_called()

    def test_ipv6_outside_policy(self):
        with socket.socket(socket.AF_INET6) as sock:
            self.assertFalse(server.trusted_peer(sock))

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
