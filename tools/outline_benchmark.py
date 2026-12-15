#!/usr/bin/env python3
"""Offline, opt-in outline benchmark. Never runs as part of the reader."""
import argparse
import difflib
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import signal
import subprocess
import sys
import tempfile
import time
import unicodedata

ENGINES = ("toc-forge", "pdf-toc-ocr", "chapter-segmentation", "docling")

def norm(value):
    return " ".join(re.findall(r"\w+", unicodedata.normalize("NFKC", value).casefold().replace("ё", "е")))

def similarity(a, b):
    a,b=norm(a),norm(b)
    # Adjacent numbered chapters are not interchangeable, even with nearly
    # identical titles. Keep numeric mismatches out of the title alignment.
    na,nb=re.findall(r"\d+",a),re.findall(r"\d+",b)
    if na and nb and na!=nb:
        return 0.0
    ra=re.match(r"^(?:глава|часть|chapter|part|section)\s+([ivxlcdm]+)\b",a)
    rb=re.match(r"^(?:глава|часть|chapter|part|section)\s+([ivxlcdm]+)\b",b)
    if ra and rb and ra[1]!=rb[1]:
        return 0.0
    return difflib.SequenceMatcher(None, a, b, autojunk=False).ratio()

def score(expected, predicted):
    # Ordered one-to-one alignment. Match by title, never by destination:
    # wrong destinations must remain visible as errors.
    n, m = len(expected), len(predicted)
    if n > 1000 or m > 1000:
        raise ValueError("Maximum 1000 outline entries")
    dp = [[0.0] * (m + 1) for _ in range(n + 1)]
    for i in range(1, n + 1):
        for j in range(1, m + 1):
            s = similarity(expected[i-1]["title"], predicted[j-1]["title"])
            dp[i][j] = max(dp[i-1][j], dp[i][j-1],
                           dp[i-1][j-1] + 1 + s/1000 if s >= .85 else -1)
    pairs = []
    i, j = n, m
    while i and j:
        s = similarity(expected[i-1]["title"], predicted[j-1]["title"])
        if s >= .85 and abs(dp[i][j] - (dp[i-1][j-1]+1+s/1000)) < 1e-8:
            pairs.append((i-1, j-1))
            i -= 1
            j -= 1
        elif dp[i-1][j] >= dp[i][j-1]:
            i -= 1
        else:
            j -= 1
    pairs.reverse()
    matched = len(pairs)
    precision = matched/m if m else 0
    recall = matched/n if n else 0
    exact = near = levels = level_known = exact_titles = 0
    diagnostics = []
    for i, j in pairs:
        a, b = expected[i], predicted[j]
        exact_titles += norm(a["title"]) == norm(b["title"])
        p = b.get("page")
        delta = abs(a["page"]-p) if type(p) is int else None
        exact += delta == 0
        near += delta is not None and delta <= 1
        if b.get("level") is not None and a.get("level") is not None:
            level_known += 1
            levels += a["level"] == b["level"]
        if delta != 0 or norm(a["title"]) != norm(b["title"]) or a.get("level") != b.get("level"):
            diagnostics.append({"expected": a, "predicted": b})
    return {"expected": n, "predicted": m, "matched": matched,
            "title_precision": precision, "title_recall": recall,
            "title_f1": 2*precision*recall/(precision+recall) if precision+recall else 0,
            "exact_titles": exact_titles,
            "destination_exact_recall": exact/n if n else 0,
            "destination_within_one_recall": near/n if n else 0,
            "level_coverage": level_known/n if n else 0,
            "level_accuracy": levels/level_known if level_known else None,
            "missing": [e for k,e in enumerate(expected) if k not in {i for i,j in pairs}],
            "extra": [e for k,e in enumerate(predicted) if k not in {j for i,j in pairs}],
            "review": diagnostics}

def digest(path):
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1024*1024), b""):
            h.update(chunk)
    return h.hexdigest()

def validate_entries(entries, reference=False):
    if not isinstance(entries, list) or not entries or len(entries)>1000:
        raise ValueError("Expected 1–1000 entries")
    for e in entries:
        if not isinstance(e, dict) or not isinstance(e.get("title"), str) or not e["title"].strip():
            raise ValueError("Missing title")
        if reference and (type(e.get("page")) is not int or e["page"]<1):
            raise ValueError("Ground truth requires 1-based PDF page")
        if e.get("page") is not None and (type(e["page"]) is not int or e["page"]<1):
            raise ValueError("Invalid PDF page")
        if e.get("level") is not None and (type(e["level"]) is not int or e["level"]<1):
            raise ValueError("Levels start at 1")
    return entries


