#!/usr/bin/env python3
"""Generate an optional hook configuration bound to one local Git checkout."""
import argparse
import json
from pathlib import Path
import shlex
import subprocess
import sys
from scaffold import safe_target

HERE = Path(__file__).resolve().parent

def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("root", type=Path)
    p.add_argument("--apply", action="store_true")
    args = p.parse_args()
    try:
        root = args.root.resolve(strict=True)
        current = subprocess.check_output(["git", "--no-optional-locks", "-C", str(root),
                                          "rev-parse", "--show-toplevel"], text=True,
                                          stderr=subprocess.DEVNULL, timeout=2).strip()
        if root != Path(current).resolve():
            raise ValueError("Select the Git checkout root, not a subdirectory")
        script = safe_target(root, ".codex/hooks/stage.py")
        config = safe_target(root, ".codex/hooks.json")
        # The trusted command names exactly one script, never chooses another via cwd.
        command = shlex.join(["python3", str(script), "hook"])
        entry = {"type": "command", "command": command, "timeout": 5}
        contents = {"hooks": {
            "SessionStart": [{"matcher": "resume|compact", "hooks": [entry]}],
            "Stop": [{"hooks": [entry]}]}}
        if not args.apply:
            print(json.dumps(contents, indent=2))
            return
        for path, data in [(script, (HERE/"templates/hooks/stage.py").read_text()),
                           (config, json.dumps(contents, indent=2)+"\n")]:
            path.parent.mkdir(parents=True, exist_ok=True)
            with path.open("x", encoding="utf-8") as out:
                out.write(data)
        print("Review the generated local config and follow the official trust flow; no trust was granted.")
    except (ValueError, OSError, subprocess.SubprocessError) as exc:
        p.error(str(exc))
if __name__ == "__main__":
    main()
