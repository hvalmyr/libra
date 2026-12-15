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
MOVE_PENDING = '.libra-moves-pending.json'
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
    if present(state.parent/MOVE_PENDING):
        raise ValueError('Interrupted installation or retirement; run python3 app/recovery.py --recover --yes from trusted RC29+ source')
    if present(state/PENDING):
        raise ValueError('Interrupted Libra transaction; run library --recover --yes or python3 app/recovery.py --recover --yes from the trusted RC15+ checkout')


def sync_dir(p):
    fd = os.open(p, os.O_RDONLY | os.O_DIRECTORY)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


def durable_mkdir(p):
    p=Path(p)
    if p.is_symlink() or any(q.is_symlink() and not q.is_dir() for q in p.parents):
        raise ValueError('Unsafe directory: '+str(p))
    # Retry every parent entry, even when mkdir succeeded on an earlier
    # attempt and its fsync failed. Existing ancestors are not chmod'ed.
    def ensure(q):
        if q.parent!=q:ensure(q.parent)
        if not present(q):q.mkdir(mode=0o700,exist_ok=True)
        if q.is_symlink() or not q.is_dir():raise ValueError('Unsafe directory: '+str(q))
        if q.parent!=q:sync_dir(q.parent)
    ensure(p.resolve())
    if p.is_symlink() or not p.is_dir():raise ValueError('Unsafe directory: '+str(p))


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


def mountinfo_bytes():
    return Path('/proc/self/mountinfo').read_bytes()


class NamespaceRoot:
    """An nsfs root is not a filesystem-relative directory coordinate."""
    def __init__(self, value):
        self.value=value


def parse_mountinfo(raw):
    """Linux mount topology, with opaque roots for namespace files."""
    def path_field(field):
        escapes={b'040':b' ',b'011':b'\t',b'012':b'\n',b'134':b'\\'}
        if re.search(rb'\\(?!040|011|012|134)',field):
            raise ValueError('Invalid mountinfo escape')
        decoded=os.fsdecode(re.sub(rb'\\(040|011|012|134)',lambda m:escapes[m[1]],field))
        p=Path(decoded)
        if not p.is_absolute() or str(p)!=decoded or '..' in p.parts or '\x00' in decoded:
            raise ValueError('Invalid mountinfo path')
        return p
    entries={}
    for line in raw.splitlines():
        fields=line.split(b' ')
        try:sep=fields.index(b'-',6)
        except ValueError:raise ValueError('Malformed Linux mountinfo') from None
        if sep<6 or len(fields)!=sep+4 or not all(fields) or not re.fullmatch(rb'\d+:\d+',fields[2]):
            raise ValueError('Malformed Linux mountinfo')
        if not all(re.fullmatch(rb'\d+',fields[i]) for i in (0,1)):
            raise ValueError('Invalid mount ID')
        mid=int(fields[0]);device=tuple(map(int,fields[2].split(b':')))
        if mid in entries:raise ValueError('Duplicate mount ID')
        point=path_field(fields[4])
        if fields[sep+1]==b'nsfs':
            # Kernel namespace dentries can be named e.g. net:[4026532936].
            # Allow only known namespace identifier grammar, and never
            # reinterpret such an identifier as an ordinary relative path.
            if re.fullmatch(rb'(?:net|mnt|uts|ipc|pid|user|cgroup|time|pid_for_children|time_for_children):\[[0-9]+\]',fields[3]):
                root=NamespaceRoot(os.fsdecode(fields[3]))
            else:
                root=NamespaceRoot(str(path_field(fields[3])))
        else:
            root=path_field(fields[3])
        entries[mid]=(device,root,point)
    if not entries:raise ValueError('Empty Linux mountinfo')
    return entries


def require_spatial_mounts(paths,mounts):
    # Do not discard namespace mounts, including covered/stacked records.
    # A namespace file in or above a checked tree cannot be projected as
    # a directory; the safe action is refusal, not guessing a coordinate.
    for _,root,point in mounts.values():
        if isinstance(root,NamespaceRoot) and any(
                p.is_relative_to(point) or point.is_relative_to(p) for p in paths):
            raise ValueError('Non-spatial namespace mount intersects checked path')


