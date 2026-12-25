"""Exercise the documented entry with a clean install and no sibling repositories."""
import json
import os
from pathlib import Path
import re
import shlex
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]


class ProjectEntry(unittest.TestCase):
    def test_install_scaffold_bind_and_isolate(self):
        with tempfile.TemporaryDirectory() as tmp:
            home = Path(tmp) / "demo user"
            env = dict(os.environ, HOME=str(home), XDG_DATA_HOME=str(home / "data"),
                       XDG_BIN_HOME=str(home / "bin"), PATH=str(home / "bin") + os.pathsep + os.environ["PATH"])
            def run(*cmd, cwd=ROOT, data=None, ok=True):
                result = subprocess.run(cmd, cwd=cwd, env=env, input=data, text=True, capture_output=True)
                self.assertEqual(result.returncode == 0, ok, result.stderr)
                return result.stdout

            run(sys.executable, "delivery/flow.py", "install")
            pages = []
            for name in ("inventory", "warehouse"):
                project = home / name
                args = (sys.executable, "scaffold.py", "init", project, "--answers", "examples/inventory.json")
                run(*args)
                self.assertFalse(project.exists())
                run(*args, "--apply")
                run("git", "init", "-q", cwd=project)
                config = (project / ".delivery/project.json").read_text()
                self.assertEqual(json.loads(config)["framework"], "Delivery Foundry")
                rules = (project / "AGENTS.md").read_text()
                self.assertIn("delivery status", rules)
                self.assertNotIn("delivery check --brief", rules)
                run("delivery", "bind", cwd=project, data=config)
                self.assertEqual((project / "AGENTS.md").read_text(), rules)
                self.assertEqual(run("delivery", "guide", cwd=project).rstrip(),
                                 (ROOT / "delivery/GUIDE.md").read_text().rstrip())
                status = json.loads(run("delivery", "status", cwd=project))
                self.assertEqual((status["project"], status["main"]), (name, "AC-001"))
                self.assertFalse(status["localState"])
                self.assertFalse(any(x.get("ready") for x in status["focus"]))
                request = json.dumps({"stamp": status["stamp"], "note": "核实未完成项"})
                entry = Path(json.loads(run("delivery", "handoff", cwd=project, data=request))["entry"])
                receive = shlex.split(entry.read_text().split("```bash\n")[1].splitlines()[0])
                self.assertEqual(Path(receive[1]), home / "data/codex-delivery/flow.py")
                self.assertTrue(json.loads(run(*receive, cwd=project))["same"])
                page = Path(json.loads(run("delivery", "dashboard", "--no-open", cwd=project)))
                self.assertEqual(page, project / ".delivery/dashboard/index.html")
                pages.append(page)
                self.assertEqual(json.loads(run("delivery", "verify", ".", "--out", page, cwd=project)), "matched")
                files = run("git", "ls-files", "-co", "--exclude-standard", "--", ".delivery", cwd=project)
                self.assertEqual(files.splitlines(), [".delivery/project.json"])
            before = pages[0].read_bytes()
            run("delivery", "publish", ".", "--out", pages[0], cwd=project, ok=False)
            self.assertEqual(before, pages[0].read_bytes())

    def test_documentation_links(self):
        for path in [ROOT / name for name in ("README.md", "ENTRY.md", "AGENTS.md")] + list((ROOT / "docs").glob("*.md")):
            for link in re.findall(r"\]\(([^)]+)\)", path.read_text()):
                target = link.partition("#")[0]
                if target and "://" not in target:
                    self.assertTrue((path.parent / target).is_file(), (path.name, target))
