#!/usr/bin/env python3
"""Local desktop UI for the opt-in outline benchmark; no web server."""
import copy
import json
import os
from pathlib import Path
import queue
import subprocess
import threading
import time
import uuid
import tkinter as tk
from tkinter import ttk, filedialog, messagebox

import outline_benchmark as bench

HOME = Path(os.environ.get("XDG_DATA_HOME", str(Path.home()/".local/share")))/"libra-outline-bench"
ROOT = Path(__file__).resolve().parents[1]
LABELS = {"ok":"Готово", "error":"Ошибка", "timeout":"Лимит времени", "not_installed":"Не установлен", "missing_pdf":"PDF не найден","not_ready":"Не готов","isolation_unavailable":"Нет изоляции","cancelled":"Остановлен"}

def atomic_json(path, obj):
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name+"."+uuid.uuid4().hex+".tmp")
    try:
        with tmp.open("x", encoding="utf-8") as f:
            os.chmod(tmp, 0o600)
            json.dump(obj, f, ensure_ascii=False, indent=2)
        tmp.replace(path)
    finally:
        tmp.unlink(missing_ok=True)

def parse_reference(text):
    rows=[]
    for number,line in enumerate(text.splitlines(),1):
        if not line.strip(): continue
        parts=line.split("\t")
        if len(parts)!=3:
            raise ValueError(f"Строка {number}: страница, уровень и название через Tab")
        page,level,title=parts
        try: rows.append({"title":title.strip(),"page":int(page),"level":int(level)})
        except ValueError as exc: raise ValueError(f"Строка {number}: страница и уровень должны быть числами") from exc
    return bench.validate_entries(rows,True)

def format_reference(rows):
    return "\n".join(f"{r['page']}\t{r.get('level',1)}\t{r['title']}" for r in rows)

def parse_range(value):
    value=value.strip()
    if not value:return None
    parts=value.split("-")
    if len(parts)!=2: raise ValueError("Диапазон страниц: например 18-19")
    try:a,b=map(int,parts)
    except ValueError as exc:raise ValueError("Диапазон страниц: например 18-19") from exc
    if not 1<=a<=b:raise ValueError("Некорректный диапазон")
    return [a,b]

PHASES={"probe":"Проверка готовности", "copy":"Проверка и копирование PDF",
        "launch":"Запуск движка","models":"Загрузка моделей","engine":"Анализ документа",
        "pages":"Обработка страниц PDF","toc_pages":"Распознавание страниц оглавления",
        "mapping":"Сопоставление страниц","assemble":"Сборка структуры документа",
        "enrich":"Завершающая обработка","extract":"Извлечение заголовков",
        "score":"Сравнение с эталоном","verify":"Проверка исходного файла"}

def elapsed_text(seconds):
    seconds=max(0,int(seconds))
    return f"{seconds//3600:02d}:{seconds%3600//60:02d}:{seconds%60:02d}"

def pct(x):
    return "—" if x is None else f"{100*x:.1f}%"

