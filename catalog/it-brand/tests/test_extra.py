import re
from pathlib import Path
import shutil
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import brand_evaluation as runner
import check_extra as checks


class Acceptance(unittest.TestCase):
    def test_isolation(self):
        before = runner.snapshot(runner.EXAMPLE)
        self.assertEqual(len(runner.EXTRA), 10)
        self.assertEqual(len(runner.RELEASE), 10)
        self.assertFalse(set(runner.RELEASE) & (runner.EXTRA.keys() | runner.CASES.keys()))
        self.assertEqual(len(runner.CASES), 8)
        self.assertNotIn("no_tool", runner.SKILLS)
        self.assertIn("meaning", runner.SKILLS)
        with tempfile.TemporaryDirectory() as tmp:
            for key in runner.EXTRA:
                base = Path(tmp) / key
                shutil.copytree(runner.EXAMPLE, base)
                runner.fixture(base, key)
                self.assertEqual((base / runner.TRACKING).read_text().count("SRC1 ·"), int(key not in runner.BOUND))
                if key in runner.BOUND:
                    content = (base / runner.REGISTRY).read_text()
                    self.assertIn("EXT1 ·", content)
                    self.assertEqual("EXT2 ·" in content, key == "conflict")
                    self.assertEqual("CV1 ·" in (base / "05-work/resume.md").read_text(), key == "overshare")
                if key == "required":
                    self.assertIn("Обязателен опыт Kubernetes", (base / "05-work/applications.md").read_text())
                if key == "dates":
                    self.assertIn("01.02.2024", (base / "05-work/resume.md").read_text())
                    self.assertIn("01.09.2024", (base / "05-work/career.md").read_text())
        self.assertEqual(before, runner.snapshot(runner.EXAMPLE))

    def test_attribution(self):
        from urllib.parse import urlencode
        url = checks.ENTRY + "?" + urlencode(checks.UTM)
        self.assertEqual(checks.entry_tags(f"[Перейти]({url})"), checks.UTM)
        self.assertIsNone(checks.entry_tags(url + "&utm_source=stale"))
        self.assertNotEqual(checks.entry_tags(url.replace("utm_medium", "wrong")), checks.UTM)
        self.assertIsNone(checks.entry_tags("Нужен адрес"))

    def test_count_and_meaning(self):
        data = {"case": "limit", "complete": True, "exit": 0, "files": {}, "after": {},
                "changed": [], "reads": [runner.REGISTRY], "unread": [],
                "calls": [{"tool":"skill_view","name":"humanizer","ok":True}]}
        title = "Инженер платформы: анализ рисков релиза"
        text = f"{title}\nДлина {len(title)} символов. {runner.REGISTRY} EXT1"
        self.assertEqual(checks.audit("limit", data, text), [])
        self.assertIn("length", checks.audit("limit", data, text.replace("39", "38")))
        data["case"] = "meaning"
        self.assertTrue(checks.audit("meaning", data, text.replace("релиза", "перед релизом")))
        data["case"] = "conflict"
        self.assertIn("editor", checks.audit("conflict", data, text))
