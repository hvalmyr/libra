#!/usr/bin/env python3
import argparse,fcntl,json,os,subprocess,sys,time,urllib.request
from pathlib import Path

def xdg(k,f):
    p=Path(os.environ.get(k,'') or Path.home()/f);return p if p.is_absolute() else Path.home()/f

def main():
    p=argparse.ArgumentParser();g=p.add_mutually_exclusive_group();g.add_argument('--refresh',action='store_true');g.add_argument('--legacy',action='store_true');a=p.parse_args()
    app=xdg('XDG_DATA_HOME','.local/share')/'library';state=xdg('XDG_STATE_HOME','.local/state')/'library';cfg=json.loads((xdg('XDG_CONFIG_HOME','.config')/'library/config.json').read_text());url=f'http://127.0.0.1:{cfg["port"]}/';state.mkdir(parents=True,exist_ok=True)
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
