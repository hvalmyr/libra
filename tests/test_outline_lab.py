import importlib.util
import sys
from pathlib import Path
import tempfile
import unittest

TOOLS=Path(__file__).resolve().parents[1]/"tools"
sys.path.insert(0,str(TOOLS))
try:
    import outline_lab as lab
except ImportError:
    lab=None
finally:
    sys.path.remove(str(TOOLS))

@unittest.skipIf(lab is None,"Tkinter not installed")
class OutlineLabTests(unittest.TestCase):
    def test_reference_roundtrip(self):
        rows=[{"page":36,"level":1,"title":"Глава I"},{"page":42,"level":2,"title":"Раздел"}]
        self.assertEqual(lab.parse_reference(lab.format_reference(rows)),rows)
        with self.assertRaises(ValueError):lab.parse_reference("0\t1\tГлава")
        with self.assertRaises(ValueError):lab.parse_reference("1\tГлава")
    def test_range(self):
        self.assertEqual(lab.parse_range("18-19"),[18,19])
        self.assertIsNone(lab.parse_range(""))
        with self.assertRaises(ValueError):lab.parse_range("19-18")
    def test_atomic_save(self):
        import json
        with tempfile.TemporaryDirectory() as tmp:
            p=Path(tmp)/"sub"/"corpus.json"
            lab.atomic_json(p,{"cases":[]})
            lab.atomic_json(p,{"cases":[{"id":"test"}]})
            self.assertEqual(json.loads(p.read_text()),{"cases":[{"id":"test"}]})
            self.assertEqual(list(p.parent.iterdir()),[p])