class App:
    def __init__(self,root):
        self.root=root
        self.root.title("Либра. — лаборатория оглавлений")
        self.root.geometry("1180x760")
        self.root.minsize(820,560)
        import tkinter.font as tkfont
        ttk.Style(root).configure("Treeview",rowheight=max(24,tkfont.nametofont("TkDefaultFont").metrics("linespace")+8))
        self.home=HOME
        self.manifest=self.home/"corpus.json"
        self.cases=[]
        self.active=None
        self.records=[]
        self.events=queue.Queue()
        self.stop=threading.Event()
        self.cancel=threading.Event()
        self.task_started=None
        self.engine_started=None
        self.task_limit=3600
        self.phase=None
        self.running=False
        self.mutations=[]
        self.build()
        if self.manifest.exists():
            try:
                self.cases=json.loads(self.manifest.read_text(encoding="utf-8"))["cases"]
                self.refresh_cases()
            except Exception as exc:messagebox.showerror("Не удалось открыть корпус",str(exc))
        self.root.protocol("WM_DELETE_WINDOW",self.close)
        self.root.after(150,self.poll)

    def build(self):
        main=ttk.Frame(self.root,padding=16)
        main.pack(fill="both",expand=True)
        ttk.Label(main,text="Лаборатория оглавлений",font=("TkDefaultFont",18,"bold")).pack(anchor="w")
        ttk.Label(main,text="Локальные испытания · эталон, движки и результаты").pack(anchor="w",pady=(0,12))
        split=ttk.Panedwindow(main,orient="horizontal")
        split.pack(fill="both",expand=True)
        left=ttk.Frame(split,padding=(0,0,12,0));right=ttk.Frame(split)
        split.add(left,weight=1);split.add(right,weight=4)
        ttk.Label(left,text="Книги").pack(anchor="w")
        self.books=tk.Listbox(left,exportselection=False,width=24,height=10,borderwidth=1,highlightthickness=0)
        self.books.pack(fill="both",expand=True,pady=6)
        self.books.bind("<<ListboxSelect>>",self.select_case)
        self.mutations.append(self.books)
        self.button(left,"Добавить PDF",self.add_book)
        self.button(left,"Удалить из корпуса",self.remove_book)
        ttk.Button(left,text="Открыть PDF",command=self.open_pdf).pack(fill="x",pady=3)
        self.path_label=ttk.Label(left,text="",wraplength=230)
        self.path_label.pack(anchor="w",pady=8)
        tabs=ttk.Notebook(right);tabs.pack(fill="both",expand=True)
        edit=ttk.Frame(tabs,padding=12);run=ttk.Frame(tabs,padding=12);results=ttk.Frame(tabs,padding=12)
        tabs.add(edit,text="Эталон");tabs.add(run,text="Запуск");tabs.add(results,text="Сравнение")
        self.tabs=tabs
        self.name=tk.StringVar()
        self.bounds=tk.StringVar()
        for label,var in [("Название книги",self.name),("Страницы печатного оглавления (необязательно)",self.bounds)]:
            ttk.Label(edit,text=label).pack(anchor="w")
            e=ttk.Entry(edit,textvariable=var);e.pack(fill="x",pady=(3,8));self.mutations.append(e)
        ttk.Label(edit,text="Эталон: физическая страница PDF, уровень, название").pack(anchor="w")
        self.reference=tk.Text(edit,wrap="none",height=12,undo=True,borderwidth=1,highlightthickness=0)
        self.reference.pack(fill="both",expand=True,pady=6)
        self.mutations.append(self.reference)
        entry=ttk.Frame(edit);entry.pack(fill="x",pady=4)
        self.page=tk.StringVar();self.level=tk.StringVar(value="1");self.title=tk.StringVar()
        for label,var,width in [("PDF",self.page,6),("Уровень",self.level,6),("Название раздела",self.title,35)]:
            ttk.Label(entry,text=label).pack(side="left",padx=(0,4))
            e=ttk.Entry(entry,textvariable=var,width=width)
            e.pack(side="left",fill="x",expand=label=="Название раздела",padx=(0,6));self.mutations.append(e)
        self.button(edit,"Добавить строку",self.add_row)
        ttk.Label(edit,text="Можно исправлять строки напрямую или вставить таблицу из трёх столбцов через Tab.",wraplength=650).pack(anchor="w",pady=4)
        self.button(edit,"Сохранить эталон",self.save_current)
        self.engine_vars={}
        self.engine_labels={}
        ttk.Label(run,text="Движки").pack(anchor="w")
        for engine in bench.ENGINES:
            row=ttk.Frame(run);row.pack(fill="x",pady=4)
            var=tk.BooleanVar(value=True);self.engine_vars[engine]=var
            e=ttk.Checkbutton(row,text=engine,variable=var);e.pack(side="left");self.mutations.append(e)
            label=ttk.Label(row);label.pack(side="right");self.engine_labels[engine]=label
        self.refresh_engines()
        ttk.Button(run,text="Обновить статус установки",command=self.refresh_engines).pack(anchor="w",pady=8)
        self.assisted=tk.BooleanVar(value=False)
        e=ttk.Checkbutton(run,text="Отдельный прогон PDF TOC OCR с указанными страницами",variable=self.assisted)
        e.pack(anchor="w",pady=4);self.mutations.append(e)
        ttk.Label(run,text="Движки запускаются в отдельном сетевом пространстве Linux. Интернет остальных приложений остаётся включён. Перед каждым прогоном проверяется готовность движка; загрузка моделей выполняется отдельно.",wraplength=600).pack(anchor="w",pady=4)
        limit_row=ttk.Frame(run);limit_row.pack(fill="x",pady=8)
        ttk.Label(limit_row,text="Лимит одного прогона, мин.").pack(side="left")
        self.limit=tk.StringVar(value="60")
        limit=ttk.Spinbox(limit_row,from_=1,to=1440,textvariable=self.limit,width=7)
        limit.pack(side="left",padx=8);self.mutations.append(limit)
        self.button(run,"Запустить выбранные движки",self.start)
        self.stop_button=ttk.Button(run,text="Остановить после текущего прогона",command=self.stop.set,state="disabled")
        self.stop_button.pack(fill="x",pady=3)
        self.status=ttk.Label(run,text="Нет активных испытаний",wraplength=600)
        self.status.pack(anchor="w",pady=8)
        self.cancel_button=ttk.Button(run,text="Прервать текущий прогон и очередь",command=self.cancel_run,state="disabled")
        self.cancel_button.pack(fill="x",pady=3)
        self.phase_label=ttk.Label(run,text="—",wraplength=600)
        self.phase_label.pack(anchor="w",pady=(12,4))
        self.bar=ttk.Progressbar(run,mode="indeterminate")
        self.bar.pack(fill="x",pady=4)
        self.timer=ttk.Label(run,text="00:00:00")
        self.timer.pack(anchor="w",pady=4)
        controls=ttk.Frame(results);controls.pack(fill="x")
        ttk.Button(controls,text="Открыть отчёт",command=self.load_report).pack(side="left")
        self.result_label=ttk.Label(controls,text="Нет результатов");self.result_label.pack(side="left",padx=8)
        self.summary=self.tree(results,("book","engine","track","status","titles","pages","levels","seconds","memory"),
            ("Книга","Движок","Режим","Статус","F1","Страницы","Уровни","Сек.","МиБ"),height=7)
        for key,width in zip(self.summary["columns"],[105,125,65,90,55,65,65,55,55]):self.summary.column(key,width=width,minwidth=40)
        self.summary.bind("<<TreeviewSelect>>",self.show_result)
        panels=ttk.Panedwindow(results,orient="horizontal");panels.pack(fill="both",expand=True,pady=8)
        self.reference_tree=self.comparison(panels,"Эталон")
        self.predicted_tree=self.comparison(panels,"Результат движка")
        diagnostic_frame=ttk.Frame(results)
        diagnostic_frame.pack(fill="x")
        self.diagnostic=tk.Text(diagnostic_frame,height=6,wrap="word",state="disabled",borderwidth=1,highlightthickness=0)
        diagnostic_scroll=ttk.Scrollbar(diagnostic_frame,command=self.diagnostic.yview)
        self.diagnostic.configure(yscrollcommand=diagnostic_scroll.set)
        self.diagnostic.pack(side="left",fill="both",expand=True)
        diagnostic_scroll.pack(side="right",fill="y")

    def tree(self,parent,columns,labels,height):
        holder=ttk.Frame(parent);holder.pack(fill="both",expand=True)
        t=ttk.Treeview(holder,columns=columns,show="headings",height=height)
        scroll=ttk.Scrollbar(holder,command=t.yview);t.configure(yscrollcommand=scroll.set)
        t.pack(side="left",fill="both",expand=True);scroll.pack(side="right",fill="y")
        for k,v in zip(columns,labels):t.heading(k,text=v);t.column(k,width=100)
        return t

    def comparison(self,panels,label):
        frame=ttk.Frame(panels,padding=4);panels.add(frame,weight=1)
        ttk.Label(frame,text=label).pack(anchor="w")
        t=self.tree(frame,("title","page","level"),("Раздел","PDF","Ур."),10)
        t.column("title",width=230);t.column("page",width=48,stretch=False);t.column("level",width=42,stretch=False)
        return t

    def button(self,parent,text,command):
        b=ttk.Button(parent,text=text,command=command);b.pack(fill="x",pady=3);self.mutations.append(b)

    def refresh_engines(self):
        for engine,label in self.engine_labels.items():
            ready=(self.home/"venvs"/engine/"bin/python").is_file() and (self.home/"installed"/engine).is_file()
            label.configure(text="Установлен" if ready else "Не подтверждена установка")

    def refresh_cases(self,select=None):
        self.books.delete(0,"end")
        for c in self.cases:self.books.insert("end",c.get("name",c["id"]))
        if self.cases:self.activate(min(select if select is not None else 0,len(self.cases)-1))
        else:
            self.active=None;self.name.set("");self.bounds.set("");self.reference.delete("1.0","end");self.path_label.configure(text="")

    def activate(self,index):
        self.active=index;self.books.selection_clear(0,"end");self.books.selection_set(index)
        c=self.cases[index];self.name.set(c.get("name",c["id"]));self.bounds.set("-".join(map(str,c.get("toc_range",[]))))
        self.reference.delete("1.0","end");self.reference.insert("1.0",format_reference(c.get("expected",[])))
        self.path_label.configure(text=c["pdf"])

    def select_case(self,_=None):
        if self.running:return
        sel=self.books.curselection()
        if sel and sel[0]!=self.active:
            if not self.save_current(allow_empty=True):
                if self.active is not None:self.books.selection_clear(0,"end");self.books.selection_set(self.active)
                return
            self.activate(sel[0])

    def persist(self):
        atomic_json(self.manifest,{"cases":self.cases})

    def save_current(self,allow_empty=False):
        if self.active is None:return True
        try:
            text=self.reference.get("1.0","end").strip()
            rows=parse_reference(text) if text or not allow_empty else []
            bounds=parse_range(self.bounds.get())
            name=self.name.get().strip()
            if not name:raise ValueError("Укажи название книги")
            c=copy.deepcopy(self.cases[self.active]);c.update(name=name,expected=rows)
            if bounds:c["toc_range"]=bounds
            else:c.pop("toc_range",None)
            updated=copy.deepcopy(self.cases);updated[self.active]=c
            atomic_json(self.manifest,{"cases":updated});self.cases=updated
            self.books.delete(self.active);self.books.insert(self.active,name);self.books.selection_set(self.active)
            return True
        except Exception as exc:messagebox.showerror("Эталон",str(exc));return False

    def add_book(self):
        if not self.save_current(allow_empty=True):return
        for name in filedialog.askopenfilenames(filetypes=[("PDF","*.pdf")]):
            p=str(Path(name).resolve())
            if not any(c["pdf"]==p for c in self.cases):
                self.cases.append({"id":uuid.uuid4().hex[:12],"name":Path(p).stem,"pdf":p,"expected":[]})
        self.persist();self.refresh_cases(len(self.cases)-1)

    def remove_book(self):
        if self.active is not None and messagebox.askyesno("Удалить из корпуса","Удалить только запись? PDF останется на диске."):
            del self.cases[self.active];self.persist();self.refresh_cases()

    def open_pdf(self):
        if self.active is not None:
            try:subprocess.Popen(["xdg-open",self.cases[self.active]["pdf"]],start_new_session=True)
            except OSError as exc:messagebox.showerror("PDF",str(exc))

    def add_row(self):
        try:
            row=parse_reference(self.page.get()+"\t"+self.level.get()+"\t"+self.title.get())[0]
            text=self.reference.get("1.0","end").rstrip("\n")
            self.reference.delete("1.0","end");self.reference.insert("1.0",(text+"\n" if text else "")+format_reference([row]))
            self.title.set("");self.page.set("")
        except Exception as exc:messagebox.showerror("Раздел",str(exc))

    def start(self):
        if self.running or not self.save_current(allow_empty=True):return
        try:bench.check_isolation()
        except RuntimeError as exc:messagebox.showerror("Сетевая изоляция",str(exc));return
        try:
            minutes=int(self.limit.get())
            if not 1<=minutes<=1440:raise ValueError()
        except ValueError:
            messagebox.showwarning("Лимит","Укажи целое число минут от 1 до 1440.");return
        timeout=minutes*60
        engines=[e for e,v in self.engine_vars.items() if v.get()]
        cases=copy.deepcopy(self.cases)
        if not engines or not cases:messagebox.showwarning("Запуск","Выбери книги и движки.");return
        try:
            for c in cases:bench.validate_entries(c["expected"],True)
        except ValueError:messagebox.showwarning("Эталон","Заполни эталон для каждой книги перед запуском.");return
        tasks=[]
        for c in cases:
            for e in engines:
                automatic=copy.deepcopy(c);automatic.pop("toc_range",None)
                tasks.append((e,automatic,"auto"))
                if e=="pdf-toc-ocr" and self.assisted.get() and c.get("toc_range"):tasks.append((e,c,"assisted"))
        report=self.home/"reports"/(time.strftime("%Y%m%d-%H%M%S")+"-"+uuid.uuid4().hex[:8]+".json")
        self.records=[];self.refresh_results();self.running=True;self.stop.clear();self.cancel.clear()
        self.task_limit=timeout
        for widget in self.mutations:widget.configure(state="disabled")
        self.stop_button.configure(state="normal");self.cancel_button.configure(state="normal")
        self.status.configure(text="Начало испытаний")
        def work():
            records=[]
            try:
                for i,(engine,case,track) in enumerate(tasks):
                    if self.stop.is_set():break
                    self.events.put(("task",(f"{i+1}/{len(tasks)} · {case['name']} · {engine}",time.monotonic())))
                    try:
                        record=bench.run_case(engine,case,Path("/"),self.home/"venvs",self.home/"src/pdf-toc-ocr",timeout,
                                             progress=lambda event:self.events.put(("stage",(event,time.monotonic()))),cancel=self.cancel)
                    except Exception as exc:record={"case":case["id"],"engine":engine,"status":"error","error":str(exc)}
                    record.update(track=track,case_name=case["name"],reference=case["expected"])
                    records.append(record)
                    atomic_json(report,{"results":records})
                    self.events.put(("result",record))
            except Exception as exc:self.events.put(("error",str(exc)))
            finally:self.events.put(("done",str(report) if records else "Нет выполненных прогонов"))
        threading.Thread(target=work,daemon=False).start()

    def cancel_run(self):
        self.stop.set();self.cancel.set()
        self.cancel_button.configure(state="disabled")
        self.status.configure(text="Остановка… (проверка готовности завершится по своему лимиту)")

    def show_stage(self,event,stamp):
        phase=event["phase"]
        if phase=="launch":self.engine_started=stamp
        label=PHASES.get(phase,phase)
        done,total=event.get("completed"),event.get("total")
        if type(done) is int and type(total) is int and 0<=done<=total and total>0:
            self.bar.stop();self.bar.configure(mode="determinate",maximum=total,value=done)
            label+=f" · {done} / {total}"
            if event.get("success") is False:label+=" · последняя страница с ошибкой"
        elif phase!=self.phase:
            self.bar.stop();self.bar.configure(mode="indeterminate",maximum=100,value=0);self.bar.start(20)
        self.phase=phase
        self.phase_label.configure(text=label)

    def poll(self):
        try:
            while True:
                kind,data=self.events.get_nowait()
                if kind=="task":
                    label,stamp=data
                    self.task_started=stamp;self.engine_started=None;self.phase=None
                    self.status.configure(text=label)
                    self.show_stage({"phase":"probe"},stamp)
                elif kind=="stage":self.show_stage(*data)
                elif kind=="result":self.records.append(data);self.refresh_results()
                elif kind=="error":messagebox.showerror("Испытания",data)
                elif kind=="done":
                    self.running=False
                    for widget in self.mutations:widget.configure(state="normal")
                    self.stop_button.configure(state="disabled");self.cancel_button.configure(state="disabled")
                    self.bar.stop();self.bar.configure(mode="determinate",value=0)
                    self.phase_label.configure(text="Очередь завершена")
                    self.status.configure(text=data)
                    self.task_started=None;self.engine_started=None
                    self.tabs.select(2)
        except queue.Empty:pass
        if self.running and self.task_started is not None:
            now=time.monotonic()
            label="Всего "+elapsed_text(now-self.task_started)
            if self.engine_started is not None:
                label+=" · распознавание "+elapsed_text(now-self.engine_started)+" / "+elapsed_text(self.task_limit)
            self.timer.configure(text=label)
        self.root.after(150,self.poll)

    def set_diagnostic(self,text):
        self.diagnostic.configure(state="normal")
        self.diagnostic.delete("1.0","end")
        self.diagnostic.insert("1.0",text)
        self.diagnostic.configure(state="disabled")
        self.diagnostic.see("end")

    def refresh_results(self):
        self.summary.delete(*self.summary.get_children())
        for i,r in enumerate(self.records):
            m=r.get("metrics",{})
            rss=r.get("peak_rss_kib")
            self.summary.insert("","end",iid=str(i),values=(r.get("case_name",r.get("case")),r["engine"],r.get("track","—"),LABELS.get(r["status"],r["status"]),pct(m.get("title_f1")),pct(m.get("destination_exact_recall")),pct(m.get("level_accuracy")),r.get("seconds","—"),round(rss/1024,1) if rss is not None else "—"))
        self.result_label.configure(text=f"Прогонов: {len(self.records)}")
        for t in (self.reference_tree,self.predicted_tree):t.delete(*t.get_children())
        self.set_diagnostic("Выбери результат в таблице")

    def show_result(self,_=None):
        sel=self.summary.selection()
        if not sel:return
        r=self.records[int(sel[0])]
        reference=r.get("reference")
        if reference is None:reference=next((c["expected"] for c in self.cases if c["id"]==r["case"]),[])
        for tree,entries in ((self.reference_tree,reference),(self.predicted_tree,r.get("entries",[]))):
            tree.delete(*tree.get_children())
            for e in entries:tree.insert("","end",values=(e["title"],e.get("page") or "—",e.get("level") or "—"))
        m=r.get("metrics",{})
        self.set_diagnostic(f"Пропущено: {len(m.get('missing',[]))} · Лишних: {len(m.get('extra',[]))} · На проверку: {len(m.get('review',[]))} · Покрытие уровней: {pct(m.get('level_coverage'))}" if m else r.get("error",LABELS.get(r["status"],r["status"])))

    def load_report(self):
        if self.running:return
        path=filedialog.askopenfilename(initialdir=self.home/"reports",filetypes=[("JSON","*.json")])
        if path:
            try:
                records=json.loads(Path(path).read_text(encoding="utf-8"))["results"]
                if not isinstance(records,list) or any(not isinstance(r,dict) or not {"engine","status","case"}<=r.keys() for r in records):raise ValueError("Некорректный отчёт")
                self.records=records;self.refresh_results()
            except Exception as exc:messagebox.showerror("Отчёт",str(exc))

    def close(self):
        if self.running:
            messagebox.showinfo("Испытания","Останови очередь и дождись завершения текущего прогона перед закрытием.");return
        if self.save_current(allow_empty=True):self.root.destroy()

if __name__=="__main__":
    root=tk.Tk();App(root);root.mainloop()
