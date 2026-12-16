#!/usr/bin/env python3
import argparse,fcntl,hashlib,json,os,shutil,subprocess,sys,time,urllib.request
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
        assert_idle(state)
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

# Prefer the user's Chromium-family default to keep its existing profile,
# localStorage and extensions. Never use a private/new profile or disable sandboxing.
BROWSERS = {
    'chromium.desktop': ('chromium', 'chromium-browser'),
    'chromium-browser.desktop': ('chromium-browser', 'chromium'),
    'google-chrome.desktop': ('google-chrome', 'google-chrome-stable'),
    'google-chrome-stable.desktop': ('google-chrome-stable', 'google-chrome'),
    'brave-browser.desktop': ('brave-browser', 'brave-browser-stable', 'brave'),
    'com.brave.Browser.desktop': ('brave-browser', 'brave-browser-stable', 'brave'),
    'microsoft-edge.desktop': ('microsoft-edge', 'microsoft-edge-stable'),
    'vivaldi-stable.desktop': ('vivaldi-stable', 'vivaldi'),
}
FALLBACK_BROWSERS = ('chromium', 'chromium-browser', 'google-chrome',
                     'google-chrome-stable', 'brave-browser', 'brave-browser-stable',
                     'brave', 'microsoft-edge', 'microsoft-edge-stable',
                     'vivaldi-stable', 'vivaldi')

def window_command(url):
    try:
        default = subprocess.check_output(
            ['xdg-settings', 'get', 'default-web-browser'],
            text=True, stderr=subprocess.DEVNULL, timeout=2).strip()
    except (OSError, subprocess.SubprocessError):
        default = ''
    # Only use known executable names; never execute arbitrary desktop entry contents.
    for name in dict.fromkeys((*BROWSERS.get(default, ()), *FALLBACK_BROWSERS)):
        executable = shutil.which(name)
        if executable:
            return [executable, '--app='+url]
    raise SystemExit('No supported Chromium browser found. Install Chromium or use library --browser.')

def open_interface(command, state):
    try:
        with (state/'desktop.log').open('a') as log:
            subprocess.Popen(command, stdin=subprocess.DEVNULL,
                             stdout=log, stderr=log, start_new_session=True)
    except OSError as exc:
        raise SystemExit('Cannot launch Libra: '+str(exc)) from exc

def assert_idle(state):
    moves=state.parent/'.libra-moves-pending.json'
    if moves.exists() or moves.is_symlink():raise SystemExit('Interrupted installation or retirement; run python3 app/recovery.py --recover --yes from trusted RC29+ source')
    journal=state/'pending-transaction'
    if journal.exists() or journal.is_symlink():raise SystemExit('Interrupted Libra transaction; run library --recover --yes')

