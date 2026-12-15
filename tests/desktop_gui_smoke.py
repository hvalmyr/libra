#!/usr/bin/env python3
"""Real Tk controls and a real app-mode Chromium window under Xvfb.

Native file picker and confirmation results are controlled by the test.
No personal profile, library or data is touched.
"""
import argparse
import json
import os
from pathlib import Path
import runpy
import shutil
import signal
import sqlite3
import subprocess
import sys
import tarfile
import tempfile
import time
import urllib.request

from release_bundle_smoke import ROOT, VERSION, pdf_fixture, run


def drive_gui(module, mode, archive):
    import tkinter as tk
    from tkinter import filedialog, messagebox
    original_tk = tk.Tk
    errors = []
    completed = []
    confirmations = []
    messages = []
    messagebox.showerror = lambda title, message, **kw: messages.append(str(message))
    messagebox.showinfo = lambda *a, **kw: None
    messagebox.askokcancel = lambda *a, **kw: confirmations.append('install') or True
    messagebox.askyesno = lambda *a, **kw: confirmations.append('restore') or True
    filedialog.asksaveasfilename = lambda **kw: str(archive)
    filedialog.askopenfilename = lambda **kw: str(archive)

    def root_factory(*a, **kw):
        window = original_tk(*a, **kw)
        started = time.monotonic()
        stage = 0

        def widgets(w):
            yield w
            for child in w.winfo_children():
                yield from widgets(child)

        def control(text):
            matches = []
            for w in widgets(window):
                try:
                    if w.winfo_class() in ('TButton','TCheckbutton') and w.cget('text') == text:
                        matches.append(w)
                except tk.TclError:
                    pass
            assert len(matches) == 1, (text, len(matches))
            return matches[0]

        def tick():
            nonlocal stage
            try:
                assert time.monotonic()-started < 100, 'GUI operation timeout'
                # Timer events can run before Tk has processed the initial map idle event.
                if not window.winfo_ismapped():
                    window.after(100,tick)
                    return
                if stage == 0:
                    if mode == 'install':
                        from tkinter import font as tkfont
                        brands=[w for w in widgets(window) if w.winfo_class()=='TLabel' and w.cget('text')=='Либра.']
                        assert len(brands)==1,'native setup wordmark'
                        assert tkfont.Font(root=window,font=brands[0].cget('font')).actual('slant')=='roman','upright native wordmark'
                        bars=[w for w in widgets(window) if w.winfo_class()=='TProgressbar']
                        assert len(bars)==1
                        bar=bars[0]
                        assert str(bar.cget('mode'))=='determinate' and float(bar.cget('value'))==0
                        window.geometry('420x340')
                        window.update_idletasks()
                        button=control('Установить')
                        assert button.winfo_rooty()+button.winfo_height()<=window.winfo_rooty()+window.winfo_height()
                        assert bar.winfo_rooty()+bar.winfo_height()<=window.winfo_rooty()+window.winfo_height()
                        button.invoke()
                        assert str(bar.cget('mode'))=='indeterminate'
                        assert button.instate(['disabled'])
                    else:
                        # Both data dialogs select a real path via the picker callback.
                        choices = [w for w in widgets(window) if w.winfo_class() == 'TButton' and w.cget('text') == 'Выбрать…']
                        choices[0].invoke()
                        if mode == 'restore':
                            control('Восстановить из копии').invoke()
                            assert messages and not confirmations, 'restore must require checkbox'
                            messages.clear()
                            control('Я закрыл все вкладки Либры и сохранил изменения').invoke()
                            control('Восстановить из копии').invoke()
                        else:
                            control('Создать резервную копию').invoke()
                    stage = 1
                else:
                    assert not messages, messages
                    labels = []
                    for w in widgets(window):
                        if w.winfo_class() == 'TLabel':
                            variable=w.cget('textvariable')
                            labels.append(str(w.getvar(variable) if variable else w.cget('text')))
                    prefix = 'Либра установлена.' if mode == 'install' else 'Готово:'
                    if any(s.startswith(prefix) for s in labels):
                        if mode in ('install','restore'):
                            assert confirmations, 'explicit confirmation was not used'
                        if mode == 'install':
                            bar=next(w for w in widgets(window) if w.winfo_class()=='TProgressbar')
                            assert str(bar.cget('mode'))=='determinate' and float(bar.cget('value'))==100
                            assert control('Открыть Либру').instate(['!disabled'])
                        completed.append(mode)
                        window.destroy()
                        return
                window.after(100,tick)
            except BaseException as e:
                errors.append(e)
                window.destroy()

        window.after(250,tick)
        return window

    tk.Tk = root_factory
    old_argv = sys.argv
    sys.argv = [str(module)] + ([] if mode == 'install' else [mode])
    try:
        # Run the actual unpacked/installed entry point, not copied GUI code.
        sys.path.insert(0,str(module.parent))
        runpy.run_path(str(module), run_name='__main__')
    finally:
        sys.argv = old_argv
        tk.Tk = original_tk
    if errors:
        raise errors[0]
    assert completed == [mode], completed
    print('Tk GUI completed:',mode)