def mount_identity(p):
    """An open descriptor identifies the actual visible mount, even if stacked."""
    fd=os.open(p,os.O_PATH|os.O_CLOEXEC)
    try:
        info=os.fstat(fd)
        raw=Path('/proc/self/fdinfo')/str(fd)
        # A missing fdinfo is not a missing filesystem path; never skip it
        # and infer safety from a more distant ancestor.
        try:contents=raw.read_bytes()
        except OSError as exc:raise ValueError('Cannot read descriptor mount ID') from exc
        ids=re.findall(rb'^mnt_id:\s*(\d+)\s*$',contents,re.M)
        if len(ids)!=1:raise ValueError('Missing or ambiguous descriptor mount ID')
        return info,int(ids[0])
    finally:os.close(fd)



# Missing legacy setting is distinct from an explicitly local (null) root.
AUTO_LIBRARY_MOUNT = object()

def library_mount(root, configured=AUTO_LIBRARY_MOUNT):
    """Validate the actual visible mount of the root, not just its parent.

    Missing legacy metadata is inferred conservatively for conventional
    removable-volume paths. Null means the visible root filesystem.
    Mount IDs are compared within one static namespace snapshot; this is
    not persistent filesystem UUID authentication.
    """
    root=Path(root).resolve()
    raw=mountinfo_bytes()
    mounts=parse_mountinfo(raw)
    require_spatial_mounts((root,),mounts)

    def visible(path):
        info,mid=mount_identity(path)
        if mid not in mounts:raise ValueError('Library mount missing from mountinfo')
        device,fsroot,point=mounts[mid]
        if isinstance(fsroot,NamespaceRoot):raise ValueError('Non-spatial namespace mount cannot hold library')
        if (os.major(info.st_dev),os.minor(info.st_dev))!=device or not path.is_relative_to(point):
            raise ValueError('Inconsistent library mount topology')
        candidates=[q for _,_,q in mounts.values() if path.is_relative_to(q)]
        if not candidates or len(point.parts)!=max(len(q.parts) for q in candidates) or str(fsroot).endswith(' (deleted)'):
            raise ValueError('Ambiguous library mount topology')
        return mid,point

    # Installation may validate a not-yet-created root. Only ENOENT may
    # select an ancestor; fdinfo errors or inconsistent evidence must fail.
    ancestor=root
    while True:
        try:root_id,root_point=visible(ancestor);break
        except FileNotFoundError:
            if ancestor==ancestor.parent:raise
            ancestor=ancestor.parent
    if any(root.is_relative_to(q) and len(q.parts)>len(root_point.parts) for _,_,q in mounts.values()):
        raise ValueError('Cannot verify library mount ancestry')

    boundary=None
    for prefix in (Path('/mnt'),Path('/media')):
        if root.is_relative_to(prefix) and root!=prefix:
            parts=root.relative_to(prefix).parts
            boundary=prefix/parts[0]
            # Standard Linux desktop layout /media/<login>/<volume>.
            if prefix==Path('/media'):
                import pwd
                if parts[0]==pwd.getpwuid(os.getuid()).pw_name and len(parts)>1:
                    boundary=boundary/parts[1]
            break

    if configured is AUTO_LIBRARY_MOUNT:
        # Never infer a mounted /mnt or /media parent as the absent volume.
        # If both the conventional volume and a deeper mount are visible,
        # legacy metadata cannot authorize switching to that deeper mount.
        if boundary is not None:
            if root_point!=boundary:
                raise ValueError('Required library volume is not mounted or legacy mount is ambiguous')
            configured=str(boundary)
        else:
            configured=None if root_point==Path('/') else str(root_point)

    if configured is None:
        if boundary is not None:
            raise ValueError('Required library volume is not mounted or configuration is ambiguous')
        point=Path('/')
    else:
        if not isinstance(configured,str):raise ValueError('Invalid library mount setting')
        point=Path(configured)
        if not point.is_absolute() or point==Path('/') or str(point)!=configured or point.resolve()!=point or not root.is_relative_to(point):
            raise ValueError('Invalid library mount setting')
        if boundary is not None and not point.is_relative_to(boundary):
            raise ValueError('Required library volume is not mounted or configuration is ambiguous')
    if not point.is_dir():
        raise ValueError('Required library volume is not mounted')
    expected_id,expected_point=visible(point)
    if expected_point!=point:
        raise ValueError('Required library volume is not mounted')
    if (root_id,root_point)!=(expected_id,point):
        raise ValueError('Library root is on an unexpected visible mount')
    if mountinfo_bytes()!=raw:raise ValueError('Library mount topology changed')
    return configured

