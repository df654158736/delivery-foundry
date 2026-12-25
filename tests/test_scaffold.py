import importlib.util
import json
import re
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
import uuid

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("stage", ROOT / "templates/hooks/stage.py")
stage = importlib.util.module_from_spec(spec)
spec.loader.exec_module(stage)

class ScaffoldTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.target = self.root / "project"
        self.answers = self.root / "input.json"
        self.answers.write_text(json.dumps({k: "confirmed fictional "+k for k in
                                            ("goal","scope","constraints","acceptance","authorization")}))
    def run_cli(self,*args):
        return subprocess.run([sys.executable,str(ROOT/"scaffold.py"),*map(str,args)],
                              capture_output=True,text=True)
    def test_plan_is_read_only(self):
        self.assertEqual(self.run_cli("plan",self.target).returncode,0)
        self.assertFalse(self.target.exists())
    def test_interactive_questions_and_apply(self):
        answers=["Warehouse staff find stock","Read only; no allocation","Authorization enforced",
                 "Correct items; forbidden items absent","Fictional local data only"]
        result=subprocess.run([sys.executable,str(ROOT/"scaffold.py"),"init",str(self.target),"--apply"],
                              input="\n".join(answers)+"\n",capture_output=True,text=True)
        self.assertEqual(result.returncode,0,result.stderr)
        self.assertIn("Who needs",result.stdout)
        self.assertIn("Warehouse staff find stock",(self.target/"docs/spec.md").read_text())
        self.assertIn("Pending",(self.target/"docs/CHECKLIST.md").read_text())
    def test_personal_conflict_before_init(self):
        import os
        path = self.root / "skills/delivery-update/SKILL.md"
        path.parent.mkdir(parents=True)
        path.write_text("personal")
        result = subprocess.run([sys.executable, str(ROOT/"scaffold.py"), "init", str(self.target),
                                 "--answers", str(self.answers), "--apply"],
                                env=dict(os.environ, CODEX_HOME=str(self.root)), capture_output=True,text=True)
        self.assertIn("冲突", result.stderr)
        self.assertFalse(self.target.exists())

    def test_init_dry_run(self):
        self.assertEqual(self.run_cli("init",self.target,"--answers",self.answers).returncode,0)
        self.assertFalse(self.target.exists())
    def test_init_and_no_overwrite(self):
        self.assertEqual(self.run_cli("init",self.target,"--answers",self.answers,"--apply").returncode,0)
        p=self.target/"docs/spec.md"
        original=p.read_bytes()
        self.assertIn(b"confirmed fictional goal",original)
        self.assertNotEqual(self.run_cli("init",self.target,"--answers",self.answers,"--apply").returncode,0)
        self.assertEqual(p.read_bytes(),original)
    def test_core_skills_are_installed_and_linked(self):
        result=self.run_cli("init",self.target,"--answers",self.answers,"--apply")
        self.assertEqual(result.returncode,0,result.stderr)
        generated=[p for p in self.target.rglob("*") if p.is_file()]
        self.assertEqual(len(generated),13)
        self.assertIn("!/.delivery/project.json", (self.target / ".gitignore").read_text())
        for name in ("goal-driven-development","goal-aligned-design","codebase-design"):
            installed=self.target/".agents/skills"/name/"SKILL.md"
            self.assertEqual(installed.read_bytes(),(ROOT/"skills"/name/"SKILL.md").read_bytes())
            self.assertIn(name,(self.target/"AGENTS.md").read_text())
        for name in ("delivery-check", "delivery-update", "delivery-new"):
            installed = self.target/".agents/skills"/name/"SKILL.md"
            self.assertEqual(installed.read_bytes(),(ROOT/"delivery/skills"/name/"SKILL.md").read_bytes())
        for doc in generated:
            if doc.suffix==".md":
                for link in re.findall(r"\]\(([^)]+)\)",doc.read_text()):
                    if "://" not in link:
                        self.assertTrue((doc.parent/link).is_file(),f"Broken link in {doc}: {link}")
        self.assertFalse((self.target/".agents/skills/debug-agent-reallink").exists())
        self.assertEqual(json.loads((self.target/".delivery/project.json").read_text())["checklist"], "docs/CHECKLIST.md")
        self.assertFalse((self.target/".agents/skills/session-handoff").exists())
    def test_existing_nonempty_refused(self):
        self.target.mkdir()
        (self.target/"existing.py").write_text("unchanged")
        self.assertNotEqual(self.run_cli("init",self.target,"--answers",self.answers,"--apply").returncode,0)
        self.assertEqual(list(self.target.iterdir()),[self.target/"existing.py"])
    def test_invalid_answers(self):
        self.answers.write_text("{}")
        self.assertNotEqual(self.run_cli("init",self.target,"--answers",self.answers,"--apply").returncode,0)
        self.assertFalse(self.target.exists())
    def test_symlink_refused(self):
        self.target.symlink_to(self.root/"elsewhere")
        self.assertNotEqual(self.run_cli("init",self.target,"--answers",self.answers,"--apply").returncode,0)
    def test_inventory_existing(self):
        p=self.target/"docs/requirements/Spec-41.md"
        p.parent.mkdir(parents=True)
        p.write_text("current")
        result=self.run_cli("plan",self.target)
        self.assertIn("docs/requirements/Spec-41.md",result.stdout)
        self.assertEqual(p.read_text(),"current")

