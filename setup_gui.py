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

# Libra light-theme tokens from app/styles.css and app/ui.css.
PALETTE = {'bg':'#f5f1e7','panel':'#faf7ef','text':'#302c26',
           'muted':'#655d50','line':'#ded6c7','accent':'#725338',
           'hover':'#eee8db','active':'#e8dfce','green':'#506540'}


def setup_style(window, ttk):
    c=PALETTE
    window.configure(background=c['bg'])
    style=ttk.Style(window)
    if 'clam' in style.theme_names():
        style.theme_use('clam')
    style.configure('.',background=c['bg'],foreground=c['text'])
    style.configure('TFrame',background=c['bg'])
    style.configure('TLabel',background=c['bg'],foreground=c['text'])
    style.configure('Muted.TLabel',foreground=c['muted'])
    style.configure('Success.TLabel',foreground=c['green'])
    style.configure('TButton',padding=(12,8),background=c['panel'],
                    bordercolor=c['line'],foreground=c['text'])
    style.map('TButton',background=[('disabled',c['bg']),('pressed',c['active']),('active',c['hover'])],
              foreground=[('disabled',c['muted'])],bordercolor=[('focus',c['accent'])])
    style.configure('Primary.TButton',background=c['active'],foreground=c['accent'])
    style.map('Primary.TButton',background=[('disabled',c['bg']),('pressed',c['hover']),('active',c['hover'])],
              foreground=[('disabled',c['muted'])],bordercolor=[('focus',c['accent'])])
    style.configure('TEntry',padding=6,fieldbackground=c['panel'],bordercolor=c['line'])
    style.map('TEntry',fieldbackground=[('readonly',c['bg']),('disabled',c['bg'])],
              bordercolor=[('focus',c['accent'])])
    style.configure('TCheckbutton',padding=(0,5),background=c['bg'])
    style.map('TCheckbutton',background=[('active',c['hover'])])
    style.configure('Horizontal.TProgressbar',background=c['green'],troughcolor=c['active'],
                    bordercolor=c['line'],lightcolor=c['green'],darkcolor=c['green'],thickness=7)


