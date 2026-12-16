#!/usr/bin/env python3
"""Reconstruct a pinned synthetic 5.4.1 install, then exercise a real upgrade."""
import argparse
import ast
import hashlib
import json
import os
from pathlib import Path
import shutil
import socket
import sqlite3
import subprocess
import sys
import tarfile
import tempfile
import zipfile

from release_bundle_smoke import ROOT, VERSION, pdf_fixture, run

LEGACY='b90eac193f9b3156e623f20c6f08e89a66e1c801'
PDFJS_SHA256='a0f6139f8d8de5f62f384b1de899e084f86dceb98b1cd3d8ee0d7bb40b1de541'

def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()

def names_from_source(source):
    tree=ast.parse((source/'deploy.py').read_text())
    values={}
    for node in tree.body:
        if isinstance(node,ast.Assign) and len(node.targets)==1 and isinstance(node.targets[0],ast.Name) and node.targets[0].id in ('BASE_NAMES','NEW_NAMES'):
            values[node.targets[0].id]=ast.literal_eval(node.value)
    names=values['BASE_NAMES']+values['NEW_NAMES']
    if len(set(names))!=len(names) or any(Path(n).name!=n for n in names):raise ValueError('Unsafe legacy file list')
    return names

def main(pdfjs_archive):
    if os.getuid()==0 or os.geteuid()==0:raise ValueError('Use an unprivileged disposable test account')
    with tempfile.TemporaryDirectory(prefix='libra-541-upgrade-') as name:
        tmp=Path(name);verified=tmp/'pdfjs.zip';shutil.copyfile(pdfjs_archive,verified)
        if sha(verified)!=PDFJS_SHA256:raise ValueError('Official PDF.js ZIP checksum mismatch')
        source=tmp/'legacy';source.mkdir()
        archive=tmp/'legacy.tar'
        run('git','-C',ROOT,'archive','--format=tar','--output='+str(archive),LEGACY,'app','deploy.py','launcher.py','VERSION','baseline-4.3.1.json','baseline-4.3.2-blobs.json')
        with tarfile.open(archive) as tar:tar.extractall(source,filter='data')
        assert (source/'VERSION').read_text().strip()=='5.4.1'
        home=tmp/'home';root=home/'Library';(root/'Books').mkdir(parents=True);(root/'Courses').mkdir()
        book=root/'Books/fixture.pdf';pdf_fixture(book);original=sha(book)
        app=home/'data/library';state=home/'state/library';config=home/'config/library'
        launcher=home/'.local/bin/library'
        for p in (app,state,config,launcher.parent):p.mkdir(parents=True,mode=0o700)
        names=names_from_source(source)
        for n in names:shutil.copyfile(source/'app'/n,app/n)
        shutil.copyfile(source/'launcher.py',launcher);launcher.chmod(0o700)
        vendor=app/'pdfjs';vendor.mkdir()
        with zipfile.ZipFile(verified) as z:z.extractall(vendor)
        alias=vendor/'web/pdf_viewer.css'
        if not alias.exists():shutil.copyfile(vendor/'web/viewer.css',alias)
        with socket.socket() as sock:
            sock.bind(('127.0.0.1',0));port=sock.getsockname()[1]
        (config/'config.json').write_text(json.dumps({'base':str(root),'port':port,'instance':'synthetic-legacy-541'}))
        receipt=state/'git-deployment.json'
        receipt.write_text(json.dumps({'version':'5.4.1','hashes':{n:sha(app/n) for n in names},'launcher_hash':sha(launcher),'repository':str(source)}))
        env={**os.environ,'HOME':str(home),'XDG_DATA_HOME':str(home/'data'),'XDG_CONFIG_HOME':str(home/'config'),'XDG_STATE_HOME':str(home/'state'),'XDG_CACHE_HOME':str(home/'cache')}
        run(sys.executable,app/'server.py','refresh',env=env,cwd=app)
        db=state/'library.sqlite3';note=json.dumps({'note':'legacy 5.4.1 fixture'})
        with sqlite3.connect(db) as c:
            ident=c.execute("SELECT id FROM items WHERE path='Books/fixture.pdf' AND present=1").fetchone()[0]
            c.execute('INSERT INTO progress VALUES(?,?,?)',(ident,'В процессе',note))
            c.execute('INSERT INTO reader_positions VALUES(?,?,?,?)',(ident,2,'page',1234))
        # Verify the original deploy path accepts the reconstructed image.
        run(sys.executable,source/'deploy.py',env=env,cwd=source)
        backup=tmp/'independent.sqlite3'
        with sqlite3.connect(db) as a,sqlite3.connect(backup) as b:a.backup(b)
        with sqlite3.connect(backup) as c:assert c.execute('PRAGMA integrity_check').fetchall()==[('ok',)]
        run(sys.executable,ROOT/'deploy.py',env=env,cwd=ROOT)
        assert json.loads(receipt.read_text())['version']==VERSION
        with sqlite3.connect(db) as c:
            assert c.execute('PRAGMA integrity_check').fetchall()==[('ok',)]
            assert c.execute('SELECT status,detail FROM progress WHERE id=?',(ident,)).fetchone()==('В процессе',note)
            assert c.execute('SELECT page FROM reader_positions WHERE id=?',(ident,)).fetchone()==(2,)
        assert sha(book)==original
        assert not (state/'pending-transaction').exists()
        run(sys.executable,launcher,'--doctor',env=env)
        print('Pinned 5.4.1 synthetic installation upgraded:',LEGACY,'->',VERSION,flush=True)

if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--pdfjs-archive',required=True,type=Path)
    main(parser.parse_args().pdfjs_archive)
