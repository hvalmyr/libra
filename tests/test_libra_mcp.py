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


    @unittest.skipUnless(importlib.util.find_spec("mcp") and importlib.util.find_spec("pypdf"),"Optional MCP SDK and pypdf required")
    def test_real_stdio_roundtrip(self):
        import asyncio
        import json
        import shutil
        import subprocess
        import sys
        from mcp import ClientSession, StdioServerParameters
        from mcp.client.stdio import stdio_client
        if not (shutil.which("pdftotext") and shutil.which("pdftoppm")):
            self.skipTest("Poppler required")
        repo=Path(__file__).resolve().parents[1]
        script=repo/"tools/libra_mcp.py"
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);(root/"Books").mkdir();(root/"Courses").mkdir()
            pdf=root/"Books/fixture.pdf"
            # One page with a known text layer, no native outline.
            stream=b"BT /F1 24 Tf 40 700 Td (Chapter One) Tj ET"
            objects=[b"<< /Type /Catalog /Pages 2 0 R >>",
                     b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
                     b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Resources << /Font << /F1 4 0 R >> >> /Contents 5 0 R >>",
                     b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
                     b"<< /Length "+str(len(stream)).encode()+b" >>\nstream\n"+stream+b"\nendstream"]
            content=bytearray(b"%PDF-1.4\n");offsets=[]
            for n,obj in enumerate(objects,1):
                offsets.append(len(content));content.extend(str(n).encode()+b" 0 obj\n"+obj+b"\nendobj\n")
            xref=len(content);content.extend(b"xref\n0 6\n0000000000 65535 f \n")
            for offset in offsets:content.extend(f"{offset:010d} 00000 n \n".encode())
            content.extend(f"trailer\n<< /Size 6 /Root 1 0 R >>\nstartxref\n{xref}\n%%EOF\n".encode())
            pdf.write_bytes(content)
            second=root/"Books/other.pdf";second.write_bytes(bytes(content).replace(b"Chapter One",b"Chapter Two"))
            env={**os.environ,"XDG_STATE_HOME":str(root/"state"),"XDG_CONFIG_HOME":str(root/"config"),
                 "PYTHONPATH":str(repo/"app")}
            config=root/"config/library/config.json";config.parent.mkdir(parents=True)
            config.write_text(json.dumps({"base":str(root),"port":18764,"instance":"fixture"}))
            subprocess.run([sys.executable,"-c","import server;server.refresh()"],env=env,check=True)
            async def interact():
                params=StdioServerParameters(command=sys.executable,args=[str(script),"serve","--book",str(pdf)],env=env)
                async with stdio_client(params) as (read,write):
                    async with ClientSession(read,write) as session:
                        await session.initialize()
                        self.assertEqual({tool.name for tool in (await session.list_tools()).tools},
                                         {"book_info","read_page","view_page","search_titles","stage_outline"})
                        async def call(name,args):
                            result=await session.call_tool(name,args)
                            self.assertFalse(result.isError,str(result))
                            return result
                        async def obj(name,args):
                            result=await call(name,args)
                            return json.loads(result.content[0].text)
                        self.assertEqual((await obj("book_info",{}))["pdf_pages"],1)
                        self.assertIn("Chapter One",(await obj("read_page",{"page":1}))["text"])
                        self.assertEqual((await obj("search_titles",{"query":"Chapter One","start":1,"end":1}))["hits"][0]["page"],1)
                        image=await call("view_page",{"page":1})
                        self.assertEqual(image.content[0].type,"image")
                        self.assertEqual(image.content[0].mimeType,"image/jpeg")
                        bad=await session.call_tool("read_page",{"page":2})
                        self.assertTrue(bad.isError)
                        draft=await obj("stage_outline",{"entries":[{"title":"Chapter One","page":1,"level":0}]})
                        self.assertFalse(draft["saved_to_library"])
                        self.assertIsNone((await obj("book_info",{}))["generated_outline"])
                        return draft
            draft=asyncio.run(asyncio.wait_for(interact(),timeout=60))
            applied=subprocess.check_output([sys.executable,str(script),"apply",draft["draft_id"],"--sha256",draft["sha256"]],env=env,text=True)
            self.assertTrue(json.loads(applied)["applied"])
            self.assertEqual(pdf.read_bytes(),bytes(content))
            async def catalog_interact():
                params=StdioServerParameters(command=sys.executable,args=[str(script),"serve"],env=env)
                async with stdio_client(params) as (read,write):
                    async with ClientSession(read,write) as session:
                        await session.initialize()
                        self.assertEqual({tool.name for tool in (await session.list_tools()).tools},
                                         {"search_books","select_book","book_info","read_page","view_page","search_titles","stage_outline"})
                        async def obj(name,args):
                            result=await session.call_tool(name,args)
                            self.assertFalse(result.isError,str(result))
                            return json.loads(result.content[0].text)
                        found=await obj("search_books",{"query":"fixture"})
                        self.assertEqual([x["path"] for x in found["matches"]],["Books/fixture.pdf"])
                        self.assertEqual((await obj("search_books",{"query":"other"}))["total"],1)
                        a=await obj("select_book",{"path":"Books/fixture.pdf"})
                        b=await obj("select_book",{"path":"Books/other.pdf"})
                        ha,hb=a["book_handle"],b["book_handle"]
                        self.assertNotEqual(ha,hb)
                        self.assertIn("Chapter One",(await obj("read_page",{"page":1,"book_handle":ha}))["text"])
                        self.assertIn("Chapter Two",(await obj("read_page",{"page":1,"book_handle":hb}))["text"])
                        for name,args in [("book_info",{}),("read_page",{"page":1,"book_handle":"invalid"}),
                                          ("select_book",{"path":"../outside.pdf"}),("select_book",{"path":str(pdf)})]:
                            self.assertTrue((await session.call_tool(name,args)).isError)
                        self.assertIsNotNone((await obj("book_info",{"book_handle":ha}))["generated_outline"])
                        self.assertIsNone((await obj("book_info",{"book_handle":hb}))["generated_outline"])
                        draft=await obj("stage_outline",{"book_handle":hb,"entries":[{"title":"Chapter Two","page":1}]})
                        self.assertEqual(draft["book"],"Books/other.pdf")
                        self.assertIsNone((await obj("book_info",{"book_handle":hb}))["generated_outline"])
                        return draft
            other=asyncio.run(asyncio.wait_for(catalog_interact(),timeout=60))
            applied=subprocess.check_output([sys.executable,str(script),"apply",other["draft_id"],"--sha256",other["sha256"]],env=env,text=True)
            self.assertEqual(json.loads(applied)["book"],"Books/other.pdf")
            self.assertEqual(second.read_bytes(),bytes(content).replace(b"Chapter One",b"Chapter Two"))


    def test_catalog_search_metadata_and_bounds(self):
        import json
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);config=root/"config.json";config.touch()
            with patch.object(m.server,"STATE",root/"state"),patch.object(m.server,"DB",root/"state/db"),patch.object(m.server,"CONFIG",config):
                with m.server.connect() as c:
                    c.execute("INSERT INTO folders VALUES(?,?)",("Books/a.pdf",json.dumps({"folder":False})))
                    c.execute("INSERT INTO folders VALUES(?,?)",("Courses/b.PDF",json.dumps({"folder":False})))
                    c.execute("INSERT INTO folders VALUES(?,?)",("Books/folder.pdf",json.dumps({"folder":True})))
                    c.execute("INSERT INTO folders VALUES(?,?)",("Books/a.epub",json.dumps({"folder":False})))
                    c.execute("INSERT INTO items VALUES(?,?,?,?,?,?,?,?)",("book","Books/a.pdf","legacy","hash",0,1,json.dumps({"title":"Old","author":"Author"}),1))
                    c.execute("INSERT INTO metadata_overrides VALUES(?,?)",("book",json.dumps({"title":"Гёдель, Эшер, Бах"})))
                result=m.catalog_search("гедель бах")
                self.assertEqual(result["matches"][0]["path"],"Books/a.pdf")
                self.assertEqual(result["total"],1)
                self.assertEqual(m.catalog_search("courses")["matches"][0]["path"],"Courses/b.PDF")
                self.assertEqual(m.catalog_search("folder")["total"],0)
                for q,l in [("",20),("a",51),("a",True)]:
                    with self.assertRaises(ValueError):m.catalog_search(q,l)

    def test_selection_binding_and_eviction(self):
        from types import SimpleNamespace
        def fake(path):
            return SimpleNamespace(info=lambda:{"book":path},rel=path)
        with patch.object(m,"Book",side_effect=fake):
            session=m.BookSelections()
            a=session.select("Books/a.pdf")["book_handle"]
            b=session.select("Books/b.pdf")["book_handle"]
            self.assertEqual(session.get(a).rel,"Books/a.pdf")
            self.assertEqual(session.get(b).rel,"Books/b.pdf")
            for bad in (None,"invalid"):
                with self.assertRaises(ValueError):session.get(bad)
            for i in range(16):session.select(f"Books/{i}.pdf")
            with self.assertRaises(ValueError):session.get(a)
            fixed=m.BookSelections("Books/a.pdf")
            self.assertEqual(fixed.get().rel,"Books/a.pdf")
            with self.assertRaises(ValueError):fixed.select("Books/b.pdf")
