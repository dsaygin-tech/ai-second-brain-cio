import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]


class Projects(unittest.TestCase):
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

    def cli(self, *args, ok=True):
        result = subprocess.run([ROOT / "brain.sh", *args], cwd=self.root, env=self.env,
                                capture_output=True, text=True)
        self.assertEqual(result.returncode == 0, ok, result.stdout + result.stderr)
        return result.stdout

    def test_create_open_and_guard_paths(self):
        self.assertIn(str(self.base), (self.base / "AGENTS.md").read_text())
        self.assertIn("0.4.1", self.cli("list"))
        self.cli("init", "alpha", "--agent", "alice", ok=False)
        self.cli("init", "cio/../escape", "--agent", "alice", ok=False)
        self.cli("check", "--all", "alpha", ok=False)
        self.cli("init", "unknown/alpha", "--agent", "alice", ok=False)
        (self.home / "cio/link").symlink_to(self.base)
        self.cli("backup", "link", ok=False)
        self.cli("backup", "--all", ok=False)
        stub = self.root / "hermes"
        stub.write_text('#!/bin/sh\necho "$@ $HERMES_HOME"\npwd\n')
        stub.chmod(0o700)
        self.env["PATH"] = str(self.root) + os.pathsep + os.environ["PATH"]
        output = self.cli("open", "alpha").splitlines()
        self.assertEqual(output[-1], str(self.base))
        self.assertEqual(output[-2], f"-p alice {self.root}/hermes-home/profiles/alice")
        self.cli("open", "alpha", "--agent", "bob", ok=False)
        profile = self.root / "hermes-home/profiles/alice"
        shutil.rmtree(profile / "skills")
        self.cli("open", "alpha", ok=False)
        (profile / "profile.yaml").unlink()
        self.cli("open", "alpha", ok=False)

    def test_agent_binding(self):
        self.assertIn("alice", self.cli("agents").splitlines())
        self.cli("init", "no-owner", ok=False)
        self.cli("init", "fake", "--agent", "missing", ok=False)
        self.cli("init", "fake", "--agent", "../bob", ok=False)
        meta = self.base / ".brain.json"
        meta.unlink()
        self.cli("open", "alpha", ok=False)
        self.assertIn("НЕ ПРИВЯЗАН", self.cli("list"))
        self.cli("bind", "alpha", "--agent", "alice")
        self.cli("backup", "alpha")
        snapshot = self.cli("backups", "alpha").split()[-1]
        self.cli("bind", "alpha", "--agent", "bob", ok=False)
        self.cli("bind", "alpha", "--agent", "bob", "--apply")
        self.assertEqual(json.loads(meta.read_text())["agent"], "bob")
        self.cli("restore", "alpha", snapshot, "--apply", ok=False)
        self.cli("init", "beta", "--agent", "alice")
        self.cli("backup", "--agent", "alice", "--all")
        self.assertNotIn("alpha", self.cli("list", "--agent", "alice"))
        self.assertEqual(self.cli("backups", "alpha"), "")
        self.assertTrue(self.cli("backups", "beta"))
        meta.write_text(meta.read_text().replace("alpha", "beta"))
        self.cli("check", "alpha", ok=False)

    def test_agent_update(self):
        profiles = self.root / "hermes-home/profiles"
        for agent in ("alice", "bob"):
            (profiles / agent / "skills/note-taking/second-brain-cio/local").touch()
        subprocess.run([ROOT / "update.sh", "--agent", "alice"], env=self.env, check=True,
                       capture_output=True)
        self.assertTrue(list((profiles / "alice/skill-backups").rglob("local")))
        self.assertTrue((profiles / "bob/skills/note-taking/second-brain-cio/local").exists())
        self.assertFalse((profiles / "bob/skill-backups").exists())

    def test_scoped_operations(self):
        package = self.root / "hermes-home/profiles/alice/skills/note-taking/second-brain-sewing"
        for name in ("SKILL.md", "scripts/brain_check.py", "templates/entry-block.md",
                     "templates/INDEX.md", "templates/RULES.md", "templates/document.md",
                     "templates/PLAYBOOKS.md"):
            path = package / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text((ROOT / name).read_text().replace("second-brain-cio", "second-brain-sewing"))
        checker = package / "scripts/brain_check.py"
        checker.write_text("import os\nassert os.environ['HERMES_HOME'] == " +
                           repr(str(package.parents[2])) + "\n" + checker.read_text())
        other = self.home / "sewing/alpha"
        self.cli("init", "sewing/alpha", "--agent", "alice")
        self.assertIn("sewing/alpha", self.cli("list"))
        self.assertNotIn("sewing/alpha", self.cli("list", "--context", "cio"))
        self.cli("check", "--context", "sewing", "--all")
        self.cli("backup", "--all")
        self.assertFalse((other.parent / ".second-brain-backups").exists())
        self.cli("backup", "--context", "sewing", "--all")
        other_id = self.cli("backups", "sewing/alpha").split()[-1]
        self.cli("restore", "alpha", other_id, "--apply", ok=False)
        index = other / "INDEX.md"
        index.write_text(index.read_text().replace("second-brain-sewing", "second-brain-cio"))
        self.cli("backup", "sewing/alpha", ok=False)

    def test_restore(self):
        self.cli("backup", "alpha")
        key = self.cli("backups", "alpha").split()[-1]
        note = self.base / "local.txt"
        note.write_text("changed")
        self.cli("restore", "alpha", key)
        self.assertTrue(note.exists())
        self.cli("restore", "alpha", key, "--apply")
        self.assertFalse(note.exists())
        keys = self.cli("backups", "alpha").splitlines()
        self.assertEqual(len(keys), 2)
        shutil.rmtree(self.base)
        self.cli("restore", "alpha", keys[0].split()[-1], "--apply", "--agent", "alice")
        self.assertEqual(note.read_text(), "changed")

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
