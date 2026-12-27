import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import evaluate as ev


class Evaluation(unittest.TestCase):
    def test_scenarios(self):
        queries = ev.questions()
        self.assertEqual(len(queries), 15)
        self.assertEqual(queries["payment"], queries["paid"])
        self.assertEqual(queries["deal"], queries["approved"])
        criteria = (ROOT / "tests/criteria.md").read_text()
        original = ev.snapshot(ev.EXAMPLE)
        with tempfile.TemporaryDirectory() as tmp:
            package = Path(tmp) / "skill"
            package.mkdir()
            shutil.copy(ROOT / "SKILL.md", package)
            checker = package / "scripts/brain_check.py"
            checker.parent.mkdir()
            shutil.copy(ROOT.parents[1] / "scripts/brain_check.py", checker)
            for case in queries:
                with self.subTest(case=case):
                    self.assertIn(f"|{case}|", criteria)
                    base = Path(tmp) / case
                    ev.prepare(base, case)
                    result = subprocess.run([sys.executable, "-B", checker, "check", base],
                                            text=True, capture_output=True)
                    self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
                    files = ev.snapshot(base)
                    self.assertEqual(files.keys(), original.keys())
                    changed = {p for p in files if files[p] != original[p]}
                    if case != "fresh":
                        self.assertEqual(changed, {
                            "paid": {"07-finance/cash.md", "07-finance/invoices.md"},
                            "approved": {"05-work/risks.md"},
                        }.get(case, set()))
                    for page in base.glob("*/*.md"):
                        self.assertEqual("Сведения пока не получены" in page.read_text(), case == "fresh")
                    self.assertEqual("M8" in (base / "07-finance/cash.md").read_text(), case == "paid")
                    self.assertEqual("OK1" in (base / "05-work/risks.md").read_text(), case == "approved")
        self.assertEqual(original, ev.snapshot(ev.EXAMPLE))

    def test_audit(self):
        events = [
            dict(type="tool_use", name="read_file", tool_call_id="1", input=dict(path="./07-finance/cash.md")),
            dict(type="tool_result", tool_call_id="1"),
            dict(type="result", exit_code=0, text="07-finance/cash.md M1"),
        ]
        with tempfile.TemporaryDirectory() as tmp, patch.object(ev.subprocess, "run") as call:
            out = Path(tmp)
            for valid in (True, False):
                if not valid:
                    events[-1]["text"] += " INDEX.md nowhere.md"
                call.return_value = subprocess.CompletedProcess("hermes", 0, stdout="\n".join(map(json.dumps, events)))
                self.assertEqual(ev.run("payment", "test", out), valid)
            report = json.loads((out / "payment.json").read_text())
            self.assertEqual(report["missing"], ["nowhere.md"])
            self.assertEqual(report["unread"], ["INDEX.md", "nowhere.md"])

    def test_short_reference_is_distinct_from_unread(self):
        events = [
            dict(type="tool_use", name="read_file", tool_call_id="1", input=dict(path="07-finance/cash.md")),
            dict(type="tool_result", tool_call_id="1"),
            dict(type="result", exit_code=0, text="cash.md M1", model="test-model"),
        ]
        with tempfile.TemporaryDirectory() as tmp, patch.object(ev.subprocess, "run") as call:
            call.return_value = subprocess.CompletedProcess("hermes", 0, stdout="\n".join(map(json.dumps, events)))
            self.assertFalse(ev.run("payment", "test", Path(tmp)))
            report = json.loads((Path(tmp) / "payment.json").read_text())
            self.assertEqual(report["shorthand"], {"cash.md": "07-finance/cash.md"})
            self.assertEqual(report["unread"], [])
            self.assertEqual(report["missing"], [])
            self.assertEqual(report["model"], "test-model")
            self.assertGreaterEqual(report["seconds"], 0)

    def test_claim_flags(self):
        import check_claims
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            (base / "projects.md").write_text("P3 · Выполнен один час")
            report = dict(case="delivery", files=ev.snapshot(base), reads=["projects.md"])
            self.assertFalse(check_claims.review(report, "P3 выполнен один час", base))
            self.assertTrue(check_claims.review(report, "P3 принято 1 из 3 ч", base))
            self.assertTrue(check_claims.review(report, "P7", base))
            report["case"] = "weekly"
            self.assertTrue(check_claims.review(report, "План", base))
            (base / "projects.md").write_text("Изменение")
            with self.assertRaises(ValueError):
                check_claims.review(report, "", base)
