#!/usr/bin/env python3
"""Deploy tracked code to an existing Libra XDG installation; keep data local."""
import argparse, contextlib, socket, datetime, fcntl, hashlib, json, os, shutil, signal, sqlite3, subprocess, sys, tempfile, time, urllib.request
from pathlib import Path
REPO = Path(__file__).resolve().parent
BASE_NAMES = ('server.py','indexer.py','reader.html','reader.css','reader.mjs','template-v3.html','styles.css','core.js','views.js')
NEW_NAMES = ('ebook.py','ebook.html','ebook.mjs','annotations.mjs','library_features.py','outline_ai.py','reading_stats.py','reading-stats.mjs','reader-history.mjs','reader-extras.mjs','workspace.html','workspace.mjs','study_tools.py','study-tools.mjs','pdf_ink.py','pdf-ink.mjs','lifecycle.py','maintenance_gui.py','libra.svg','ui.css','recovery.py')
NAMES = BASE_NAMES+NEW_NAMES
def xdg(key, fallback):
    p = Path(os.environ.get(key) or Path.home()/fallback)
    return p if p.is_absolute() else Path.home()/fallback
def digest(p): return hashlib.sha256(p.read_bytes()).hexdigest()
def blob_digest(p):
    data=p.read_bytes()
    return hashlib.sha1(b"blob "+str(len(data)).encode()+b"\0"+data).hexdigest()
def atomic(p, data, mode=0o600):
    with tempfile.NamedTemporaryFile(dir=p.parent, delete=False) as f:
        f.write(data); tmp=Path(f.name)
    try: tmp.chmod(mode); os.replace(tmp,p)
    finally: tmp.unlink(missing_ok=True)
