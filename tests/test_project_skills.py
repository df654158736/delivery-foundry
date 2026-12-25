"""Offline install, project ownership and upgrades with real CLI processes."""
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest
from zipfile import ZipFile

SOURCE = Path(__file__).resolve().parents[1] / "delivery"


class ProjectSkills(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        base = Path(temp.name)
        self.source = base / "source"
        shutil.copytree(SOURCE, self.source, ignore=shutil.ignore_patterns("__pycache__"))
        self.env = dict(os.environ, HOME=str(base), XDG_DATA_HOME=str(base / "data"),
                        XDG_BIN_HOME=str(base / "bin"), CODEX_HOME=str(base / "codex"))
        self.cli = base / "bin/delivery"
        self.root = base / "sample"
        self.root.mkdir()
        subprocess.run(["git", "init", "-q"], cwd=self.root, check=True)
        self.call(sys.executable, self.source / "install.py", "delivery", "install")
        self.config = json.dumps(dict(framework="Delivery Foundry", project="demo", scope="sample",
            goal="test", limits=[], rules=[], specs=["spec.md"], checklist="tasks.md"))
        for path in ("AGENTS.md", "spec.md", "tasks.md"):
            (self.root/path).write_text("Initial text\n")
        self.folder = self.root/".agents/skills"
        self.check = self.folder/"delivery-check/SKILL.md"
        self.update = self.folder/"delivery-update/SKILL.md"

    def call(self, *args, data=None, ok=True):
        r = subprocess.run(args, cwd=self.root, env=self.env, input=data, capture_output=True, text=True)
        self.assertEqual(ok, r.returncode == 0, r.stderr)
        return json.loads(r.stdout) if ok else r.stderr

    def bind(self, ok=True):
        return self.call(self.cli, "--framework", "delivery", "bind", data=self.config, ok=ok)

    def test_fresh_bind_upgrade_and_local_override(self):
        self.bind()
        self.assertEqual(self.check.read_bytes(),(self.source/"skills/delivery-check/SKILL.md").read_bytes())
        edited = self.check.read_text()+"\nProject-specific review style.\n"
        self.check.write_text(edited)
        original = self.update.read_text()
        for name in ("delivery-check","delivery-update"):
            p = self.source/"skills"/name/"SKILL.md"
            p.write_text(p.read_text()+"\nNew upstream revision.\n")
        (self.source/"VERSION").write_text("81.0.0")
        self.call(sys.executable,self.source/"install.py","delivery","install","--upgrade")
        self.assertEqual(self.update.read_text(), original)
        diff = self.call(self.cli,"skills","diff")
        self.assertEqual(diff["delivery-check"]["status"],"modified")
        self.assertIn("Project-specific review style",str(diff["delivery-check"]["diff"]))
        self.assertEqual(diff["delivery-update"]["status"],"upgrade")
        self.call(self.cli,"skills","sync")
        self.assertEqual(self.check.read_text(),edited)
        self.assertEqual(self.update.read_text(),original+"\nNew upstream revision.\n")
        self.bind()
        self.assertEqual(self.check.read_text(),edited)
        self.assertEqual(self.call(self.cli,"skills")["delivery-update"]["status"],"current")

    def test_unowned_conflict_prevents_partial_install(self):
        self.update.parent.mkdir(parents=True)
        self.update.write_text("foreign")
        self.assertIn("冲突",self.bind(False))
        self.assertFalse(self.check.exists())
        self.assertFalse((self.root/".agents/delivery-skills.json").exists())
        self.assertFalse((self.root/".gitignore").exists())
        self.assertEqual(self.update.read_text(),"foreign")
        self.assertEqual((self.root/"AGENTS.md").read_text(),"Initial text\n")

    def test_declared_alias_and_symlink(self):
        other = self.folder/"other/SKILL.md"
        other.parent.mkdir(parents=True)
        other.write_text('---\nname: "delivery-check"\ndescription: external\n---\n')
        self.assertIn("冲突",self.bind(False))
        other.write_text("other")
        self.check.parent.symlink_to(other.parent)
        self.assertIn("链接",self.bind(False))
        self.assertEqual(other.read_text(),"other")
        self.assertFalse(self.update.exists())

    def test_user_name_collision_preserves_personal_copy(self):
        user = Path(self.env["CODEX_HOME"])/"skills/delivery-check/SKILL.md"
        user.parent.mkdir(parents=True)
        user.write_text("existing")
        self.assertIn("用户级",self.bind(False))
        self.assertFalse(self.update.exists())
        self.assertEqual(user.read_text(),"existing")

    def test_nested_and_personal_declared_alias(self):
        for folder in (self.folder, Path(self.env["HOME"])/".agents/skills"):
            alias = folder/"team/export/SKILL.md"
            alias.parent.mkdir(parents=True)
            alias.write_text("---\nname: delivery-update\ndescription: custom\n---\n")
            self.assertIn("冲突",self.bind(False))
            self.assertFalse(self.check.exists())
            alias.unlink()

    def test_linked_alias_and_yaml_names(self):
        other = self.root/"extras"
        other.mkdir()
        self.folder.mkdir(parents=True)
        (self.folder/"external").symlink_to(other)
        (other/"loop").symlink_to(self.folder)
        for field in ('"name": delivery-check', 'name: >-\n  delivery-check', 'name: delivery-check'):
            (other/"SKILL.md").write_text("---\n"+field+"\ndescription: custom\n---\n")
            self.bind(False)
            self.assertFalse(self.check.exists())
            self.assertFalse((self.root/".gitignore").exists())

    def test_offline_scalar_names(self):
        other = self.folder / "third-party/SKILL.md"
        other.parent.mkdir(parents=True)
        for field in ('"name": third-party', 'name: >-\n  third-party', "name: 'third-party'"):
            other.write_text("---\n"+field+"\ndescription: custom\n---\n")
            self.call(sys.executable, "-BS", self.source/"flow.py", "bind", data=self.config)
            self.assertTrue(self.check.exists())
            other.write_text(other.read_text().replace("third-party", "delivery-update"))
            result = self.call(sys.executable, "-BS", self.source/"flow.py", "skills", "sync", ok=False)
            self.assertIn("冲突",result)

    def test_indented_frontmatter_and_nested_name(self):
        other = self.folder / "existing/SKILL.md"
        other.parent.mkdir(parents=True)
        other.write_text("---\n  name: delivery-check\n  description: test\n---\n")
        self.assertIn("冲突", self.bind(False))
        other.write_text("---\n  metadata:\n    name: delivery-check\n  name: existing\n  description: test\n---\n")
        self.bind()

    def test_deleted_skill_is_not_silently_recreated(self):
        self.bind()
        self.check.unlink()
        self.assertEqual(self.call(self.cli,"skills","sync")["delivery-check"]["status"],"deleted")
        self.assertFalse(self.check.exists())

    def test_release_install_without_source_tree(self):
        out = self.root.parent/"release"
        subprocess.run([sys.executable,self.source/"release.py",out],env=self.env,check=True)
        with ZipFile(out/"core.zip") as z:
            z.extractall(out)
        self.env["XDG_DATA_HOME"] = str(out/"data")
        self.env["XDG_BIN_HOME"] = str(out/"bin")
        self.cli = out/"bin/delivery"
        self.call(sys.executable,out/"install.py","delivery","install")
        self.bind()
        self.assertEqual(self.update.read_bytes(),(self.source/"skills/delivery-update/SKILL.md").read_bytes())
        self.assertEqual((self.folder/"delivery-new/SKILL.md").read_bytes(),(self.source/"skills/delivery-new/SKILL.md").read_bytes())
