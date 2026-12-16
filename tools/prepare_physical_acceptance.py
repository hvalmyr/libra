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
import zlib

from prepare_candidate import ROOT, prepare, digest, git

PDFJS_SHA256='a0f6139f8d8de5f62f384b1de899e084f86dceb98b1cd3d8ee0d7bb40b1de541'
PDFJS_URL='https://github.com/mozilla/pdf.js/releases/download/v5.4.149/pdfjs-5.4.149-dist.zip'

FB2='''<?xml version="1.0" encoding="UTF-8"?>
<FictionBook xmlns="http://www.gribuser.ru/xml/fictionbook/2.0">
<description><title-info><genre>nonf_publicism</genre><author><first-name>Libra</first-name><last-name>Fixture</last-name></author><book-title>Acceptance Field Notes</book-title><lang>en</lang></title-info><document-info><author><nickname>Fixture</nickname></author><id>libra-acceptance-fixture</id><version>1.0</version></document-info></description>
<body><section id="first"><title><p>First chapter</p></title><p>The amber compass points toward a quiet library. This synthetic paragraph is for search and annotation.</p><p>Practice a bookmark and return to the same sentence.</p></section><section id="second"><title><p>Second chapter</p></title><p>The silver telescope observes the evening sky. Use this chapter for progress, split reading, and planning.</p></section></body>
</FictionBook>
'''

def epub_fixture(path):
    entries={
        'mimetype':'application/epub+zip',
        'META-INF/container.xml':'<container xmlns="urn:oasis:names:tc:opendocument:xmlns:container" version="1.0"><rootfiles><rootfile full-path="OPS/package.opf" media-type="application/oebps-package+xml"/></rootfiles></container>',
        'OPS/package.opf':'''<package xmlns="http://www.idpf.org/2007/opf" xmlns:dc="http://purl.org/dc/elements/1.1/" version="3.0" unique-identifier="id"><metadata><dc:identifier id="id">libra-fixture</dc:identifier><dc:title>Acceptance EPUB</dc:title><dc:creator>Libra Fixture</dc:creator><dc:language>en</dc:language><meta property="dcterms:modified">2026-01-01T00:00:00Z</meta></metadata><manifest><item id="nav" href="nav.xhtml" media-type="application/xhtml+xml" properties="nav"/><item id="a" href="first.xhtml" media-type="application/xhtml+xml"/><item id="b" href="second.xhtml" media-type="application/xhtml+xml"/></manifest><spine><itemref idref="a"/><itemref idref="b"/></spine></package>''',
        'OPS/nav.xhtml':'<html xmlns="http://www.w3.org/1999/xhtml" xmlns:epub="http://www.idpf.org/2007/ops"><head><title>Contents</title></head><body><nav epub:type="toc"><ol><li><a href="first.xhtml">First</a></li><li><a href="second.xhtml">Second</a></li></ol></nav></body></html>',
        'OPS/first.xhtml':'<html xmlns="http://www.w3.org/1999/xhtml" xmlns:epub="http://www.idpf.org/2007/ops"><head><title>First</title></head><body><h1>First chapter</h1><p>The amber compass is a synthetic search fixture. <a epub:type="noteref" href="second.xhtml#note1">1</a></p><p><a href="second.xhtml#second">Next chapter</a></p></body></html>',
        'OPS/second.xhtml':'<html xmlns="http://www.w3.org/1999/xhtml" xmlns:epub="http://www.idpf.org/2007/ops"><head><title>Second</title></head><body><h1 id="second">Second chapter</h1><p>The silver telescope is ready.</p><aside epub:type="footnote" id="note1"><p>Synthetic footnote about the compass.</p></aside><p><a href="first.xhtml">Return</a></p></body></html>',
    }
    with zipfile.ZipFile(path,'x') as out:
        for name,value in entries.items():
            entry=zipfile.ZipInfo(name,(2026,1,1,0,0,0))
            out.writestr(entry,value)