def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--install',action='store_true',help='Clean installation (interactive if paths are omitted)')
    parser.add_argument('--library-root')
    parser.add_argument('--pdfjs-dir')
    args=parser.parse_args()
    sys.path.insert(0,str(REPO/'app'))
    import lifecycle, recovery
    if frozenset(NAMES)!=recovery.APP_NAMES:raise SystemExit('Recovery allowlist mismatch')
    try:lifecycle.verify_bundle(REPO,NAMES)
    except (OSError,ValueError) as e:raise SystemExit('Bundle verification failed: '+str(e))
    if args.install:
        sys.path.insert(0,str(REPO/'app'))
        import lifecycle
        try:lifecycle.install(REPO,NAMES,args.library_root,args.pdfjs_dir)
        except (OSError,ValueError,subprocess.CalledProcessError,EOFError) as e:raise SystemExit('Installation failed: '+str(e))
        return
    if args.library_root or args.pdfjs_dir:parser.error('Paths require --install')
    app=xdg('XDG_DATA_HOME','.local/share')/'library'; state=xdg('XDG_STATE_HOME','.local/state')/'library'; cfg=xdg('XDG_CONFIG_HOME','.config')/'library/config.json'; db=state/'library.sqlite3'; receipt=state/'git-deployment.json'
    launcher=Path.home()/'.local/bin/library'
    recovery.assert_idle(state)
    if any(p.is_symlink() for p in (app,state,cfg.parent,receipt)):raise SystemExit('Unsafe installation path')
    if launcher.is_symlink() or (launcher.exists() and not launcher.is_file()): raise SystemExit('Unexpected launcher path: '+str(launcher))
    for p in (cfg,db,*(app/n for n in BASE_NAMES),app/'pdfjs/build/pdf.mjs',app/'pdfjs/build/pdf.worker.mjs'):
        if not p.is_file() or p.is_symlink(): raise SystemExit('Existing Libra 4.3.1/4.3.2 required: '+str(p))
    if not any((app/name).is_file() and not (app/name).is_symlink() for name in ('pdfjs/web/pdf_viewer.css','pdfjs/web/viewer.css')):raise SystemExit('Existing PDF.js viewer stylesheet missing')
    def installed_hashes():
        result={}
        for n in NAMES:
            p=app/n
            if p.is_symlink() or (p.exists() and not p.is_file()):
                raise SystemExit('Unexpected installed file: '+str(p))
            if p.is_file():result[n]=digest(p)
            elif n in BASE_NAMES:raise SystemExit('Missing installed file: '+str(p))
        return result
    version=(REPO/'VERSION').read_text().strip(); payload={n:(REPO/'app'/n).read_bytes() for n in NAMES}; desired={n:hashlib.sha256(b).hexdigest() for n,b in payload.items()}
    launcher_data=(REPO/'launcher.py').read_bytes()
    launcher_hash=hashlib.sha256(launcher_data).hexdigest()
    compile(launcher_data,'launcher.py','exec')
    for n,b in payload.items():
        if n.endswith('.py'): compile(b,n,'exec')
    baseline432=json.loads((REPO/'baseline-4.3.2-blobs.json').read_text())
    def record():
        recovery.atomic(receipt,(json.dumps({'version':version,'hashes':desired,'launcher_hash':launcher_hash,'repository':str(REPO)},indent=2)+'\n').encode())

    conf=lifecycle.read_config(cfg); url=f'http://127.0.0.1:{int(conf["port"])}/health'; opener=urllib.request.build_opener(urllib.request.ProxyHandler({}))
    def health():
        try:
            with opener.open(url,timeout=.6) as r: return json.load(r)
        except (OSError,ValueError): return None
    def matches(proc):
        try:
            if proc.stat().st_uid!=os.getuid():return False
            argv=[os.fsdecode(x) for x in (proc/'cmdline').read_bytes().split(b'\0') if x]
            return len(argv)==3 and Path(argv[1]).resolve()==(app/'server.py').resolve() and argv[2]=='serve' and Path(argv[0]).name.startswith('python')
        except (OSError,ValueError): return False
    with contextlib.ExitStack() as stack:
        lock=stack.enter_context((state/'launch.lock').open('a'))
        fcntl.flock(lock,fcntl.LOCK_EX)
        recovery.assert_idle(state)
        if lifecycle.read_config(cfg)!=conf:raise SystemExit('Configuration changed; retry')
        current=installed_hashes()
        previous=json.loads(receipt.read_text()) if receipt.is_file() else {}
        known=previous.get('hashes',json.loads((REPO/'baseline-4.3.1.json').read_text()))
        if current!=desired and current!=known and not (not previous and set(current)==set(BASE_NAMES) and all(blob_digest(app/n)==baseline432[n] for n in BASE_NAMES)):
            raise SystemExit('Installed code differs from known baseline; no changes made. Keep local modifications and inspect first.')
        old_launcher=launcher.read_bytes() if launcher.exists() else None
        old_mode=launcher.stat().st_mode & 0o777 if launcher.exists() else 0o700
        if launcher.exists() and digest(launcher) not in (launcher_hash,previous.get('launcher_hash')) and blob_digest(launcher)!=baseline432['launcher.py']:
            raise SystemExit('Installed launcher differs from known baseline; no changes made: '+str(launcher))
        if current==desired and old_launcher==launcher_data and old_mode&0o100:
            if previous.get('version')==version and previous.get('hashes')==desired and previous.get('launcher_hash')==launcher_hash and previous.get('repository')==str(REPO):
                print('Already installed:',version);return
        launcher.parent.mkdir(parents=True,exist_ok=True)
        h=health(); procs=[p for p in Path('/proc').iterdir() if p.name.isdigit() and matches(p)]
        if h and (h.get('app')!='library-3' or h.get('instance')!=conf['instance'] or not procs): raise SystemExit('Unexpected service on Library port')
        if procs:raise SystemExit('Close all Libra windows, save changes and run library --stop before deploying. No server was stopped.')
        serve=stack.enter_context((state/'serve.lock').open('a'))
        try:fcntl.flock(serve,fcntl.LOCK_EX|fcntl.LOCK_NB)
        except BlockingIOError:raise SystemExit('Server or maintenance still active; retry')
        recovery.exclusive_data(state,stack)
        recovery.assert_idle(state)
        if lifecycle.port_busy(conf):raise SystemExit('Library port still occupied; no changes made')
        if lifecycle.read_config(cfg)!=conf:raise SystemExit('Configuration changed; retry')
        if installed_hashes()!=current or launcher.is_symlink() or (launcher.read_bytes() if launcher.exists() else None)!=old_launcher:raise SystemExit('Files changed; retry')
        recovery.check_db_paths(db,required=True)
        backup_root=state/'backups';backup_root.mkdir(mode=0o700,exist_ok=True)
        if backup_root.is_symlink() or not backup_root.is_dir():raise SystemExit('Unsafe backup directory')
        recovery.sync_dir(state)
        backup=backup_root/('git-'+datetime.datetime.now().strftime('%Y%m%d-%H%M%S-%f'));backup.mkdir(mode=0o700)
        for n in current:shutil.copy2(app/n,backup/n)
        shutil.copy2(cfg,backup/'config.json')
        if old_launcher is not None: shutil.copy2(launcher,backup/'launcher.py')
        if receipt.is_file():shutil.copy2(receipt,backup/'git-deployment.json')
        recovery.copy_db(db,backup/'library.sqlite3',snapshot=True)
        recovery.begin(app,state,cfg,launcher,'update')
        try:
            # Install fail-closed entry points first, before any database mutation.
            for n in ('recovery.py','server.py'):
                recovery.atomic(app/n,payload[n])
            recovery.atomic(launcher,launcher_data,0o700)
            for n,b in payload.items():
                if n not in ('recovery.py','server.py'):
                    recovery.atomic(app/n,b)
            with tempfile.TemporaryDirectory(dir=state,prefix='.upgrade-stage-') as tmp:
                staged=Path(tmp)/'migration.sqlite3'
                recovery.copy_db(db,staged,snapshot=True)
                subprocess.run([sys.executable,'-c','import server,sys;from pathlib import Path;server.DB=Path(sys.argv[1]);\nwith server.connect() as c:\n assert c.execute("PRAGMA quick_check").fetchone()[0]=="ok"\n server.load(c)',str(staged)],cwd=app,check=True)
                recovery.copy_db(staged,db)
            record()
            if installed_hashes()!=desired or digest(launcher)!=launcher_hash:
                raise RuntimeError('Installed code verification failed')
        except BaseException:
            recovery.rollback(app,state,cfg,launcher)
            raise
        recovery.complete(state)
        print('Installed:',version,'\nBackup:',backup,'\nOpen: library')
if __name__=='__main__':main()
