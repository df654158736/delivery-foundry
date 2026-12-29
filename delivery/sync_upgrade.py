"""Opt-in paired upgrade, called under the existing installation lock."""
from contextlib import ExitStack
import hashlib
import json
import os
from pathlib import Path
import subprocess
import tempfile
from zipfile import ZipFile

import flow
import maintenance
from release import build
from router import FILES, digest


def replace(path, data):
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as tmp:
        tmp.write(data)
    try:
        os.chmod(tmp.name, path.stat().st_mode & 0o777)
        os.replace(tmp.name, path)
    finally:
        Path(tmp.name).unlink(missing_ok=True)


def skill_changes(root):
    record = root / ".agents/delivery-skills.json"
    if not record.exists():
        return {}
    status = maintenance.project_skills(flow, root)
    prior = record.read_bytes()
    hashes = json.loads(prior)
    changes = {}
    for name, text in maintenance.skill_templates().items():
        if status[name]["status"] != "upgrade":
            continue
        path = root / ".agents/skills" / name / "SKILL.md"
        old = path.read_bytes()
        if flow.digest(old) != hashes[name]:
            raise ValueError("Skill 已被修改，请重新核对")
        changes[path] = (old, text.encode())
        hashes[name] = flow.digest(text.encode())
    if changes:
        changes[record] = (prior, (json.dumps(hashes, indent=2) + "\n").encode())
    return changes


def version_number(record):
    return tuple(map(int, record["version"].split(".")))


def upgrade(config, prepare, cli):
    bundle = Path(config["agentBundle"])
    projects = config["projects"]
    if not bundle.is_absolute() or bundle.resolve() != bundle or set(projects) != {"delivery", "agent"}:
        raise ValueError("请核对离线包目录和两个验证项目")
    archive, lock = bundle / "core.zip", bundle / "core.lock.json"
    if any(p.is_symlink() or not p.is_file() for p in (archive, lock)):
        raise ValueError("请核对原离线包和版本锁")
    originals = {p: p.read_bytes() for p in (archive, lock)}
    pin = json.loads(originals[lock])
    if hashlib.sha256(originals[archive]).hexdigest() != pin["sha256"]:
        raise ValueError("原离线包摘要不符，已保留")
    changes = {}
    for root in projects.values():
        if not Path(root).is_absolute():
            raise ValueError("验证项目必须使用绝对路径")
        changes.update(skill_changes(Path(root)))
    with tempfile.TemporaryDirectory() as tmp:
        stage = Path(tmp)
        build(stage)
        new = json.loads((stage / lock.name).read_text())
        if any(pin[k] != new[k] for k in ("source", "protocol")):
            raise ValueError("原离线包来源或协议不符")
        if version_number(pin) > version_number(new):
            raise ValueError("同步升级不能降级现有离线包")
        if pin["version"] == new["version"] and pin != new:
            raise ValueError("同版本离线包内容不同，请递增版本")
        with ZipFile(stage / archive.name) as z:
            for name in FILES:
                (stage / name).write_bytes(z.read(name))
        target = dict(version=new["version"], digest=digest(stage))
        for path in (archive, lock):
            changes[path] = (originals[path], (stage / path.name).read_bytes())
    for owner in ("agent", "delivery"):
        state, current, candidate = prepare(owner, ["install", "--upgrade"])
        if not current or candidate != target:
            raise ValueError("同步升级需要两个已安装框架，且候选核心必须与离线包一致")
        if version_number(current) > version_number(target):
            raise ValueError("同步升级不能降级现有运行时")
        if current != target:
            changes[state] = (state.read_bytes(), json.dumps(dict(current=target, previous=current)).encode())
    # Preserve both prior pointers and the exact old bundle on a failed activation.
    with ExitStack() as undo:
        for path, (old, data) in changes.items():
            if path.is_symlink() or path.read_bytes() != old:
                raise ValueError(f"升级期间文件已变更，已停止 {path}")
            if old != data:
                replace(path, data)
                undo.callback(replace, path, old)
        for owner, root in projects.items():
            try:
                proc = subprocess.run([cli, "--version"], cwd=root, capture_output=True, timeout=15)
            except subprocess.TimeoutExpired as exc:
                raise ValueError(f"{owner} 项目入口超时，恢复原版本") from exc
            if proc.returncode or json.loads(proc.stdout) != dict(target, framework=owner):
                raise ValueError(f"{owner} 项目入口版本或摘要不符，恢复原版本")
        undo.pop_all()
    return dict(target, framework="delivery", synchronized=["agent", "delivery"],
                skillsUpdated=sum(path.name == "SKILL.md" for path in changes))
