import os
import pathlib
import subprocess
import sys
import tempfile
import unittest

ROOT=pathlib.Path(__file__).resolve().parents[1]

class ReaderDefaults(unittest.TestCase):
    def test_new_reader_fits_page_and_keeps_saved_zoom(self):
        with tempfile.TemporaryDirectory() as tmp:
            env={**os.environ,'XDG_STATE_HOME':tmp,'PYTHONPATH':str(ROOT/'app')}
            code="""import server, os
from pathlib import Path
from unittest.mock import patch
fixture=Path(os.environ['XDG_STATE_HOME'])/'test.pdf';fixture.write_bytes(b'PDF')
with patch.object(server,'reader_file',return_value=(fixture,None)):
    fresh=server.reader_state('Books/test.pdf')
    assert fresh['zoom']=='page' and fresh['sourceSignature']==server.features.file_signature(fixture.stat()),fresh
    server.reader_save({'path':'Books/test.pdf','page':7,'pages':20,'zoom':'width','action':'position'})
    saved=server.reader_state('Books/test.pdf')
    assert saved['zoom']=='width' and saved['page']==7,saved
    assert server.reader_state('Books/other.pdf')['zoom']=='page'
"""
            subprocess.run([sys.executable,'-c',code],env=env,check=True)
