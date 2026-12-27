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
            self.assertEqual(len(pages), 33)
            self.assertEqual(len({page.parent for page in pages}), 8)
            for name in ("04-sales/pipeline", "05-work/career", "07-finance/cash", "08-growth/capacity"):
                self.assertTrue((base / (name + ".md")).is_file())

            for route in ("02-brand/core", "02-brand/evidence", "03-marketing/site",
                          "03-marketing/profiles", "05-work/resume", "05-work/applications",
                          "04-sales/pitches", "01-strategy/extensions"):
                self.assertIn("## ", (base / (route + ".md")).read_text())
            self.assertNotIn("включён", (base / "01-strategy/extensions.md").read_text())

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
            page = base / "02-brand/core.md"
            page.parent.mkdir()
            page.write_text("Моя формулировка бренда")
            (base / "INDEX.md").write_text("# Моя карта\n")
            changes = plan(base, None, root / "templates")
            self.assertNotIn(page, changes)
            self.assertEqual(changes[base / "INDEX.md"].count("[[02-brand/core|"), 1)
            self.assertIn(base / "RULES.md", changes)
            for path, text in changes.items():
                if path.exists():
                    self.assertTrue(text.startswith(path.read_text()))
                path.parent.mkdir(exist_ok=True)
                path.write_text(text)
            self.assertFalse(plan(base, None, root / "templates"))

    def test_existing_040_updates_only_missing_sections(self):
        import runpy
        root = Path(__file__).resolve().parents[1]
        plan = runpy.run_path(str(root / "migrations.py"))["plan"]
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            log = base / "log.md"
            log.write_text("".join(f"<!-- second-brain-it-brand:migration:{v} -->\n" for v in ("0.2.0", "0.3.0", "0.4.0")))
            rules = base / "RULES.md"
            plays = base / "PLAYBOOKS.md"
            rules.write_text("## Подключение навыков\nПользовательские настройки\n")
            plays.write_text("## Контроль материалов\nСвоя редакция\n")
            changes = plan(base, None, root / "templates")
            self.assertEqual(set(changes), {log, rules, plays})
            self.assertTrue(changes[plays].startswith(plays.read_text()))
            self.assertEqual(changes[plays].count("## Контроль материалов"), 1)
            self.assertIn("Метки и факты для публикации", changes[plays])
            self.assertTrue(changes[rules].startswith(rules.read_text()))
            self.assertIn("skills_list", changes[rules])
            self.assertIn("skill_view", changes[rules])
            self.assertIn("migration:0.5.0", changes[log])
            self.assertIn("migration:0.7.0", changes[log])
            for path, content in changes.items():
                path.write_text(content)
            self.assertEqual(plan(base, None, root / "templates"), {})

    def test_episode_upgrade_from_070(self):
        import runpy
        root = Path(__file__).resolve().parents[1]
        plan = runpy.run_path(str(root / "migrations.py"))["plan"]
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            log = base / "log.md"
            log.write_text("".join(
                f"<!-- second-brain-it-brand:migration:0.{n}.0 -->\n" for n in range(2, 8)))
            sections = {"RULES.md": "Согласование рабочего эпизода",
                        "PLAYBOOKS.md": "Разбор рабочего эпизода"}
            for name, title in sections.items():
                template = (root / "templates" / name).read_text()
                old, heading, _ = template.partition("## " + title)
                self.assertTrue(heading)
                (base / name).write_text(old + "Моя заметка\n")
            changes = plan(base, None, root / "templates")
            self.assertEqual(set(changes), {log, base / "RULES.md", base / "PLAYBOOKS.md"})
            for path, content in changes.items():
                self.assertTrue(content.startswith(path.read_text()))
                path.write_text(content)
            for name, title in sections.items():
                heading = "## " + title
                new = (base / name).read_text()
                self.assertEqual(new.count(heading), 1)
                template = (root / "templates" / name).read_text()
                expected = template.partition(heading)[2].split("\n## ", 1)[0].strip()
                self.assertEqual(new.partition(heading)[2].split("\n## ", 1)[0].strip(), expected)
            self.assertEqual(log.read_text().count("migration:0.8.0"), 1)
            self.assertEqual(plan(base, None, root / "templates"), {})

    def test_from_050_keeps_project_values(self):
        import runpy
        root = Path(__file__).resolve().parents[1]
        plan = runpy.run_path(str(root / "migrations.py"))["plan"]
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            (base / "log.md").write_text("".join(
                f"<!-- second-brain-it-brand:migration:0.{n}.0 -->\n" for n in range(2, 6)))
            for key, title in (("RULES.md", "Смысл заголовка"), ("PLAYBOOKS.md", "Метки и факты для публикации")):
                original = (root / "templates" / key).read_text().split("## " + title)[0]
                (base / key).write_text(original + "Мои правила\n")
            changes = plan(base, None, root / "templates")
            self.assertEqual(set(changes), set(base.iterdir()))
            for path, content in changes.items():
                self.assertTrue(content.startswith(path.read_text()))
                path.write_text(content)
            self.assertIn("utm_medium", (base / "PLAYBOOKS.md").read_text())
            self.assertIn("Смысл заголовка", (base / "RULES.md").read_text())
            self.assertEqual(plan(base, None, root / "templates"), {})
