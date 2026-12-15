#!/usr/bin/env python3
"""Deploy tracked code to an existing Libra XDG installation; keep data local."""
import datetime, fcntl, hashlib, json, os, shutil, signal, sqlite3, subprocess, sys, tempfile, time, urllib.request
from pathlib import Path
REPO = Path(__file__).resolve().parent
NAMES = ('server.py','indexer.py','reader.html','reader.css','reader.mjs','template-v3.html','styles.css','core.js','views.js')
def xdg(key, fallback):
    p = Path(os.environ.get(key) or Path.home()/fallback)
    return p if p.is_absolute() else Path.home()/fallback
def digest(p): return hashlib.sha256(p.read_bytes()).hexdigest()
def atomic(p, data, mode=0o600):
    with tempfile.NamedTemporaryFile(dir=p.parent, delete=False) as f:
        f.write(data); tmp=Path(f.name)
    try: tmp.chmod(mode); os.replace(tmp,p)
    finally: tmp.unlink(missing_ok=True)
def main():
    app=xdg('XDG_DATA_HOME','.local/share')/'library'; state=xdg('XDG_STATE_HOME','.local/state')/'library'; cfg=xdg('XDG_CONFIG_HOME','.config')/'library/config.json'; db=state/'library.sqlite3'; receipt=state/'git-deployment.json'
    for p in (cfg,db,*(app/n for n in NAMES),app/'pdfjs/build/pdf.mjs',app/'pdfjs/build/pdf.worker.mjs',app/'pdfjs/web/pdf_viewer.css'):
        if not p.is_file() or p.is_symlink(): raise SystemExit('Existing Libra 4.3.1/4.3.2 required: '+str(p))
    version=(REPO/'VERSION').read_text().strip(); payload={n:(REPO/'app'/n).read_bytes() for n in NAMES}; desired={n:hashlib.sha256(b).hexdigest() for n,b in payload.items()}
    for n,b in payload.items():
        if n.endswith('.py'): compile(b,n,'exec')
    conf=json.loads(cfg.read_text()); url=f'http://127.0.0.1:{int(conf["port"])}/health'; opener=urllib.request.build_opener(urllib.request.ProxyHandler({}))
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
    with (state/'launch.lock').open('a') as lock:
        fcntl.flock(lock,fcntl.LOCK_EX)
        current={n:digest(app/n) for n in NAMES}
        known=json.loads(receipt.read_text())['hashes'] if receipt.is_file() else json.loads((REPO/'baseline-4.3.1.json').read_text())
        if current==desired:
            atomic(receipt,(json.dumps({'version':version,'hashes':desired},indent=2)+'\n').encode()); print('Already installed:',version);return
        if current!=known: raise SystemExit('Installed code differs from known baseline; no changes made. Keep local modifications and inspect first.')
        h=health(); procs=[p for p in Path('/proc').iterdir() if p.name.isdigit() and matches(p)]
        if h and (h.get('app')!='library-3' or h.get('instance')!=conf['instance'] or not procs): raise SystemExit('Unexpected service on Library port')
        if len(procs)>1:raise SystemExit('Multiple servers; stop them first')
        for p in procs:
            if not matches(p):raise SystemExit('Process changed; retry')
            os.kill(int(p.name),signal.SIGTERM)
            for _ in range(60):
                if not matches(p):break
                time.sleep(.1)
            else:raise SystemExit('Server did not stop')
        if health():raise SystemExit('Service still responding')
        if {n:digest(app/n) for n in NAMES}!=current:raise SystemExit('Files changed; retry')
        backup=state/'backups'/('git-'+datetime.datetime.now().strftime('%Y%m%d-%H%M%S-%f'));backup.mkdir(parents=True,mode=0o700)
        for n in NAMES:shutil.copy2(app/n,backup/n)
        shutil.copy2(cfg,backup/'config.json')
        with sqlite3.connect(db) as src,sqlite3.connect(backup/'library.sqlite3') as dst:
            src.backup(dst)
            if dst.execute('PRAGMA integrity_check').fetchone()[0]!='ok':raise RuntimeError('Invalid DB backup')
        try:
            for n,b in payload.items(): atomic(app/n,b)
            subprocess.run([sys.executable,'-c','import server;\nwith server.connect() as c:\n assert c.execute("PRAGMA quick_check").fetchone()[0]=="ok"\n server.load(c)'],cwd=app,check=True)
            atomic(receipt,(json.dumps({'version':version,'hashes':desired},indent=2)+'\n').encode())
        except BaseException:
            for n in NAMES:atomic(app/n,(backup/n).read_bytes())
            # Restore DB using SQLite backup API, not raw copying over WAL.
            with sqlite3.connect(backup/'library.sqlite3') as src,sqlite3.connect(db) as dst:src.backup(dst)
            raise
        print('Installed:',version,'\nBackup:',backup,'\nOpen: library')
if __name__=='__main__':main()
