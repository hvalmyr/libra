#!/usr/bin/env python3
"""Explicit online setup of isolated benchmark environments (Linux)."""
import argparse
import os
from pathlib import Path
import shutil
import subprocess
import sys
import venv

HOME=Path(os.environ.get("XDG_DATA_HOME",str(Path.home()/".local/share")))/"libra-outline-bench"
SOURCES={
 "toc-forge":("https://github.com/electroniccc/toc_forge.git","4ea369fef904c8d1cd8a9653c3cfabcc8dabdd31"),
 "pdf-toc-ocr":("https://github.com/ennheng/pdf-toc-ocr.git","577c36d248556d69f17ee2dd07ba5a24463a9889"),
 "chapter-segmentation":("https://github.com/cboulanger/chapter-segmentation.git","c8fc55e7cbfe7cf42d998dfff5409264234e5927"),
 "docling":("https://github.com/docling-project/docling.git","bae625a44b343d929b9a1e72c1a9007482c6d1fd"),
}
def run(*args,**kwargs):
    subprocess.run([str(x) for x in args],check=True,**kwargs)
def install(engine):
    source=HOME/"src"/engine;env=HOME/"venvs"/engine;marker=HOME/"installed"/engine
    url,sha=SOURCES[engine]
    marker.unlink(missing_ok=True)
    source.parent.mkdir(parents=True,exist_ok=True)
    if not source.exists():run("git","clone","--no-checkout",url,source)
    if subprocess.check_output(["git","-C",str(source),"remote","get-url","origin"],text=True).strip()!=url:
        raise RuntimeError("Unexpected source origin")
    if subprocess.check_output(["git","-C",str(source),"status","--porcelain"],text=True).strip():
        raise RuntimeError("Source checkout contains local changes")
    run("git","-C",source,"fetch","origin",sha)
    run("git","-C",source,"checkout","--detach",sha)
    venv.EnvBuilder(with_pip=True).create(env)
    python=env/"bin/python"
    pip=[python,"-m","pip","install"]
    if engine=="toc-forge":run(*pip,str(source)+"[onnx-cpu]","pymupdf")
    elif engine=="pdf-toc-ocr":run(*pip,"-r",source/"requirements.txt","pytesseract")
    elif engine=="chapter-segmentation":run(*pip,str(source)+"[tesseract]")
    else:run(*pip,source)
    run(python,"-m","pip","check")
    marker.parent.mkdir(parents=True,exist_ok=True)
    marker.with_suffix(".freeze.txt").write_text(subprocess.check_output([str(python),"-m","pip","freeze"],text=True),encoding="utf-8")
    marker.write_text(sha+"\n",encoding="utf-8")
def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--engine",choices=tuple(SOURCES),action="append")
    p.add_argument("--all",action="store_true")
    p.add_argument("--allow-unverified-license",action="store_true",help="Explicitly allow experimental Chapter Segmentation installation")
    a=p.parse_args()
    if sys.version_info[:2]!=(3,12):p.error("Use Python 3.12")
    if not shutil.which("git"):p.error("Install git first")
    engines=list(SOURCES) if a.all else a.engine
    if not engines:p.error("Choose --engine or --all")
    if "chapter-segmentation" in engines and not a.allow_unverified_license:
        p.error("Chapter Segmentation license unverified; review rights before using --allow-unverified-license")
    print("Network required. This installs third-party code in separate venvs; no books are opened.",flush=True)
    failed=[]
    for e in dict.fromkeys(engines):
        try:install(e);print(e,"installed (models not checked)",flush=True)
        except (OSError,RuntimeError,subprocess.CalledProcessError) as exc:failed.append(e);print(e,str(exc),file=sys.stderr)
    print("Prepare OCR language packages and model caches using public test data before disabling network.")
    return int(bool(failed))
if __name__=="__main__":sys.exit(main())
