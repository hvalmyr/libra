#!/usr/bin/env python3
import argparse,fcntl,json,os,subprocess,sys,time,urllib.request
from pathlib import Path

def xdg(k,f):
    p=Path(os.environ.get(k,'') or Path.home()/f);return p if p.is_absolute() else Path.home()/f

ORIGINS = {"git@github.com:hvalmyr/libra.git", "https://github.com/hvalmyr/libra.git", "https://github.com/hvalmyr/libra", "ssh://git@github.com/hvalmyr/libra.git"}

def update(state):
    receipt = state / "git-deployment.json"
    try:
        repo = Path(json.loads(receipt.read_text())["repository"])
    except (OSError, ValueError, KeyError, TypeError):
        raise SystemExit("Run python3 deploy.py from your Libra checkout first.")
    if not repo.is_absolute() or not (repo / ".git").exists():
        raise SystemExit("Git checkout missing. For a bundle installation, unpack a trusted newer bundle and run its deploy.py to update.")
    def git(*args):
        return subprocess.check_output(["git", "-C", str(repo), *args], text=True).strip()
    def clean():
        if git("status", "--porcelain", "--untracked-files=all"):
            raise SystemExit("Working tree is not clean; commit or move local changes first.")
    with (state / "update.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        if git("symbolic-ref", "--short", "HEAD") != "main":
            raise SystemExit("Switch to main before updating.")
        if git("remote", "get-url", "origin") not in ORIGINS:
            raise SystemExit("Unexpected origin; update cancelled.")
        clean()
        # Fetch explicitly: do not merge an arbitrary upstream or create a merge commit.
        subprocess.run(["git", "-C", str(repo), "fetch", "--no-tags", "origin", "refs/heads/main"], check=True)
        target = git("rev-parse", "FETCH_HEAD")
        clean()
        subprocess.run(["git", "-C", str(repo), "merge-base", "--is-ancestor", "HEAD", target], check=True)
        subprocess.run(["git", "-C", str(repo), "merge", "--ff-only", target], check=True)
        clean()
        if git("rev-parse", "HEAD") != target or git("symbolic-ref", "--short", "HEAD") != "main":
            raise SystemExit("Unexpected checkout revision; deployment cancelled.")
        subprocess.run([sys.executable, str(repo / "deploy.py")], cwd=repo, check=True)

def main():
    if len(sys.argv)>1 and sys.argv[1]=='--data-dialog':
        app=xdg('XDG_DATA_HOME','.local/share')/'library'
        os.execv(sys.executable,[sys.executable,str(app/'maintenance_gui.py'),*sys.argv[2:]])
    if len(sys.argv)>1 and sys.argv[1] in ('--backup','--export','--restore','--import','--relocate','--stop','--desktop'):
        app=xdg('XDG_DATA_HOME','.local/share')/'library'
        os.execv(sys.executable,[sys.executable,str(app/'lifecycle.py'),*sys.argv[1:]])
    p=argparse.ArgumentParser();g=p.add_mutually_exclusive_group();g.add_argument('--refresh',action='store_true');g.add_argument('--legacy',action='store_true');g.add_argument('--update',action='store_true');a=p.parse_args()
    app=xdg('XDG_DATA_HOME','.local/share')/'library';state=xdg('XDG_STATE_HOME','.local/state')/'library';cfg=json.loads((xdg('XDG_CONFIG_HOME','.config')/'library/config.json').read_text());url=f'http://127.0.0.1:{cfg["port"]}/';state.mkdir(parents=True,exist_ok=True)
    if a.update:
        try:
            update(state)
        except (OSError, subprocess.CalledProcessError) as exc:
            raise SystemExit(f"Update failed: {exc}. Resolve the error and retry; no reset was performed.")
        os.execv(sys.executable,[sys.executable,str(Path.home()/".local/bin/library")])
    def launch(target): subprocess.Popen(['xdg-open',str(target)],stdin=subprocess.DEVNULL,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,start_new_session=True)
    if a.legacy: launch(Path.home()/'Library.html');return
    def healthy():
        try:
            with urllib.request.build_opener(urllib.request.ProxyHandler({})).open(url+'health',timeout=.5) as r: v=json.load(r)
            return v.get('app')=='library-3' and v.get('instance')==cfg['instance']
        except (OSError,ValueError):return False
    with (state/'launch.lock').open('a') as lock:
        fcntl.flock(lock,fcntl.LOCK_EX)
        if a.refresh or not (state/'library.sqlite3').exists(): subprocess.run([sys.executable,str(app/'server.py'),'refresh'],check=True)
        if not healthy():
            with (state/'server.log').open('a') as log:
                proc=subprocess.Popen([sys.executable,str(app/'server.py'),'serve'],stdin=subprocess.DEVNULL,stdout=log,stderr=log,start_new_session=True)
            for i in range(60):
                if healthy(): break
                if proc.poll() is not None:break
                time.sleep(.1)
            if not healthy():
                if proc.poll() is None:proc.terminate()
                sys.exit('Library server failed; see '+str(state/'server.log'))
    launch(url)
if __name__=='__main__':main()
