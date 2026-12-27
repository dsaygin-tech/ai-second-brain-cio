import contextlib
import io
import re
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import hermes_eval as ev
from hermes_eval import brain_check as brain


class BrainTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name) / "demo"
        log = contextlib.redirect_stdout(io.StringIO())
        log.__enter__()
        self.addCleanup(log.__exit__, None, None, None)

    def test_manual_build(self):
        ev.prepare(self.base, "fresh")
        self.assertEqual(brain.check(self.base), 0)
        templates = ROOT / "templates"
        index = (templates / "INDEX.md").read_text()
        paths = []
        for line in index.splitlines():
            if not line.startswith("- [["):
                continue
            link, fields = line.split(" — ", 1)
            name, title = link[4:-2].split("|")
            paths.append(name)
            expected = (templates / "document.md").read_text()
            expected = expected.replace("{{title}}", title).replace("{{fields}}", fields)
            self.assertEqual((self.base / (name+".md")).read_text(), expected)
            index = index.replace(line, link)
        self.assertEqual(len(set(paths)), 58)
        self.assertEqual(len({n.split("/")[0] for n in paths}), 12)
        self.assertEqual((self.base / "INDEX.md").read_text(), index)
        for name in ("PLAYBOOKS.md", "RULES.md"):
            self.assertEqual((templates / name).read_bytes(), (self.base / name).read_bytes())
        self.assertEqual((self.base / "PLAYBOOKS.md").read_text().count("\n## "), 8)
        text = " ".join(p.read_text() for p in templates.glob("*.md"))
        self.assertNotRegex(text, r"коворкинг|Медный клён|V-03|D-04|37,44")

    def test_protect_and_legacy(self):
        ev.prepare(self.base, "fresh")
        (self.base / "PLAYBOOKS.md").unlink()
        old = ev.snapshot(self.base)
        self.assertEqual(brain.initialize(self.base), 2)
        self.assertEqual(brain.check(self.base), 0)
        self.assertEqual(old, ev.snapshot(self.base))

    def test_invalid(self):
        ev.prepare(self.base, "fresh")
        entry = self.base / "AGENTS.md"
        block = entry.read_text()
        entry.write_text("local\n"+block+block)
        self.assertEqual(brain.check(self.base), 1)
        entry.write_text("local\n"+block)
        page = self.base / "02-finance/budget.md"
        text = page.read_text()
        for bad in (text+"[[invalid/path]]", text.replace("source:", "other:")):
            page.write_text(bad)
            self.assertEqual(brain.check(self.base), 1)

    def test_fixtures(self):
        for case in ("payment", "paid", "moved"):
            base = self.base / case
            ev.prepare(base, case)
            self.assertEqual(brain.check(base), 0)
            content = "\n".join(p.read_text() for p in base.rglob("*.md"))
            self.assertIn("сеть коворкингов", content)
            self.assertIn("система бронирования рабочих мест", content)
            self.assertEqual("PAY-71" in content, case == "paid")
            self.assertIn("до возврата "+("19" if case == "moved" else "18")+".12", content)
            self.assertIn("два резервных до выдачи "+("19" if case == "moved" else "18")+".12", content)
            self.assertEqual("поручение закрыто" in content, case == "moved")
            for fact in ("16.12 после 22:00", "до 20.12", "уведомления 31.12",
                         "к 22.12 запрошена", "Оба значения условны", "OPEX — 24 000",
                         "480 тыс. ₽ на 12 ПК", "960 тыс. ₽", "48 обслуживания"):
                self.assertIn(fact, content, fact)

    def test_prompts(self):
        for i in range(1, 5):
            src = ROOT / f"reports/baseline-v030/{i}.md"
            prompt = re.search(r"^> (.+)$", src.read_text(), re.M)[1]
            for suffix in "ab":
                self.assertEqual(ev.questions()[str(i)+suffix], prompt)

    def test_trace(self):
        events = [dict(type="tool_use", tool_call_id="1", name="read_file",
                       input={"path": "./one.md"}),
                  dict(type="tool_result", tool_call_id="1", output='{"content": "...', is_error=False),
                  dict(type="text", text="partial"), dict(type="result", text="one.md two.md x.md")]
        answer, _, calls = ev.parse(events, self.base)
        audit = ev.audit(answer, calls, {"one.md": "", "two.md": ""})
        self.assertEqual(audit["unread"], ["two.md", "x.md"])
        self.assertEqual(audit["missing"], ["x.md"])

    def test_general_example(self):
        ev.prepare(self.base, "fresh")
        page = self.base / "01-management/decisions.md"
        page.write_text(page.read_text().replace("Сведения пока не получены.",
            "Z-9 · совет проекта рассматривает закупку оборудования 31.12.2026. "
            "Поставка возможна с 01.01.2027 только после одобрения."))
        self.assertEqual(brain.check(self.base), 0)
        self.assertEqual(brain.inventory(self.base), 0)

    def test_local_rules(self):
        base = ROOT / "examples/coworking"
        common = "## Аналитический запрос"
        for root in (base, ROOT / "templates"):
            rules = (root / "RULES.md").read_text()
            self.assertEqual(rules.count(common), 1)
            self.assertEqual(rules.split(common)[1],
                             (base / "RULES.md").read_text().split(common)[1])
            self.assertEqual((root / "PLAYBOOKS.md").read_bytes(),
                             (base / "PLAYBOOKS.md").read_bytes())
        entry = (base / "AGENTS.md").read_text()
        self.assertEqual(entry.count(brain.START), 1)
        self.assertEqual(entry.count(brain.END), 1)
        self.assertIn("15.12.2026", entry)
