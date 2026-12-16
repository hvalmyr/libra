#!/usr/bin/env python3
"""Prepare a local disposable physical-acceptance kit; do not install or publish."""
import argparse
import hashlib
import json
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import zipfile

from prepare_candidate import ROOT, prepare, digest, git

PDFJS_SHA256='a0f6139f8d8de5f62f384b1de899e084f86dceb98b1cd3d8ee0d7bb40b1de541'
PDFJS_URL='https://github.com/mozilla/pdf.js/releases/download/v5.4.149/pdfjs-5.4.149-dist.zip'

FB2='''<?xml version="1.0" encoding="UTF-8"?>
<FictionBook xmlns="http://www.gribuser.ru/xml/fictionbook/2.0">
<description><title-info><genre>nonf_publicism</genre><author><first-name>Libra</first-name><last-name>Fixture</last-name></author><book-title>Acceptance Field Notes</book-title><lang>en</lang></title-info><document-info><author><nickname>Fixture</nickname></author><id>libra-acceptance-fixture</id><version>1.0</version></document-info></description>
<body><section id="first"><title><p>First chapter</p></title><p>The amber compass points toward a quiet library. This synthetic paragraph is for search and annotation.</p><p>Practice a bookmark and return to the same sentence.</p></section><section id="second"><title><p>Second chapter</p></title><p>The silver telescope observes the evening sky. Use this chapter for progress, split reading, and planning.</p></section></body>
</FictionBook>
'''

def prepare_kit(commit,archive,output):
    if not re.fullmatch(r'[0-9a-f]{40}',commit) or git('rev-parse','HEAD')!=commit:
        raise ValueError('Use the exact checked-out commit SHA')
    if git('status','--porcelain','--untracked-files=no'):
        raise ValueError('Tracked checkout must be clean')
    requested=Path(output).expanduser().absolute()
    output=requested.parent.resolve(strict=True)/requested.name
    if output.is_relative_to(ROOT.resolve()):raise ValueError('Kit must be outside the repository')
    if output.exists() or output.is_symlink():raise ValueError('Kit directory already exists')
    archive=Path(archive).expanduser().resolve(strict=True)
    with tempfile.TemporaryDirectory(prefix='libra-physical-kit-') as name:
        tmp=Path(name)
        # Verify the exact copied bytes before any extraction. Only the pinned
        # official archive is accepted; no arbitrary user ZIP is extracted.
        verified=tmp/'pdfjs.zip'
        shutil.copyfile(archive,verified)
        if digest(verified)!=PDFJS_SHA256:raise ValueError('Official PDF.js ZIP checksum mismatch')
        vendor=tmp/'pdfjs';vendor.mkdir()
        with zipfile.ZipFile(verified) as z:z.extractall(vendor)
        stage=tmp/'kit';stage.mkdir()
        prepare(commit,vendor,stage/'candidate')
        receipt=json.loads((stage/'candidate/SOURCE-COMMIT.json').read_text())
        fixtures=stage/'fixtures/Library'
        (fixtures/'Books').mkdir(parents=True)
        (fixtures/'Courses/Acceptance Course').mkdir(parents=True)
        # Reuse the repository's synthetic, real two-page PDF generator.
        sys.path.insert(0,str(ROOT/'tests'))
        try:
            from release_bundle_smoke import pdf_fixture
            pdf_fixture(fixtures/'Books/fixture.pdf')
            pdf_fixture(fixtures/'Courses/Acceptance Course/lesson.pdf')
        finally:sys.path.pop(0)
        (fixtures/'Books/fixture.fb2').write_text(FB2,encoding='utf-8')
        baseline={p.relative_to(fixtures).as_posix():digest(p) for p in sorted(fixtures.rglob('*')) if p.is_file()}
        (stage/'FIXTURE-SHA256.json').write_text(json.dumps(baseline,indent=2,sort_keys=True)+'\n',encoding='utf-8')
        evidence={'commit':commit,'tree':receipt['tree'],'archive_sha256':receipt['sha256'],'pdfjs_zip_sha256':PDFJS_SHA256,'status':'UNTESTED','platform':{'os':None,'kernel':None,'desktop':None,'browser':None,'python_tk':None,'orca':None},'scenarios':{f'P{i:02}':{'result':'PENDING','notes':''} for i in range(1,11)}}
        (stage/'ACCEPTANCE-RESULT.json').write_text(json.dumps(evidence,indent=2)+'\n',encoding='utf-8')
        shutil.copyfile(ROOT/'docs/rc35-release-acceptance.md',stage/'ACCEPTANCE-PROCEDURE.md')
        instructions=f"""# Local Libra physical acceptance kit

Candidate: {commit}
Version: {receipt['version']}
Archive SHA-256: {receipt['sha256']}

This kit is not a release, installation, or passed physical acceptance.
Use a disposable VM or separate OS test account, not your normal desktop
profile or live library. Copy only this kit into that environment.

1. Independently obtain the expected candidate digest from the trusted
   builder; in candidate/ run: sha256sum --check SHA256SUMS
2. Extract the verified archive in the disposable account. Open its
   setup_gui.py with system Python, or use install.sh.
3. Choose an empty library root for P01. For reading/transfer scenarios,
   use copies of fixtures/Library, never the originals or personal books.
4. Follow ACCEPTANCE-PROCEDURE.md. Keep all ten scenarios PENDING until
   actually exercised on the physical environment. Record failures as FAIL,
   unavailable scenarios as BLOCKED, never as PASS.
5. Check copied fixture hashes against FIXTURE-SHA256.json after reading
   and transfer. Keep all logs, screenshots and ACCEPTANCE-RESULT.json local
   until reviewed for privacy. Share only redacted evidence.
6. Before deleting the disposable account/VM, close Libra and stop its
   own launcher. Never stop or alter the production service or Docker.

No scripts are executed against a live installation by the kit preparer.
"""
        (stage/'START-HERE.md').write_text(instructions,encoding='utf-8')
        # Exclusive destination; a failed copy is incomplete and is never
        # marked ready. Do not delete arbitrary paths during error handling.
        output.mkdir(mode=0o700)
        for child in sorted(stage.iterdir()):
            if child.is_dir():shutil.copytree(child,output/child.name)
            else:shutil.copyfile(child,output/child.name)
        (output/'KIT-READY').write_text('PREPARED_NOT_ACCEPTED\n',encoding='ascii')
    print('Local acceptance kit:',output)
    return output

def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--commit',required=True)
    parser.add_argument('--pdfjs-archive',required=True)
    parser.add_argument('--output-dir',required=True)
    args=parser.parse_args()
    try:prepare_kit(args.commit,args.pdfjs_archive,args.output_dir)
    except (OSError,ValueError,subprocess.CalledProcessError,zipfile.BadZipFile) as exc:raise SystemExit('Kit preparation failed: '+str(exc))

if __name__=='__main__':main()
