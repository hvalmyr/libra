import importlib.util
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

spec=importlib.util.spec_from_file_location("libra_mcp",Path(__file__).resolve().parents[1]/"tools/libra_mcp.py")
m=importlib.util.module_from_spec(spec)
spec.loader.exec_module(m)

class OutlineMCPTests(unittest.TestCase):
    def test_validate_order_and_hierarchy(self):
        rows=[{"title":"  Part   I ","page":1},{"title":"Chapter","page":5,"level":1,"printed":"IV"}]
        self.assertEqual(m.normalize_entries(rows,10)[0],{"title":"Part I","page":1,"level":0})
        for bad in ([{"title":"x","page":True}],[{"title":"x","page":11}],[{"title":"x","page":1,"level":2}],rows[::-1],
                    [{"title":"x","page":1},{"title":"y","page":2,"level":3}]):
            with self.assertRaises(ValueError):m.normalize_entries(bad,10)
    def test_private_draft_and_hash(self):
        with tempfile.TemporaryDirectory() as tmp,patch.object(m,"drafts_dir",return_value=Path(tmp)/"drafts"):
            data={"entries":[{"title":"x","page":1}]}
            ident=m.atomic_draft(data)
            self.assertEqual(m.load_draft(ident),data)
            self.assertEqual(m.draft_path(ident).stat().st_mode&0o777,0o600)
            with self.assertRaises(ValueError):m.load_draft("../secret")
            with self.assertRaises(ValueError):m.apply_draft(ident,"wrong")
    def test_atomic_conflict_and_explicit_replacement(self):
        from types import SimpleNamespace
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);pdf=root/"book.pdf";pdf.write_bytes(b"fixture")
            sig=m.server.features.file_signature(pdf.stat())
            book=SimpleNamespace(native=False,key="path:Books/book.pdf",signature=sig,pages=5,rel="Books/book.pdf",path=pdf,check=lambda:None)
            data={"path":book.rel,"book_key":book.key,"signature":sig,"pages":5,"previous":None,
                  "entries":[{"title":"Chapter","page":2,"level":0}]}
            with patch.object(m.server,"STATE",root/"state"),patch.object(m.server,"DB",root/"state/db"),patch.object(m,"Book",return_value=book):
                with m.server.connect() as c:c.execute("INSERT INTO folders VALUES(?,?)",(book.rel,"{}"))
                ident=m.atomic_draft(data)
                self.assertTrue(m.apply_draft(ident,m.digest(data))["applied"])
                with self.assertRaisesRegex(ValueError,"changed since draft"):m.apply_draft(ident,m.digest(data))
                data["previous"]=data["entries"];data["entries"]=[{"title":"New","page":3,"level":0}]
                ident=m.atomic_draft(data)
                with self.assertRaisesRegex(ValueError,"--replace"):m.apply_draft(ident,m.digest(data))
                self.assertTrue(m.apply_draft(ident,m.digest(data),True)["applied"])
                with m.server.connect() as c:
                    self.assertIn("New",c.execute("SELECT payload FROM generated_outlines").fetchone()[0])
