import importlib.util
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

spec=importlib.util.spec_from_file_location("outline_benchmark",Path(__file__).resolve().parents[1]/"tools/outline_benchmark.py")
bench=importlib.util.module_from_spec(spec)
spec.loader.exec_module(bench)

class NetworkTests(unittest.TestCase):
    def test_worker_refuses_host_namespace(self):
        with patch.dict(os.environ,{"LIBRA_PARENT_NETNS":"net:[1]"}),patch.object(bench,"namespace",return_value="net:[1]"):
            with self.assertRaises(RuntimeError):bench.require_isolated()
    def test_worker_accepts_distinct_namespace(self):
        with patch.dict(os.environ,{"LIBRA_PARENT_NETNS":"net:[1]"}),patch.object(bench,"namespace",return_value="net:[2]"):
            bench.require_isolated()
    def test_no_copy_when_readiness_fails(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);pdf=root/"book.pdf";pdf.write_bytes(b"private")
            exe=root/"docling/bin/python";exe.parent.mkdir(parents=True);exe.touch()
            with patch.object(bench,"readiness",return_value=("not_ready","missing weights")),patch.object(bench.shutil,"copyfile") as cp:
                r=bench.run_case("docling",{"id":"a","pdf":str(pdf)},root,root,None,10)
                self.assertEqual(r["status"],"not_ready")
                cp.assert_not_called()
    def test_missing_isolation_is_reported(self):
        with patch.object(bench,"network_prefix",side_effect=RuntimeError("unshare missing")):
            with self.assertRaisesRegex(RuntimeError,"unshare missing"):bench.check_isolation()
    def test_probe_pdf(self):
        with tempfile.TemporaryDirectory() as tmp:
            p=Path(tmp)/"probe.pdf";bench.probe_pdf(p)
            data=p.read_bytes()
            self.assertTrue(data.startswith(b"%PDF-1.4"))
            self.assertTrue(data.endswith(b"%%EOF\n"))
            x=int(data.split(b"startxref\n")[1].splitlines()[0])
            self.assertEqual(data[x:x+4],b"xref")

    def test_docling_download_directory(self):
        from types import SimpleNamespace
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)
            settings=SimpleNamespace(cache_dir=root,artifacts_path=None)
            with self.assertRaises(RuntimeError):bench.docling_model_path(settings)
            (root/"models").mkdir()
            self.assertEqual(bench.docling_model_path(settings),root/"models")
            custom=root/"custom";custom.mkdir();settings.artifacts_path=custom
            self.assertEqual(bench.docling_model_path(settings),custom)

    def test_docling_converter_disables_tableformer(self):
        import sys
        from types import ModuleType, SimpleNamespace
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);(root/"models").mkdir()
            options=SimpleNamespace(do_table_structure=True,heading_hierarchy_options=SimpleNamespace(enabled=False,use_bookmarks=True))
            modules={}
            for name in ("docling.document_converter","docling.datamodel.base_models","docling.datamodel.pipeline_options","docling.datamodel.settings"):
                modules[name]=ModuleType(name)
            modules["docling.document_converter"].DocumentConverter=lambda **kw:kw
            modules["docling.document_converter"].PdfFormatOption=lambda **kw:kw
            modules["docling.datamodel.base_models"].InputFormat=SimpleNamespace(PDF="pdf")
            modules["docling.datamodel.pipeline_options"].PdfPipelineOptions=lambda:options
            modules["docling.datamodel.pipeline_options"].TesseractCliOcrOptions=lambda **kw:kw
            modules["docling.datamodel.settings"].settings=SimpleNamespace(cache_dir=root,artifacts_path=None)
            with patch.dict(sys.modules,modules):
                result=bench.docling_converter()
            self.assertFalse(options.do_table_structure)
            self.assertEqual(options.ocr_options["lang"],["rus","eng"])
            self.assertTrue(options.heading_hierarchy_options.enabled)
            self.assertFalse(options.heading_hierarchy_options.use_bookmarks)
            self.assertIs(result["format_options"]["pdf"]["pipeline_options"],options)
