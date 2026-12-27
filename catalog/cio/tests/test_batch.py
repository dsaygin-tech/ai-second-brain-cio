from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[3] / "tests"))
from project_case import ProjectCase


class BatchMigration(ProjectCase):
    def test_migrate_all(self):
        self.cli("init", "Проект Б", "--agent", "alice")
        plays = self.base / "PLAYBOOKS.md"
        plays.unlink()
        self.cli("migrate", "--all")
        self.assertFalse(plays.exists())
        self.cli("migrate", "--all", "--apply")
        self.assertTrue(plays.exists())
        self.assertEqual(len(self.cli("backups", "alpha").splitlines()), 1)
        self.assertIn("0.4.1", self.cli("list").splitlines()[1])
        self.assertEqual(self.cli("backups", "Проект Б"), "")
