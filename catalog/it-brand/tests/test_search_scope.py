import json
from pathlib import Path
import runpy
import tempfile
import unittest


ROOT = Path(__file__).resolve().parents[1]
guard = runpy.run_path(str(ROOT / "scripts/search_scope.py"))["guard"]


class ProjectSearch(unittest.TestCase):
    def test_search_roots(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp).resolve() / "access-test"
            folder = base / "02-brand"
            folder.mkdir(parents=True)
            (base / ".brain.json").write_text(json.dumps({"context": "it-brand"}))
            sibling = base.with_name("access-test-copy")
            sibling.mkdir()
            (base / "link").symlink_to(sibling)
            event = {"cwd": str(base), "tool_name": "search_files",
                     "tool_input": {"pattern": "EVID-001"}}
            self.assertEqual(guard(event)["args"], {"pattern": "EVID-001", "path": str(base)})
            for path in (".", "02-brand", str(folder)):
                event["tool_input"]["path"] = path
                self.assertEqual(guard(event)["action"], "modify")
            for path in ("..", "../access-test-copy", str(sibling), "link", "~", ".,..", ". .."):
                event["tool_input"]["path"] = path
                self.assertEqual(guard(event)["action"], "block", path)
            self.assertEqual(guard(dict(event, cwd=str(folder)))["action"], "block")
            self.assertEqual(guard(dict(event, cwd=str(sibling))), {})
            self.assertEqual(guard(dict(event, tool_name="read_file")), {})

    def test_local_check_upgrade(self):
        plan = runpy.run_path(str(ROOT / "migrations.py"))["plan"]
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            (base / "log.md").write_text("".join(
                f"<!-- second-brain-it-brand:migration:0.{n}.0 -->\n" for n in range(2, 9)))
            rules = base / "RULES.md"
            play = base / "PLAYBOOKS.md"
            rules.write_text("Моя заметка. Выполни из репозитория `./brain.sh check it-brand/имя` с фактическим именем проекта.\n")
            play.write_text("Мой сценарий\n")
            for path, content in plan(base, None, ROOT / "templates").items():
                path.write_text(content)
            self.assertIn("Моя заметка. Для отдельной проверки предложи владельцу", rules.read_text())
            self.assertIn("## Границы поиска в базе", rules.read_text())
            self.assertIn("## Локальная проверка записи", play.read_text())
            self.assertEqual(plan(base, None, ROOT / "templates"), {})
