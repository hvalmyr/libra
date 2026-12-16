#!/usr/bin/env python3
"""Exercise the unpacked release with official PDF.js, no personal data."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import shutil
import sqlite3
import subprocess
import sys
import tarfile
import tempfile
import urllib.parse
import urllib.request

ROOT = Path(__file__).resolve().parents[1]
VERSION = (ROOT / 'VERSION').read_text().strip()


def pdf_fixture(path):
    # A real, minimal two-page PDF with an exact cross-reference table.
    def stream(text):
        data = f'BT /F1 24 Tf 72 700 Td ({text}) Tj ET\n'.encode('ascii')
        return b'<< /Length %d >>\nstream\n' % len(data) + data + b'endstream'
    objects = [
        b'<< /Type /Catalog /Pages 2 0 R >>',
        b'<< /Type /Pages /Kids [3 0 R 4 0 R] /Count 2 >>',
        b'<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Resources << /Font << /F1 5 0 R >> >> /Contents 6 0 R >>',
        b'<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Resources << /Font << /F1 5 0 R >> >> /Contents 7 0 R >>',
        b'<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>',
        stream('Libra real PDF first page'),
        stream('Libra real PDF second page'),
    ]
    doc = bytearray(b'%PDF-1.4\n%\xe2\xe3\xcf\xd3\n')
    offsets = []
    for i, body in enumerate(objects, 1):
        offsets.append(len(doc))
        doc.extend(f'{i} 0 obj\n'.encode() + body + b'\nendobj\n')
    xref = len(doc)
    doc.extend(f'xref\n0 {len(objects)+1}\n0000000000 65535 f \n'.encode())
    for offset in offsets:
        doc.extend(f'{offset:010d} 00000 n \n'.encode())
    doc.extend(f'trailer\n<< /Size {len(objects)+1} /Root 1 0 R >>\nstartxref\n{xref}\n%%EOF\n'.encode())
    path.write_bytes(doc)


def run(*args, env=None, cwd=None):
    subprocess.run([str(x) for x in args], env=env, cwd=cwd, check=True, timeout=180)


class Installation:
    def __init__(self, home, release, source):
        self.home = home
        home.mkdir()
        self.env = {**os.environ, 'HOME': str(home), 'XDG_DATA_HOME': str(home/'data'),
                    'XDG_CONFIG_HOME': str(home/'config'), 'XDG_STATE_HOME': str(home/'state'),
                    'XDG_CACHE_HOME': str(home/'cache')}
        self.root = home/'Library'
        (self.root/'Books').mkdir(parents=True)
        self.book = self.root/'Books'/'real.pdf'
        shutil.copyfile(source, self.book)
        self.launcher = home/'.local/bin/library'
        self.db = home/'state/library/library.sqlite3'
        self.conf = home/'config/library/config.json'
        self.app = home/'data/library'
        run(sys.executable, release/'deploy.py', '--install', '--library-root', self.root,
            '--pdfjs-dir', release/'vendor/pdfjs', env=self.env, cwd=release)
        assert not (release/'.git').exists()
        assert self.launcher.is_file()
        assert hashlib.sha256(self.book.read_bytes()).digest() == hashlib.sha256(source.read_bytes()).digest()
        self.cli('--desktop')
        self.url = 'http://127.0.0.1:'+str(json.loads(self.conf.read_text())['port'])

    def cli(self, *args):
        run(sys.executable, self.launcher, *args, env=self.env)

    def json(self, route):
        opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
        with opener.open(self.url+route, timeout=5) as response:
            return json.load(response)

    def start(self):
        self.cli('--serve-only')
        assert self.json('/health')['version'] == VERSION

    def stop(self):
        self.cli('--stop')

    def page(self):
        return self.json('/reader/state?'+urllib.parse.urlencode({'path':'Books/real.pdf'}))['page']

    def browser(self, mode):
        run('node', ROOT/'tests/release_pdf_browser.mjs', self.url, mode, env=self.env)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--pdfjs-dir', required=True, type=Path)
    parser.add_argument('--candidate-commit', help='Build and test the exact Git commit via the local candidate preparer')
    parser.add_argument('--candidate-dir', type=Path, help='Use an already prepared local candidate for the exact commit')
    args = parser.parse_args()
    if args.candidate_dir and not args.candidate_commit:parser.error('--candidate-dir requires --candidate-commit')
    with tempfile.TemporaryDirectory(prefix='libra-release-real-') as tmp:
        tmp = Path(tmp)
        source = tmp/'source.pdf'
        pdf_fixture(source)
        extracted = subprocess.check_output(['pdftotext', str(source), '-'], text=True)
        assert 'Libra real PDF first page' in extracted and 'Libra real PDF second page' in extracted
        if args.candidate_commit:
            out=args.candidate_dir.resolve() if args.candidate_dir else tmp/'candidate'
            if not args.candidate_dir:
                run(sys.executable,ROOT/'tools/prepare_candidate.py','--commit',args.candidate_commit,'--pdfjs-dir',args.pdfjs_dir.resolve(),'--output-dir',out)
            run('sha256sum','--check','SHA256SUMS',cwd=out)
            receipt=json.loads((out/'SOURCE-COMMIT.json').read_text())
            assert receipt['commit']==args.candidate_commit
            assert receipt['tree']==subprocess.check_output(['git','rev-parse',args.candidate_commit+'^{tree}'],cwd=ROOT,text=True).strip()
            assert receipt['version']==VERSION
            assert receipt['archive']=='libra-'+VERSION+'-linux.tar.gz'
            archive=out/receipt['archive']
            assert hashlib.sha256(archive.read_bytes()).hexdigest()==receipt['sha256']
        else:
            archive = tmp/'release.tar.gz'
            run(sys.executable, ROOT/'tools/build_bundle.py', '--pdfjs-dir', args.pdfjs_dir.resolve(), '--output', archive)
        unpacked = tmp/'unpacked'
        unpacked.mkdir()
        with tarfile.open(archive) as tar:
            tar.extractall(unpacked, filter='data')
        release = unpacked/('libra-'+VERSION)
        first = Installation(tmp/'first', release, source)
        second = None
        try:
            first.start()
            first.browser('advance')
            assert first.page() == 2, 'Page 2 must be persisted in installed backend'
            first.stop()
            archive_data = tmp/'transfer.libra.zip'
            first.cli('--export', archive_data)
            assert archive_data.is_file()
            second = Installation(tmp/'second', release, source)
            assert first.book.stat().st_ino != second.book.stat().st_ino
            second.cli('--import', archive_data, '--library-root', second.root, '--yes')
            second.start()
            assert second.page() == 2, 'Restored page must be 2'
            second.browser('restore')
            second.stop()
            for instance in (first, second):
                with sqlite3.connect(instance.db) as c:
                    assert c.execute('PRAGMA integrity_check').fetchall() == [('ok',)]
                assert instance.book.read_bytes() == source.read_bytes()
            print('Official PDF.js bundle: two clean installs, real rendering/text, page persistence and cross-install transfer passed.')
        finally:
            if second is not None:
                second.stop()
            first.stop()


if __name__ == '__main__':
    main()