def main(pdfjs):
    assert os.environ.get('DISPLAY'), 'Run under Xvfb or an isolated desktop'
    real_chrome = next((p for n in ('google-chrome','chromium','chromium-browser') if (p:=shutil.which(n))),None)
    assert real_chrome, 'Chromium required'
    with tempfile.TemporaryDirectory(prefix='libra-desktop-ci-') as name:
        tmp=Path(name)
        archive=tmp/'release.tar.gz'
        run(sys.executable,ROOT/'tools/build_bundle.py','--pdfjs-dir',pdfjs.resolve(),'--output',archive)
        with tarfile.open(archive) as tar:
            tar.extractall(tmp,filter='data')
        release=tmp/('libra-'+VERSION)
        home=tmp/'home'
        books=home/'Library/Books'
        books.mkdir(parents=True)
        book=books/'real.pdf'
        pdf_fixture(book)
        original=book.read_bytes()
        env={**os.environ,'HOME':str(home),'XDG_DATA_HOME':str(home/'data'),'XDG_CONFIG_HOME':str(home/'config'),
             'XDG_STATE_HOME':str(home/'state'),'XDG_CACHE_HOME':str(home/'cache')}
        launcher=home/'.local/bin/library'
        app=home/'data/library'
        db=home/'state/library/library.sqlite3'
        transfer=tmp/'gui.libra.zip'

        def drive(mode,module):
            run(sys.executable,Path(__file__).resolve(),'--drive',mode,'--module',module,'--archive',transfer,env=env)

        drive('install',release/'setup_gui.py')
        assert launcher.is_file()
        assert (home/'data/applications/libra-local.desktop').is_file()
        assert book.read_bytes()==original
        with sqlite3.connect(db) as c:
            ident=c.execute("SELECT id FROM items WHERE path='Books/real.pdf'").fetchone()[0]
            c.execute('INSERT INTO progress VALUES(?,?,?)',(ident,'В процессе','{}'))
        drive('backup',app/'maintenance_gui.py')
        assert transfer.is_file()
        with sqlite3.connect(db) as c:
            c.execute('DELETE FROM progress')
        drive('restore',app/'maintenance_gui.py')
        with sqlite3.connect(db) as c:
            assert c.execute('SELECT status FROM progress WHERE id=?',(ident,)).fetchone()==('В процессе',)
            assert c.execute('PRAGMA integrity_check').fetchall()==[('ok',)]
        assert book.read_bytes()==original

        # A test-only browser adapter gives each app window its own disposable profile.
        # The real installed launcher chooses a supported executable and passes --app.
        wrappers=tmp/'bin'
        wrappers.mkdir()
        pidfile=tmp/'browser.json'
        script=('#!'+sys.executable+'\nimport os,sys,json\n'
                +'open('+repr(str(pidfile))+',"w").write(json.dumps({"pid":os.getpid(),"args":sys.argv[1:]}))\n'
                +'os.execv('+repr(real_chrome)+',['+repr(real_chrome)+',"--no-sandbox","--disable-dev-shm-usage","--disable-background-networking","--no-proxy-server","--user-data-dir='+str(tmp/'profile')+'",*sys.argv[1:]])\n')
        for browser in ('chromium','chromium-browser','google-chrome','google-chrome-stable','brave','brave-browser','brave-browser-stable','microsoft-edge','microsoft-edge-stable','vivaldi','vivaldi-stable'):
            p=wrappers/browser
            p.write_text(script)
            p.chmod(0o700)
        launch_env={**env,'PATH':str(wrappers)+os.pathsep+env['PATH']}
        try:
            run(launcher,env=launch_env)
            deadline=time.monotonic()+45
            found=False
            while time.monotonic()<deadline:
                ids=subprocess.run(['xdotool','search','--onlyvisible','--name','.'],capture_output=True,text=True).stdout.split()
                for window in ids:
                    title=subprocess.run(['xdotool','getwindowname',window],capture_output=True,text=True).stdout
                    if 'Либра' in title:
                        found=True
                        break
                if found and pidfile.is_file():
                    break
                time.sleep(.2)
            assert found,'No mapped Libra app window'
            launched=json.loads(pidfile.read_text())
            conf=json.loads((home/'config/library/config.json').read_text())
            origin='http://127.0.0.1:'+str(conf['port'])
            assert launched['args']==['--no-first-run','--no-default-browser-check','--app='+origin+'/libra-desktop'],launched
            opener=urllib.request.build_opener(urllib.request.ProxyHandler({}))
            with opener.open(origin+'/health',timeout=5) as r:
                assert json.load(r)['version']==VERSION
            print('Actual Chromium app-mode window mapped under Xvfb:',title.strip())
        finally:
            if pidfile.is_file():
                try:os.kill(json.loads(pidfile.read_text())['pid'],signal.SIGTERM)
                except ProcessLookupError:pass
                time.sleep(.5)
            run(launcher,'--stop',env=env)
        print('Desktop bundle: actual Tk install, backup, restore and app-mode window passed.')


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--pdfjs-dir',type=Path)
    parser.add_argument('--drive',choices=('install','backup','restore'))
    parser.add_argument('--module',type=Path)
    parser.add_argument('--archive',type=Path)
    args=parser.parse_args()
    if args.drive:
        drive_gui(args.module,args.drive,args.archive)
    else:
        if not args.pdfjs_dir:parser.error('--pdfjs-dir required')
        main(args.pdfjs_dir)
