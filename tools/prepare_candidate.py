#!/usr/bin/env python3
"""Build a local test candidate from an exact trusted Git commit; never publish."""
import argparse
import hashlib
import json
from pathlib import Path
import re
import subprocess
import sys
import tarfile
import tempfile

ROOT=Path(__file__).resolve().parents[1]

def git(*args):
    return subprocess.check_output(['git','-C',str(ROOT),*args],text=True).strip()

def digest(path):
    h=hashlib.sha256()
    with path.open('rb') as f:
        for chunk in iter(lambda:f.read(1024*1024),b''):h.update(chunk)
    return h.hexdigest()

def prepare(commit,pdfjs,output):
    if not re.fullmatch(r'[0-9a-f]{40}',commit) or git('rev-parse','--verify',commit+'^{commit}')!=commit:
        raise ValueError('Specify an exact trusted 40-character commit SHA')
    tree=git('rev-parse',commit+'^{tree}')
    pdfjs=Path(pdfjs).expanduser().resolve(strict=True)
    output=Path(output).expanduser().absolute()
    if output.exists() or output.is_symlink():raise ValueError('Candidate directory already exists')
    with tempfile.TemporaryDirectory(prefix='libra-candidate-') as tmp:
        tmp=Path(tmp);source=tmp/'source';source.mkdir()
        tar=tmp/'source.tar'
        subprocess.run(['git','-C',str(ROOT),'archive','--format=tar','--output='+str(tar),commit],check=True)
        with tarfile.open(tar) as archive:archive.extractall(source,filter='data')
        version=(source/'VERSION').read_text().strip()
        if not re.fullmatch(r'[0-9]+\.[0-9]+\.[0-9]+(?:-rc\.[0-9]+)?',version):raise ValueError('Invalid candidate version')
        name='libra-'+version+'-linux.tar.gz'
        subprocess.run([sys.executable,str(source/'tools/build_bundle.py'),'--pdfjs-dir',str(pdfjs),'--output',str(tmp/name)],cwd=source,check=True)
        output.mkdir(mode=0o700)
        # Exclusive destination; failure leaves a visibly incomplete directory.
        import shutil
        with (tmp/name).open('rb') as src,(output/name).open('xb') as dst:shutil.copyfileobj(src,dst)
        receipt={'commit':commit,'tree':tree,'version':version,'archive':name,'sha256':digest(output/name),'status':'LOCAL_CANDIDATE_NOT_RELEASE_APPROVAL'}
        with (output/'SOURCE-COMMIT.json').open('x',encoding='utf-8') as f:json.dump(receipt,f,indent=2,sort_keys=True);f.write('\n')
        with (output/'SHA256SUMS').open('x',encoding='utf-8') as f:
            for path in (output/name,output/'SOURCE-COMMIT.json'):f.write(digest(path)+'  '+path.name+'\n')
        print('Local candidate:',output)
        return output/name

def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--commit',required=True)
    parser.add_argument('--pdfjs-dir',required=True)
    parser.add_argument('--output-dir',required=True)
    args=parser.parse_args()
    try:prepare(args.commit,args.pdfjs_dir,args.output_dir)
    except (OSError,ValueError,subprocess.CalledProcessError,tarfile.TarError) as exc:raise SystemExit('Candidate preparation failed: '+str(exc))

if __name__=='__main__':main()
