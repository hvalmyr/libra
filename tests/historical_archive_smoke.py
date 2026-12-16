#!/usr/bin/env python3
"""Exercise original historical exporters, never just relabel a current database."""
import argparse
import json
import os
from pathlib import Path
import shutil
import sqlite3
import subprocess
import sys
import tarfile
import tempfile
import zipfile

from release_bundle_smoke import ROOT, VERSION, pdf_fixture, run

HISTORICAL={
    '6.0.0-rc.1':'dd099dd6ca84ec8ce56d507d06bd2c20fa898552',
    '6.0.0-rc.15':'04c6de90caf88bbe09cef9e1a37ed210cbf13711',
    '6.0.0-rc.27':'52a1f290444a4d4babad80b190576bf7db658728',
    '6.0.0-rc.35':'eb7192ab9d63ce83c932fcd9dc5a7e8fb1ec7d1b',
    '6.0.0-rc.37':'3f4009c0840476d06e6196f0b9d6cfcb9b20b6f0',
}

def install(source,home,pdfjs,fixture):
    root=home/'Library'
    (root/'Books').mkdir(parents=True)
    (root/'Courses').mkdir()
    shutil.copyfile(fixture,root/'Books/fixture.pdf')
    env={**os.environ,'HOME':str(home),'XDG_DATA_HOME':str(home/'data'),'XDG_CONFIG_HOME':str(home/'config'),'XDG_STATE_HOME':str(home/'state'),'XDG_CACHE_HOME':str(home/'cache')}
    run(sys.executable,source/'deploy.py','--install','--library-root',root,'--pdfjs-dir',pdfjs,env=env,cwd=source)
    return root,env,home/'.local/bin/library',home/'state/library/library.sqlite3'

def main(pdfjs):
    pdfjs=pdfjs.resolve()
    with tempfile.TemporaryDirectory(prefix='libra-historical-') as name:
        tmp=Path(name);fixture=tmp/'fixture.pdf';pdf_fixture(fixture)
        original=fixture.read_bytes()
        # RC1 predates the official generic viewer.css filename support.
        # Preserve the verified vendor bytes; supply an additional historical
        # filename in a disposable copy, not a patch to the historical code.
        legacy_pdfjs=tmp/'legacy-pdfjs'
        shutil.copytree(pdfjs,legacy_pdfjs)
        old_css=legacy_pdfjs/'web/pdf_viewer.css'
        if not old_css.exists():
            shutil.copyfile(legacy_pdfjs/'web/viewer.css',old_css)
        for version,commit in HISTORICAL.items():
            with tempfile.TemporaryDirectory(dir=tmp,prefix='historical-') as case:
                case=Path(case);source=case/'source';source.mkdir()
                archive=case/'source.tar'
                run('git','-C',ROOT,'archive','--format=tar','--output='+str(archive),commit)
                with tarfile.open(archive) as tar:tar.extractall(source,filter='data')
                assert (source/'VERSION').read_text().strip()==version
                oldroot,oldenv,oldcli,olddb=install(source,case/'old',legacy_pdfjs,fixture)
                with sqlite3.connect(olddb) as c:
                    ident=c.execute("SELECT id FROM items WHERE path='Books/fixture.pdf' AND present=1").fetchone()[0]
                    c.execute('INSERT INTO progress VALUES(?,?,?)',(ident,'В процессе',json.dumps({'note':'historical fixture note'})))
                    c.execute('INSERT INTO reader_positions VALUES(?,?,?,?)',(ident,2,'page',1234))
                portable=case/'original-export.libra.zip'
                run(sys.executable,oldcli,'--export',portable,env=oldenv)
                with zipfile.ZipFile(portable) as z:assert json.loads(z.read('manifest.json'))['version']==version
                newroot,newenv,newcli,newdb=install(ROOT,case/'new',pdfjs,fixture)
                run(sys.executable,newcli,'--import',portable,'--library-root',newroot,'--yes',env=newenv)
                with sqlite3.connect(newdb) as c:
                    assert c.execute('PRAGMA integrity_check').fetchall()==[('ok',)]
                    assert c.execute('SELECT status,detail FROM progress WHERE id=?',(ident,)).fetchone()==('В процессе',json.dumps({'note':'historical fixture note'}))
                    assert c.execute('SELECT page FROM reader_positions WHERE id=?',(ident,)).fetchone()==(2,)
                assert (oldroot/'Books/fixture.pdf').read_bytes()==original
                assert (newroot/'Books/fixture.pdf').read_bytes()==original
                print('Original historical export restored:',version,commit,'->',VERSION,flush=True)

if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--pdfjs-dir',required=True,type=Path)
    main(parser.parse_args().pdfjs_dir)
