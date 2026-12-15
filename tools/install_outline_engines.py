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
def git_output(source,*args):
    return subprocess.check_output(["git","-C",str(source),*args],text=True).strip()

def prepare_source(source,url,sha,recover_empty=False):
    source.parent.mkdir(parents=True,exist_ok=True)
    if not source.exists():
        # A normal clone populates the index and worktree before the dirty check.
        run("git","clone",url,source)
    if git_output(source,"remote","get-url","origin")!=url:
        raise RuntimeError("Unexpected source origin")
    if git_output(source,"status","--porcelain"):
        # Recover only a completely empty no-checkout clone and only when
        # explicitly requested. Never reset a populated or modified tree.
        empty=not git_output(source,"ls-files") and all(p.name==".git" for p in source.iterdir())
        if not (recover_empty and empty):
            raise RuntimeError("Source checkout contains local changes")
        run("git","-C",source,"checkout","--detach","HEAD")
        if git_output(source,"status","--porcelain"):
            raise RuntimeError("Recovered source is not clean")
    if subprocess.run(["git","-C",str(source),"cat-file","-e",sha+"^{commit}"],
                      stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL).returncode:
        run("git","-C",source,"fetch","origin",sha)
    run("git","-C",source,"checkout","--detach",sha)
    if git_output(source,"rev-parse","HEAD")!=sha or git_output(source,"status","--porcelain"):
        raise RuntimeError("Source checkout verification failed")

def install(engine,recover_empty=False):
    source=HOME/"src"/engine;env=HOME/"venvs"/engine;marker=HOME/"installed"/engine
    url,sha=SOURCES[engine]
    marker.unlink(missing_ok=True)
    prepare_source(source,url,sha,recover_empty)
    venv.EnvBuilder(with_pip=True).create(env)
    python=env/"bin/python"
    pip=[python,"-m","pip","install"]
    if engine=="toc-forge":run(*pip,str(source)+"[onnx-cpu]","pymupdf")
    elif engine=="pdf-toc-ocr":run(*pip,"-r",source/"requirements.txt","pytesseract")
    elif engine=="chapter-segmentation":run(*pip,str(source)+"[tesseract]")
    else:run(*pip,str(source)+"[format-pdf,convert-core,models-local,cli]")
    run(python,"-m","pip","check")
    marker.parent.mkdir(parents=True,exist_ok=True)
    marker.with_suffix(".freeze.txt").write_text(subprocess.check_output([str(python),"-m","pip","freeze"],text=True),encoding="utf-8")
    marker.write_text(sha+"\n",encoding="utf-8")
def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--engine",choices=tuple(SOURCES),action="append")
    p.add_argument("--all",action="store_true")
    p.add_argument("--allow-unverified-license",action="store_true",help="Explicitly allow experimental Chapter Segmentation installation")
    p.add_argument("--recover-empty-clone",action="store_true",help="Restore only completely empty clones left by the old installer")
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
        try:install(e,a.recover_empty_clone);print(e,"installed (models not checked)",flush=True)
        except (OSError,RuntimeError,subprocess.CalledProcessError) as exc:failed.append(e);print(e,str(exc),file=sys.stderr)
    print("Prepare OCR language packages and model caches using public test data before disabling network.")
    return int(bool(failed))
if __name__=="__main__":sys.exit(main())