def network_prefix():
    """Direct IP networking is isolated for the worker and its descendants."""
    if sys.platform!="linux" or not shutil.which("unshare"):
        raise RuntimeError("Нужен Linux с util-linux (unshare).")
    return [shutil.which("unshare"), "--user", "--map-root-user", "--net", "--"]

def namespace():
    return os.readlink("/proc/self/ns/net")

def require_isolated():
    parent=os.environ.get("LIBRA_PARENT_NETNS")
    if not parent or namespace()==parent:
        raise RuntimeError("Worker network namespace is not isolated")

def worker_env():
    env={k:v for k,v in os.environ.items()
         if not re.search(r"TOKEN|SECRET|API.?KEY|PASSWORD|PROXY|DBUS|SSH_AUTH_SOCK",k,re.I)}
    env.update(HF_HUB_OFFLINE="1",TRANSFORMERS_OFFLINE="1",CUDA_VISIBLE_DEVICES="",
               LIBRA_PARENT_NETNS=namespace())
    return env

def check_isolation():
    try:
        p=subprocess.run(network_prefix()+[sys.executable,"-c",
              "import os;print(os.readlink('/proc/self/ns/net'))"],
              capture_output=True,text=True,timeout=10,check=True)
        if not p.stdout.strip().startswith("net:[") or p.stdout.strip()==namespace():
            raise RuntimeError("Network namespace did not change")
    except (OSError,subprocess.SubprocessError,RuntimeError) as exc:
        detail=getattr(exc,"stderr",None) or str(exc)
        raise RuntimeError("Сетевая изоляция недоступна: "+detail.strip()) from exc

def model_root():
    return Path(os.environ.get("XDG_DATA_HOME",str(Path.home()/".local/share")))/"libra-outline-bench/models/toc-forge"

def docling_model_path(settings):
    # The downloader writes a directory tree under settings.cache_dir/models,
    # not a Hugging Face hub snapshot. Use that exact path in offline mode.
    path=Path(settings.artifacts_path or (settings.cache_dir/"models")).expanduser()
    if not path.is_dir():
        raise RuntimeError("Модели Docling не найдены: "+str(path)+
                           ". Выполни docling-tools models download layout")
    return path

def docling_converter():
    from docling.document_converter import DocumentConverter, PdfFormatOption
    from docling.datamodel.base_models import InputFormat
    from docling.datamodel.pipeline_options import PdfPipelineOptions, TesseractCliOcrOptions
    from docling.datamodel.settings import settings
    options=PdfPipelineOptions()
    options.artifacts_path=docling_model_path(settings)
    # The outline benchmark only needs text, layout and section headings.
    # TableFormer is irrelevant and loads additional OpenCV/model dependencies.
    options.do_table_structure=False
    options.ocr_options=TesseractCliOcrOptions(lang=["rus","eng"])
    if hasattr(options,"heading_hierarchy_options"):
        options.heading_hierarchy_options.enabled=True
        options.heading_hierarchy_options.use_bookmarks=False
    return DocumentConverter(allowed_formats=[InputFormat.PDF],format_options={InputFormat.PDF:PdfFormatOption(pipeline_options=options)})

def probe_pdf(path):
    # A tiny public synthetic PDF. No personal content is ever passed to
    # a readiness check; the exact same Docling converter is exercised.
    stream=b"BT /F1 18 Tf 40 720 Td (Chapter 1 - Readiness test) Tj ET"
    objects=[b"<< /Type /Catalog /Pages 2 0 R >>",
             b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
             b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Resources << /Font << /F1 4 0 R >> >> /Contents 5 0 R >>",
             b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
             b"<< /Length "+str(len(stream)).encode()+b" >>\nstream\n"+stream+b"\nendstream"]
    data=bytearray(b"%PDF-1.4\n");offsets=[0]
    for n,obj in enumerate(objects,1):
        offsets.append(len(data));data.extend(str(n).encode()+b" 0 obj\n"+obj+b"\nendobj\n")
    xref=len(data);data.extend(b"xref\n0 6\n0000000000 65535 f \n")
    for offset in offsets[1:]:data.extend(f"{offset:010d} 00000 n \n".encode())
    data.extend(f"trailer\n<< /Size 6 /Root 1 0 R >>\nstartxref\n{xref}\n%%EOF\n".encode())
    path.write_bytes(data)

