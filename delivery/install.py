"""Install one framework from a local release. Never replace a foreign entry."""
from contextlib import ExitStack
import fcntl
import hashlib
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
        from maintenance import skill_templates, update_topics
        marker = b"PACKAGED_SKILLS = None"
        if raw.count(marker) != 1:
            raise ValueError("Skill 打包标记异常")
        raw = raw.replace(marker, b"PACKAGED_SKILLS = " + repr(skill_templates()).encode())
        topics = update_topics()
        if not topics or raw.count(b"PACKAGED_TOPICS = None")!=1:
            raise ValueError("更新操作说明缺失")
        raw = raw.replace(b"PACKAGED_TOPICS = None", b"PACKAGED_TOPICS = "+repr(topics).encode())
    return raw


def prepare(owner, args):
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
    return state, current, target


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
        local = HOME / "sync-upgrade.json"
        if local.is_symlink():
            raise ValueError("同步配置不能是链接")
        config = json.loads(local.read_text()) if local.exists() else None
        if local.exists() and (not isinstance(config, dict) or not config.get("agentBundle")):
            raise ValueError("同步配置缺少 agentBundle")
        entries = {HOME / "flow.py": (SOURCE / "router.py").read_bytes(),
                   HOME / "GUIDE.md": GUIDE, BIN: LAUNCH}
        if config and not BIN.is_symlink() and BIN.is_file() and hashlib.sha256(BIN.read_bytes()).hexdigest() == config.get("launcherSha256"):
            entries[BIN] = BIN.read_bytes()
        router = HOME / "flow.py"
        migrate = (args == ["install", "--upgrade"] and not router.is_symlink() and router.is_file()
                   and hashlib.sha256(router.read_bytes()).hexdigest() ==
                   "decb4f279fd575e3796d6425fe91d0d07e0134cdf7a532f594856ebbf72d9ed7")
        for path, data in entries.items():
            if path == router and migrate:
                continue
            if path.is_symlink() or (path.exists() and path.read_bytes() != data):
                raise ValueError(f"保留已有入口 {path}，请使用独立 XDG_DATA_HOME 和 XDG_BIN_HOME")
        if BIN.exists() and not os.access(BIN, os.X_OK):
            raise ValueError("已有 delivery 命令不可执行，请核对权限")
        if migrate:
            original = router.read_bytes()
            def write_router(content):
                with tempfile.NamedTemporaryFile(dir=HOME, delete=False) as tmp:
                    tmp.write(content)
                os.replace(tmp.name, router)
            write_router(entries[router])
            def undo_router(exc, *_):
                if exc is not None:
                    write_router(original)
            stack.push(undo_router)
        if config and args == ["install", "--upgrade"] and owner == "delivery":
            from sync_upgrade import upgrade
            return upgrade(config, prepare, BIN)
        state, current, target = prepare(owner, args)
        if config and owner == "agent" and args == ["install", "--upgrade"]:
            if target != json.loads((HOME / "delivery/active.json").read_text())["current"]:
                raise ValueError("本机已启用同步升级，请从 Delivery Foundry 执行 install --upgrade")
        for path, data in entries.items():
            if not path.exists():
                path.parent.mkdir(parents=True, exist_ok=True)
                with path.open("xb") as out:
                    out.write(data)
                if path == BIN:
                    path.chmod(0o755)
        if target != current:
            with tempfile.NamedTemporaryFile(dir=state.parent, mode="w", delete=False) as tmp:
                json.dump(dict(current=target, previous=current), tmp)
            os.replace(tmp.name, state)
        return dict(target, framework=owner)


if __name__ == "__main__":
    try:
        print(json.dumps(manage(sys.argv[1], sys.argv[2:])))
    except (ValueError, KeyError, TypeError, OSError) as exc:
        sys.exit(str(exc))
