from pathlib import Path
import os
import subprocess
import tempfile
import unittest


class BrandStructure(unittest.TestCase):
    def test_practice(self):
        repo = Path(__file__).resolve().parents[3]
        with tempfile.TemporaryDirectory() as tmp:
            env = dict(os.environ, HERMES_HOME=tmp, SECOND_BRAIN_HOME=str(Path(tmp) / "bases"))
            for command in (["install.sh", "--context", "it-brand"],
                            ["brain.sh", "init", "it-brand/practice", "--agent", "default"],
                            ["brain.sh", "check", "it-brand/practice"]):
                subprocess.run([repo / command[0], *command[1:]], env=env, check=True, capture_output=True)
            base = Path(tmp) / "bases/it-brand/practice"
            pages = list(base.glob("*/*.md"))
            self.assertEqual(len(pages), 25)
            self.assertEqual(len({page.parent for page in pages}), 8)
            for name in ("04-sales/pipeline", "05-work/career", "07-finance/cash", "08-growth/capacity"):
                self.assertTrue((base / (name + ".md")).is_file())

            rules = base / "RULES.md"
            plays = base / "PLAYBOOKS.md"
            for path, title in ((rules, "Проверка выводов"), (plays, "Проверка расчётов")):
                path.write_text(path.read_text().split("## " + title)[0] + "Моя заметка\n")
            old = rules.read_bytes()
            migrate = [repo / "brain.sh", "migrate", "it-brand/practice"]
            subprocess.run(migrate, env=env, check=True, capture_output=True)
            self.assertEqual(old, rules.read_bytes())
            for _ in range(2):
                subprocess.run(migrate + ["--apply"], env=env, check=True, capture_output=True)
            self.assertTrue(rules.read_bytes().startswith(old))
            self.assertEqual(rules.read_text().count("## Проверка выводов"), 1)
            self.assertEqual(plays.read_text().count("## Проверка расчётов"), 1)
            self.assertEqual((base / "log.md").read_text().count("migration:0.2.0"), 1)
            self.assertEqual((base / "log.md").read_text().count("migration:0.3.0"), 1)
            self.assertEqual(rules.read_text().count("## Сверка резюме"), 1)
            self.assertEqual(plays.read_text().count("## Краткий ответ"), 1)

    def test_upgrade_from_020(self):
        import runpy
        root = Path(__file__).resolve().parents[1]
        plan = runpy.run_path(str(root / "migrations.py"))["plan"]
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            (base / "log.md").write_text("<!-- second-brain-it-brand:migration:0.2.0 -->\n")
            for name, title in (("RULES.md", "Сверка резюме"), ("PLAYBOOKS.md", "Краткий ответ")):
                template = (root / "templates" / name).read_text()
                self.assertEqual(template, (root / "examples/signal" / name).read_text())
                (base / name).write_text(template.split("## " + title)[0] + "Моя заметка\n")
            changes = plan(base, None, root / "templates")
            self.assertEqual(set(changes), set(base.iterdir()))
            for path, text in changes.items():
                self.assertTrue(text.startswith(path.read_text()))
                path.write_text(text)
            self.assertFalse(plan(base, None, root / "templates"))