def probe_engine(engine,source):
    require_isolated()
    if engine=="docling":
        with tempfile.TemporaryDirectory() as tmp:
            pdf=Path(tmp)/"probe.pdf";probe_pdf(pdf)
            result=docling_converter().convert(pdf)
            if not result.document:raise RuntimeError("Docling did not return a document")
    elif engine=="toc-forge":
        from toc_forge.gui_support import all_models_exist
        import fitz, onnxruntime
        if not all_models_exist(str(model_root())):
            raise RuntimeError("Модели TOC Forge не найдены: "+str(model_root()))
    elif engine=="pdf-toc-ocr":
        if source is None:raise RuntimeError("Не указан исходный код PDF TOC OCR")
        sys.path.insert(0,str(source))
        from app.core import analyze_pdf
        from app.ocr_providers import create_provider
        import pytesseract
        if not {"chi_sim","eng"}<=set(pytesseract.get_languages()):
            raise RuntimeError("Нужны языки Tesseract chi_sim и eng")
        create_provider("tesseract")
    elif engine=="chapter-segmentation":
        from chapter_segmentation.segmentation import analyze_attachment
        from chapter_segmentation.ocr_backends.tesseract import TesseractOcrBackend
        import pytesseract
        if "eng" not in pytesseract.get_languages():raise RuntimeError("Нужен Tesseract eng")
    else:raise ValueError(engine)

def readiness(engine,env_root,source):
    exe=env_root/engine/"bin/python"
    if not exe.is_file():return "not_installed","Окружение не найдено"
    try:
        check_isolation()
        cmd=network_prefix()+[str(exe),str(Path(__file__).resolve()),"--probe",engine]
        if source:cmd+=["--pdf-toc-source",str(source)]
        # Run in a new process group; reap descendants on timeout.
        with tempfile.TemporaryDirectory(prefix="libra-probe-") as tmp:
            log=Path(tmp)/"probe.log"
            with log.open("w") as out:
                with subprocess.Popen(cmd,cwd=tmp,env=worker_env(),stdout=out,stderr=out,start_new_session=True) as proc:
                    try:code=proc.wait(timeout=180)
                    except subprocess.TimeoutExpired:
                        try:os.killpg(proc.pid,signal.SIGKILL)
                        except ProcessLookupError:pass
                        proc.wait()
                        return "not_ready","Истёк лимит проверки моделей (180 с)"
            if code:
                with log.open("rb") as f:
                    f.seek(max(0,log.stat().st_size-3500))
                    return "not_ready",f.read().decode("utf-8","replace")
        return "ready","Проверка пройдена"
    except (OSError,RuntimeError) as exc:
        return "isolation_unavailable",str(exc)



def progress_emit(phase, **data):
    """Atomic latest progress snapshot, written only in a benchmark worker."""
    target=os.environ.get("LIBRA_OUTLINE_PROGRESS")
    if not target:return
    path=Path(target);tmp=path.with_suffix(".tmp")
    tmp.write_text(json.dumps({"phase":phase,**data},ensure_ascii=False),encoding="utf-8")
    tmp.replace(path)

def docling_progress(event):
    kind=getattr(event.kind,"value",event.kind)
    if kind=="phase_started":
        phase=getattr(event.phase,"value",event.phase)
        progress_emit({"initialize":"models","build":"pages","assemble":"assemble","enrich":"enrich"}.get(phase,"engine"))
    elif kind=="page_completed":
        # completed_pages includes failed pages; never infer completion from page_no.
        progress_emit("pages",completed=event.completed_pages,total=event.total_pages,
                      last_page=event.page_no,success=event.success)
    elif kind=="document_completed":
        progress_emit("extract")

def wait_worker(proc,timeout,progress_path=None,progress=None,cancel=None):
    """Poll without buffering engine logs or blocking the UI event loop."""
    deadline=time.monotonic()+timeout
    previous=None
    while True:
        if progress_path and progress:
            try:
                raw=progress_path.read_text(encoding="utf-8")
                if raw!=previous:
                    event=json.loads(raw)
                    if isinstance(event,dict) and isinstance(event.get("phase"),str):
                        progress(event);previous=raw
            except (OSError,ValueError):pass
        code=proc.poll()
        if code is not None:return code
        cancelled=cancel is not None and cancel.is_set()
        if cancelled or time.monotonic()>=deadline:
            try:os.killpg(proc.pid,signal.SIGKILL)
            except ProcessLookupError:pass
            proc.wait()
            if cancelled:raise InterruptedError("Прогон остановлен")
            raise subprocess.TimeoutExpired(proc.args,timeout)
        time.sleep(.2)


