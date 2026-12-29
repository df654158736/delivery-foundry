"""Real CLI lifecycle in a disposable XDG environment."""
import hashlib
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

    def test_paired_upgrade_and_failed_project_check(self):
        bundle = self.root / "offline"
        subprocess.run([sys.executable, "-B", self.source / "release.py", bundle], check=True)
        projects = {}
        for owner, label in (("agent", "Agent"), ("delivery", "Delivery")):
            self.manage(owner, "install")
            root = self.root / (owner + "-project")
            (root / ".delivery").mkdir(parents=True)
            (root / ".delivery/project.json").write_text(json.dumps({"framework": label + " Foundry"}))
            projects[owner] = str(root)
        skills = Path(projects["agent"]) / ".agents"
        hashes = {}
        for name in ("delivery-check", "delivery-new", "delivery-update"):
            file = skills / "skills" / name / "SKILL.md"
            file.parent.mkdir(parents=True)
            hashes[name] = hashlib.sha256(b"old").hexdigest()
            if name != "delivery-new":
                file.write_text("old" if name == "delivery-check" else "custom")
        (skills / "delivery-skills.json").write_text(json.dumps(hashes))
        policy = self.data / "sync-upgrade.json"
        policy.write_text(json.dumps(dict(agentBundle=str(bundle), projects=projects)))
        entry = (sys.executable, "-B", self.source / "flow.py", "install", "--upgrade")
        (self.source / "VERSION").write_text("90.1.0")
        result = self.call(*entry)
        self.assertEqual(result["skillsUpdated"], 1)
        self.assertEqual((skills / "skills/delivery-update/SKILL.md").read_text(), "custom")
        self.assertFalse((skills / "skills/delivery-new/SKILL.md").exists())
        self.assertEqual(result["synchronized"], ["agent", "delivery"])
        self.assertEqual(json.loads((bundle / "core.lock.json").read_text())["version"], "90.1.0")
        for owner, project in projects.items():
            active = self.call(self.cli, "--root", project, "--version")
            self.assertEqual(active["digest"], result["digest"])
            self.assertEqual(active["version"], "90.1.0")
        def snapshot():
            return [p.read_bytes() for p in (bundle / "core.zip", bundle / "core.lock.json",
                    self.data / "agent/active.json", self.data / "delivery/active.json",
                    skills / "skills/delivery-check/SKILL.md", skills / "delivery-skills.json")]
        before = snapshot()
        self.call(*entry)
        self.assertEqual(snapshot(), before)
        (self.source / "VERSION").write_text("90.0.9")
        self.assertIn("降级", self.call(*entry, ok=False))
        self.assertEqual(snapshot(), before)
        (self.source / "VERSION").write_text("90.1.1")
        with (self.source / "skills/delivery-check/SKILL.md").open("a") as out:
            out.write("new rule")
        self.manage("agent", "install", "--upgrade", ok=False)
        policy.write_text(json.dumps(dict(agentBundle=str(bundle), projects=dict(projects, agent=projects["delivery"]))))
        self.call(*entry, ok=False)
        self.assertEqual(snapshot(), before)
        (bundle / "core.zip").write_bytes(b"modified")
        self.assertIn("摘要", self.call(*entry, ok=False))
        self.assertEqual((bundle / "core.zip").read_bytes(), b"modified")

    def test_local_config_router_and_retired_workspace(self):
        self.manage("delivery", "install")
        for name in ("retired", "main"):
            docs = self.root / name / ".delivery"
            docs.mkdir(parents=True)
            config = "project.local.json" if name == "main" else "project.json"
            (docs / config).write_text(json.dumps(dict(framework="Delivery Foundry",
                mode="personal",workspaceId="a"*20)))
        old = self.root / "retired"
        self.assertEqual(self.call(self.cli, "--root", docs.parent, "--version")["framework"], "delivery")
        key = hashlib.sha256(str(old).encode()).hexdigest()[:20]
        alias = self.data / "trees" / key / "moved.json"
        alias.parent.mkdir(parents=True)
        alias.write_text(json.dumps(dict(root=str(docs.parent))))
        self.assertIn("当前代码工作树", self.call(self.cli,"--root",old,"trial",ok=False))
        for root in (old,docs.parent):
            (root/".delivery/CHECKLIST.md").write_text("已核对")
            (root/".artifacts").mkdir()
        (old/".artifacts/result").write_text("原件")
        snap=self.root/"snapshot"
        shutil.copytree(old,snap)
        seal=[sys.executable,"-B",self.source/"retire_personal.py",old,snap]
        self.assertIn("目标缺少",self.call(*seal,ok=False))
        (docs.parent/".artifacts/result").write_text("原件")
        (old/".delivery/CHECKLIST.md").write_text("临时增量")
        self.assertIn("旧资料已变化",self.call(*seal,ok=False))
        (old/".delivery/CHECKLIST.md").write_text("已核对")
        archive=Path(subprocess.check_output(seal,env=self.env,text=True).strip())
        self.assertEqual((archive/".artifacts/result").read_text(),"原件")
        self.assertFalse((old/".delivery/CHECKLIST.md").exists())
        for name in (".delivery",".artifacts"):
            self.assertEqual((old/name).stat().st_mode & 0o222,0)
            self.addCleanup((old/name).chmod,0o700)
        self.assertIn("当前代码工作树", self.call(self.cli,"--root",old,"trial",ok=False))
        (docs / config).write_text((docs / config).read_text().replace("a"*20,"b"*20))
        self.assertIn("迁移目标", self.call(self.cli,"--root",old,"update","R01",ok=False))

    def test_offline_release_rebuild(self):
        for name in ("a", "b"):
            subprocess.run([sys.executable, "-B", self.source / "release.py", self.root / name], check=True)
        for file in ("core.zip", "core.lock.json"):
            self.assertEqual((self.root / "a" / file).read_bytes(), (self.root / "b" / file).read_bytes())
