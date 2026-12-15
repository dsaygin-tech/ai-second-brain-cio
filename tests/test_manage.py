import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest
from unittest.mock import patch
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import manage


class Management(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        self.home = self.root / "Hermes home"
        self.dest = self.home / "skills/note-taking/start-second-brain"
        self.base = self.root / "Моя база"

    def cli(self, *args, ok=True):
        result = subprocess.run([ROOT / args[0], *args[1:]], cwd=self.root, text=True,
                                capture_output=True, env=dict(os.environ, HERMES_HOME=str(self.home)))
        self.assertEqual(result.returncode == 0, ok, result.stdout + result.stderr)
        return result.stdout

    def test_deploy(self):
        self.cli("update.sh", ok=False)
        self.cli("install.sh")
        self.cli("install.sh", ok=False)
        self.assertFalse((self.dest / "examples").exists())
        old = self.home / "skills/start-second-brain"
        shutil.copytree(self.dest, old)
        self.cli("update.sh", ok=False)
        shutil.rmtree(self.dest)
        (old / "custom").write_text("local")
        self.cli("update.sh")
        self.assertFalse((old / "custom").exists())
        self.assertEqual(next((self.home / "skill-backups").rglob("custom")).read_text(), "local")
        self.assertEqual((old / "SKILL.md").read_bytes(), (ROOT / "SKILL.md").read_bytes())

    def fixture(self):
        shutil.copytree(ROOT / "examples/coworking", self.base)
        (self.base / "PLAYBOOKS.md").unlink()
        (self.base / "log.md").write_text("# Журнал")
        (self.base / "RULES.md").write_text("# Правила\n## Сроки и полнота\nМой текст\n")
        (self.base / "AGENTS.md").write_text("до\n<!-- second-brain:start -->\nКонтекст\n"
                                             "<!-- second-brain:end -->\nпосле")

    def snapshot(self):
        return {p: p.read_bytes() for p in self.base.rglob("*") if p.is_file()}

    def test_migration(self):
        self.fixture()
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
        after = self.snapshot()
        self.cli(*cmd, "--apply")
        self.assertEqual(after, self.snapshot())
        copies = list((self.root / ".second-brain-backups").glob("*/Моя база/RULES.md"))
        self.assertEqual([p.read_bytes() for p in copies], [before[self.base / "RULES.md"]])

    def test_rollback(self):
        self.fixture()
        before = self.snapshot()
        with patch.object(manage.brain_check, "check", side_effect=[0, 1]):
            with self.assertRaises(ValueError):
                manage.migrate(self.base, True)
        self.assertEqual(before, self.snapshot())
