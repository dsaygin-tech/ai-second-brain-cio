import os
from pathlib import Path
import subprocess
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]


class ProjectCase(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        self.home = self.root / "Мои базы"
        self.env = dict(os.environ, SECOND_BRAIN_HOME=str(self.home), HERMES_HOME=str(self.root / "hermes-home"))
        self.base = self.home / "cio/alpha"
        for agent in ("alice", "bob"):
            home = self.root / "hermes-home/profiles" / agent
            home.mkdir(parents=True)
            (home / "profile.yaml").touch()
            subprocess.run([ROOT / "install.sh", "--agent", agent], env=self.env, check=True,
                           capture_output=True)
        self.cli("init", "cio/alpha", "--agent", "alice")

    def cli(self, *args, ok=True, answers=None):
        result = subprocess.run([ROOT / "brain.sh", *args], cwd=self.root, env=self.env,
                                capture_output=True, text=True, input=answers)
        self.assertEqual(result.returncode == 0, ok, result.stdout + result.stderr)
        return result.stdout
