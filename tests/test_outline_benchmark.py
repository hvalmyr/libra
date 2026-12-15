import importlib.util
from pathlib import Path
import unittest

spec=importlib.util.spec_from_file_location("outline_bench",Path(__file__).resolve().parents[1]/"tools"/"outline_benchmark.py")
bench=importlib.util.module_from_spec(spec)
spec.loader.exec_module(bench)

class OutlineBenchmarkTests(unittest.TestCase):
    def test_correct_titles_do_not_hide_wrong_pages(self):
        expected=[dict(title="Глава I",page=4,level=1),dict(title="Введение",page=6,level=2)]
        predicted=[dict(title="Глава I",page=5,level=1),dict(title="Введение",page=6,level=None)]
        result=bench.score(expected,predicted)
        self.assertEqual(result["title_f1"],1)
        self.assertEqual(result["destination_exact_recall"],.5)
        self.assertEqual(result["destination_within_one_recall"],1)
        self.assertEqual(result["level_coverage"],.5)
    def test_duplicates_and_missing_entries(self):
        expected=[dict(title="Глава 1",page=4),dict(title="Глава 2",page=8)]
        predicted=[dict(title="Глава 1",page=4),dict(title="Глава 1",page=4)]
        result=bench.score(expected,predicted)
        self.assertEqual(result["matched"],1)
        self.assertEqual(len(result["missing"]),1)
        self.assertEqual(len(result["extra"]),1)
    def test_empty_output(self):
        self.assertEqual(bench.score([dict(title="Введение",page=1)],[])["destination_exact_recall"],0)
    def test_reference_validation(self):
        with self.assertRaises(ValueError):
            bench.validate_entries([dict(title="Введение",page=0)],True)
