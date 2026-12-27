import json
import os
import shutil
import subprocess

from project_case import ProjectCase, ROOT


class Projects(ProjectCase):
    def test_it_brand_alongside_cio(self):
        base = self.home / "it-brand/alpha"
        skills = self.root / "hermes-home/profiles/alice/skills/note-taking"

        def cio_files():
            return {p: p.read_bytes() for root in (self.base, skills / "second-brain-cio")
                    for p in root.rglob("*") if p.is_file()}

        before = cio_files()
        for action in ("install", "update"):
            subprocess.run([ROOT / (action + ".sh"), "--agent", "alice", "--context", "it-brand"],
                           env=self.env, check=True, capture_output=True)
            if action == "install":
                self.cli("init", "it-brand/alpha", "--agent", "alice")
                page = base / "04-sales/pipeline.md"
                with page.open("a") as out:
                    out.write("DEAL-001")
        self.cli("check", "it-brand/alpha")
        self.cli("migrate", "it-brand/alpha", "--apply")
        self.assertIn("DEAL-001", page.read_text())
        self.assertFalse((base / "07-governance").exists())
        self.assertIn("second-brain-it-brand", self.cli("list"))
        self.assertEqual(before, cio_files())
        index = base / "INDEX.md"
        index.write_text(index.read_text().replace("second-brain-it-brand", "second-brain-cio"))
        self.cli("check", "it-brand/alpha", ok=False)

    def test_wizard_defaults(self):
        profile = self.root / "hermes-home/profiles/alice"
        output = self.cli("init", answers="\n" * 4)
        self.assertIn("Локальное подключение проверено", output)
        self.assertIn("Стартовый промпт", output)
        self.assertIn("./brain.sh open cio/company-a", output)
        self.assertIn(str(self.home), (profile / ".env").read_text())
        self.assertIn("SECOND_BRAIN_HOME", (profile / "config.yaml").read_text())
        self.cli("check", "company-a", "--agent", "alice")

    def test_wizard_existing_profile(self):
        profile = self.root / "hermes-home/profiles/bob"
        env, config = profile / ".env", profile / "config.yaml"
        env.write_text("TOKEN=private\nSECOND_BRAIN_HOME=/old\n")
        config.write_text("# keep\nterminal:\n  env_passthrough:\n    - LANG\n  timeout: 10\n")
        root = self.root / "Другие базы"
        output = self.cli("init", answers=f"\nbob\n{root}\nПроект Б\n")
        self.assertNotIn("TOKEN=private", output)
        self.assertIn("export SECOND_BRAIN_HOME=", output)
        self.assertIn("TOKEN=private", env.read_text())
        self.assertNotIn("/old", env.read_text())
        self.assertIn("# keep", config.read_text())
        self.assertIn("- LANG", config.read_text())
        self.cli("init", answers="\nbob\n\nbeta\n")
        self.assertTrue((root / "cio/beta/INDEX.md").exists())
        for path in (env, config):
            self.assertEqual(path.read_text().count("SECOND_BRAIN_HOME"), 1)

    def test_wizard_rollback(self):
        profile = self.root / "hermes-home/profiles/alice"
        env, config = profile / ".env", profile / "config.yaml"
        env.write_text("TOKEN=private\n")
        config.write_text("terminal: [")
        self.cli("init", answers="\n" * 4, ok=False)
        self.assertEqual(env.read_text(), "TOKEN=private\n")
        self.assertEqual(config.read_text(), "terminal: [")
        self.assertFalse((self.home / "cio/company-a").exists())

    def test_create_open_and_guard_paths(self):
        self.assertIn(str(self.base), (self.base / "AGENTS.md").read_text())
        self.assertIn("second-brain-cio", self.cli("list"))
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
        # A new context requires only a catalog directory.
        repo = self.root / "repository"
        for folder in ("scripts", "catalog"):
            shutil.copytree(ROOT / folder, repo / folder)
        for file in ("install.sh", "update.sh", "LICENSE"):
            shutil.copy2(ROOT / file, repo)
        source = repo / "catalog/sewing"
        shutil.copytree(repo / "catalog/it-brand", source, ignore=shutil.ignore_patterns("migrations.py"))
        for path in source.rglob("*.md"):
            path.write_text(path.read_text().replace("second-brain-it-brand", "second-brain-sewing"))
        for command in ("install.sh", "update.sh"):
            subprocess.run([repo / command, "--context", "sewing", "--agent", "alice"],
                           env=self.env, check=True, capture_output=True)
        self.assertFalse((package / "migrations.py").exists())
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
