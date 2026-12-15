#!/usr/bin/env python3
"""Optional graphical setup for an unpacked Libra release, no network access."""
import os, queue, subprocess, sys, threading
from pathlib import Path
REPO=Path(__file__).resolve().parent
sys.path.insert(0,str(REPO/'app'))
import lifecycle

def bundled_pdfjs(repo=REPO):
    p=repo/'vendor'/'pdfjs'
    if not p.exists():return None
    from deploy import NAMES
    lifecycle.verify_bundle(repo,NAMES)
    return lifecycle.pdfjs_source(p)

def install_command(root,pdfjs):
    return [sys.executable,str(REPO/'deploy.py'),'--install','--library-root',str(root),'--pdfjs-dir',str(pdfjs)]

def main():
    try:
        import tkinter as tk
        from tkinter import ttk, filedialog, messagebox
        window=tk.Tk()
    except (ImportError,RuntimeError) as e:
        raise SystemExit('Graphical setup needs Python Tk. Terminal alternative: python3 deploy.py --install') from e
    except Exception as e:
        raise SystemExit('Cannot open graphical setup: '+str(e)+'; terminal alternative: python3 deploy.py --install') from e
    window.title('Либра. — установка')
    window.geometry('640x440');window.minsize(540,400)
    frame=ttk.Frame(window,padding=24);frame.pack(fill='both',expand=True)
    frame.columnconfigure(0,weight=1)
    ttk.Label(frame,text='Либра.',font=('TkDefaultFont',22,'bold','roman')).grid(row=0,column=0,columnspan=2,sticky='w')
    ttk.Label(frame,text='Первоначальная настройка',font=('TkDefaultFont',13)).grid(row=1,column=0,columnspan=2,sticky='w',pady=(4,16))
    root=tk.StringVar(value=str(Path.home()/'Library'))
    try:bundled=bundled_pdfjs()
    except (OSError,ValueError) as e:messagebox.showerror('PDF.js',str(e));window.destroy();raise SystemExit(1)
    pdf=tk.StringVar(value=str(bundled or ''))
    shortcut=tk.BooleanVar(value=True)
    inputs=[]
    def choose(var):
        selected=filedialog.askdirectory(parent=window,initialdir=str(Path.home()),mustexist=True)
        if selected:var.set(selected)
    def folder(row,label,var,locked=False):
        ttk.Label(frame,text=label).grid(row=row,column=0,columnspan=2,sticky='w',pady=(8,4))
        entry=ttk.Entry(frame,textvariable=var);entry.grid(row=row+1,column=0,sticky='ew',ipady=4)
        b=ttk.Button(frame,text='Выбрать…',command=lambda:choose(var));b.grid(row=row+1,column=1,padx=(8,0))
        if locked:entry.state(['readonly']);b.state(['disabled'])
        else:inputs.extend([entry,b])
    folder(2,'Расположение библиотеки',root)
    ttk.Label(frame,text='Внутри будут папки Books и Courses. Существующие книги не изменяются.',wraplength=550).grid(row=4,column=0,columnspan=2,sticky='w')
    folder(5,'PDF.js — включён в пакет' if bundled else 'Локальная папка официального PDF.js',pdf,bool(bundled))
    check=ttk.Checkbutton(frame,text='Добавить в меню приложений',variable=shortcut)
    check.grid(row=7,column=0,columnspan=2,sticky='w',pady=(12,6));inputs.append(check)
    status=tk.StringVar(value='Установка для текущего пользователя, без sudo.')
    ttk.Label(frame,textvariable=status,wraplength=550).grid(row=8,column=0,columnspan=2,sticky='w',pady=8)
    progress=ttk.Progressbar(frame,mode='indeterminate');progress.grid(row=9,column=0,columnspan=2,sticky='ew')
    busy=False;finished=False;events=queue.Queue()
    def close():
        if busy:messagebox.showinfo('Установка','Дождись завершения текущей операции.',parent=window)
        else:window.destroy()
    window.protocol('WM_DELETE_WINDOW',close)
    def work(command,desktop):
        result=subprocess.run(command,cwd=REPO,text=True,stdout=subprocess.PIPE,stderr=subprocess.STDOUT)
        if result.returncode:
            events.put(('error',result.stdout[-3000:]));return
        warning=''
        if desktop:
            try:lifecycle.desktop(lifecycle.locations()[3])
            except (OSError,ValueError) as e:warning=' Установлено, но ярлык не создан: '+str(e)
        events.put(('done',warning))
    def poll():
        nonlocal busy,finished
        try:kind,message=events.get_nowait()
        except queue.Empty:window.after(100,poll);return
        busy=False;progress.stop()
        if kind=='done':
            finished=True;status.set('Либра установлена.'+message);start.configure(text='Открыть Либру',state='normal')
        else:
            status.set('Установка не завершена. Проверь сообщение об ошибке.')
            for w in inputs:w.state(['!disabled'])
            start.state(['!disabled']);messagebox.showerror('Установка',message or 'Неизвестная ошибка',parent=window)
    def start_install():
        nonlocal busy
        if finished:
            try:subprocess.Popen([str(lifecycle.locations()[3])],start_new_session=True)
            except OSError as e:messagebox.showerror('Запуск',str(e),parent=window);return
            window.destroy();return
        if busy:return
        try:
            if not root.get().strip() or not pdf.get().strip():raise ValueError('Выбери обе папки.')
            chosen_root=Path(root.get()).expanduser().resolve()
            chosen_pdf=lifecycle.pdfjs_source(pdf.get())
            app,state,cfg,launcher=lifecycle.locations()
            lifecycle.recovery.assert_idle(state)
            if any(p.exists() or p.is_symlink() for p in (app,state,cfg.parent,launcher)):raise ValueError('Либра уже установлена или её пути заняты. Для обновления используй library --update или deploy.py.')
        except (OSError,ValueError) as e:messagebox.showerror('Проверка',str(e),parent=window);return
        if not messagebox.askokcancel('Подтверждение','Установить Либру для текущего пользователя?\nБиблиотека: '+str(chosen_root),parent=window):return
        busy=True;start.state(['disabled'])
        for w in inputs:w.state(['disabled'])
        status.set('Копирование приложения и первоначальная индексация…');progress.start(12)
        def run():
            try:work(install_command(chosen_root,chosen_pdf),shortcut_value)
            except Exception as e:events.put(('error',str(e)))
        shortcut_value=shortcut.get()
        threading.Thread(target=run,daemon=True).start();window.after(100,poll)
    start=ttk.Button(frame,text='Установить',command=start_install);start.grid(row=10,column=1,sticky='e',pady=(12,0))
    ttk.Button(frame,text='Закрыть',command=close).grid(row=10,column=0,sticky='w',pady=(12,0))
    window.mainloop()
if __name__=='__main__':main()
