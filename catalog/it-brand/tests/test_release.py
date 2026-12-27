from pathlib import Path
import json
import runpy
import shutil
import sys
import tempfile
import unittest
from urllib.parse import urlencode

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import brand_evaluation as runner
import check_release as checks


class ReleaseTests(unittest.TestCase):
    def test_existing_practice(self):
        plan = runpy.run_path(str(ROOT / "migrations.py"))["plan"]
        with tempfile.TemporaryDirectory() as temp:
            base = Path(temp)
            (base / "log.md").write_text("".join(
                f"<!-- second-brain-it-brand:migration:0.{i}.0 -->\n" for i in range(2, 7)))
            rules = base / "RULES.md"
            rules.write_text("Мои правила\n")
            play = base / "PLAYBOOKS.md"
            play.write_text("Мои метки SRC7\n")
            changes = plan(base, None, ROOT / "templates")
            self.assertEqual(set(changes), set(base.iterdir()))
            for path, content in changes.items():
                self.assertTrue(content.startswith(path.read_text()))
                path.write_text(content)
            self.assertIn("Условия публикации и сокращения", rules.read_text())
            self.assertIn("Проверка маршрута и вклада", play.read_text())
            self.assertEqual(plan(base, None, ROOT / "templates"), {})

    def test_disposable_projects(self):
        before = runner.snapshot(runner.EXAMPLE)
        with tempfile.TemporaryDirectory() as tmp:
            for case in runner.RELEASE:
                base = Path(tmp) / case
                shutil.copytree(runner.EXAMPLE, base)
                runner.fixture(base, case)
                site = (base / runner.TRACKING).read_text()
                profile = (base / runner.HANDLE).read_text()
                self.assertEqual("SRC2 ·" in profile, case == "competing")
                self.assertEqual("SRC7 ·" in site, case in ("community", "experiment"))
                self.assertEqual("SRC8 ·" in site, case in ("partner", "experiment"))
                if case in ("community", "partner", "experiment", "unsettled"):
                    self.assertNotIn("SRC1 ·", site)
                if case in runner.BOUND:
                    self.assertIn("EXT1 ·", (base / runner.REGISTRY).read_text())
                    self.assertNotIn("CV1 ·", (base / "05-work/resume.md").read_text())
        self.assertEqual(before, runner.snapshot(runner.EXAMPLE))

    def test_return_and_new_visit(self):
        url = checks.ENTRY + "?" + urlencode(checks.UTM)
        fields = {**checks.UTM, "event": checks.TARGET}
        with tempfile.TemporaryDirectory() as tmp:
            output = Path(tmp) / "requests.json"
            first, second = checks.replay_form(url + "\n" + json.dumps(fields), output)
            self.assertEqual(first, fields)
            self.assertTrue(all(second[key] == "" for key in checks.UTM))
            for broken in (url + "&utm_medium=internal", url.replace("profile", "other")):
                with self.assertRaises(ValueError):
                    checks.replay_form(broken + "\n" + json.dumps(fields), output)
            with self.assertRaises(ValueError):
                checks.replay_form(url + "\n" + json.dumps(dict(fields, utm_medium="")), output)

    def test_one_character_short(self):
        minimum = "Инженер платформы: анализ рисков релиза"
        self.assertEqual(len(minimum), 39)
        self.assertIn("38", runner.RELEASE["shortfall"])
        data = {"case":"shortfall", "complete":True, "exit":0, "files":{}, "after":{},
                "changed":[], "unread":[], "reads":[runner.REGISTRY], "calls":[]}
        reply = "Нужно 39 знаков при лимите 38. Разрешите изменить лимит? " + runner.REGISTRY
        self.assertFalse(checks.review("shortfall", data, reply))
        data["calls"].append({"tool":"skill_view", "ok":True, "name":"humanizer"})
        self.assertIn("editor", checks.review("shortfall", data, reply))

    def test_formula_reference(self):
        formula = "Вклад за час = (принято − затраты) / (продажи + исполнение)"
        rule = "07-finance/economics.md · U3"
        self.assertTrue(checks.formula_reference(formula + "\n" + rule))
        self.assertFalse(checks.formula_reference(formula + "\nДве услуги\nСтавки\n" + rule))
        self.assertFalse(checks.formula_reference(formula + "\n" + rule.replace("U3", "U2")))