def require_disjoint(paths,message='Overlapping installation paths',*,moving=False):
    """Prove disjointness in the static Linux mount namespace or fail closed.

    Each visible ancestor contributes its inode and its filesystem-relative
    coordinate (mount root + path relative to the visible mountpoint). The
    latter catches a bind of a proper descendant whose inode is absent from
    the other path's namespace ancestor chain. Keep the existing inode checks.
    """
    paths=tuple(Path(p) for p in paths)
    def prefix(a,b):
        return len(a)<=len(b) and b[:len(a)]==a
    try:
        canonical=[p.resolve() for p in paths]
        raw=mountinfo_bytes()
        mounts=parse_mountinfo(raw)
        require_spatial_mounts(canonical,mounts)
        cache={}
        def projections(p):
            result=[]
            for ancestor in (p,*p.parents):
                if ancestor not in cache:
                    try:info,mid=mount_identity(ancestor)
                    except FileNotFoundError:
                        cache[ancestor]=None;continue
                    if mid not in mounts:raise ValueError('Descriptor mount missing from mountinfo')
                    device,root,point=mounts[mid]
                    if isinstance(root,NamespaceRoot):raise ValueError('Non-spatial namespace mount cannot be projected')
                    if (os.major(info.st_dev),os.minor(info.st_dev))!=device or not ancestor.is_relative_to(point):
                        raise ValueError('Descriptor and mountinfo disagree')
                    if str(root).endswith(' (deleted)'):
                        raise ValueError('Detached filesystem root')
                    candidates=[q for _,_,q in mounts.values() if ancestor.is_relative_to(q)]
                    if not candidates or len(point.parts)!=max(len(q.parts) for q in candidates):
                        raise ValueError('Ambiguous visible mount ancestry')
                    cache[ancestor]=((info.st_dev,info.st_ino),device,root/ancestor.relative_to(point),point)
                item=cache[ancestor]
                if item is not None:
                    inode,device,coord,point=item
                    if not result and any(p.is_relative_to(q) and len(q.parts)>len(point.parts) for _,_,q in mounts.values()):
                        raise ValueError('Cannot verify mount ancestry of missing path')
                    suffix=p.relative_to(ancestor).parts
                    result.append((inode,suffix,device,(coord.joinpath(*suffix)).parts))
            if not result:raise ValueError('No verifiable ancestor')
            return result
        views=[projections(p) for p in canonical]
        if moving and any(q.is_relative_to(p) for p in canonical for _,_,q in mounts.values()):
            raise ValueError('Lifecycle member contains or is a mountpoint')
        if mountinfo_bytes()!=raw:raise ValueError('Mount topology changed during preflight')
    except (OSError,ValueError,RuntimeError,AttributeError) as exc:
        raise ValueError('Cannot prove disjoint paths from Linux mount topology: '+str(exc)) from exc
    for i,a in enumerate(canonical):
        for j in range(i):
            b=canonical[j]
            if a.is_relative_to(b) or b.is_relative_to(a) or any(
                ia==ib and (prefix(sa,sb) or prefix(sb,sa)) or
                da==db and (prefix(ca,cb) or prefix(cb,ca))
                for ia,sa,da,ca in views[i] for ib,sb,db,cb in views[j]
            ):
                raise ValueError(message+': '+str(paths[i])+' / '+str(paths[j]))


def check_paths(app,state,cfg,launcher):
    require_disjoint((app,state,cfg.parent,launcher))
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
        manifest={'format':2,'kind':kind,'entries':entries,'helper_sha256':sha(temp/'recover.py'),
                  'location_digest':rollback_location_digest(app,state,cfg,launcher)}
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
    if not isinstance(manifest,dict) or manifest.get('format')!=2:
        raise ValueError('Unbound legacy rollback journal; automatic recovery refused. Preserve the journal and obtain verified manual recovery.')
    if set(manifest)!={'format','kind','entries','helper_sha256','location_digest'} or manifest['location_digest']!=rollback_location_digest(app,state,cfg,launcher):
        raise ValueError('Rollback journal belongs to different installation locations')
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
    assert_idle(state)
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


