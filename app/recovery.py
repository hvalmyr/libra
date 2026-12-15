#!/usr/bin/env python3
"""Durable, offline rollback journal for Libra update and restore.

Trust boundary: local user-owned installation and trusted application code.
No external paths from archives are used as write destinations.
"""
import argparse
import contextlib
import fcntl
import hashlib
import json
import os
from pathlib import Path
import re
import select
import shutil
import signal
import socket
import sqlite3
import stat
import tempfile
import uuid

PENDING = 'pending-transaction'
APP_NAMES = frozenset(('server.py','indexer.py','reader.html','reader.css','reader.mjs','template-v3.html','styles.css','core.js','views.js','ebook.py','ebook.html','ebook.mjs','annotations.mjs','library_features.py','outline_ai.py','reading_stats.py','reading-stats.mjs','reader-history.mjs','reader-extras.mjs','workspace.html','workspace.mjs','study_tools.py','study-tools.mjs','pdf_ink.py','pdf-ink.mjs','lifecycle.py','maintenance_gui.py','libra.svg','ui.css','recovery.py'))
BASE_NAMES = frozenset(('server.py','indexer.py','reader.html','reader.css','reader.mjs','template-v3.html','styles.css','core.js','views.js'))


def locations():
    def xdg(key, fallback):
        p = Path(os.environ.get(key) or Path.home()/fallback)
        return p if p.is_absolute() else Path.home()/fallback
    return (xdg('XDG_DATA_HOME','.local/share')/'library',
            xdg('XDG_STATE_HOME','.local/state')/'library',
            xdg('XDG_CONFIG_HOME','.config')/'library/config.json',
            Path.home()/'.local/bin/library')


def present(p):
    return p.exists() or p.is_symlink()


def assert_idle(state):
    if present(state/PENDING):
        raise ValueError('Interrupted Libra transaction; run library --recover --yes or python3 app/recovery.py --recover --yes from the trusted RC15+ checkout')


def sync_dir(p):
    fd = os.open(p, os.O_RDONLY | os.O_DIRECTORY)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


def sync_file(p):
    with p.open('rb') as f:
        os.fsync(f.fileno())


def atomic(p, data, mode=0o600):
    if p.is_symlink():
        raise ValueError('Unsafe destination: '+str(p))
    with tempfile.NamedTemporaryFile(dir=p.parent, delete=False) as f:
        tmp=Path(f.name)
        try:
            os.fchmod(f.fileno(),mode)
            f.write(data)
            f.flush()
            os.fsync(f.fileno())
        except BaseException:
            tmp.unlink(missing_ok=True)
            raise
    try:
        os.replace(tmp,p)
        sync_dir(p.parent)
    finally:
        tmp.unlink(missing_ok=True)


def sha(p):
    h=hashlib.sha256()
    with p.open('rb') as f:
        for chunk in iter(lambda:f.read(1024*1024),b''):
            h.update(chunk)
    return h.hexdigest()


def regular(p):
    if p.is_symlink() or not p.is_file():
        raise ValueError('Missing or unsafe file: '+str(p))


def db_check(c):
    if c.execute('PRAGMA integrity_check').fetchall()!=[('ok',)]:
        raise ValueError('SQLite integrity check failed')


def check_db_paths(p, required=False):
    # A single lstat avoids rejecting an ordinary WAL that another connection
    # removed between an existence test and a second stat.
    for path in (p,*(Path(str(p)+suffix) for suffix in ('-wal','-shm','-journal'))):
        try:mode=path.lstat().st_mode
        except FileNotFoundError:
            if required and path==p:raise ValueError('Missing database: '+str(p))
            continue
        if not stat.S_ISREG(mode):raise ValueError('Unsafe SQLite file: '+str(path))


def ro(p):
    check_db_paths(p,required=True)
    c=sqlite3.connect(p.resolve().as_uri()+'?mode=ro',uri=True,timeout=30)
    c.execute('PRAGMA trusted_schema=OFF')
    c.execute('PRAGMA query_only=ON')
    return c


def copy_db(source, target, snapshot=False):
    check_db_paths(source,required=True)
    check_db_paths(target)
    with contextlib.closing(ro(source)) as src, contextlib.closing(sqlite3.connect(target,timeout=30)) as dst:
        dst.execute('PRAGMA synchronous=FULL')
        src.backup(dst)
        db_check(dst)
        if dst.execute('PRAGMA journal_mode').fetchone()[0]=='wal':
            if dst.execute('PRAGMA wal_checkpoint(TRUNCATE)').fetchone()[0]:
                raise ValueError('SQLite checkpoint blocked')
        if snapshot:
            if dst.execute('PRAGMA journal_mode=DELETE').fetchone()[0]!='delete':
                raise ValueError('Snapshot requires standalone SQLite file')
    if snapshot:
        target.chmod(0o600)
        if any(present(Path(str(target)+s)) for s in ('-wal','-shm','-journal')):
            raise ValueError('Snapshot has unexpected sidecar')
    sync_file(target)
    sync_dir(target.parent)


