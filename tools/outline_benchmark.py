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

def worker(engine, pdf, case, work, source):
    # Imports live inside separate opt-in environments.
    if engine == "toc-forge":
        subprocess.run([sys.executable, "-m", "toc_forge", "--input", str(pdf),
                        "--output", str(work), "--device", "cpu",
                        "--ocr_model_size", "mobile", "--engine", "onnxruntime",
                        "--model_dir", str(Path(os.environ.get("XDG_DATA_HOME", str(Path.home()/".local/share")))/"libra-outline-bench/models/toc-forge")], check=True, stdout=sys.stderr)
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
        result = analyze_pdf(pdf, start, end, provider=provider)
        offset = detect_page_offset(pdf, end, result["items"], provider=provider)
        return [{"title":e["title"], "page":e["printed_page"]+offset["offset"]
                 if offset and e["printed_page"]+offset["offset"]>0 else None,
                 "level":e.get("level")} for e in result["items"]]
    if engine == "docling":
        from docling.document_converter import DocumentConverter, PdfFormatOption
        from docling.datamodel.base_models import InputFormat
        from docling.datamodel.pipeline_options import PdfPipelineOptions, TesseractCliOcrOptions
        options = PdfPipelineOptions()
        options.ocr_options = TesseractCliOcrOptions(lang=["rus","eng"])
        if hasattr(options,'heading_hierarchy_options'):
            options.heading_hierarchy_options.enabled=True
            options.heading_hierarchy_options.use_bookmarks=False
        # Use the installed release's native section-header predictions.
        # Do not fabricate hierarchy when a header lacks a level.
        doc = DocumentConverter(format_options={InputFormat.PDF:PdfFormatOption(pipeline_options=options)}).convert(pdf).document
        return [{"title":t.text, "page":t.prov[0].page_no if t.prov else None,
                 "level":getattr(t,"level",None)} for t,_ in doc.iterate_items()
                if str(getattr(t.label,"value",t.label))=="section_header"]
    raise ValueError(engine)

def run_case(engine, case, root, env_root, source, timeout):
    pdf = (root/case["pdf"]).resolve()
    exe = env_root/engine/"bin/python"
    start = time.monotonic()
    record = {"case":case["id"], "engine":engine, "status":"error"}
    if not exe.is_file():
        return {**record,"status":"not_installed"}
    if not pdf.is_file():
        return {**record,"status":"missing_pdf"}
    original = digest(pdf)
    record["sha256"] = original
    with tempfile.TemporaryDirectory(prefix="libra-outline-bench-") as tmp:
        work = Path(tmp)
        copy = work/"source.pdf"
        shutil.copyfile(pdf, copy)
        config = work/"case.json"
        config.write_text(json.dumps(case,ensure_ascii=False),encoding="utf-8")
        output = work/"result.json"
        cmd = [str(exe), str(Path(__file__).resolve()), "--worker", engine, str(copy), str(config), str(output)]
        if source:
            cmd += ["--pdf-toc-source", str(source)]
        # Avoid forwarding API tokens. Model files must be prepared before
        # offline evaluation; these flags are advisory, not a network sandbox.
        env = {k:v for k,v in os.environ.items() if not re.search(r"TOKEN|SECRET|API.?KEY|PASSWORD",k,re.I)}
        env.update(HF_HUB_OFFLINE="1",TRANSFORMERS_OFFLINE="1",CUDA_VISIBLE_DEVICES="")
        time_bin = Path("/usr/bin/time")
        rss = work/"rss"
        if time_bin.is_file():
            cmd = [str(time_bin),"-f","%M","-o",str(rss),*cmd]
        try:
            with (work/"stderr.log").open("w") as log:
                with subprocess.Popen(cmd,cwd=work,env=env,stdout=log,stderr=log,start_new_session=True) as proc:
                    try:
                        code=proc.wait(timeout=timeout)
                    except subprocess.TimeoutExpired:
                        try:os.killpg(proc.pid,signal.SIGKILL)
                        except ProcessLookupError:pass
                        proc.wait()
                        raise
                    if code:raise subprocess.CalledProcessError(code,cmd)
            data = json.loads(output.read_text(encoding="utf-8"))
            predicted = data["entries"]
            if predicted:
                validate_entries(predicted)
            record.update(status="ok", entries=predicted, metrics=score(case["expected"],predicted),
                          packages=data["packages"])
        except subprocess.TimeoutExpired:
            record.update(status="timeout")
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
    parser.add_argument("--timeout",type=int,default=900)
    parser.add_argument("--worker",nargs=4,metavar=("ENGINE","PDF","CASE","RESULT"))
    args=parser.parse_args()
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
