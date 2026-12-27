import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest
from unittest.mock import patch
import sys

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / "scripts"))
import manage


class Management(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        self.home = self.root / "Hermes home"
        self.base = self.root / "Моя база"

    def cli(self, *args, ok=True):
        result = subprocess.run([ROOT / args[0], *args[1:]], cwd=self.root, text=True,
                                capture_output=True, env=dict(os.environ, HERMES_HOME=str(self.home)))
        self.assertEqual(result.returncode == 0, ok, result.stdout + result.stderr)
        return result.stdout

    def test_foreign_base(self):
        self.fixture()
        index = self.base / "INDEX.md"
        index.write_text(index.read_text().replace("second-brain-cio", "second-brain-business"))
        before = self.snapshot()
        self.cli("update.sh", "--migrate", self.base, "--apply", ok=False)
        self.assertEqual(before, self.snapshot())

    def fixture(self):
        shutil.copytree(ROOT / "catalog/cio/examples/coworking", self.base)
        (self.base / "PLAYBOOKS.md").unlink()
        (self.base / "log.md").write_text("# Журнал")
        (self.base / "RULES.md").write_text("# Правила\n## Сроки и полнота\nМой текст\n")
        (self.base / "AGENTS.md").write_text("до\n<!-- second-brain:start -->\nКонтекст\n"
                                             "<!-- second-brain:end -->\nпосле")

    def snapshot(self):
        return {p: p.read_bytes() for p in self.base.rglob("*") if p.is_file()}

    def test_migration(self):
        self.fixture()
        index = self.base / "INDEX.md"
        index.write_text(index.read_text().split("\n", 1)[1])
        before = self.snapshot()
        cmd = ("update.sh", "--migrate", self.base)
        self.cli(*cmd)
        self.assertEqual(before, self.snapshot())
        self.cli(*cmd, "--apply")
        rules = (self.base / "RULES.md").read_text()
        self.assertEqual(rules.count("## Сроки и полнота"), 1)
        self.assertIn("Мой текст", rules)
        self.assertIn("## Аналитический запрос", rules)
        self.assertIn("Контекст", (self.base / "AGENTS.md").read_text())
        self.assertTrue((self.base / "PLAYBOOKS.md").exists())
        self.assertIn("second-brain-cio:start", (self.base / "AGENTS.md").read_text())
        self.assertIn("skill=second-brain-cio", index.read_text())
        after = self.snapshot()
        self.cli(*cmd, "--apply")
        self.assertEqual(after, self.snapshot())
        copies = list((self.root / ".second-brain-backups").glob("*/Моя база/RULES.md"))
        self.assertEqual([p.read_bytes() for p in copies], [before[self.base / "RULES.md"]])

    def test_already_migrated_040(self):
        self.fixture()
        log = self.base / "log.md"
        log.write_text("<!-- second-brain:migration:0.4.0 -->")
        self.cli("update.sh", "--migrate", self.base, "--apply")
        self.assertIn("second-brain-cio:migration:0.4.1", log.read_text())
        self.assertFalse((self.base / "PLAYBOOKS.md").exists())
        self.assertIn("second-brain-cio:start", (self.base / "AGENTS.md").read_text())

    def test_rollback(self):
        self.fixture()
        before = self.snapshot()
        with patch.object(manage.brain_check, "check", side_effect=[0, 1]):
            with self.assertRaises(ValueError):
                manage.migrate(self.base, True)
        self.assertEqual(before, self.snapshot())
