"""Install one framework from a local release. Never replace a foreign entry."""
from contextlib import ExitStack
import fcntl
import json
import os
from pathlib import Path
import sys
import tempfile

from router import FILES, OWNERS, digest, verified, version_dir

SOURCE = Path(__file__).resolve().parent
HOME = Path(os.getenv("XDG_DATA_HOME") or Path.home() / ".local/share") / "codex-delivery"
BIN = Path(os.getenv("XDG_BIN_HOME") or Path.home() / ".local/bin") / "delivery"
LAUNCH = b'#!/bin/sh\nexec python3 -B "${XDG_DATA_HOME:-$HOME/.local/share}/codex-delivery/flow.py" "$@"\n'
GUIDE = "在项目根运行 delivery guide 阅读当前框架指南，delivery --version 核对版本。\n".encode()


def packaged(name):
    raw = (SOURCE / name).read_bytes()
    if name == "maintenance.py" and (SOURCE / "skills").exists():
        from maintenance import skill_templates
        marker = b"PACKAGED_SKILLS = None"
        if raw.count(marker) != 1:
            raise ValueError("Skill 打包标记异常")
        raw = raw.replace(marker, b"PACKAGED_SKILLS = " + repr(skill_templates()).encode())
    return raw


def manage(owner, args):
    if owner not in OWNERS.values() or args not in (["install"], ["install", "--upgrade"], ["rollback"]):
        raise ValueError("用法 install [--upgrade] 或 rollback")
    if HOME.is_symlink():
        raise ValueError("安装目录不能是链接")
    HOME.mkdir(mode=0o700, parents=True, exist_ok=True)
    with ExitStack() as stack:
        # Lock the directory itself so a refused legacy install leaves no files.
        fd = os.open(HOME, os.O_DIRECTORY | os.O_NOFOLLOW)
        stack.callback(os.close, fd)
        fcntl.flock(fd, fcntl.LOCK_EX)
        entries = {HOME / "flow.py": (SOURCE / "router.py").read_bytes(),
                   HOME / "GUIDE.md": GUIDE, BIN: LAUNCH}
        for path, data in entries.items():
            if path.is_symlink() or (path.exists() and path.read_bytes() != data):
                raise ValueError(f"保留已有入口 {path}，请使用独立 XDG_DATA_HOME 和 XDG_BIN_HOME")
        if BIN.exists() and not os.access(BIN, os.X_OK):
            raise ValueError("已有 delivery 命令不可执行，请核对权限")
        slot = HOME / owner
        if slot.is_symlink():
            raise ValueError("安装目录不能是链接")
        state = slot / "active.json"
        if state.is_symlink():
            raise ValueError("版本记录不能是链接")
        old = json.loads(state.read_text()) if state.exists() else {}
        current = old.get("current")
        if args == ["rollback"]:
            target = old.get("previous")
            if not target:
                raise ValueError("没有可回退版本")
            verified(slot, target)
        else:
            if current:
                verified(slot, current)
            version = (SOURCE / "VERSION").read_text().strip()
            folder = version_dir(slot, version)
            slot.mkdir(mode=0o700, exist_ok=True)
            with tempfile.TemporaryDirectory(dir=slot) as tmp:
                for name in FILES:
                    (Path(tmp) / name).write_bytes(packaged(name))
                target = dict(version=version, digest=digest(Path(tmp)))
                if current and current != target and "--upgrade" not in args:
                    raise ValueError("切换版本需要 install --upgrade")
                if not folder.exists():
                    Path(tmp).rename(folder)
            verified(slot, target)
        for path, data in entries.items():
            if not path.exists():
                path.parent.mkdir(parents=True, exist_ok=True)
                with path.open("xb") as out:
                    out.write(data)
                if path == BIN:
                    path.chmod(0o755)
        if target != current:
            with tempfile.NamedTemporaryFile(dir=slot, mode="w", delete=False) as tmp:
                json.dump(dict(current=target, previous=current), tmp)
            os.replace(tmp.name, state)
        return dict(target, framework=owner)


if __name__ == "__main__":
    try:
        print(json.dumps(manage(sys.argv[1], sys.argv[2:])))
    except (ValueError, KeyError, TypeError, OSError) as exc:
        sys.exit(str(exc))