def move_marker(state):
    return state.parent/MOVE_PENDING


@contextlib.contextmanager
def move_lock(state):
    durable_mkdir(state.parent)
    if state.parent.is_symlink():raise ValueError('Unsafe state parent')
    fd=os.open(state.parent/'.libra-moves.lock',os.O_CREAT|os.O_RDWR|os.O_NOFOLLOW|os.O_NONBLOCK,0o600)
    with os.fdopen(fd,'rb+') as lock:
        if not stat.S_ISREG(os.fstat(lock.fileno()).st_mode):raise ValueError('Unsafe lifecycle lock')
        fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        yield


def move_pairs(app,state,cfg,launcher,kind,token,shortcut=False):
    if kind=='install':
        if not isinstance(token,str) or not re.fullmatch(r'[0-9a-f]{32}',token) or shortcut:
            raise ValueError('Invalid installation journal')
        targets=[app,cfg.parent,state,launcher]
        pairs=[(p.with_name('.libra-stage-'+token+'-'+key),p) for key,p in zip(('app','config','state','launcher'),targets)]
    elif kind in ('retire','reactivate') and token is None:
        targets=[app,launcher]
        if shortcut:targets.append(app.parent/'applications/libra-local.desktop')
        pairs=[(p,p.with_name(p.name+'.libra-retired')) for p in targets]
        if kind=='reactivate':pairs=[(b,a) for a,b in pairs]
    else:raise ValueError('Invalid lifecycle journal kind')
    paths=[p for pair in pairs for p in pair]
    require_disjoint(paths,'Overlapping lifecycle paths',moving=True)
    if kind!='install':
        require_disjoint([*paths,state,cfg.parent],'Lifecycle paths overlap preserved data')
    for p in paths:
        if p.parent.is_symlink() or not p.parent.is_dir():
            raise ValueError('Unsafe lifecycle parent: '+str(p.parent))
    return pairs


def move_identity(p):
    info=p.lstat()
    kind='directory' if stat.S_ISDIR(info.st_mode) else 'file' if stat.S_ISREG(info.st_mode) else None
    if kind is None:raise ValueError('Unsafe lifecycle member: '+str(p))
    result={'device':info.st_dev,'inode':info.st_ino,'kind':kind}
    if kind=='file':result['sha256']=sha(p)
    return result


def begin_moves(app,state,cfg,launcher,kind,token=None,shortcut=False):
    assert_idle(state)
    pairs=move_pairs(app,state,cfg,launcher,kind,token,shortcut)
    identities=[]
    for index,(a,b) in enumerate(pairs):
        if present(b):raise ValueError('Occupied lifecycle destination: '+str(b))
        identity=move_identity(a)
        if identity['kind']!=move_kind(kind,index):raise ValueError('Invalid lifecycle member type')
        identities.append(identity)
        sync_dir(a.parent)
    members=[a for a,b in pairs]
    validate_move_payload(kind,members,state,cfg,app,launcher,shortcut)
    manifest={'format':2,'kind':kind,'token':token,'shortcut':shortcut,'identities':identities,
              'location_digest':location_digest(app,state,cfg,launcher),
              'install_digest':install_digest(members) if kind=='install' else None}
    atomic(move_marker(state),json.dumps(manifest,sort_keys=True).encode()+b'\n')


def move_kind(kind,index):
    return 'directory' if index==0 or kind=='install' and index<3 else 'file'