def main():
    state=xdg('XDG_STATE_HOME','.local/state')/'library'
    if len(sys.argv)>1 and sys.argv[1]=='--recover':
        moves=state.parent/'.libra-moves-pending.json'
        if moves.exists() or moves.is_symlink():raise SystemExit('Use python3 app/recovery.py --recover --yes from trusted RC29+ source for lifecycle recovery')
        helper=state/'pending-transaction/recover.py'
        manifest=helper.parent/'manifest.json'
        try:
            if helper.parent.is_symlink() or helper.is_symlink() or not helper.is_file() or manifest.is_symlink() or not manifest.is_file() or manifest.stat().st_size>65536 or helper.stat().st_size>1024*1024:raise ValueError('Unsafe recovery helper')
            record=json.loads(manifest.read_text())
            if not isinstance(record,dict) or record.get('format')!=2 or not isinstance(record.get('location_digest'),str):raise ValueError('Unbound legacy journal; automatic recovery refused. Preserve it for verified manual recovery.')
            expected=record['helper_sha256']
            if hashlib.sha256(helper.read_bytes()).hexdigest()!=expected:raise ValueError('Recovery helper checksum mismatch')
        except (OSError,ValueError,TypeError,KeyError) as e:
            raise SystemExit('No safe recovery helper; use python3 app/recovery.py --recover --yes from trusted checkout: '+str(e))
        os.execv(sys.executable,[sys.executable,str(helper),*sys.argv[1:]])
    if sys.argv[1:2]!=['--stop']:assert_idle(state)
    if len(sys.argv)>1 and sys.argv[1]=='--check-inet-diag':
        if len(sys.argv)!=2:raise SystemExit('--check-inet-diag accepts no arguments')
        app=xdg('XDG_DATA_HOME','.local/share')/'library'
        os.execv(sys.executable,[sys.executable,str(app/'server.py'),'check-inet-diag'])
    if len(sys.argv)>1 and sys.argv[1]=='--data-dialog':
        app=xdg('XDG_DATA_HOME','.local/share')/'library'
        os.execv(sys.executable,[sys.executable,str(app/'maintenance_gui.py'),*sys.argv[2:]])
    if len(sys.argv)>1 and sys.argv[1] in ('--backup','--export','--restore','--import','--relocate','--stop','--desktop','--doctor','--uninstall'):
        app=xdg('XDG_DATA_HOME','.local/share')/'library'
        os.execv(sys.executable,[sys.executable,str(app/'lifecycle.py'),*sys.argv[1:]])
    p=argparse.ArgumentParser();g=p.add_mutually_exclusive_group();g.add_argument('--refresh',action='store_true');g.add_argument('--legacy',action='store_true');g.add_argument('--update',action='store_true');g.add_argument('--status',action='store_true',help='Check the local server without starting it');g.add_argument('--serve-only',action='store_true',help='Start or reuse the local server without opening a window');p.add_argument('--browser',action='store_true',help='Open in the default browser instead of a separate app window');a=p.parse_args()
    if a.browser and (a.legacy or a.update or a.status or a.serve_only):p.error('--browser is only supported with normal launch or --refresh')
    app=xdg('XDG_DATA_HOME','.local/share')/'library';state=xdg('XDG_STATE_HOME','.local/state')/'library';cfg=json.loads((xdg('XDG_CONFIG_HOME','.config')/'library/config.json').read_text());url=f'http://127.0.0.1:{cfg["port"]}/';state.mkdir(parents=True,exist_ok=True)
    if a.update:
        try:
            update(state)
        except (OSError, subprocess.CalledProcessError) as exc:
            raise SystemExit(f"Update failed: {exc}. Resolve the error and retry; no reset was performed.")
        os.execv(sys.executable,[sys.executable,str(Path.home()/".local/bin/library")])
    if a.legacy: open_interface(['xdg-open',str(Path.home()/'Library.html')],state);return
    def healthy():
        try:
            with urllib.request.build_opener(urllib.request.ProxyHandler({})).open(url+'health',timeout=.5) as r: v=json.load(r)
            return v.get('app')=='library-3' and v.get('instance')==cfg['instance']
        except (OSError,ValueError):return False
    if type(cfg.get('port')) is not int or not 1<=cfg['port']<=65535 or not isinstance(cfg.get('instance'),str):raise SystemExit('Invalid Libra configuration')
    if a.status:
        if healthy():print('Libra server ready: '+url);return
        raise SystemExit('Libra server not ready (stopped, unhealthy or unexpected service).')
    command=None if a.serve_only else (['xdg-open',url] if a.browser else window_command(url+'libra-desktop'))
    if a.refresh or not (state/'library.sqlite3').exists():
        subprocess.run([sys.executable,str(app/'server.py'),'refresh'],check=True)
    with (state/'launch.lock').open('a') as lock:
        fcntl.flock(lock,fcntl.LOCK_EX)
        assert_idle(state)
        if json.loads((xdg('XDG_CONFIG_HOME','.config')/'library/config.json').read_text())!=cfg:raise SystemExit('Configuration changed; retry')
        if not healthy():
            with (state/'server.log').open('a') as log:
                proc=subprocess.Popen([sys.executable,str(app/'server.py'),'serve'],stdin=subprocess.DEVNULL,stdout=log,stderr=log,start_new_session=True)
            for i in range(60):
                if healthy(): break
                if proc.poll() is not None:break
                time.sleep(.1)
            if not healthy():
                if proc.poll()==78:
                    sys.exit('Libra: INET_DIAG compatibility check failed. Run library --check-inet-diag; no fallback. See '+str(state/'server.log'))
                if proc.poll() is None:proc.terminate()
                sys.exit('Library server failed; see '+str(state/'server.log'))
    if command is None:print('Libra server ready: '+url)
    else:open_interface(command,state)
if __name__=='__main__':main()