def installation_progress(progress, phase):
    """No percentage is invented while deploy.py is doing its work."""
    progress.stop()
    progress.configure(mode='indeterminate' if phase=='busy' else 'determinate',
                       maximum=100,value=100 if phase=='done' else 0)
    if phase=='busy':
        progress.start(12)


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
    setup_style(window,ttk)
    # Keep actions visible when the content needs scrolling.
    width=max(360,min(700,window.winfo_screenwidth()-40))
    height=max(300,min(530,window.winfo_screenheight()-80))
    window.geometry(f'{width}x{height}');window.minsize(min(420,width),min(340,height))
    window.columnconfigure(0,weight=1)
    window.rowconfigure(0,weight=1)
    viewport=ttk.Frame(window)
    viewport.grid(row=0,column=0,sticky='nsew')
    viewport.columnconfigure(0,weight=1);viewport.rowconfigure(0,weight=1)
    canvas=tk.Canvas(viewport,background=PALETTE['bg'],borderwidth=0,highlightthickness=0,takefocus=0)
    canvas.grid(row=0,column=0,sticky='nsew')
    scrollbar=ttk.Scrollbar(viewport,orient='vertical',command=canvas.yview)
    scrollbar.grid(row=0,column=1,sticky='ns')
    canvas.configure(yscrollcommand=scrollbar.set)
    frame=ttk.Frame(canvas,padding=(24,20,24,12))
    frame_id=canvas.create_window(0,0,window=frame,anchor='nw')
    frame.columnconfigure(0,weight=1)
    wrapped=[]
    def resize_content(event):
        canvas.itemconfigure(frame_id,width=event.width)
        for label in wrapped:
            label.configure(wraplength=max(180,event.width-48))
    canvas.bind('<Configure>',resize_content)
    frame.bind('<Configure>',lambda event:canvas.configure(scrollregion=canvas.bbox('all')))
    def reveal(event):
        widget=event.widget
        top=widget.winfo_rooty()-frame.winfo_rooty()
        bottom=top+widget.winfo_height()
        view_top=canvas.canvasy(0)
        view_height=canvas.winfo_height()
        total=max(1,frame.winfo_height())
        if top<view_top:
            canvas.yview_moveto(top/total)
        elif bottom>view_top+view_height:
            canvas.yview_moveto(max(0,bottom-view_height)/total)
    def scroll(event):
        delta=-1 if getattr(event,'num',0)==4 or getattr(event,'delta',0)>0 else 1
        canvas.yview_scroll(delta*3,'units')
    for sequence in ('<MouseWheel>','<Button-4>','<Button-5>'):
        canvas.bind(sequence,scroll);frame.bind(sequence,scroll)
    from tkinter import font as tkfont
    families={name.lower():name for name in tkfont.families(window)}
    serif=next((families[n] for n in ('georgia','liberation serif','noto serif','dejavu serif') if n in families),'TkDefaultFont')
    ttk.Label(frame,text='Либра.',font=(serif,26,'normal','roman')).grid(row=0,column=0,columnspan=2,sticky='w')
    ttk.Label(frame,text='Первоначальная настройка',font=('TkDefaultFont',13,'bold')).grid(row=1,column=0,columnspan=2,sticky='w',pady=(4,14))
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
        for widget in (entry,b):
            widget.bind('<FocusIn>',reveal)
    folder(2,'Расположение библиотеки',root)
    hint=ttk.Label(frame,text='Внутри будут папки Books и Courses. Существующие книги не изменяются.',
                   style='Muted.TLabel',wraplength=550,justify='left')
    hint.grid(row=4,column=0,columnspan=2,sticky='w',pady=(4,2));wrapped.append(hint)
    folder(5,'PDF.js — включён в пакет' if bundled else 'Локальная папка официального PDF.js',pdf,bool(bundled))
    check=ttk.Checkbutton(frame,text='Добавить в меню приложений',variable=shortcut)
    check.grid(row=7,column=0,columnspan=2,sticky='w',pady=(12,6));inputs.append(check)
    check.bind('<FocusIn>',reveal)
    footer=ttk.Frame(window,padding=(24,8,24,16))
    footer.grid(row=1,column=0,sticky='ew')
    footer.columnconfigure(0,weight=1)
    status=tk.StringVar(value='Установка для текущего пользователя, без sudo.')
    status_label=ttk.Label(footer,textvariable=status,style='Muted.TLabel',wraplength=550,justify='left')
    status_label.grid(row=0,column=0,columnspan=2,sticky='w',pady=(0,6))
    footer.bind('<Configure>',lambda event:status_label.configure(wraplength=max(180,event.width-48)))
    progress=ttk.Progressbar(footer,mode='determinate',maximum=100,value=0)
    progress.grid(row=1,column=0,columnspan=2,sticky='ew',pady=(0,10))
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
        busy=False
        if kind=='done':
            installation_progress(progress,'done')
            status_label.configure(style='Success.TLabel' if not message else 'Muted.TLabel')
            finished=True;status.set('Либра установлена.'+message);start.configure(text='Открыть Либру',state='normal')
            start.focus_set()
        else:
            installation_progress(progress,'error')
            status_label.configure(style='Muted.TLabel')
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
        status_label.configure(style='Muted.TLabel')
        status.set('Копирование приложения и первоначальная индексация…')
        installation_progress(progress,'busy')
        def run():
            try:work(install_command(chosen_root,chosen_pdf),shortcut_value)
            except Exception as e:events.put(('error',str(e)))
        shortcut_value=shortcut.get()
        threading.Thread(target=run,daemon=True).start();window.after(100,poll)
    start=ttk.Button(footer,text='Установить',command=start_install,style='Primary.TButton')
    start.grid(row=2,column=1,sticky='e')
    ttk.Button(footer,text='Закрыть',command=close).grid(row=2,column=0,sticky='w')
    inputs[0].focus_set()
    window.mainloop()
if __name__=='__main__':main()
