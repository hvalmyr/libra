#!/usr/bin/env python3
"""Desktop dialogs for local data maintenance, independent of the HTTP server."""
import argparse, contextlib, datetime, fcntl, queue, subprocess, threading, tempfile, sqlite3
from pathlib import Path
import lifecycle, recovery

ACTIONS={'backup':'Создать резервную копию','export':'Экспортировать данные','restore':'Восстановить из копии','import':'Импортировать данные','relocate':'Изменить папку библиотеки'}

def validate_action(action):
    if not isinstance(action,str) or action not in ACTIONS:raise ValueError('Неизвестная операция с данными')
    return action

def preflight_restore(app,state,source,version):
    with tempfile.TemporaryDirectory(dir=state,prefix='.preflight-') as tmp:
        target=Path(tmp)/'candidate.sqlite3'
        lifecycle.unpack(source,target,version)
        with contextlib.closing(lifecycle.readonly(state/'library.sqlite3')) as current,contextlib.closing(lifecycle.readonly(target)) as candidate:
            if lifecycle.schema(current)!=lifecycle.schema(candidate):raise ValueError('Несовместимая схема базы данных')

def execute(action,selection,root,expected_version,confirmed=False):
    validate_action(action)
    app,state,cfg,_=lifecycle.locations()
    recovery.assert_idle(state)
    if lifecycle.version(state)!=expected_version:raise ValueError('Версия Либры изменилась. Открой настройки заново.')
    if action in ('backup','export'):
        with (state/'launch.lock').open('a') as lock:
            fcntl.flock(lock,fcntl.LOCK_EX)
            recovery.assert_idle(state)
            if lifecycle.version(state)!=expected_version:raise ValueError('Версия изменилась. Повтори операцию.')
            return str(lifecycle.export_archive(state,selection))
    if not confirmed:raise ValueError('Нужно явно подтвердить остановку сервера и операцию')
    conf=lifecycle.read_config(cfg)
    requested=Path(root).expanduser().resolve()
    mountpoint=conf.get('library_mount',recovery.AUTO_LIBRARY_MOUNT) if requested==Path(conf['base']).resolve() else recovery.AUTO_LIBRARY_MOUNT
    target=lifecycle.root_path(requested,mountpoint=mountpoint)
    source=selection if action in ('restore','import') else None
    if source is not None:preflight_restore(app,state,source,expected_version)
    # No HTTP mutation or server shutdown before the native dialog confirms.
    if lifecycle.read_config(cfg)!=conf:raise ValueError('Configuration changed; retry')
    lifecycle.stop(app,state,conf)
    lifecycle.replace_data(app,state,cfg,source,target,expected_version=expected_version)
    return str(target)

def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('action',choices=tuple(ACTIONS));a=parser.parse_args()
    app,state,cfg,launcher=lifecycle.locations()
    recovery.assert_idle(state)
    # Protect against duplicate windows, including after a server restart.
    with (state/'maintenance-gui.lock').open('a') as lock:
        try:fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        except BlockingIOError:raise SystemExit('Окно обслуживания уже открыто')
        graphical(a.action,app,state,cfg,launcher)