class HookInstallerTests(unittest.TestCase):
    def test_bound_command_and_nested_scope(self):
        with tempfile.TemporaryDirectory() as temp:
            root=Path(temp)/"checkout with space"
            root.mkdir()
            subprocess.run(["git","init","-q",str(root)],check=True)
            result=subprocess.run([sys.executable,str(ROOT/"install_hooks.py"),str(root),"--apply"],
                                  capture_output=True,text=True)
            self.assertEqual(result.returncode,0,result.stderr)
            command=json.loads((root/".codex/hooks.json").read_text())["hooks"]["Stop"][0]["hooks"][0]["command"]
            nested=root/"nested"
            nested.mkdir()
            subprocess.run(["git","init","-q",str(nested)],check=True)
            session=str(uuid.uuid4())
            self.addCleanup(stage.state_path(root,session).unlink,missing_ok=True)
            stage.manual("begin",root,session)
            def invoke(cwd):
                event=json.dumps(dict(hook_event_name="Stop",session_id=session,cwd=str(cwd)))
                return subprocess.run(command,shell=True,cwd=cwd,input=event,capture_output=True,text=True)
            self.assertEqual(invoke(nested).stdout,"")
            good=invoke(root)
            self.assertEqual(good.returncode,0,good.stderr)
            self.assertEqual(json.loads(good.stdout)["decision"],"block")
            self.assertEqual(invoke(root).stdout,"")
            retry=subprocess.run([sys.executable,str(ROOT/"install_hooks.py"),str(root),"--apply"],capture_output=True)
            self.assertNotEqual(retry.returncode,0)

class HookTests(unittest.TestCase):
    def setUp(self):
        self.t=tempfile.TemporaryDirectory()
        self.addCleanup(self.t.cleanup)
        self.root=Path(self.t.name)
        self.session=str(uuid.uuid4())
        self.other=str(uuid.uuid4())
        for session in (self.session,self.other):
            self.addCleanup(stage.state_path(self.root,session).unlink,missing_ok=True)
    def event(self,kind="Stop",session=None,**kwargs):
        return stage.handle(dict(hook_event_name=kind,session_id=session or self.session,
                                 cwd=str(self.root),**kwargs),self.root)
    def test_silent_unmarked(self):
        self.assertEqual(self.event(),{})
        self.assertEqual(self.event("SessionStart",source="resume"),{})
    def test_stage_one_continuation_and_repeated_begin(self):
        stage.manual("begin",self.root,self.session)
        reminder=self.event()
        self.assertEqual(reminder["decision"],"block")
        self.assertIn("Archive only if due under the agreed project policy",reminder["reason"])
        stage.manual("begin",self.root,self.session)
        self.assertEqual(self.event(),{})
        stage.manual("seal",self.root,self.session)
        self.assertEqual(self.event(),{})
        stage.manual("begin",self.root,self.session)
        self.assertEqual(self.event()["decision"],"block")
    def test_resume_and_other_session(self):
        stage.manual("begin",self.root,self.session)
        self.assertIn("hookSpecificOutput",self.event("SessionStart",source="compact"))
        self.assertEqual(self.event("SessionStart",source="startup"),{})
        self.assertEqual(self.event(session=self.other),{})
        self.assertEqual(self.event(permission_mode="plan"),{})
        self.assertEqual(self.event(stop_hook_active=True),{})
    def test_scope(self):
        stage.manual("begin",self.root,self.session)
        self.assertEqual(stage.handle(dict(hook_event_name="Stop",session_id=self.session,cwd="/"),self.root),{})
if __name__=="__main__":
    unittest.main()