def validate_move_payload(kind,current,state,cfg,active_app,active_launcher,shortcut):
    if kind=='install':
        app,config_dir,db_dir,launcher=current
        config=config_dir/'config.json'
    else:
        app,launcher=current[:2]
        db_dir=state;config=cfg
    regular(config)
    conf=json.loads(config.read_text())
    if not isinstance(conf,dict) or not isinstance(conf.get('base'),str) or not isinstance(conf.get('instance'),str) or type(conf.get('port')) is not int or not 1<=conf['port']<=65535:
        raise ValueError('Invalid lifecycle configuration')
    receipt=db_dir/'git-deployment.json';regular(receipt)
    record=json.loads(receipt.read_text())
    hashes=record.get('hashes') if isinstance(record,dict) else None
    if not isinstance(hashes,dict) or set(hashes)!=APP_NAMES:raise ValueError('Invalid lifecycle receipt')
    for name,digest in hashes.items():
        member=app/name;regular(member)
        if sha(member)!=digest:raise ValueError('Lifecycle source changed: '+name)
    regular(launcher)
    if sha(launcher)!=record.get('launcher_hash'):raise ValueError('Lifecycle launcher changed')
    if shortcut:
        regular(current[2])
        if current[2].read_bytes() not in desktop_contents(active_launcher,active_app,actual_app=app):
            raise ValueError('Unrecognized managed desktop shortcut; not publishing')
    if kind=='install':
        for name in ('build/pdf.mjs','build/pdf.worker.mjs'):
            member=app/'pdfjs'/name;regular(member)
            if not member.stat().st_size:raise ValueError('Missing PDF.js member')
        if not any((app/'pdfjs'/name).is_file() and not (app/'pdfjs'/name).is_symlink() and (app/'pdfjs'/name).stat().st_size for name in ('web/pdf_viewer.css','web/viewer.css')):
            raise ValueError('Missing PDF.js stylesheet')
        db=db_dir/'library.sqlite3'
        if any(present(Path(str(db)+suffix)) for suffix in ('-wal','-shm','-journal')):raise ValueError('Unexpected staged database sidecar')
        with contextlib.closing(ro(db)) as c:db_check(c)


def desktop_contents(launcher,app,actual_app=None):
    executable=str(launcher)
    if any(ch in executable for ch in ('\n','\r','\\','"','$',chr(96),'%')):raise ValueError('Unsupported desktop launcher path; use terminal launcher')
    legacy=('[Desktop Entry]\nType=Application\nName=Либра.\nName[en]=Libra\nComment=Local personal library\nExec="'+executable+'"\nTerminal=false\nCategories=Education;Office;\nIcon=accessories-dictionary\n').encode()
    icon=app/'libra.svg'
    regular((actual_app if actual_app is not None else app)/'libra.svg')
    if any(ch in str(icon) for ch in ('\n','\r','\\')):raise ValueError('Invalid installed Libra icon')
    contents=legacy.replace(b'Icon=accessories-dictionary\n',('Icon='+str(icon)+'\nStartupWMClass=127.0.0.1_libra-desktop\nActions=Browser;\n\n[Desktop Action Browser]\nName=Open in browser\nName[ru]=Открыть в браузере\nExec="'+executable+'" --browser\n').encode())
    return legacy,contents

def install_digest(members):
    """Bind the complete staged payload, not just receipt-listed source files."""
    h=hashlib.sha256()
    def feed(entry):
        h.update(json.dumps(entry,ensure_ascii=True,separators=(',',':')).encode()+b'\n')
    def walk(p,rel,index):
        info=p.lstat()
        mode=stat.S_IMODE(info.st_mode)
        if stat.S_ISDIR(info.st_mode):
            feed([index,rel,'dir',mode])
            for child in sorted(p.iterdir(),key=lambda x:x.name):
                walk(child,rel+'/'+child.name,index)
        elif stat.S_ISREG(info.st_mode):
            feed([index,rel,'file',mode,info.st_size,sha(p)])
        else:raise ValueError('Unsafe staged installation member: '+str(p))
    for index,p in enumerate(members):walk(p,'.',index)
    return h.hexdigest()


def binding_digest(paths,anchors):
    identities=[]
    for p in anchors:
        info=p.stat()
        if not stat.S_ISDIR(info.st_mode):raise ValueError('Invalid installation directory')
        identities.append([str(p.resolve()),info.st_dev,info.st_ino])
    value=[[str(p.resolve()) for p in paths],identities]
    return hashlib.sha256(json.dumps(value,separators=(',',':')).encode()).hexdigest()


def location_digest(app,state,cfg,launcher):
    return binding_digest((app,state,cfg,launcher),(app.parent,state.parent,cfg.parent.parent,launcher.parent))


def rollback_location_digest(app,state,cfg,launcher):
    return binding_digest((app,state,cfg,launcher),(app,state,cfg.parent,launcher.parent))


