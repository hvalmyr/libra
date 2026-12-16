#!/usr/bin/env python3
"""Build a local, offline Linux release bundle from an explicit source allowlist."""
import argparse, gzip, hashlib, json, os, re, shutil, sys, tarfile, tempfile
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from deploy import NAMES
sys.path.insert(0,str(ROOT/'app'))
from lifecycle import pdfjs_source,sha,json_bytes,verify_bundle,BUNDLE_TOP as TOP,PDF_DIRS,PDF_NOTICES
def build(pdfjs,output):
    source=pdfjs_source(pdfjs);output=Path(output).expanduser().absolute()
    if output.exists() or output.is_symlink():raise ValueError('Output exists; not overwriting')
    if not output.parent.is_dir():raise ValueError('Output directory missing')
    if not any((source/name).is_file() and (source/name).stat().st_size>0 for name in ('LICENSE','LICENSE.txt')):raise ValueError('PDF.js license notice is required for a bundled distribution')
    version=(ROOT/'VERSION').read_text().strip()
    if not re.fullmatch(r'[0-9]+\.[0-9]+\.[0-9]+(?:-rc\.[0-9]+)?',version):raise ValueError('Invalid release version')
    name='libra-'+version
    with tempfile.TemporaryDirectory(prefix='libra-build-') as tmp:
        bundle=Path(tmp)/name;bundle.mkdir()
        for rel in (*TOP,*('app/'+n for n in NAMES)):
            src=ROOT/rel
            if src.is_symlink() or not src.is_file():raise ValueError('Missing source: '+rel)
            dst=bundle/rel;dst.parent.mkdir(parents=True,exist_ok=True);shutil.copyfile(src,dst);dst.chmod(0o644)
        (bundle/'install.sh').chmod(0o755)
        vendor=bundle/'vendor/pdfjs';vendor.mkdir(parents=True)
        for directory in PDF_DIRS:
            if (source/directory).is_dir():shutil.copytree(source/directory,vendor/directory)
        for notice in PDF_NOTICES:
            if (source/notice).is_file():shutil.copyfile(source/notice,vendor/notice)
        files={str(p.relative_to(bundle)):sha(p) for p in sorted(bundle.rglob('*')) if p.is_file()}
        (bundle/'bundle-manifest.json').write_bytes(json_bytes({'version':version,'files':files}))
        verify_bundle(bundle,NAMES)
        fd,temp=tempfile.mkstemp(dir=output.parent,prefix='.libra-bundle-');os.close(fd);temp=Path(temp)
        try:
            def metadata(info):
                info.uid=info.gid=0;info.uname=info.gname='';info.mode=0o755 if info.isdir() or info.name.endswith('/install.sh') else 0o644
                info.mtime=0
                info.pax_headers={}
                return info
            # Normalize both tar metadata and the gzip header; the temporary
            # filename, wall clock and copied file mtimes are not release inputs.
            with temp.open('wb') as raw:
                with gzip.GzipFile(filename='',mode='wb',fileobj=raw,mtime=0) as compressed:
                    with tarfile.open(fileobj=compressed,mode='w',format=tarfile.PAX_FORMAT) as archive:
                        archive.add(bundle,arcname=name,filter=metadata)
            os.link(temp,output)
        finally:temp.unlink(missing_ok=True)
    print('Local release bundle:',output,'\nSHA-256:',sha(output))
    return output
def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--pdfjs-dir',required=True);p.add_argument('--output',required=True);a=p.parse_args()
    try:build(a.pdfjs_dir,a.output)
    except (OSError,ValueError) as e:raise SystemExit('Bundle build failed: '+str(e))
if __name__=='__main__':main()