def targets(app,state,cfg,launcher,kind):
    common={'config':cfg, 'database':state/'library.sqlite3'}
    if kind=='restore':
        return common
    if kind=='update':
        return {**common,'launcher':launcher,'receipt':state/'git-deployment.json',
                **{'app-'+name:app/name for name in sorted(APP_NAMES)}}
    raise ValueError('Unknown transaction kind')


def check_paths(app,state,cfg,launcher):
    for p in (app,state,cfg.parent,launcher.parent):
        if p.is_symlink() or not p.is_dir():
            raise ValueError('Unsafe installation directory: '+str(p))


def begin(app,state,cfg,launcher,kind):
    """Caller holds launch, serve and exclusive data locks. No live mutation yet."""
    assert_idle(state)
    check_paths(app,state,cfg,launcher)
    mapping=targets(app,state,cfg,launcher,kind)
    temp=Path(tempfile.mkdtemp(prefix='.txn-prepared-',dir=state))
    published=False
    try:
        entries={}
        for key,p in mapping.items():
            if not present(p):
                if key in ('config','database') or key.removeprefix('app-') in BASE_NAMES:
                    raise ValueError('Required rollback file absent: '+key)
                entries[key]=None
                continue
            regular(p)
            out=temp/key
            if key=='database':
                copy_db(p,out,snapshot=True)
            else:
                atomic(out,p.read_bytes())
            entries[key]={'sha256':sha(out),'mode':p.stat().st_mode & 0o777}
        # Standalone trusted helper survives interruption while app code is replaced.
        atomic(temp/'recover.py',Path(__file__).read_bytes())
        manifest={'format':1,'kind':kind,'entries':entries,'helper_sha256':sha(temp/'recover.py')}
        atomic(temp/'manifest.json',json.dumps(manifest,sort_keys=True).encode()+b'\n')
        sync_dir(temp)
        if present(state/PENDING):
            raise ValueError('Another pending transaction exists')
        os.rename(temp,state/PENDING)
        published=True
        sync_dir(state)
    finally:
        if not published:
            shutil.rmtree(temp,ignore_errors=True)


def validated(app,state,cfg,launcher):
    check_paths(app,state,cfg,launcher)
    journal=state/PENDING
    if journal.is_symlink() or not journal.is_dir():
        raise ValueError('Missing or unsafe recovery journal')
    regular(journal/'manifest.json')
    if (journal/'manifest.json').stat().st_size>65536:
        raise ValueError('Oversized recovery manifest')
    manifest=json.loads((journal/'manifest.json').read_text())
    if not isinstance(manifest,dict) or manifest.get('format')!=1:
        raise ValueError('Unsupported recovery manifest')
    mapping=targets(app,state,cfg,launcher,manifest.get('kind'))
    entries=manifest.get('entries')
    if not isinstance(entries,dict) or set(entries)!=set(mapping):
        raise ValueError('Invalid recovery file set')
    regular(journal/'recover.py')
    if sha(journal/'recover.py')!=manifest.get('helper_sha256'):
        raise ValueError('Recovery helper checksum mismatch')
    for key,p in mapping.items():
        if p.is_symlink() or (present(p) and not p.is_file()):
            raise ValueError('Unsafe recovery destination: '+key)
        value=entries[key]
        if value is None:
            if key in ('config','database') or key.removeprefix('app-') in BASE_NAMES or present(journal/key):
                raise ValueError('Invalid absent rollback file: '+key)
            continue
        if not isinstance(value,dict) or set(value)!= {'sha256','mode'} or type(value['mode']) is not int or not 0<=value['mode']<=0o777:
            raise ValueError('Invalid recovery entry: '+key)
        regular(journal/key)
        if sha(journal/key)!=value['sha256']:
            raise ValueError('Recovery checksum mismatch: '+key)
    # Validate the live database and its sidecars before any rollback write,
    # including replacement of config or the launcher.
    check_db_paths(mapping['database'])
    # The checksummed journal database is standalone. An additional WAL or
    # rollback journal is not part of the authenticated snapshot file set.
    if any(present(Path(str(journal/'database')+suffix)) for suffix in ('-wal','-shm','-journal')):
        raise ValueError('Unexpected recovery snapshot sidecar')
    with contextlib.closing(ro(journal/'database')) as c:
        db_check(c)
    old=json.loads((journal/'config').read_text())
    if not isinstance(old,dict) or not isinstance(old.get('base'),str) or not isinstance(old.get('instance'),str) or type(old.get('port')) is not int or not 1<=old['port']<=65535:
        raise ValueError('Invalid recovery configuration')
    return journal,mapping,entries,old