def worker(engine, pdf, case, work, source):
    require_isolated()
    # Imports live inside separate opt-in environments.
    progress_emit('models' if engine=='docling' else 'engine')
    if engine == "toc-forge":
        subprocess.run([sys.executable, "-m", "toc_forge", "--input", str(pdf),
                        "--output", str(work), "--device", "cpu",
                        "--ocr_model_size", "mobile", "--engine", "onnxruntime",
                        "--model_dir", str(model_root())], check=True, stdout=sys.stderr)
        import fitz
        with fitz.open(work/(pdf.stem+"_bookmarked.pdf")) as doc:
            return [{"title":t, "page":p if p>0 else None, "level":l} for l,t,p in doc.get_toc()]
    if engine == "chapter-segmentation":
        result = subprocess.run([sys.executable, "-m", "chapter_segmentation.cli", "analyze", str(pdf),
                                 "--ocr-backend", "tesseract", "--ocr-cache-dir", str(work/"ocr")],
                                check=True, capture_output=True, text=True)
        return [{"title":e["title"], "page":e["pdf_start_index"]+1, "level":None}
                for e in json.loads(result.stdout)["chapters"]]
    if engine == "pdf-toc-ocr":
        if source is None:
            raise ValueError("Provide --pdf-toc-source")
        sys.path.insert(0, str(source))
        from app.core import analyze_pdf, detect_toc_pages, detect_page_offset
        from app.ocr_providers import create_provider
        # The pinned upstream Tesseract provider hardcodes chi_sim+eng.
        # Evaluate as shipped; do not pretend it supports Russian.
        provider = create_provider("tesseract")
        bounds = case.get("toc_range")
        start,end = bounds if bounds is not None else detect_toc_pages(pdf, provider=provider)
        def on_progress(done,total,message):
            progress_emit("toc_pages",completed=done,total=total)
        result = analyze_pdf(pdf, start, end, provider=provider,progress=on_progress)
        progress_emit("mapping")
        offset = detect_page_offset(pdf, end, result["items"], provider=provider)
        return [{"title":e["title"], "page":e["printed_page"]+offset["offset"]
                 if offset and e["printed_page"]+offset["offset"]>0 else None,
                 "level":e.get("level")} for e in result["items"]]
    if engine == "docling":
        converter=docling_converter()
        import inspect
        # Older releases lack the callback; show an indeterminate phase instead.
        kwargs={"progress_callback":docling_progress} if "progress_callback" in inspect.signature(converter.convert).parameters else {}
        progress_emit("engine")
        result=converter.convert(pdf,**kwargs)
        status=getattr(result.status,"value",result.status)
        if status!="success":raise RuntimeError("Docling завершил конвертацию со статусом "+str(status))
        progress_emit("extract")
        doc=result.document
        return [{"title":t.text, "page":t.prov[0].page_no if t.prov else None,
                 "level":getattr(t,"level",None)} for t,_ in doc.iterate_items()
                if str(getattr(t.label,"value",t.label))=="section_header"]
    raise ValueError(engine)

