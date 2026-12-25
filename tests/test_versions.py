"""Real CLI lifecycle in a disposable XDG environment."""
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

SOURCE = Path(__file__).resolve().parents[1] / "delivery"


class Versions(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.source = self.root / "source"
        shutil.copytree(SOURCE, self.source, ignore=shutil.ignore_patterns("__pycache__"))
        self.data = self.root / "data/codex-delivery"
        self.cli = self.root / "bin/delivery"
        self.env = dict(os.environ, HOME=str(self.root), XDG_DATA_HOME=str(self.data.parent),
                        XDG_BIN_HOME=str(self.cli.parent))

    def call(self, *args, ok=True, data=None):
        p = subprocess.run(args, cwd=self.root, input=data, env=self.env, text=True, capture_output=True)
        self.assertEqual(p.returncode == 0, ok, (args, p.stdout, p.stderr))
        if ok:
            return json.loads(p.stdout)
        return p.stderr

    def manage(self, owner, *args, ok=True):
        return self.call(sys.executable, "-B", self.source / "install.py", owner, *args, ok=ok)

    def snapshot(self, owner):
        return {p: p.read_bytes() for p in (self.data / owner).rglob("*") if p.is_file()}

    def test_independent_versions(self):
        original = self.manage("agent", "install")
        self.call(self.cli, "--framework", "delivery", "--version", ok=False)
        self.manage("delivery", "install")
        for owner, other, version in [("delivery", "agent", "90.0.1"), ("agent", "delivery", "91.1.0")]:
            before = self.snapshot(other)
            args = (self.cli, "--framework", owner, "--version")
            old = self.call(*args)
            self.assertEqual(old["digest"], original["digest"])
            (self.source / "VERSION").write_text(version)
            self.manage(owner, "install", ok=False)
            upgraded = self.manage(owner, "install", "--upgrade")
            self.assertEqual(self.call(*args)["version"], version)
            self.manage(owner, "install")
            (self.source / "GUIDE.md").write_text("changed " + owner)
            self.manage(owner, "install", "--upgrade", ok=False)
            self.assertEqual(self.call(*args), upgraded)
            self.assertEqual(before, self.snapshot(other))
            self.assertEqual(self.manage(owner, "rollback"), old)
            self.assertEqual(before, self.snapshot(other))
            (self.data / owner / version / "flow.py").write_text("broken")
            self.manage(owner, "rollback", ok=False)
            self.assertEqual(self.call(*args), old)

    def test_recover_from_corrupt_current(self):
        old = self.manage("agent", "install")
        (self.source / "VERSION").write_text("80.0.0")
        self.manage("agent", "install", "--upgrade")
        (self.data / "agent/80.0.0/flow.py").write_text("broken")
        self.call(self.cli, "--framework", "agent", "--version", ok=False)
        self.assertEqual(self.manage("agent", "rollback"), old)
        self.assertEqual(self.call(self.cli, "--framework", "agent", "--version"), old)

    def test_refuse_wrong_owner_and_untrusted_entry(self):
        self.data.mkdir(parents=True)
        legacy = self.data / "flow.py"
        legacy.write_text("legacy")
        self.manage("delivery", "install", "--upgrade", ok=False)
        self.assertEqual(list(self.data.iterdir()), [legacy])
        self.assertEqual(legacy.read_text(), "legacy")
        legacy.unlink()
        self.manage("delivery", "install")
        self.call(self.cli, "--framework", "delivery", "bind", ok=False,
                  data=json.dumps({"framework": "Agent Foundry"}))
        self.assertFalse((self.root / ".gitignore").exists())
        config = self.root / ".delivery/project.json"
        config.parent.mkdir()
        config.write_text(json.dumps({"framework": "Agent Foundry"}))
        self.call(self.cli, "--version", ok=False)
        self.call(self.cli, "--framework", "delivery", "--version", ok=False)
        for flags in [[], ["--framework", "agent"]]:
            error = self.call(sys.executable, self.source / "flow.py", *flags, "publish",
                              self.root, "--out", self.root / ".delivery/dashboard/index.html", ok=False)
            self.assertIn("框架不匹配", error)
            self.assertFalse((config.parent / "dashboard").exists())
        config.write_text(json.dumps({"framework": "unknown"}))
        self.assertIn("沿用原安装", self.call(self.cli, "--version", ok=False))

    def test_offline_release_rebuild(self):
        for name in ("a", "b"):
            subprocess.run([sys.executable, "-B", self.source / "release.py", self.root / name], check=True)
        for file in ("core.zip", "core.lock.json"):
            self.assertEqual((self.root / "a" / file).read_bytes(), (self.root / "b" / file).read_bytes())
