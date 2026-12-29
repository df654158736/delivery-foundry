"""Stable local entry, protocol 1. No framework imports before selection."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import sys

OWNERS = {"Agent Foundry": "agent", "Delivery Foundry": "delivery"}
FILES = ("VERSION", "flow.py", "maintenance.py", "board.html", "GUIDE.md")


def digest(folder):
    result = hashlib.sha256()
    for name in FILES:
        path = folder / name
        if path.is_symlink():
            raise ValueError("运行文件不能是链接")
        result.update(hashlib.sha256(path.read_bytes()).digest())
    return result.hexdigest()


def version_dir(slot, version):
    if not re.fullmatch(r"(0|[1-9][0-9]*)(\.(0|[1-9][0-9]*)){2}", version):
        raise ValueError("版本号无效")
    path = slot / version
    if slot.is_symlink() or path.is_symlink():
        raise ValueError("安装目录不能是链接")
    return path


def verified(slot, record):
    folder = version_dir(slot, record["version"])
    if digest(folder) != record["digest"] or (folder / "VERSION").read_text().strip() != record["version"]:
        raise ValueError("运行文件校验失败")
    return folder


def main(args):
    parser = argparse.ArgumentParser(add_help=False, allow_abbrev=False)
    parser.add_argument("--framework", choices=OWNERS.values())
    parser.add_argument("--root", type=Path, default=Path.cwd())
    parser.add_argument("--out")
    parser.add_argument("--id")
    parser.add_argument("--refresh", action="store_true")
    parser.add_argument("--no-open", action="store_true")
    parser.add_argument("--version", action="store_true")
    parser.add_argument("command", nargs="?")
    parser.add_argument("values", nargs="*")
    opts, _ = parser.parse_known_args(args)  # Runtime owns version-specific options.
    root = opts.root.resolve()
    if opts.command in ("publish", "verify"):
        if len(opts.values) != 1:
            raise ValueError("请选择一个项目")
        root = Path(opts.values[0]).resolve()
    common = subprocess.run(["git", "-C", str(root), "rev-parse", "--path-format=absolute",
                             "--git-common-dir"], capture_output=True, text=True)
    if not common.returncode and Path(common.stdout.strip()).name == ".git":
        root = Path(common.stdout.strip()).resolve().parent
    config = root / ".delivery/project.json"
    # Older projects and shared checkouts keep the original routing contract.
    if not config.exists():
        config = root / ".delivery/project.local.json"
    owner = opts.framework
    if config.exists():
        selected = OWNERS.get(json.loads(config.read_text())["framework"])
        if not selected:
            raise ValueError("未知框架，请沿用原安装。由项目负责人核实归属并授权后，"
                             "再备份并迁移绑定到 Agent Foundry 或 Delivery Foundry")
        if owner and owner != selected:
            raise ValueError("项目框架不匹配")
        owner = selected
    if not owner:
        raise ValueError("请在项目根运行，首次绑定可指定 --framework agent 或 delivery")
    slot = Path(__file__).resolve().parent / owner
    if (slot / "active.json").is_symlink() or not (slot / "active.json").is_file():
        raise ValueError(f"尚未安装 {owner} 的交付工具")
    active = json.loads((slot / "active.json").read_text())["current"]
    folder = verified(slot, active)
    if opts.version:
        print(json.dumps(dict(active, framework=owner)))
    elif opts.command == "guide":
        print((folder / "GUIDE.md").read_text())
    elif opts.command in ("install", "rollback"):
        raise ValueError("请通过对应框架发行包管理版本")
    else:
        os.execv(sys.executable, [sys.executable, "-IB", str(folder / "flow.py"),
                                  "--framework", owner, *args])


if __name__ == "__main__":
    try:
        main(sys.argv[1:])
    except (ValueError, KeyError, TypeError, OSError) as exc:
        sys.exit(f"交付入口不可用，请核对绑定与安装。{exc}")