def run_case(engine, case, root, env_root, source, timeout, progress=None, cancel=None):
    def notify(phase,**data):
        if progress:progress({'phase':phase,**data})
    pdf = (root/case["pdf"]).resolve()
    exe = env_root/engine/"bin/python"
    start = time.monotonic()
    record = {"case":case["id"], "engine":engine, "status":"error"}
    if not exe.is_file():
        return {**record,"status":"not_installed"}
    if not pdf.is_file():
        return {**record,"status":"missing_pdf"}
    notify("probe")
    ready,detail=readiness(engine,env_root,source)
    if ready!="ready":return {**record,"status":ready,"error":detail}
    if cancel is not None and cancel.is_set():return {**record,"status":"cancelled"}
    notify("copy")
    original = digest(pdf)
    record["sha256"] = original
    with tempfile.TemporaryDirectory(prefix="libra-outline-bench-") as tmp:
        work = Path(tmp)
        copy = work/"source.pdf"
        shutil.copyfile(pdf, copy)
        config = work/"case.json"
        config.write_text(json.dumps(case,ensure_ascii=False),encoding="utf-8")
        output = work/"result.json"
        cmd = network_prefix()+[str(exe), str(Path(__file__).resolve()), "--worker", engine, str(copy), str(config), str(output)]
        if source:
            cmd += ["--pdf-toc-source", str(source)]
        env=worker_env()
        progress_path=work/"progress.json"
        env["LIBRA_OUTLINE_PROGRESS"]=str(progress_path)
        time_bin = Path("/usr/bin/time")
        rss = work/"rss"
        if time_bin.is_file():
            cmd = [str(time_bin),"-f","%M","-o",str(rss),*cmd]
        try:
            with (work/"stderr.log").open("w") as log:
                with subprocess.Popen(cmd,cwd=work,env=env,stdout=log,stderr=log,start_new_session=True) as proc:
                    notify("launch",limit=timeout)
                    code=wait_worker(proc,timeout,progress_path,progress,cancel)
                    if code:raise subprocess.CalledProcessError(code,cmd)
            notify("score")
            data = json.loads(output.read_text(encoding="utf-8"))
            predicted = data["entries"]
            if predicted:
                validate_entries(predicted)
            record.update(status="ok", entries=predicted, metrics=score(case["expected"],predicted),
                          packages=data["packages"])
        except subprocess.TimeoutExpired:
            record.update(status="timeout",error=f"Лимит распознавания: {timeout} с")
        except InterruptedError:
            record.update(status="cancelled")
        except Exception as exc:
            record.update(error=str(exc))
            log_path=work/"stderr.log"
            if log_path.is_file():
                with log_path.open("rb") as f:
                    f.seek(max(0,log_path.stat().st_size-3000))
                    record["log_tail"]=f.read().decode("utf-8","replace")
        if rss.is_file():
            try:record["peak_rss_kib"]=int(rss.read_text().splitlines()[-1])
            except (ValueError,IndexError):pass
    notify("verify")
    if digest(pdf)!=original:
        raise RuntimeError("Original PDF changed during benchmark")
    record["seconds"]=round(time.monotonic()-start,3)
    return record

def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--manifest",type=Path)
    parser.add_argument("--env-root",type=Path,default=Path.home()/".local/share/libra-outline-bench/venvs")
    parser.add_argument("--pdf-toc-source",type=Path)
    parser.add_argument("--engine",choices=ENGINES,action="append")
    parser.add_argument("--output",type=Path)
    parser.add_argument("--timeout",type=int,default=3600)
    parser.add_argument("--worker",nargs=4,metavar=("ENGINE","PDF","CASE","RESULT"))
    parser.add_argument("--probe",choices=ENGINES)
    args=parser.parse_args()
    if args.probe:
        probe_engine(args.probe,args.pdf_toc_source)
        return
    if args.worker:
        import importlib.metadata
        engine,pdf,case,result=args.worker
        pdf,case,result=map(Path,(pdf,case,result))
        entries=worker(engine,pdf,json.loads(case.read_text(encoding="utf-8")),pdf.parent,args.pdf_toc_source)
        packages={d.metadata["Name"]:d.version for d in importlib.metadata.distributions() if d.metadata["Name"]}
        result.write_text(json.dumps({"entries":entries,"packages":packages},ensure_ascii=False),encoding="utf-8")
        return
    if not args.manifest or not args.output or args.timeout<1:
        parser.error("--manifest, --output and a positive --timeout are required")
    if args.output.exists():
        parser.error("Output already exists; choose a fresh report path")
    manifest=json.loads(args.manifest.read_text(encoding="utf-8"))
    cases=manifest["cases"]
    if not cases or len({c["id"] for c in cases})!=len(cases):
        parser.error("Provide cases with unique IDs")
    for case in cases:
        validate_entries(case["expected"],True)
    results=[]
    for case in cases:
        for engine in args.engine or ENGINES:
            record=run_case(engine,case,args.manifest.resolve().parent,args.env_root.resolve(),
                            args.pdf_toc_source.resolve() if args.pdf_toc_source else None,args.timeout)
            results.append(record)
            print(case["id"],engine,record["status"],flush=True)
            # Save incremental progress locally; never upload report or books.
            args.output.write_text(json.dumps({"results":results},ensure_ascii=False,indent=2),encoding="utf-8")
if __name__=="__main__":
    main()