def scanned_pdf_fixture(source,path):
    # Rasterize a generated document, then wrap its grayscale bitmap in a
    # one-page PDF. This has no selectable text and exercises real OCR.
    with tempfile.TemporaryDirectory(prefix='libra-ocr-fixture-') as name:
        prefix=Path(name)/'image'
        subprocess.run(['pdftoppm','-f','1','-l','1','-r','150','-gray','-singlefile',str(source),str(prefix)],check=True,timeout=30)
        magic,dims,maxval,pixels=prefix.with_suffix('.pgm').read_bytes().split(b'\n',3)
        w,h=map(int,dims.split())
        if magic!=b'P5' or maxval!=b'255' or len(pixels)!=w*h:raise ValueError('Unexpected Poppler bitmap')
        image=zlib.compress(pixels)
        drawing=b'q 612 0 0 792 0 0 cm /Im0 Do Q'
        objects=[b'<< /Type /Catalog /Pages 2 0 R >>',
            b'<< /Type /Pages /Kids [3 0 R] /Count 1 >>',
            b'<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Resources << /XObject << /Im0 4 0 R >> >> /Contents 5 0 R >>',
            f'<< /Type /XObject /Subtype /Image /Width {w} /Height {h} /ColorSpace /DeviceGray /BitsPerComponent 8 /Filter /FlateDecode /Length {len(image)} >>\nstream\n'.encode()+image+b'\nendstream',
            b'<< /Length %d >>\nstream\n'%len(drawing)+drawing+b'\nendstream']
        result=bytearray(b'%PDF-1.4\n');offsets=[]
        for i,obj in enumerate(objects,1):
            offsets.append(len(result));result.extend(f'{i} 0 obj\n'.encode()+obj+b'\nendobj\n')
        xref=len(result);result.extend(f'xref\n0 {len(objects)+1}\n0000000000 65535 f \n'.encode())
        for offset in offsets:result.extend(f'{offset:010d} 00000 n \n'.encode())
        result.extend(f'trailer\n<< /Size {len(objects)+1} /Root 1 0 R >>\nstartxref\n{xref}\n%%EOF\n'.encode())
        path.write_bytes(result)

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
        (fixtures/'Courses/Science/Acceptance Course').mkdir(parents=True)
        # Reuse the repository's synthetic, real two-page PDF generator.
        sys.path.insert(0,str(ROOT/'tests'))
        try:
            from release_bundle_smoke import pdf_fixture
            pdf_fixture(fixtures/'Books/fixture.pdf')
            pdf_fixture(fixtures/'Courses/Science/Acceptance Course/lesson.pdf')
        finally:sys.path.pop(0)
        (fixtures/'Books/fixture.fb2').write_text(FB2,encoding='utf-8')
        epub_fixture(fixtures/'Books/fixture.epub')
        scanned_pdf_fixture(fixtures/'Books/fixture.pdf',fixtures/'Books/scan.pdf')
        # Validate the actual generated fixtures using production readers
        # and indexer; never assume that a filesystem tree is a catalog.
        sys.path.insert(0,str(ROOT/'app'))
        try:
            from indexer import scan
            from ebook import read_book
            rows=scan(fixtures,None)
            actual={r['path']:r['kind'] for r in rows}
            expected={'Books/fixture.pdf':'Book','Books/fixture.fb2':'Book','Books/fixture.epub':'Book','Books/scan.pdf':'Book','Courses/Science/Acceptance Course':'Course'}
            if actual!=expected:raise ValueError('Unexpected physical fixture catalog')
            for book in ('fixture.fb2','fixture.epub'):
                if len(read_book(fixtures/'Books'/book)['chapters'])<2:raise ValueError('Invalid ebook fixture')
            extracted=subprocess.check_output(['pdftotext',str(fixtures/'Books/scan.pdf'),'-'])
            if extracted.strip():raise ValueError('OCR fixture unexpectedly contains text')
        finally:sys.path.pop(0)
        baseline={p.relative_to(fixtures).as_posix():digest(p) for p in sorted(fixtures.rglob('*')) if p.is_file()}
        (stage/'FIXTURE-SHA256.json').write_text(json.dumps(baseline,indent=2,sort_keys=True)+'\n',encoding='utf-8')
        evidence={'commit':commit,'tree':receipt['tree'],'archive_sha256':receipt['sha256'],'pdfjs_zip_sha256':PDFJS_SHA256,'status':'UNTESTED','platform':{'os':None,'kernel':None,'desktop':None,'browser':None,'python_tk':None,'orca':None},'scenarios':{f'P{i:02}':{'result':'PENDING','notes':''} for i in range(1,11)},'desktop_details':{f'D{i:02}':{'result':'PENDING','notes':''} for i in range(1,10)}}
        (stage/'ACCEPTANCE-RESULT.json').write_text(json.dumps(evidence,indent=2)+'\n',encoding='utf-8')
        shutil.copyfile(ROOT/'docs/rc35-release-acceptance.md',stage/'ACCEPTANCE-PROCEDURE.md')
        shutil.copyfile(ROOT/'docs/rc27-acceptance.md',stage/'rc27-acceptance.md')
        shutil.copyfile(ROOT/'docs/third-party.md',stage/'third-party.md')
        # Test code is obtained from the trusted exact checkout, separately
        # from the allowlisted installation bundle. Retain the verified
        # vendor ZIP for reproducing historical installations in a test VM.
        shutil.copyfile(verified,stage/'pdfjs-official.zip')
        legacy_commit='b90eac193f9b3156e623f20c6f08e89a66e1c801'
        source_recipe={'repository':'https://github.com/hvalmyr/libra.git','commit':commit,'tree':receipt['tree'],'legacy_commit':legacy_commit,'legacy_version':'5.4.1'}
        (stage/'ACCEPTANCE-SOURCE.json').write_text(json.dumps(source_recipe,indent=2,sort_keys=True)+'\n',encoding='utf-8')
        shutil.copyfile(ROOT/'docs/physical-source-procedure.md',stage/'physical-source-procedure.md')
        instructions=f"""# Local Libra physical acceptance kit

Candidate: {commit}
Version: {receipt['version']}
Archive SHA-256: {receipt['sha256']}

This kit is not a release, installation, or passed physical acceptance.
Use a disposable VM or separate OS test account, not your normal desktop
profile or live library. Copy this kit into that environment. P03 and P07\nalso require a separately verified exact source checkout; follow\nphysical-source-procedure.md. If it cannot be obtained, record BLOCKED.

1. Independently obtain the expected candidate digest from the trusted
   builder; in candidate/ run: sha256sum --check SHA256SUMS
2. Extract the verified archive in the disposable account. Open its
   setup_gui.py with system Python, or use install.sh.
3. Choose an empty library root for P01. For reading/transfer scenarios,
   use copies of fixtures/Library, never the originals or personal books.
   The EPUB contains a footnote and internal link; scan.pdf has no text layer.
   For OCR install Tesseract and the English language data. The course is
   indexed under Science / Acceptance Course.
4. Follow ACCEPTANCE-PROCEDURE.md, rc27-acceptance.md and\n   physical-source-procedure.md. Keep all P01-P10 and D01-D09 scenarios PENDING until
   actually exercised on the physical environment. Record failures as FAIL,
   unavailable scenarios as BLOCKED, never as PASS.
5. Verify the kit's immutable members using KIT-SHA256SUMS before use.\n   Check copied fixture hashes against FIXTURE-SHA256.json after reading
   and transfer. Keep all logs, screenshots and ACCEPTANCE-RESULT.json local
   until reviewed for privacy. Share only redacted evidence.
6. Before deleting the disposable account/VM, close Libra and stop its
   own launcher. Never stop or alter the production service or Docker.

No scripts are executed against a live installation by the kit preparer.
"""
        (stage/'START-HERE.md').write_text(instructions,encoding='utf-8')
        with (stage/'KIT-SHA256SUMS').open('x',encoding='utf-8') as checks:
            for path in sorted(stage.rglob('*')):
                if path.is_file() and path.name not in ('KIT-SHA256SUMS','ACCEPTANCE-RESULT.json'):
                    checks.write(digest(path)+'  '+path.relative_to(stage).as_posix()+'\n')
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