def graphical(action,app,state,cfg,launcher):
    try:
        import tkinter as tk
        from tkinter import ttk, filedialog, messagebox
        window=tk.Tk()
    except Exception as e:raise SystemExit('Не удалось открыть системный диалог: '+str(e))
    window.title('Либра. — '+ACTIONS[action]);window.geometry('670x440');window.minsize(540,400)
    frame=ttk.Frame(window,padding=24);frame.pack(fill='both',expand=True);frame.columnconfigure(0,weight=1)
    conf=lifecycle.read_config(cfg);installed=lifecycle.version(state)
    destructive=action in ('restore','import','relocate')
    archive_action=action in ('restore','import')
    root=tk.StringVar(value=conf['base']);selection=tk.StringVar(value='')
    status=tk.StringVar(value='Выбери расположение архива.' if action!='relocate' else 'Выбери папку, содержащую Books и Courses.')
    confirmed=tk.BooleanVar(value=False);busy=False;finished=False;events=queue.Queue();inputs=[]
    ttk.Label(frame,text='Либра.',font=('TkDefaultFont',22,'bold','roman')).grid(row=0,column=0,columnspan=2,sticky='w')
    ttk.Label(frame,text=ACTIONS[action],font=('TkDefaultFont',13)).grid(row=1,column=0,columnspan=2,sticky='w',pady=(4,12))
    row=2
    def choose(var,kind):
        if kind=='save':
            name='libra-'+datetime.datetime.now().strftime('%Y%m%d-%H%M%S')+'.libra.zip'
            selected=filedialog.asksaveasfilename(parent=window,initialdir=str(Path.home()),initialfile=name,defaultextension='.libra.zip',filetypes=[('Архив Либры','*.zip')])
        elif kind=='open':selected=filedialog.askopenfilename(parent=window,initialdir=str(Path.home()),filetypes=[('Архив Либры','*.zip')])
        else:selected=filedialog.askdirectory(parent=window,initialdir=str(Path.home()),mustexist=True)
        if selected:var.set(selected);confirmed.set(False)
    def field(label,var,kind):
        nonlocal row
        ttk.Label(frame,text=label).grid(row=row,column=0,columnspan=2,sticky='w',pady=(8,4))
        entry=ttk.Entry(frame,textvariable=var,state='readonly');entry.grid(row=row+1,column=0,sticky='ew',ipady=4)
        b=ttk.Button(frame,text='Выбрать…',command=lambda:choose(var,kind));b.grid(row=row+1,column=1,padx=(8,0));inputs.append(b);row+=2
    if action!='relocate':field('Архив пользовательских данных',selection,'open' if archive_action else 'save')
    if destructive:field('Папка библиотеки',root,'folder')
    if destructive:
        warning='Текущая база будет заменена. Перед заменой Либра создаст резервную копию.' if archive_action else 'Либра переиндексирует выбранную папку, но не переместит книги.'
        ttk.Label(frame,text=warning,wraplength=580).grid(row=row,column=0,columnspan=2,sticky='w',pady=8);row+=1
        check=ttk.Checkbutton(frame,text='Я закрыл все вкладки Либры и сохранил изменения',variable=confirmed)
        check.grid(row=row,column=0,columnspan=2,sticky='w');inputs.append(check);row+=1
    else:
        ttk.Label(frame,text='Архив содержит сохранённые данные SQLite, без файлов книг. Он не зашифрован. Существующий архив не перезаписывается.',wraplength=580).grid(row=row,column=0,columnspan=2,sticky='w',pady=10);row+=1
    ttk.Label(frame,textvariable=status,wraplength=580).grid(row=row,column=0,columnspan=2,sticky='w',pady=8);row+=1
    progress=ttk.Progressbar(frame,mode='indeterminate');progress.grid(row=row,column=0,columnspan=2,sticky='ew');row+=1
    def close():
        if busy:return
        window.destroy()
    def reopen():
        try:subprocess.Popen([str(launcher)],stdin=subprocess.DEVNULL,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,start_new_session=True)
        except OSError as e:messagebox.showerror('Запуск',str(e),parent=window);return
        window.destroy()
    def poll():
        nonlocal busy,finished
        try:ok,message=events.get_nowait()
        except queue.Empty:window.after(100,poll);return
        busy=False;progress.stop();close_button.state(['!disabled'])
        if ok:
            finished=True;status.set('Готово: '+message)
            start.configure(text='Открыть Либру' if destructive else 'Закрыть',state='normal')
        else:
            status.set('Операция не завершена. Проверь сообщение об ошибке.')
            for control in inputs:control.state(['!disabled'])
            start.state(['!disabled'])
            messagebox.showerror('Ошибка',message,parent=window)
            if destructive:restart.state(['!disabled'])
    def begin():
        nonlocal busy
        if finished:
            if destructive:reopen()
            else:close()
            return
        if busy:return
        chosen=selection.get();target=root.get()
        if action!='relocate' and not chosen:messagebox.showerror('Архив','Выбери файл.',parent=window);return
        if destructive:
            if not confirmed.get():messagebox.showerror('Подтверждение','Сначала закрой все вкладки Либры и отметь подтверждение.',parent=window);return
            text=('Заменить текущую базу выбранным архивом?' if archive_action else 'Переключить расположение библиотеки?')+'\n\nЛибра остановит локальный сервер. Папка: '+target
            if not messagebox.askyesno('Подтверждение',text,parent=window):return
        busy=True;start.state(['disabled']);close_button.state(['disabled']);restart.state(['disabled'])
        for control in inputs:control.state(['disabled'])
        status.set('Проверка данных и выполнение операции…');progress.start(12)
        def work():
            try:events.put((True,execute(action,chosen,target,installed,confirmed=destructive)))
            except Exception as e:events.put((False,str(e)))
        threading.Thread(target=work,daemon=True).start();window.after(100,poll)
    window.protocol('WM_DELETE_WINDOW',close)
    controls=ttk.Frame(frame);controls.grid(row=row,column=0,columnspan=2,sticky='ew',pady=(12,0));controls.columnconfigure(1,weight=1)
    close_button=ttk.Button(controls,text='Закрыть',command=close);close_button.grid(row=0,column=0,sticky='w')
    restart=ttk.Button(controls,text='Открыть Либру',command=reopen,state='disabled')
    if destructive:restart.grid(row=0,column=1,padx=8)
    start=ttk.Button(controls,text=ACTIONS[action],command=begin);start.grid(row=0,column=2,sticky='e')
    window.mainloop()
if __name__=='__main__':main()