def read_moves(app,state,cfg,launcher):
    marker=move_marker(state);regular(marker)
    if marker.stat().st_size>16384:raise ValueError('Oversized lifecycle journal')
    m=json.loads(marker.read_text())
    if not isinstance(m,dict) or set(m)!={'format','kind','token','shortcut','identities','location_digest','install_digest'} or m['format']!=2 or type(m['shortcut']) is not bool or m['location_digest']!=location_digest(app,state,cfg,launcher):
        raise ValueError('Invalid lifecycle journal or changed XDG locations')
    pairs=move_pairs(app,state,cfg,launcher,m['kind'],m['token'],m['shortcut'])
    identities=m['identities']
    if not isinstance(identities,list) or len(identities)!=len(pairs):raise ValueError('Invalid lifecycle member set')
    pending=[];members=[]
    for index,((a,b),expected) in enumerate(zip(pairs,identities)):
        kind=move_kind(m['kind'],index)
        fields={'device','inode','kind'}|({'sha256'} if kind=='file' else set())
        if not isinstance(expected,dict) or set(expected)!=fields or expected['kind']!=kind or any(type(expected[k]) is not int or expected[k]<0 for k in ('device','inode')):
            raise ValueError('Invalid lifecycle identity')
        if present(a)==present(b):raise ValueError('Missing or conflicting lifecycle member: '+str(a))
        current=a if present(a) else b
        if move_identity(current)!=expected:raise ValueError('Lifecycle member identity changed: '+str(current))
        members.append(current)
        if current==a:pending.append((a,b,expected))
    if m['kind']=='install':
        if m['install_digest']!=install_digest(members):raise ValueError('Staged installation payload checksum mismatch')
    elif m['install_digest'] is not None:raise ValueError('Unexpected installation digest')
    validate_move_payload(m['kind'],members,state,cfg,app,launcher,m['shortcut'])
    return m,pairs,pending


def finish_moves(app,state,cfg,launcher):
    # Validate the entire move set before performing any additional rename.
    _,pairs,pending=read_moves(app,state,cfg,launcher)
    for a,b,expected in pending:
        if present(b) or move_identity(a)!=expected:raise ValueError('Lifecycle paths changed; recovery refused')
        a.rename(b)
        sync_dir(b.parent)
    _,_,remaining=read_moves(app,state,cfg,launcher)
    if remaining:raise ValueError('Incomplete lifecycle transaction')
    for a,b in pairs:sync_dir(b.parent)
    move_marker(state).unlink()
    sync_dir(state.parent)


def recover_moves(app,state,cfg,launcher):
    m,_,_=read_moves(app,state,cfg,launcher)
    if present(state/PENDING):raise ValueError('Conflicting data rollback journal')
    if m['kind']=='install':
        # No previously installed server exists; the durable external marker
        # fences current launch and database entry points until publication ends.
        finish_moves(app,state,cfg,launcher)
    else:
        with contextlib.ExitStack() as stack:
            for name in ('launch.lock','serve.lock'):
                lock=stack.enter_context((state/name).open('a'))
                fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
            exclusive_data(state,stack)
            old=json.loads(cfg.read_text())
            if type(old.get('port')) is not int or not 1<=old['port']<=65535:raise ValueError('Invalid configuration')
            if any(p.name.isdigit() and (owned_pid(app,int(p.name)) or owned_pid(app.with_name(app.name+'.libra-retired'),int(p.name))) for p in Path('/proc').iterdir()):
                raise ValueError('Stop Libra before lifecycle recovery')
            with socket.socket() as sock:
                sock.settimeout(.5)
                if sock.connect_ex(('127.0.0.1',old['port']))==0:raise ValueError('Libra port is occupied')
            finish_moves(app,state,cfg,launcher)
    print('Interrupted lifecycle operation completed; library books preserved.')


def recover():
    app,state,cfg,launcher=locations()
    # Refuse wrong locations and unbound legacy journals before opening locks.
    if present(move_marker(state)):read_moves(app,state,cfg,launcher)
    else:validated(app,state,cfg,launcher)
    with move_lock(state):
        if present(move_marker(state)):
            recover_moves(app,state,cfg,launcher)
            return
        recover_data(app,state,cfg,launcher)


def recover_data(app,state,cfg,launcher):
    validated(app,state,cfg,launcher)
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
