import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]


class Management(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        self.home = self.root / "Hermes home"
        self.dest = self.home / "skills/note-taking/second-brain-cio"

    def cli(self, *args, ok=True):
        result = subprocess.run([ROOT / args[0], *args[1:]], cwd=self.root, text=True,
                                capture_output=True, env=dict(os.environ, HERMES_HOME=str(self.home)))
        self.assertEqual(result.returncode == 0, ok, result.stdout + result.stderr)
        return result.stdout

    def test_other_skills(self):
        for name in ("start-second-brain", "second-brain-business", "second-brain-sewing"):
            path = self.dest.parent / name
            path.mkdir(parents=True)
            (path / "SKILL.md").write_text(f"name: {name}")
        before = {p: p.read_bytes() for p in self.home.rglob("SKILL.md")}
        self.cli("install.sh")
        self.cli("update.sh")
        self.assertEqual(before, {p: p.read_bytes() for p in before})
        self.assertIn("name: second-brain-cio", (self.dest / "SKILL.md").read_text())

    def test_deploy(self):
        self.cli("update.sh", ok=False)
        self.cli("install.sh")
        self.cli("install.sh", ok=False)
        for name in ("examples", "reports", "docs", "tests", "scripts/hermes_eval.py"):
            self.assertFalse((self.dest / name).exists())
        old = self.home / "skills/second-brain-cio"
        shutil.copytree(self.dest, old)
        self.cli("update.sh", ok=False)
        shutil.rmtree(self.dest)
        (old / "custom").write_text("local")
        self.cli("update.sh")
        self.assertFalse((old / "custom").exists())
        self.assertEqual(next((self.home / "skill-backups").rglob("custom")).read_text(), "local")
        self.assertEqual((old / "SKILL.md").read_bytes(), (ROOT / "catalog/cio/SKILL.md").read_bytes())
