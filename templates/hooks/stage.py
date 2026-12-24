#!/usr/bin/env python3
"""Optional project hook: explicit stage marker, no workspace inspection."""
import hashlib
import json
import os
from pathlib import Path
import sys
import subprocess
import tempfile

ROOT = Path(__file__).resolve().parents[2]
NOTICE = ("This session registered an unfinished stage. Review the current Checklist, "
          "evidence and remaining work under AGENTS.md. Archive only if due under the "
          "agreed project policy, not because of this reminder; then run "
          "python3 .codex/hooks/stage.py seal. No business pass or external permission is implied.")

def state_path(root, session):
    base = Path(tempfile.gettempdir()) / f"delivery-foundry-stage-{os.getuid()}"
    base.mkdir(mode=0o700, exist_ok=True)
    if base.is_symlink() or base.stat().st_uid != os.getuid() or base.stat().st_mode & 0o077:
        raise ValueError("Unsafe stage state directory")
    key = hashlib.sha256(json.dumps([str(root.resolve()), session]).encode()).hexdigest()
    return base / (key + ".json")

def load(path):
    if path.is_symlink():
        raise ValueError("Unsafe state path")
    return json.loads(path.read_text()) if path.exists() else {}

def store(path, value):
    with tempfile.NamedTemporaryFile("w", dir=path.parent, delete=False) as f:
        json.dump(value, f)
    Path(f.name).replace(path)

def valid_git_scope(cwd, root):
    try:
        result = subprocess.run(["git", "--no-optional-locks", "-C", str(cwd),
                                 "rev-parse", "--show-toplevel"], capture_output=True,
                                text=True, timeout=2, check=False)
        return result.returncode == 0 and Path(result.stdout.strip()).resolve() == root.resolve()
    except (OSError, subprocess.SubprocessError):
        return False

def handle(event, root=ROOT):
    if not isinstance(event, dict) or event.get("permission_mode") == "plan":
        return {}
    session = event.get("session_id")
    cwd = event.get("cwd")
    if not isinstance(session, str) or not session or not isinstance(cwd, str):
        return {}
    if not Path(cwd).resolve().is_relative_to(root.resolve()):
        return {}
    kind = event.get("hook_event_name")
    if kind not in {"SessionStart", "Stop"}:
        return {}
    path = state_path(root, session)
    state = load(path)
    if not state.get("pending"):
        return {}
    if kind == "SessionStart":
        if event.get("source") in {"resume", "compact"}:
            return {"hookSpecificOutput": {"hookEventName": "SessionStart", "additionalContext": NOTICE}}
        return {}
    if state.get("reminded") or event.get("stop_hook_active"):
        return {}
    store(path, {"pending": True, "reminded": True})
    return {"decision": "block", "reason": NOTICE}

def manual(action, root=ROOT, session=None):
    if session is None:
        a, b = os.getenv("CODEX_THREAD_ID"), os.getenv("CODEX_SESSION_ID")
        if a and b and a != b:
            raise ValueError("Ambiguous session identity; use the main conversation")
        session = a or b
    if not session:
        raise ValueError("No session identity; close stages manually")
    path = state_path(root, session)
    if action == "begin":
        if not load(path).get("pending"):
            store(path, {"pending": True, "reminded": False})
    elif action == "seal":
        store(path, {"pending": False})
    else:
        raise ValueError("Unknown action")

if __name__ == "__main__":
    try:
        action = sys.argv[1]
        if action == "hook":
            event = json.load(sys.stdin)
            cwd = event.get("cwd") if isinstance(event, dict) else None
            result = handle(event) if isinstance(cwd, str) and valid_git_scope(cwd, ROOT) and valid_git_scope(Path.cwd(), ROOT) else {}
            if result:
                print(json.dumps(result))
        else:
            manual(action)
    except (OSError, ValueError, TypeError, IndexError):
        if len(sys.argv) > 1 and sys.argv[1] == "hook":
            print(json.dumps({"systemMessage": "Stage state unavailable; use manual closure."}))
        else:
            sys.exit("Stage marker unavailable; use manual closure.")