def complete(state):
    """All live writes already synced. Rename is the durable commit point."""
    journal=state/PENDING
    if journal.is_symlink() or not journal.is_dir():
        raise ValueError('Missing pending transaction')
    done=state/('.txn-completed-'+uuid.uuid4().hex)
    os.rename(journal,done)
    sync_dir(state)
    shutil.rmtree(done,ignore_errors=True)


def rollback(app,state,cfg,launcher):
    """Idempotent: validate every recovery input before modifying anything."""
    journal,mapping,entries,_=validated(app,state,cfg,launcher)
    for key,p in mapping.items():
        if key=='database':
            copy_db(journal/key,p)
        elif entries[key] is None:
            p.unlink(missing_ok=True)
            sync_dir(p.parent)
        else:
            atomic(p,(journal/key).read_bytes(),entries[key]['mode'])
    for key,p in mapping.items():
        if key=='database':
            with contextlib.closing(ro(p)) as c:
                db_check(c)
        elif entries[key] is None:
            if present(p):
                raise ValueError('Rollback failed to remove '+key)
        elif sha(p)!=entries[key]['sha256']:
            raise ValueError('Rollback verification failed: '+key)
    complete(state)


@contextlib.contextmanager
def data_access(state,db):
    """Fence supported direct database clients, including the MCP."""
    if Path(db)!=state/'library.sqlite3':
        # Explicit staging database, never the live destination.
        yield
        return
    state.mkdir(parents=True,exist_ok=True,mode=0o700)
    with (state/'data.lock').open('a') as lock:
        try:fcntl.flock(lock,fcntl.LOCK_SH|fcntl.LOCK_NB)
        except BlockingIOError as exc:raise ValueError('Libra maintenance active; retry after it finishes') from exc
        assert_idle(state)
        check_db_paths(Path(db))
        yield


def exclusive_data(state,stack):
    lock=stack.enter_context((state/'data.lock').open('a'))
    try:
        fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
    except BlockingIOError as exc:
        raise ValueError('A database client is active; close Libra/MCP and retry') from exc


def owned_pid(app,pid):
    p=Path('/proc')/str(pid)
    try:
        argv=[os.fsdecode(x) for x in (p/'cmdline').read_bytes().split(b'\0') if x]
        return p.stat().st_uid==os.getuid() and len(argv)==3 and Path(argv[0]).name.startswith('python') and Path(argv[1]).resolve()==(app/'server.py').resolve() and argv[2]=='serve'
    except (OSError,ValueError):
        return False


def terminate_server(app,pid,timeout=10000):
    if not hasattr(os,'pidfd_open') or not hasattr(signal,'pidfd_send_signal'):
        raise ValueError('Safe automatic stop requires Linux pidfd; stop server manually')
    try:
        fd=os.pidfd_open(pid)
    except OSError as exc:
        raise ValueError('Cannot obtain stable server handle; retry or stop manually') from exc
    try:
        poll=select.poll()
        poll.register(fd,select.POLLIN)
        if poll.poll(0) or not owned_pid(app,pid):
            raise ValueError('Server identity changed; no signal sent')
        try:
            signal.pidfd_send_signal(fd,signal.SIGTERM)
        except ProcessLookupError:
            pass
        if not poll.poll(timeout):
            raise ValueError('Server did not stop; no forced kill')
    finally:
        os.close(fd)


def recover():
    app,state,cfg,launcher=locations()
    with contextlib.ExitStack() as stack:
        launch=stack.enter_context((state/'launch.lock').open('a'))
        fcntl.flock(launch,fcntl.LOCK_EX)
        serve=stack.enter_context((state/'serve.lock').open('a'))
        fcntl.flock(serve,fcntl.LOCK_EX|fcntl.LOCK_NB)
        exclusive_data(state,stack)
        _,_,_,old=validated(app,state,cfg,launcher)
        if any(p.name.isdigit() and owned_pid(app,int(p.name)) for p in Path('/proc').iterdir()):
            raise ValueError('Stop Libra before recovery')
        with socket.socket() as sock:
            sock.settimeout(.5)
            if sock.connect_ex(('127.0.0.1',old['port']))==0:
                raise ValueError('Libra port is occupied; recovery refused')
        rollback(app,state,cfg,launcher)
    print('Interrupted transaction rolled back; previous installation and user data restored.')


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--recover',action='store_true',required=True)
    parser.add_argument('--yes',action='store_true')
    args=parser.parse_args()
    if not args.yes:
        parser.error('Close all Libra windows and MCP clients, then explicitly pass --yes')
    try:
        recover()
    except (OSError,ValueError,RuntimeError,sqlite3.Error) as e:
        raise SystemExit('Recovery refused: '+str(e))
