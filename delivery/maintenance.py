"""Explicit, reviewable document operations. No discovery of business decisions."""

import datetime
from concurrent.futures import ThreadPoolExecutor
from copy import deepcopy
from contextvars import ContextVar
import difflib
import hashlib
import json
import os
import re
from pathlib import Path
from urllib.parse import quote, unquote

TARGET = "docs/CHECKLIST.md"
LINK = re.compile(r"(\]\()([^)#\s]+)([^)]*\))")


SKILL_NAMES = ("delivery-check", "delivery-update", "delivery-new")
PACKAGED_SKILLS = None
PACKAGED_TOPICS = None


def update_topics():
    if PACKAGED_TOPICS is not None:
        return PACKAGED_TOPICS
    folder = Path(__file__).parent/"skills"/"delivery-update"/"references"
    return {"update/"+path.stem:path.read_text() for path in sorted(folder.glob("*.md"))}


def skill_templates():
    if PACKAGED_SKILLS is not None:
        return PACKAGED_SKILLS
    return {name: (Path(__file__).parent / "skills" / name / "SKILL.md").read_text()
            for name in SKILL_NAMES}


def declared_skill_name(path):
    with path.open(errors="replace") as stream:
        if stream.readline(8192).strip() != "---":
            return None
        lines = []
        for line in stream:
            if line.rstrip() == "---":
                break
            lines.append(line)
        else:
            return None
    # Read only the top-level name scalar, never construct arbitrary YAML objects.
    import textwrap
    lines = textwrap.dedent("".join(lines)).splitlines()
    for i, line in enumerate(lines):
        field = re.match(r"""^(['"]?)name\1[ \t]*:[ \t]*(.*)$""", line)
        if not field:
            continue
        value = field[2].strip()
        if re.fullmatch(r"[|>][1-9+\-]{0,2}(?:\s+#.*)?", value) or not value:
            parts = []
            for child in lines[i+1:]:
                if child.strip() and not child[0].isspace():
                    break
                if child.strip():
                    parts.append(child.strip())
            return (" " if value.startswith(">") else "\n").join(parts).strip()
        if value.startswith('"'):
            return json.JSONDecoder().raw_decode(value)[0].strip()
        if value.startswith("'"):
            return re.split(r"'(?:\s+#.*)?$", value[1:])[0].replace("''", "'").strip()
        if value.startswith(("*", "&", "!")):
            raise ValueError(f"无法核对 Skill 名称引用 {path.parent.name}")
        return re.split(r"\s+#", value)[0].strip()
    if "\n".join(lines).lstrip().startswith("{"):
        return json.loads("\n".join(lines)).get("name")
    raise ValueError(f"无法核对 Skill 顶层名称 {path.parent.name}")


def skill_conflicts(root):
    folder = root / ".agents/skills"
    conflicts = set()
    user_scopes = {Path.home()/".agents/skills",
                   Path(os.getenv("CODEX_HOME") or Path.home()/".codex")/"skills"}
    for personal in user_scopes:
        for name in SKILL_NAMES:
            if (personal/name/"SKILL.md").is_file():
                conflicts.add("用户级 " + name)
    for scope in (folder, *user_scopes):
        seen = set()
        for directory, dirs, files in os.walk(scope, followlinks=True):
            path = Path(directory) / "SKILL.md"
            stat = path.parent.stat()
            key = (stat.st_dev, stat.st_ino)
            if key in seen:
                dirs.clear()
                continue
            seen.add(key)
            if "SKILL.md" not in files or not path.is_file():
                continue
            name = declared_skill_name(path)
            if name in SKILL_NAMES and path != folder / name / "SKILL.md":
                conflicts.add(str(path.relative_to(root)) if scope == folder else "用户级 " + name)
    return sorted(conflicts)


def project_skills(f, root, action="status"):
    """Manage only project copies whose last installed digest is still intact."""
    import difflib
    base = root / ".agents"
    folder = base / "skills"
    record = base / "delivery-skills.json"
    for path in (base, folder, record):
        f.require(path.resolve() == path and not path.is_symlink(), "Skill 路径不可为链接")
    prior = f.read(record) if record.exists() else {}
    f.require(isinstance(prior, dict) and not set(prior) - set(SKILL_NAMES)
              and all(isinstance(v,str) and re.fullmatch("[0-9a-f]{64}",v) for v in prior.values()),
              "Skill 摘要记录异常，未覆盖")
    templates = skill_templates()
    statuses, writes, conflicts = {}, {}, []
    updated = dict(prior)
    conflicts.extend(skill_conflicts(root))
    for name in SKILL_NAMES:
        path = folder / name / "SKILL.md"
        f.require(path.resolve() == path and not path.parent.is_symlink() and not path.is_symlink(),
                  "Skill 路径不可为链接 " + name)
        wanted = templates[name]
        f.require(wanted.startswith("---\nname: " + name + "\ndescription: "), "发行 Skill 名称不匹配")
        digest = f.digest(wanted.encode())
        if (name not in prior and path.parent.exists()) or (path.exists() and not path.is_file()):
            conflicts.append(name)
            continue
        original = path.read_bytes() if path.exists() else None
        if original is None:
            status = "deleted" if name in prior else "install"
        elif f.digest(original) == digest:
            status = "current"
        elif f.digest(original) == prior.get(name):
            status = "upgrade"
        else:
            status = "modified"
        statuses[name] = {"status": status}
        if action == "diff" and status in ("modified", "upgrade", "deleted"):
            statuses[name]["diff"] = list(difflib.unified_diff(
                (original or b"").decode(errors="replace").splitlines(), wanted.splitlines(),
                fromfile=name + "/project", tofile=name + "/framework", lineterm=""))
        if status in ("install", "current", "upgrade"):
            updated[name] = digest
        if status in ("install", "upgrade"):
            writes[path] = (original, wanted)
    f.require(not conflicts, "同名 Skill 冲突，未覆盖 " + ", ".join(conflicts))
    if action == "sync":
        done = []
        try:
            for path, (old, text) in writes.items():
                path.parent.mkdir(parents=True, exist_ok=True)
                f.require(path.resolve() == path, "Skill 路径变化")
                if old is None:
                    with path.open("x") as out:
                        done.append(path)
                        out.write(text)
                else:
                    f.require(path.read_bytes() == old, "Skill 已被修改，请重新核对")
                    f.atomic(path, text)
                    done.append(path)
            if updated != prior:
                f.save(record, updated)
        except Exception:
            for path in reversed(done):
                old, text = writes[path]
                if path.is_file() and path.read_bytes() == text.encode():
                    if old is None:
                        path.unlink()
                        if not any(path.parent.iterdir()):
                            path.parent.rmdir()
                    else:
                        f.atomic(path, old.decode())
            raise
    return statuses


def active_files(root):
    ignored = {
        "archive",
        "archives",
        "归档",
        ".git",
        ".delivery",
        "node_modules",
        ".venv",
        "vendor",
        "__pycache__",
    }

    def failed(exc):
        raise exc

    for folder, dirs, files in os.walk(root, onerror=failed):
        dirs[:] = [n for n in dirs if n not in ignored]
        for name in files:
            path = Path(folder) / name
            if not path.is_symlink() and path.is_file():
                yield path


def documents(root, checklist=None):
    for path in active_files(root):
        rel = path.relative_to(root)
        if (
            str(rel) == checklist
            or path.suffix.lower() in {".md", ".mdx", ".rst", ".txt"}
            or (path.suffix == ".toml" and rel.parts[0] in {".codex", ".agents"})
        ):
            yield path


def referenced(root, original, fragment, content, changes=None):
    """Check active guidance and script references. Never edit consumers."""
    changes = changes or {}
    name = original.name + ("#" if fragment else "")
    if fragment:
        remaining = changes[original] if original in changes else original.read_text()
        anchors = {
            re.sub(r"[^\w -]", "", heading.strip().lower()).replace(" ", "-")
            for heading in re.findall(r"(?m)^#{1,6} +(.+)$", remaining)
        }
        anchors.update(re.findall(r"""(?:id|name)=["']([^"']+)["']""", remaining))
        pattern = re.compile(re.escape(name) + r"""([^\s)'"><]*)""")
    for path in active_files(root):
        if path == original or (path in changes and changes[path] is None):
            continue
        if (
            path.suffix.lower()
            not in {
                ".md",
                ".mdx",
                ".rst",
                ".txt",
                ".toml",
                ".py",
                ".js",
                ".mjs",
                ".cjs",
                ".ts",
                ".sh",
                ".bash",
                ".yaml",
                ".yml",
                ".json",
                ".go",
                ".java",
                ".rs",
            }
            and path.name != "Makefile"
        ):
            continue
        data = changes[path].encode() if path in changes else path.read_bytes()
        if content and content.strip() in data:
            return True
        if name.encode() in data and (
            not fragment
            or any(
                unquote(anchor) not in anchors
                for anchor in pattern.findall(data.decode(errors="replace"))
            )
        ):
            return True
    return False


def has_basis(f, root, basis, keepers):
    if (
        not isinstance(basis, dict)
        or not basis.get("file")
        or not basis.get("quote", "").strip()
    ):
        return False
    path = f.local(root, basis["file"])
    keepers.add(path)
    data = path.read_bytes()
    return (
        f.digest(data) == basis.get("sha") and data.count(basis["quote"].encode()) == 1
    )


def findings(f, docs, root):
    groups = {}
    broken = []
    for path, body in docs.items():
        if body.strip():
            groups.setdefault(f.digest(body.encode()), []).append(
                str(path.relative_to(root))
            )
        for link in LINK.finditer(body):
            name = link[2]
            if (
                ":" not in name
                and not name.startswith("/")
                and not (path.parent / name).exists()
            ):
                broken.append(
                    f.public(
                        f"{path.relative_to(root)}:{body.count(chr(10), 0, link.start()) + 1}"
                    )
                )
    return {
        "duplicateCandidates": [sorted(v) for v in groups.values() if len(v) > 1],
        "unresolvedLinks": sorted(set(broken)),
    }


def rewrite(text, src, dest, old, new):
    def replace(m):
        link = m[2]
        if ":" in link or link.startswith("/"):
            return m[0]
        target = Path(os.path.normpath(src.parent / link))
        if target == old:
            target = new
        elif src == dest:
            return m[0]
        return m[1] + os.path.relpath(target, dest.parent) + m[3]

    return LINK.sub(replace, text)


def migration(f, root, c, docs):
    old = f.local(root, c["checklist"])
    new = f.local(root, TARGET)
    if old == new:
        f.require(new.is_file() and TARGET in docs[root / "AGENTS.md"], "切换不完整")
        return {}
    f.require(not new.exists(), "目标已存在，不覆盖")
    body = old.read_text()
    moved = rewrite(body, old, new, old, new)
    f.require(body and rewrite(moved, new, old, new, old) == body, "不能无损重定位原文")
    changes = {new: moved}
    for path, text in docs.items():
        if path == old or (
            path != root / "AGENTS.md"
            and path.relative_to(root).parts[0] not in {"docs", ".codex"}
        ):
            continue
        after = rewrite(text, path, path, old, new)
        if path.suffix == ".toml":
            after = after.replace(c["checklist"], TARGET)
        if path == root / "AGENTS.md" and TARGET not in after:
            after += "\n唯一活动清单 [CHECKLIST](docs/CHECKLIST.md)\n"
        if after != text:
            changes[path] = after
    changes[f.config_path(root)] = (
        json.dumps(dict(c, checklist=TARGET), ensure_ascii=False, indent=2) + "\n"
    )
    return changes


def plan_health(f, root, c, docs, ops):
    changes = {}
    history = {}
    protected = {
        root / "AGENTS.md",
        root / c["checklist"],
        *(root / n for n in f.source_files(c)),
    }
    keepers = set()
    for op in ops:
        path = f.local(root, op["file"])
        f.require(
            path in docs
            and path not in changes
            and op.get("reason")
            and (
                path == root / "AGENTS.md" or path.relative_to(root).parts[0] == "docs"
            ),
            "只处理唯一明确的研发文档",
        )
        before = docs[path]
        f.require(f.digest(before.encode()) == op["sha"], "文档已变化")
        action = op["action"]
        if action == "correct":
            f.require(
                op["old"]
                and before.count(op["old"]) == 1
                and op["new"].strip()
                and (
                    path not in protected
                    or (
                        before.strip() != op["old"].strip()
                        and "\n" not in op["old"]
                        and "\n" not in op["new"]
                        and f.TAG not in op["old"]
                        and f.TAG not in op["new"]
                        and has_basis(f, root, op.get("basis"), keepers)
                    )
                ),
                "修订范围不唯一",
            )
            changes[path] = before.replace(op["old"], op["new"])
            if path in protected:
                f.require(
                    f.tracked(changes[path]) == f.tracked(before)
                    and all(
                        link[2] in changes[path]
                        for link in LINK.finditer(before)
                        if link[2] == c["checklist"]
                    ),
                    "不得破坏活动任务或主入口",
                )
            continue
        f.require(
            op.get("closed") is True
            and path.suffix == ".md"
            and path != root / c["checklist"],
            "只处理明确已结说明",
        )
        if action == "duplicate":
            keep = f.local(root, op["keep"])
            f.require(
                keep != path
                and keep in docs
                and docs[keep] == before
                and path not in protected,
                "无法证明有相同保留件",
            )
            keepers.add(keep)
            changes[path] = None
        elif action == "archive":
            f.require(path not in protected, "不能移出活动条款")
            part = op.get("fragment")
            if part is not None:
                f.require(
                    part.strip()
                    and before.count(part) == 1
                    and before.replace(part, "").strip(),
                    "片段不唯一或无剩余正文",
                )
                changes[path] = before.replace(part, "")
            else:
                f.require(path not in protected, "不能移出活动入口")
                changes[path] = None
            history[path] = part or before
        else:
            raise ValueError("未知处理动作")
    f.require(not keepers.intersection(changes), "保留件也在变更范围")
    active = {p: t for p, t in {**docs, **changes}.items() if t is not None}
    for path, new in changes.items():
        if new is None or path in history:
            f.require(
                not referenced(
                    root, path, new is not None, history.get(path, "").encode(), changes
                ),
                "仍有活动引用或历史正文",
            )
        if new is None:
            f.require(
                not any(path.name in t for t in [*active.values(), f.encode(c)]),
                "仍有活动引用",
            )
        if path in history:
            f.require(
                not any(history[path].strip() in t for t in active.values()),
                "历史正文仍在活动资料",
            )
    return changes, history


def archive_root(f, root):
    return f.private_dir(root, "archives")


def archive(f, root, history):
    if not history:
        return []
    folder = archive_root(f, root) / datetime.date.today().isoformat()
    f.require(folder == folder.resolve(), "归档目录不可使用链接")
    folder.mkdir(parents=True, exist_ok=True, mode=0o700)
    number = max((int(p.name) for p in folder.iterdir() if p.name.isdecimal()), default=0)
    dest = folder / f"{number + 1:03d}"
    dest.mkdir(mode=0o700)
    receipts = []
    for path, body in history.items():
        rel = str(path.relative_to(root))
        target = dest / rel
        f.atomic(target, body)
        f.require(target.read_bytes() == body.encode(), "外部副本不一致")
        receipts.append(
            {
                "file": rel,
                "location": str(target),
                "sha": f.digest(body.encode()),
                "fragment": body != path.read_text(),
                "checked": f.now(),
            }
        )
    return receipts


def run(f, root, cmd, d):
    f.require(
        root == Path.cwd().resolve() == f.authority(root)
        and f.git(root, "rev-parse", "--show-toplevel") == str(root)
        and d.get("target") == f.data_key(root)
        and d.get("repo") == root.name,
        "目标仓、当前目录或权威工作树不符，请回正确入口",
    )
    c = f.read(f.config_path(root))
    f.require(
        c["project"] == d["project"]
        and c["checklist"] == d["checklist"]
        and f.local(root, c["checklist"]).is_file()
        and f.local(root, "AGENTS.md").is_file()
        and all(f.local(root, n).is_file() for n in f.source_files(c)),
        "绑定或来源不明",
    )
    docs = {p: p.read_text() for p in documents(root, c["checklist"])}
    routes = [root / "AGENTS.md", root / "docs/README.md"]
    bound = root / c["checklist"]
    targets = {
        (path.parent / m[2]).resolve()
        for path in routes
        for m in LINK.finditer(docs.get(path, ""))
        if Path(m[2]).name in {bound.name, "CHECKLIST.md"}
    }
    if not targets and ("`" + c["checklist"] + "`") in docs[root / "AGENTS.md"]:
        targets.add(bound)
    f.require(targets == {bound}, "现行入口与绑定冲突")
    s = f.scan(root)
    f.require(d["stamp"] == s["stamp"], "现场已变化，请重新核对")
    history = {}
    if cmd == "migrate":
        changes = migration(f, root, c, docs)
        if changes:
            for src, body in changes.items():
                if src.suffix != ".md":
                    continue
                origin = bound if src == root / TARGET else src
                old_links = list(LINK.finditer(docs[origin]))
                links = list(LINK.finditer(body))
                for a, b in zip(old_links, links, strict=False):
                    if ":" in a[2]:
                        continue
                    old = (origin.parent / a[2]).resolve()
                    new = (src.parent / b[2]).resolve()
                    f.require(
                        (old == bound and new == root / TARGET) or old == new,
                        "新增断链或错向",
                    )
                f.require(len(links) >= len(old_links), "迁移丢失链接")
    else:
        changes, history = plan_health(f, root, c, docs, d.get("operations", []))
    changes = {p: v for p, v in changes.items() if not p.exists() or p.read_text() != v}
    result = {
        "files": [str(p.relative_to(root)) for p in changes],
        "alerts": s["alerts"],
        "findings": findings(f, docs, root) if cmd == "health" else {},
        "applied": False,
    }
    if not changes or d.get("apply") is not True:
        return result
    f.require(d.get("decision") and d["action"] == cmd, "缺本次明确处理依据")
    original = {p: p.read_text() if p.exists() else None for p in changes}
    written = []
    with f.lock(f.shared(root)):
        f.require(
            f.scan(root)["stamp"] == s["stamp"]
            and docs == {p: p.read_text() for p in documents(root, c["checklist"])},
            "并发修改",
        )
        if cmd == "health":
            f.require(
                plan_health(f, root, c, docs, d.get("operations", []))
                == (changes, history),
                "依据或引用已变更",
            )
        receipts = archive(f, root, history)
        try:
            for path, after in changes.items():
                f.require(
                    (path.read_text() if path.exists() else None) == original[path],
                    "并发修改，已停止",
                )
                if after is None:
                    path.unlink()
                else:
                    f.atomic(path, after)
                written.append(path)
            for path, after in changes.items():
                f.require(
                    (path.read_text() if path.exists() else None) == after,
                    "移除或写入未核实",
                )
            if cmd == "migrate":
                f.require(
                    f.scan(root)["checklist"] == TARGET
                    and (root / c["checklist"]).read_text()
                    == docs[root / c["checklist"]],
                    "原件或绑定变化",
                )
            else:
                f.require(
                    f.scan(root)["checklist"] == c["checklist"], "自查不能切换清单"
                )
            if receipts:
                for r in receipts:
                    r.update(
                        reason=d["decision"],
                        removed=True,
                        checkedDocs=True,
                        target=f.project_key(root),
                        remaining=f.digest((root / r["file"]).read_bytes())
                        if r["fragment"]
                        else None,
                    )
                batch = Path(receipts[0]["location"]).parents[
                    len(Path(receipts[0]["file"]).parts) - 1
                ]
                f.save(batch / "receipt.json", [
                    dict(r, location=str(Path(r["location"]).relative_to(root)))
                    for r in receipts
                ])
                index_archives(f, root)
            return dict(result, applied=True, receipts=receipts)
        except Exception:
            for path in reversed(written):
                if (path.read_text() if path.exists() else None) == changes[path]:
                    if original[path] is None:
                        path.unlink()
                    else:
                        f.atomic(path, original[path])
            raise


def receipt_path(f, root, name):
    # A prior in-repo archive may itself have been moved outside the workspace.
    # Permit that location for receipt checks only, never for active input.
    path = Path(name)
    if path.parent == Path("docs/archive") and path.suffix == ".md":
        folder = root / path.parent
        f.require(folder.resolve() == folder, "归档目录不能是链接")
        return f.local(folder, path.name)
    return f.local(root, name)


def index_archives(f, root):
    """Derived navigation only. Verification always uses the original receipts."""
    base = archive_root(f, root)
    paths = [str(p.relative_to(base)) for p in sorted(base.glob("*/*/receipt.json"))
             if p.resolve() == p and p.is_file()]
    f.save(f.local(base, "index.json"), {"receipts": paths})


def review_archives(f, root):
    """Read receipt metadata only. Hash copies in place; never include archive text."""
    base = archive_root(f, root)
    if not base.is_dir() or base.resolve() != base:
        return []
    rows = []
    for receipt in sorted(base.glob("*/*/receipt.json")):
        if receipt.resolve() != receipt:
            continue
        try:
            records = f.read(receipt)
            for r in records:
                if r.get("target") != f.project_key(root):
                    continue
                original = receipt_path(f, root, r["file"])
                target = receipt_path(f, receipt.parent, r["file"])
                ok = target.is_file() and f.digest(target.read_bytes()) == r["sha"]
                removed = (
                    (
                        original.is_file()
                        and f.digest(original.read_bytes()) == r.get("remaining")
                    )
                    if r["fragment"]
                    else not original.exists()
                )
                ok = ok and removed and r["removed"] and r["checkedDocs"]
                if ok:
                    ok = not referenced(
                        root, original, r["fragment"], target.read_bytes()
                    )
                    if ok and r["fragment"]:
                        ok = target.read_bytes().strip() not in original.read_bytes()
                rows.append(
                    {
                        "file": f.public(r["file"]),
                        "location": f.public(
                            str(target.relative_to(root))
                        ),
                        "checked": f.public(r["checked"]),
                        "fragment": r["fragment"],
                        "status": "已归档" if ok else "待核",
                        "check": "外部内容、移除范围及活动文档已核"
                        if ok
                        else "副本、原位置或活动引用有变化",
                    }
                )
        except (OSError, KeyError, ValueError, TypeError, AttributeError):
            rows.append(
                {
                    "file": "回执待核",
                    "location": f.public(str(receipt)),
                    "checked": f.now()[:10],
                    "status": "待核",
                    "check": "缺件或回执不可读",
                }
            )
    return rows


# Personal requirement reader. Only explicitly registered proof files are opened.
REQUIREMENT_STATES = {'待确认','待开发','进行中','阻塞','暂停','待发布','待复验','待验收','已完成','已归档','已撤回'}


# The checklist is still the logical document. Large generated fields and the
# append-only narrative share its edit journal, revision and recovery boundary.
_LEGACY_RECORD = "实机验收：详见本机记录 "
_RECORD = "资料校验："
_FIELDS = {"交付模板", "实测沿革", "实测补证", "实机验收", "外部核对", "分项结果",
           "实测环境分组", "被测版本", "实测暂缓", "调研依据", "开发阶段",
           "交付取舍", "开发完成依据", "验收反馈", "验收回执", "管理记录"}
_HISTORY = "历史原件由 Delivery 保存，按需用 delivery update 需求编号 --history 追溯。\n"


def organized(docs):
    marker = docs / "state/layout.json"
    if not marker.exists() and not marker.is_symlink():
        return False
    if marker.resolve()!=marker or marker.read_bytes()!=b'{"layout":"active"}\n':
        raise ValueError("需求目录格式异常")
    return True


def requirement_dir(docs, rid):
    if not re.fullmatch(r"R[0-9]+",rid):
        raise ValueError("无效需求编号")
    active, archived = docs/"requirements"/rid, docs/"history"/rid
    if organized(docs) and (archived.exists() or archived.is_symlink()):
        if active.exists() or active.is_symlink() or archived.resolve()!=archived:
            raise ValueError("需求目录冲突或路径异常 "+rid)
        return archived
    return active


def check_path(docs, rid):
    folder = requirement_dir(docs,rid)
    if folder.parent.name=="requirements" and organized(docs):
        folder = docs/"state"/rid
    return folder/"CHECKLIST.md"


def relocate(f, docs, rid, destination, inode, check_inode):
    """Move the original pair, including recovery between the two renames."""
    folder = requirement_dir(docs,rid)
    target = docs/destination/rid
    f.require(organized(docs) and destination in ("history","requirements") and
              folder.resolve()==folder and folder.stat().st_ino==inode and
              target.resolve()==target and (target==folder or not target.exists()),"迁移目录已变更")
    inside = folder/"CHECKLIST.md"
    outside = docs/"state"/rid/"CHECKLIST.md"
    f.require(inside.resolve()==inside and outside.resolve()==outside and
              inside.exists()!=outside.exists() and
              (inside if inside.exists() else outside).stat().st_ino==check_inode,"迁移清单冲突")
    if destination=="history" and outside.exists():
        outside.rename(inside)
    if destination=="requirements" and inside.exists():
        outside.parent.mkdir(mode=0o700,exist_ok=True)
        inside.rename(outside)
    if folder!=target:
        folder.rename(target)


def record_path(check):
    return check.parents[2] / "state" / (check.parent.name + ".trials-history.generated.json")


_INLINE = '{"inline":true}\n'


def record_entry(check):
    rid = check.parent.name
    return (f"按项查依据：delivery update {rid} --item N　追溯：delivery update {rid} --history\n"
            f"程序维护：../../state/{record_path(check).name}\n")


def pack_check(check, body, changes, *, explicit=False):
    header, rest = body.split("## 验收项\n", 1)
    scope, history = rest.split("## 证据与决定\n", 1)
    plain, fields = [], []
    for i, line in enumerate(header.splitlines(keepends=True)):
        if line.partition("：")[0] in _FIELDS:
            fields.append([i, line])
        else:
            plain.append(line)
    path = record_path(check)
    visible, proofs = [], []
    for i,line in enumerate(scope.splitlines(keepends=True)):
        if line.startswith("  - [") and EVIDENCE in line:
            title, suffix = line.split(EVIDENCE, 1)
            proofs.append([i, suffix])
            line = title + "\n"
        visible.append(line)
    if not explicit and not path.exists() and len(history)+sum(len(line) for _,line in fields+proofs) < 16384:
        return
    if path.exists() and path.read_bytes()==_INLINE.encode():
        if not explicit:
            return
    elif path.exists():
        current = check.read_text(encoding="utf-8") if check.exists() else ""
        if not any("\n"+tag in current for tag in (_RECORD, _LEGACY_RECORD)):
            raise ValueError("已有独立记录，请先核对清单引用")
    scope = "".join(visible)
    record = dict(id=check.parent.name, fields=fields, history=history)
    if proofs:
        record.update(stepProofs=proofs, scopeDigest=hashlib.sha256(scope.encode()).hexdigest())
    data = json.dumps(record,
                      ensure_ascii=False, indent=2)+"\n"
    digest = hashlib.sha256(data.encode()).hexdigest()
    changes[path] = data
    changes[check] = ("".join(plain)+_RECORD+digest+"\n## 验收项\n"+scope+
                      "## 证据与决定\n"+record_entry(check))


def unpack_check(check, text):
    head, sep, rest = text.partition("## 验收项\n")
    plain, marker, key = head.rpartition("\n"+_RECORD)
    if not marker:
        plain, marker, key = head.rpartition("\n"+_LEGACY_RECORD)
    path = record_path(check)
    if not marker and (not path.exists() and not path.is_symlink() or path.resolve()==path and path.read_bytes()==_INLINE.encode()):
        return text
    if (not marker or not sep or not re.fullmatch("[0-9a-f]{64}\n",key)
            or path.resolve()!=path or not path.is_file()):
        raise ValueError("请核对本机记录与清单引用 "+check.parent.name)
    raw = path.read_bytes()
    if hashlib.sha256(raw).hexdigest()!=key.strip():
        raise ValueError("本机记录摘要不匹配 "+check.parent.name)
    record = json.loads(raw)
    scope, _, notice = rest.partition("## 证据与决定\n")
    expected = _HISTORY if marker.endswith(_LEGACY_RECORD) else record_entry(check)
    if record["id"]!=check.parent.name or notice!=expected:
        raise ValueError("请核对本机记录归属和历史入口")
    if "stepProofs" in record:
        if record.get("scopeDigest") != hashlib.sha256(scope.encode()).hexdigest():
            raise ValueError("清单与开发依据不匹配，请核对原件，用 delivery update 按项更新")
        rows = scope.splitlines(keepends=True)
        for i,suffix in record["stepProofs"]:
            if not 0 <= i < len(rows) or not rows[i].startswith("  - [") or EVIDENCE in rows[i]:
                raise ValueError("请核对开发依据的归属")
            rows[i] = rows[i].removesuffix("\n") + EVIDENCE + suffix
        scope = "".join(rows)
    lines = (plain+"\n").splitlines(keepends=True)
    for i,line in record["fields"]:
        lines.insert(i,line)
    return "".join(lines)+sep+scope+"## 证据与决定\n"+record["history"]


def personal_text(path):
    if path.resolve() != path or not path.is_file():
        raise ValueError("个人资料须为本地普通文件")
    text = path.read_text(encoding='utf-8')
    if path.name=="CHECKLIST.md" and path.parent.parent.name in ("requirements","state","history") and re.fullmatch("R[0-9]+",path.parent.name):
        return unpack_check(path,text)
    return text


def field(text, key):
    values = re.findall('^' + key + '：(.+)$', text, re.M)
    if len(values) != 1 or not values[0].strip():
        raise ValueError('字段缺失或重复 ' + key)
    return values[0].strip()


# Only the read-only view shares parsed documents. Writes and revision checks
# must always read the originals, including when another worktree is active.
_view_files = ContextVar("view_files", default=None)


def stored(docs, name):
    path = docs / "state" / name
    if path.is_symlink():
        raise ValueError("本机记录不可为链接")
    files = _view_files.get()
    if files is None:
        return json.loads(personal_text(path)) if path.exists() else {}
    if path not in files:
        files[path] = json.loads(personal_text(path)) if path.exists() else {}
    return files[path]


def separated(task):
    return bool(task.get("bin") or task["state"] in ("已归档", "已撤回"))


def stage_index(docs, changes, key, task, op):
    """Keep source locations stable. Remove inactive rows and footnotes together."""
    path = docs / "CHECKLIST.md"
    text = changes.get(path, personal_text(path))
    shelf = stored(docs, "shelved.json")
    lines = text.splitlines(keepends=True)
    if op == "create" and shelf:
        for group in shelf.values():
            for entry in group:
                if not entry[1].startswith("| R"):
                    entry[0] += 1
    elif separated(task) and key not in shelf:
        saved = []
        for i, line in enumerate(lines):
            if (line.startswith(f"| {key} |") or
                    re.match(rf"^\[[^]]+\]:\s*requirements/{key}/", line)):
                pos = i
                for n in sorted(n for group in shelf.values() for n, _ in group):
                    if n <= pos:
                        pos += 1
                saved.append([pos, line])
                lines[i] = ""
        if not saved:
            raise ValueError("找不到需求索引行")
        shelf[key] = saved
    elif not separated(task) and key in shelf:
        restore = shelf.pop(key)
        for pos, line in restore:
            missing = sum(n < pos for group in shelf.values() for n, _ in group)
            lines.insert(pos - missing, line)
    else:
        return
    changes[path] = "".join(lines)
    changes[docs / "state/shelved.json"] = json.dumps(shelf, ensure_ascii=False) + "\n"


def record_change(f, docs, changes, key, task, request, checkout=None):
    path = docs / "state/changes.json"
    data = stored(docs, path.name)
    version = data.get("version", 0) + 1
    event = {"version": version, "id": key, "op": request["op"]}
    if checkout is not None:
        event["tree"] = f.data_key(checkout)
    if request["op"] == "edit" and "spec" in request:
        event["op"] = "edit-spec"
    if type(request.get("index")) is int:
        event["item"] = request["index"] + 1
    if request["op"] == "toggle":
        event["checked"] = request["checked"]
    recent = data.get("recent", [])
    if separated(task):
        recent = [e for e in recent if e["id"] != key]
    changes[path] = f.encode({"version": version, "recent": (recent + [event])[-32:]}) + "\n"


def open_feedback(checks, notes):
    """Anchor to the exact standard, never the mutable display order or title."""
    standards=[row[1].partition(GOAL)[0] for row in checks]
    result=[]
    for key,note in notes.items():
        if standards.count(key)!=1 or checks[standards.index(key)][0]:
            raise ValueError("待整改的验收标准需唯一保留，整改后由负责人复核确认")
        result.append(dict(item=standards.index(key)+1,standard=key,**note))
    return result


TRADE_FIELDS = ("scope", "evidence", "cost", "risk", "remaining")
TRADE_STATES = ("进行中", "阻塞", "待复验", "待验收", "暂停")
TRADE_CHOICES = ("同意阶段性交付", "继续验证")


def trade_basis(spec, head, scope, runs):
    # The next action is mutable. The decision only covers the reviewed facts.
    facts = [line for line in head.splitlines() if line.strip()
             and not line.startswith(("交付取舍：", "下一步：", "实测补证：", "实测环境分组：", "被测版本：", "摘要待核："))]
    latest = {r["environment"]: [r["run"], r["status"]] for r in runs}
    data = json.dumps([spec, facts, scope, latest], ensure_ascii=False, sort_keys=True)
    return hashlib.sha256(data.encode()).hexdigest()


def trade_record(head, record):
    head = re.sub(r"^交付取舍：.*\n", "", head, flags=re.M)
    return head.rstrip()+"\n交付取舍："+json.dumps(record, ensure_ascii=False)+"\n\n"


def decision_context(task, items):
    """Keep the owner's decision independent of ordinary implementation progress."""
    def digest(data):
        return hashlib.sha256(json.dumps(data, ensure_ascii=False, sort_keys=True).encode()).hexdigest()
    standards = [text.partition(GOAL)[0] for _, text in task["checks"]]
    targets = [standards[i-1] if i <= len(standards) else None for i in items] if items else standards
    answers = [row for row in decision_answers(task["decisions"]) if row[2]]
    return {
        "范围": digest([targets, task["boundaries"], answers]),
        "风险": digest(task["owner"].get("risk")),
        "整改": digest(task.get("feedback", [])),
        "实测失败": digest(sorted(row for row in formal_trials(task) if row[1]=="失败")),
        "已通过": sorted(digest(row[0]) for row in formal_trials(task) if row[1]=="通过"),
    }


def project_trade(trade, task):
    current = decision_context(task, trade.get("items", []))
    changed = [k for k in current if k!="已通过" and current[k] != trade["context"].get(k)]
    if set(trade["context"].get("已通过",[])) - set(current["已通过"]):
        changed.append("已通过的实测")
    if changed:
        trade["review"] = "、".join(changed)+"有变化，先核对对原决定的影响，不能直接沿用或推定放行。"
    return trade


def consider_tradeoff(task, plan, trials, research, risk=None):
    """Only signal changed risks, newly blocked phases and regressions."""
    if task.get("signoff"):
        return False
    if risk and risk.strip()!=task["owner"].get("risk"):
        return True
    blocked = {p[0] for p in task["phases"] if p[1]=="阻塞"}
    conditions = task.get("conditions")
    passed = {r[0] for r in formal_trials(task) if trial_passed(r,conditions)}
    return (any(p[1]=="阻塞" and p[0] not in blocked for p in plan)
            or any(r[0] not in research and r[0] in passed and not trial_passed(r,conditions) for r in trials))


AGENT_REMAINING = ("按未证条件和原失败区分本地可补、现场依赖和待决定。"
                   "先做授权内高价值工作，复用断言、金标和取证能力，避免重复验证。")


def agent_notice(task):
    trade = task.get("tradeoff") or {}
    if trade.get("review") or (trade and not trade.get("scope")):
        return "原取舍依据有变，先核对影响，只提新增取舍。"
    if trade.get("status") in TRADE_CHOICES:
        return "按负责人已选范围继续，保留未验项，不重复询问。"
    if trade.get("status") == "待负责人决定":
        return "已有待决定建议，继续不受影响的工作，不重复提案、不推定同意。"
    return ("授权内能做的先继续。若需新授权、投入或暂缓，当轮请负责人决定，"
            "说明建议、继续与暂缓的代价、剩余风险及评审、验收、发布影响。已答复不重问。")


TRADE_ACTION = ("需新取舍时当轮用大白话举例，说清用户会看到什么、建议怎么选、代价和剩余风险，"
                "请负责人决定。已答复不重问，能做的先做")
TRIAL_ENTRY = ("先看 trialEvidence，同范围有效证据不重取，仅补引用用 trialRefs。"
               "新实测用 delivery trial，纯非页面可用 file，结束核对 delivery finish")
PENDING_PROOFS = ("已留图，待核对本轮结果","已留文件，待核对本轮结果")


def closeout(task, finish, *, agent=False):
    """Expose the current gate at handoff. Cost and authorization belong to the conversation."""
    if task["state"] not in TRADE_STATES or task.get("signoff"):
        return
    gaps=finish["gaps"]
    steps=[f"{i}.{j}" for i,group in enumerate(task["steps"],1)
           for j,(done,_,_) in enumerate(group,1) if not done]
    if not gaps and not steps and not (agent and any(p[1]=="阻塞" for p in task.get("phases",[]))):
        return
    def refs(numbers):
        return "、".join(numbers[:8])+("等" if len(numbers)>8 else "")
    facts=[]
    if steps:
        facts.append(f"开发子项未完成 {len(steps)} 项（{refs(steps)}）")
    if gaps:
        numbers=refs([str(g["number"]) for g in gaps])
        available=[str(i) for i in finish.get("reviewableItems",[]) if not task["checks"][i-1][0]]
        if available:
            facts.append("可先逐项验收 "+refs(available)+"，其余缺口仍阻塞整体签收")
        facts.append(f"正式实测未齐 {len(gaps)} 组（{numbers}），"+("不能整体签收" if finish.get("reviewableItems") else "不能正式业务验收"))
        if unlinked := finish.get("attention",{}).get("待关联"):
            facts.append("实测组 "+refs(list(map(str,unlinked)))+" 待关联，核对原判据和有效凭据，未厘清前不能整体签收")
        if conflicts := finish.get("attention",{}).get("分项待核"):
            facts.append("实测组 "+refs(list(map(str,conflicts)))+" 有通过回执但分项尚未核齐，先对照已有报告，无需重复取证")
        if mixed := finish.get("splitReview"):
            facts.append("主项 "+refs(list(map(str,mixed)))+" 核对独立结果，复用原报告或有效回执按 results 分列，缺数据、缺环境单列，需取舍时说明影响和建议")
        if finish.get("reuse"):
            facts.append("先按 reuse 核对已有凭据，能证明的用 trialScope.coverage 关联。只补缺口，需额外授权、成本或调整范围时说明影响并请负责人决定")
    stages=sum(p[1]!="已完成" for p in task.get("phases",[]))
    pending=len(task.get("review",{}).get("openDecisions",[]))
    if stages:
        facts.append(f"开发阶段未完成 {stages} 个")
    if pending:
        facts.append(f"待决 {pending} 项")
    facts.append(f"当前{task['state']}，评审按项目条件推进，提交、部署另核授权")
    trade=task.get("tradeoff",{})
    if trade.get("review") or (trade and not trade.get("scope")):
        action="原取舍依据有变，先核对影响，只提新增取舍"
    elif trade.get("status") in TRADE_CHOICES:
        action="按负责人已选范围执行，保留未验项，不重复询问"
    elif trade.get("status")=="待负责人决定":
        action="已有待决定建议，不重复提案，不推定同意"
    else:
        action=TRADE_ACTION
    if finish.get("trialConditions"):
        facts.append("有效暂缓范围不重问")
    if not agent or trade:
        facts.append("核对开发子项和回归失败，核对目标覆盖范围，说明能解除什么、剩余阻塞与风险、能推进到哪一步")
    if agent:
        return agent_notice(task) + AGENT_REMAINING + "。".join(facts) + "。保留未验项及补验条件，不代签收。"
    # A gap may have intact evidence of a failure or a partial result.
    covered={p["number"] for p in finish.get("proofs",[])}
    recorded=[str(g["number"]) for g in gaps if g["number"] in covered]
    pending_runs=[str(g["number"]) for g in gaps
                  if any(reason in PENDING_PROOFS for reason in g.get("reasons",[]))]
    actions=[action]
    if pending_runs:
        actions.append(f"实测 {refs(pending_runs)} 已取证，先核对本轮结果并登记")
    if recorded:
        actions.append(f"实测 {refs(recorded)} 已有证据，保留原结论，仅补缺口或复验受影响项")
    return "。".join([*actions,*facts])+"。"


def project_feedback(task,summary):
    if task.get("tradeoff"):
        trade = task["tradeoff"]
        summary["tradeoff"] = ({k:v for k,v in trade.items() if k not in ("context","basis")}
                               if isinstance(trade,dict) else trade)
    if task.get("signoff"):
        summary["signoff"]=task["signoff"]
    if task.get("feedback"):
        summary["feedback"]=task["feedback"]
        summary["feedbackGuide"]="先按验收原文核对整改意见和证据，按本轮授权修复并复验，保留失败，交负责人重新确认。"


def project_completion(task, summary, detail=False):
    if task.get("completionStale"):
        summary["completion"]="原完成依据与现行范围或阶段不符，待核对"
    elif task.get("completion"):
        summary["completion"]=task["completion"]
        if not task.get("owner",{}).get("implementation"):
            summary["completion"]+="，当前进展未登记，部署情况待核实"
    if detail and task.get("completionHistory"):
        summary["completionHistory"]=task["completionHistory"]


def unbound_trials(task, runs):
    """Only the latest matching run per formal trial, without reading image files."""
    if not runs or not task["trials"]:
        return []
    latest = {r["environment"]: r for r in runs}
    skip = past_trials(task)
    standards = [title.partition(GOAL)[0] for _, title in task["checks"]]
    return [i for i, row in enumerate(task["trials"], 1)
            if row[0] not in skip and (r := latest.get(row[0]))
            and (r.get("images") or r.get("file")) and "bound" not in r and r["trial"] == row
            and standards.count(r["standard"]) == 1]


def evidence_candidates(f, root, ids):
    """Optional checkout-local run index. Never read external file contents or infer results."""
    if not ids or not agent_sources(f, root):
        return {}
    config = f.HOME / "agent-evidence" / (f.data_key(root) + ".json")
    if not config.is_file():
        return {}
    pending = {}
    try:
        source = f.read(config)
        folder = Path(source["directory"])
        since = float(source["since"])
        if not folder.is_absolute() or folder.resolve() != folder or not 0 <= since < float("inf"):
            raise ValueError
        refs = {}
        with os.scandir(folder) as entries:
            for entry in entries:
                rid = entry.name.partition("-")[0]
                if (rid not in ids or not re.fullmatch(r"R[0-9]+-[\w.-]+", entry.name)
                        or not entry.is_dir(follow_symlinks=False)):
                    continue
                with os.scandir(entry.path) as files:
                    latest = max((item.stat(follow_symlinks=False).st_mtime_ns for item in files
                                  if item.is_file(follow_symlinks=False)), default=0)
                if not latest or latest < since * 1e9:
                    continue
                if rid not in refs:
                    path = check_path(root/".delivery",rid)
                    refs[rid] = (path.stat().st_mtime_ns, set(re.findall(r"[\w.-]+", personal_text(path))))
                updated, names = refs[rid]
                if latest > updated or entry.name not in names:
                    pending.setdefault(rid, []).append(entry.name)
    except (OSError, ValueError, TypeError, KeyError, RuntimeError):
        return {rid: ["本机证据目录未核实，请检查来源"] for rid in ids}
    return {rid: sorted(names) for rid, names in pending.items()}


AGENT_REVIEW = ("先核真实损失和合法反例，优先补信息，保留模型查证、纠错和自主表达。"
                "无明确收益不加限制，不降验收标准。复用关联需求同版证据，区分提案、实发和回执。"
                "核对最新授权、单批边界和暂缓项，历史记录不续权。")


def _turn_rows(f, root, ident=None, signals=None):
    docs = root / ".delivery"
    f.require(not (docs / "state/manage.pending.json").exists(), "保存中断，请先运行 delivery manage list")
    tasks = requirements(docs, active_only=True, selected=ident, light=signals is not None)
    active = {}
    runs = stored(docs,"trial-runs.json")
    candidates = evidence_candidates(f, root, tasks)
    screens = stored(docs,"screens.json") if ident else {}
    for rid, task in tasks.items():
        if ident and rid != ident:
            continue
        summary = {k: task[k] for k in ("title", "state", "next", "done")}
        summary.update(total=len(task["checks"]), specHash=f.digest(task["spec"].encode())[:16],
                       checkHash=f.digest(f.encode(task["checks"]).encode())[:16])
        if any(task["steps"]):
            summary["development"] = task["development"]
            summary["checkHash"] = f.digest(f.encode([task["checks"], task["steps"]]).encode())[:16]
        if task.get("completion") or task.get("completionStale"):
            basis=task["completionHistory"]["basis"] if task.get("completion") else None
            summary["checkHash"]=f.digest(f.encode([summary["checkHash"],basis]).encode())[:16]
            project_completion(task,summary,detail=bool(ident))
        if task.get("feedback"):
            summary["checkHash"]=f.digest(f.encode([summary["checkHash"],task["feedback"]]).encode())[:16]
        project_feedback(task,summary)
        if task.get("tradeoff"):
            summary["checkHash"]=f.digest(f.encode([summary["checkHash"],task["tradeoff"]]).encode())[:16]
            if not ident:
                summary["tradeoff"] = task["tradeoff"]["status"] + (" · 待核对影响" if task["tradeoff"].get("review") else "")
        if task.get("_results"):
            summary["checkHash"]=f.digest(f.encode([summary["checkHash"],task["_results"]]).encode())[:16]
        if task.get("trialCoverage"):
            summary["checkHash"]=f.digest(f.encode([summary["checkHash"],task["trialCoverage"]]).encode())[:16]
        if task.get("trialHistory"):
            summary["checkHash"]=f.digest(f.encode([summary["checkHash"],task["trialHistory"]]).encode())[:16]
        if task.get("summaryReview"):
            summary["summaryReview"] = task["summaryReview"]
        if task["orphanCards"]:
            summary["orphanCards"]=task["orphanCards"]
        if task["cards"]:
            summary["checkHash"]=f.digest(f.encode([summary["checkHash"],task["cards"]]).encode())[:16]
            if ident:
                summary["cards"]=task["cards"]
        if task.get("conditions"):
            summary["checkHash"]=f.digest(f.encode([summary["checkHash"],task["conditions"]]).encode())[:16]
        if task["trials"]:
            summary["checkHash"] = f.digest(f.encode([summary["checkHash"],task["trials"],[(x["run"],x["status"]) for x in runs.get(rid,[])]]).encode())[:16]
        if task["research"] or task["review"].get("decisionReview"):
            summary["checkHash"]=f.digest(f.encode([summary["checkHash"],task["research"],task["review"].get("decisionReview")]).encode())[:16]
        if task["phases"]:
            summary["checkHash"] = f.digest(f.encode([summary["checkHash"],task["phases"]]).encode())[:16]
        if task["trials"]:
            summary["trialEntry"]=TRIAL_ENTRY + ("。trialHistory 仅追溯，不重测、不重问。" if task.get("trialHistory") else "")
        if ident or (task["trials"] and (task["state"]=="待验收" or task.get("signoff"))):
            project_trials(f,docs,task,summary)
        if ident:
            if screens.get(rid):
                summary["businessScreens"] = [sum(x["standard"]==line.partition(GOAL)[0] and x.get("environment") not in past_trials(task) for x in screens[rid])
                                               for _,line in task["checks"]]
            if task["pendingNote"]:
                summary["pendingNote"]=task["pendingNote"]
            if task["dependencies"]:
                summary["dependencies"]=task["dependencies"]
            if task.get("trialRefs"):
                summary["trialRefs"]=task["trialRefs"]
            summary.update(trials=task["trials"], boundaries=task["boundaries"], phases=task["phases"])
        if task.get("owner"):
            observations = {k: v for k, v in task["owner"].items() if k in REPORT}
            if observations:
                summary["checkHash"] = f.digest(f.encode([summary["checkHash"], observations]).encode())[:16]
            if ident:
                summary["owner"] = task["owner"]
        if task["decisions"]:
            summary["pending"] = sum(not item["answer"] for item in task["decisions"])
        if ident:
            summary.update(checks=task["checks"], steps=task["steps"], spec=task["spec"],
                           review=task["review"])
        if rid in candidates:
            summary["未引用或更新的证据待核"] = candidates[rid]
            summary["checkHash"] = f.digest(f.encode([summary["checkHash"], candidates[rid]]).encode())[:16]
        if signals is not None:
            digest=lambda x:f.digest(f.encode(x).encode())[:16]
            signals[rid]=dict(
                unbound=unbound_trials(task, runs.get(rid, [])),
                scope=digest([task["boundaries"],decision_answers(task["decisions"]),[x[1] for x in task["checks"]]]),
                research=digest(task["research"]),
                suggestions=[digest([d["key"],d["suggestion"],d["impact"],d["options"]])
                             for d in task["decisions"] if not d["answer"]],
                pending=task["review"]["openDecisions"],
                reviewed=bool(task["review"].get("decisionReview")),
                stale=bool(task["review"].get("previousReview")))
        active[rid] = summary
    return active


def next_turn(f, root, ident=None):
    active = _turn_rows(f, root, ident)
    data = stored(root / ".delivery", "changes.json")
    result = {"version": data.get("version", 0), "active": active,
              "recent": [e for e in data.get("recent", []) if e["id"] in active][-12:]}
    result["fingerprint"] = f.digest(f.encode(result["active"]).encode())[:16]
    if ident and not result["active"]:
        result["instruction"] = "该项不在活动范围。停止沿用旧任务，不读取历史正文。"
    return clean_personal(f, result)


def turn_check(f, root, brief):
    """Called under the project lock. Only persist identifiers and content digests."""
    signals={}
    active = _turn_rows(f, root, signals=signals)
    if not brief:
        for rid,task in requirements(root/".delivery",active_only=True).items():
            if task["trials"]:
                active[rid]["trialEvidence"]=trial_status(f,root/".delivery",task)
    thread = os.environ.get("CODEX_THREAD_ID") or os.environ.get("CODEX_SESSION_ID")
    if not thread or not thread.strip():
        if brief:
            for rid, row in active.items():
                if signals[rid]["unbound"]:
                    row["unboundTrials"] = signals[rid]["unbound"]
        return {"mode": "no-session", "active": clean_personal(f, active)}

    folder = f.state(root) / "turns"
    path = folder / (f.digest(f.encode([f.project_key(root), f.data_key(root), thread]).encode()) + ".json")
    f.require(path.resolve() == path and not folder.is_symlink() and not path.is_symlink(),
              "会话指纹路径异常")
    current = {
        rid: {"spec": row["specHash"], "checks": row["checkHash"],
              "info": f.digest(f.encode([row[k] for k in ("title", "state", "next")]).encode())[:16]}
        for rid, row in active.items()
    }
    for rid,row in current.items():
        row["scope"]=signals[rid]["scope"]
        row["research"]=signals[rid]["research"]
        row["suggestions"]=signals[rid]["suggestions"]
    try:
        previous = f.read(path) if path.exists() else None
    except ValueError:
        previous = None
    # Seed new digest fields silently for existing sessions.
    migrated=False
    if isinstance(previous,dict):
        for rid in previous.keys() & current.keys():
            row=previous[rid]
            if isinstance(row,dict) and set(row)=={"spec","checks","info"}:
                row.update(scope=current[rid]["scope"],research=current[rid]["research"],
                           suggestions=current[rid]["suggestions"])
                migrated=True
    if (not isinstance(previous, dict)
            or any(not re.fullmatch("R[0-9]+", key) or not isinstance(row, dict)
                   or not isinstance(row.get("suggestions"),list) or set(row) != {"spec", "checks", "info","scope","research","suggestions"} for key, row in previous.items())):
        result = {"mode": "initial", "active": {k:{"title":v["title"],**({"feedback":v["feedback"]} if v.get("feedback") else {})} for k,v in active.items()} if brief else active}
    elif previous == current and list(previous) == list(current):
        if migrated:
            f.save(path,current)
        return "unchanged" if brief else {"mode": "unchanged", "active": clean_personal(f, active)}
    else:
        added = [key for key in current if key not in previous]
        exited = [key for key in previous if key not in current]
        updated = {key: [k for k in ("spec","checks","info") if row[k] != previous[key][k]]
                   for key, row in current.items() if key in previous and row != previous[key]}
        result = {"mode": "changes", "added": added, "exited": exited, "updated": updated}
        if list(previous) != list(current):
            result["order"] = list(current)
        if brief:
            result["changed"] = {}
            for rid in added+list(updated):
                row=active[rid]
                change={k:row[k] for k in ("title","state","next","done","total","pending") if k in row}
                result["changed"][rid]=change
                project_feedback(row,change)
                if rid in added:
                    continue
                detail=signals[rid]
                if detail["stale"] and "spec" in updated[rid]:
                    change["hint"]="Spec 已变，上次核对仅供参考，按影响核对"
                elif current[rid]["scope"]!=previous[rid]["scope"] and not detail["reviewed"]:
                    change["hint"]="范围、决定或主验收有变化，按影响核对"
                elif current[rid]["research"]!=previous[rid]["research"] and detail["pending"]:
                    prior=previous[rid]["suggestions"]
                    unchanged=[key for key,h in zip(detail["pending"],detail["suggestions"]) if h in prior]
                    if unchanged:
                        change["hint"]="调研依据有变化，按需复核未定建议 "+"、".join(unchanged)
        else:
            result["active"] = active
    if brief:
        # Reuse the per-session change detection. Never advance checks or auto-bind evidence.
        for rid, row in result.get("active", result.get("changed", {})).items():
            if "未引用或更新的证据待核" in active[rid]:
                row["未引用或更新的证据待核"] = active[rid]["未引用或更新的证据待核"]
            if active[rid].get("summaryReview"):
                row["summaryReview"] = active[rid]["summaryReview"]
            if active[rid].get("tradeoff"):
                row["tradeoff"] = active[rid]["tradeoff"]
            if signals[rid]["unbound"]:
                row["unboundTrials"] = signals[rid]["unbound"]
    output = clean_personal(f, result)
    f.save(path, current)
    return output


def clean_personal(f, data):
    """Retain complete user constraints in both the browser and turn reader."""
    files = _view_files.get()
    lines = files.setdefault("lines", {}) if files is not None else {}
    def redact(line):
        if line not in lines:
            lines[line] = f.public(line, limit=None)
        return lines[line]
    def clean(value):
        if isinstance(value, str):
            return '\n'.join(redact(line) for line in value.split('\n'))
        if isinstance(value, list):
            return [clean(v) for v in value]
        if isinstance(value, dict):
            return {k: clean(v) for k, v in value.items()}
        return value

    return clean(data)


EVIDENCE = " ｜依据："
GOAL = " ｜用户目标："
REPORT = {"outcome": "实测结果", "risk": "待核风险", "design": "方案设计",
          "implementation": "功能开发", "validation": "测试验证"}


LAYERS = ("核心业务", "技术验证", "专项场景")


def business_needs(spec, checks, phases):
    """Resolve authored links against current originals, independent of display order."""
    items, warnings, shared = [], [], []
    standards = [line.partition(GOAL)[0] for _, line in checks]
    names = [row[0] for row in phases]

    def links(text, sources, label):
        result = []
        for ref in text.split("｜"):
            ref = ref.strip()
            matches = [i for i, source in enumerate(sources) if ref and source.startswith(ref)]
            if len(matches) != 1:
                warnings.append(label + "未唯一匹配：" + (ref or "空引用"))
            elif matches[0] not in result:
                result.append(matches[0])
        return result

    if "### 业务需求 ·" not in spec:
        return None
    current = fence = None
    for line in spec.splitlines():
        if fence:
            if line.rstrip().startswith(fence):
                fence = None
            continue
        if line.startswith(("```", "~~~")):
            fence = line[:3]
            continue
        if line.startswith("#"):
            current = None
        if line.startswith("### 业务需求 ·"):
            title = line.partition("·")[2].strip()
            current = dict(title=title, checks=[], phases=[], examples=[])
            items.append(current)
            continue
        key, _, value = line.partition("：")
        value = value.strip()
        if key == "配套验收" and current is not None:
            shared.extend(links(value, standards, key))
        elif current is not None:
            if key in ("现状", "期望"):
                current["problem" if key == "现状" else "goal"] = value
            elif key == "关联验收":
                current["checks"].extend(links(value, standards, key))
            elif key in LAYERS:
                current.setdefault("layers", {})[key] = links(value, standards, key)
            elif key == "关联阶段":
                current["phases"].extend(links(value, names, key))
            elif key == "场景示例" and value:
                label, sep, result = value.partition("｜")
                current["examples"].append([label.strip() if sep else "", result.strip() if sep else value])
    if not items:
        return None
    covered = set(shared)
    for i, item in enumerate(items, 1):
        for key in ("checks", "phases"):
            item[key] = list(dict.fromkeys(item[key]))
        if not all(item.get(k) for k in ("title", "problem", "goal", "checks")):
            warnings.append(f"第 {i} 条业务需求请核对标题、现状、期望和关联验收")
        covered.update(item["checks"])
    missing = [i for i in range(len(checks)) if i not in covered]
    if missing:
        warnings.append("未关联验收项：" + "、".join(str(i+1) for i in missing))
    return dict(items=items, shared=sorted(set(shared)), missing=missing, warnings=warnings)


def owner_notes(head, contract):
    """Optional, authored observations. Never derive acceptance from these."""
    notes = {}
    for key, label in REPORT.items():
        if re.search("^" + label + "：", head, re.M):
            notes[key] = field(head, label)
    for key, label in (("problem", "使用场景"), ("goal", "交付目标")):
        match = re.search("^" + label + "：(.+)$", contract, re.M)
        if match:
            notes[key] = match[1].strip()
    return notes



def parse_checks(scope, rid):
    checks, groups = [], []
    for row in scope.splitlines():
        if not row.strip():
            continue
        match = re.fullmatch(r'(  )?- \[([ xX])\] (.+)', row)
        if not match:
            raise ValueError("无法识别清单层级 " + rid)
        done, text = match[2].lower() == "x", match[3]
        if not match[1]:
            if text.count(GOAL) > 1 or any(not part.strip() for part in text.split(GOAL)):
                raise ValueError("请保留完整验收标准和用户目标 " + rid)
            checks.append([done, text])
            groups.append([])
            continue
        title, _, proof = text.partition(EVIDENCE)
        if not groups or not title.strip() or (done and not proof.strip()):
            raise ValueError("子项须有主项，完成须有依据 " + rid)
        if any(s[1] == title for s in groups[-1]):
            raise ValueError("同一主项下开发子项重复 " + rid)
        groups[-1].append([done, title, proof])
    return checks, groups


def render_checks(checks, groups):
    lines = []
    for (done, title), children in zip(checks, groups, strict=True):
        lines.append(f"- [{'x' if done else ' '}] {title}")
        for flag, text, proof in children:
            lines.append(f"  - [{'x' if flag else ' '}] {text}" + (EVIDENCE + proof if proof else ""))
    return "\n" + "\n".join(lines) + "\n\n"


def patch_steps(scope, groups, changed, goals):
    """Only append or refresh display labels. Preserve standards and flags verbatim."""
    index = -1
    lines = []
    for line in scope.splitlines(keepends=True):
        if line.startswith("- ["):
            index += 1
            if index in goals:
                end = line[len(line.rstrip("\r\n")):]
                line = line.rstrip("\r\n").partition(GOAL)[0] + GOAL + goals[index] + end
            lines.append(line)
            if index in changed:
                for flag, text, proof in groups[index]:
                    lines.append(f"  - [{'x' if flag else ' '}] {text}" + (EVIDENCE + proof if proof else "") + "\n")
        elif index not in changed or not line.startswith("  - ["):
            lines.append(line)
    return "".join(lines)


BOUNDARIES = {"confirmed":"已确认范围", "excluded":"明确排除", "constraints":"项目约束"}


def boundaries(spec):
    return {k: field(spec, label) for k, label in BOUNDARIES.items()
            if re.search("^" + label + "：", spec, re.M)}


def trial_key(row, card):
    return hashlib.sha256(json.dumps([row,card],ensure_ascii=False).encode()).hexdigest()


def annotate_targets(f, head, runs, items, value):
    """A report locator describes a run, never grants it proof credit."""
    latest = {r["environment"]: r["run"] for r in runs}
    targets = json.loads(field(head, "被测版本")) if re.search("^被测版本：", head, re.M) else {}
    f.require(isinstance(items, list) and items, "请提供取证编号、被测版本和依据")
    for item in items:
        f.require(isinstance(item, list) and len(item)==3 and item[0] in latest.values(),
                  "请核对本需求本轮取证编号")
        target = [value(i, source=item) for i in (1,2)]
        f.require(targets.setdefault(item[0], target)==target, "已登记不同版本，请核对原始依据")
    line = "被测版本：" + json.dumps(targets, ensure_ascii=False)
    if re.search("^被测版本：", head, re.M):
        return re.sub("^被测版本：.*$", lambda _:line, head, flags=re.M)
    return head.rstrip()+"\n"+line+"\n\n"


def review_summary(head, task, request, trials, research):
    previous = {row[0]:row[1:] for row in task["trials"]}
    changed = any(name not in research and previous.get(name)!=details and
                  (details[0]!="未验证" or previous.get(name, ["未验证"])[0]!="未验证")
                  for name,*details in trials)
    keys = [k for k in ("validation","risk","outcome") if task["owner"].get(k)
            and k not in request and (changed or k in task.get("summaryReview", []))]
    if keys == task.get("summaryReview", []):
        return head
    head = re.sub(r"^摘要待核：.*\n", "", head, flags=re.M)
    return head.rstrip()+"\n摘要待核："+",".join(keys)+"\n\n" if keys else head


def append_trial_refs(f,head,request,task,value):
    # Locators never modify the attested row or grant evidence credit.
    refs=json.loads(field(head,"实测补证")) if re.search("^实测补证：",head,re.M) else {}
    additions=request["trialRefs"]
    f.require(isinstance(additions,list) and additions,"请提供实测序号和补充引用")
    for pair in additions:
        f.require(isinstance(pair,list) and len(pair)==2 and type(pair[0]) is int
                  and 1<=pair[0]<=len(task["trials"]),"实测补证序号从 1 开始")
        i=pair[0]-1
        row=task["trials"][i]
        ref=value(1,source=pair)
        f.require(row[1]!="未验证" and row in request.get("trials",task["trials"]) and "[实机 " not in ref,
                  "仅给原实测补充定位，新的结果和回执请按本轮登记")
        key=trial_key(row,task["cards"].get("trial"+str(i)))
        if ref not in refs.setdefault(key,[]):
            refs[key].append(ref)
    line="实测补证："+json.dumps(refs,ensure_ascii=False)
    if re.search("^实测补证：",head,re.M):
        return re.sub("^实测补证：.*$",lambda _:line,head,flags=re.M)
    return head.rstrip()+"\n"+line+"\n\n"


def result_basis(task, index, source):
    # Store identities rather than positions. Reordering a plan must never transfer credit.
    cards=task["cards"]
    return trial_key([task["checks"][index][1],cards.get("acceptance"+str(index)),
                      task["trials"][source]],cards.get("trial"+str(source)))


def split_results(f, docs, task, head, rows, value):
    """Independent observations never grant formal check, trial or signoff credit."""
    f.require(isinstance(rows,list) and rows,"请提供独立结果")
    records={x["title"]:x for x in task.get("_results",[])}
    seen=set()
    files={}
    statuses=None
    verified={}
    for row in rows:
        f.require(isinstance(row,list) and len(row) in (6,7),"请提供主项、类别、结果名、状态、范围说明、实测序号及可选报告")
        n,kind,title,state,note,num=row[:6]
        f.require(type(n) is int and 1<=n<=len(task["checks"]) and type(num) is int
                  and 1<=num<=len(task["trials"]),"请核对主项及实测序号")
        title=value(2,source=row)
        note=value(4,source=row)
        trial=task["trials"][num-1]
        f.require(kind in LAYERS and state in
                  ("已验证","部分验证","未达标","待验证","待取舍","缺数据","缺环境") and title not in seen,
                  "请核对类别、状态和重复结果名")
        seen.add(title)
        f.require(trial_items(task,trial[0])==[n] and trial[0] not in task["research"]
                  and trial[0] not in past_trials(task),"请选择同一主项下唯一关联的当前正式实测")
        item=dict(title=title,kind=kind,state=state,note=note,source=trial[0],
                  standard=task["checks"][n-1][1],basis=result_basis(task,n-1,num-1))
        if len(row)==7:
            name=value(6,source=row)
            if name.startswith("[实机 "):
                if statuses is None:
                    statuses = trial_status(f, docs, task, verified=verified)
                run = verified.get(trial[0])
                f.require(run and statuses[num-1] in PROOFS and name == "[实机 "+run["run"]+"]"
                          and run["standard"] == item["standard"].partition(GOAL)[0],
                          "请引用本项当前有效回执，按已证范围分列")
                item["run"] = run["run"]
            else:
                f.require(name.startswith(".delivery/evidence/files/"),"请引用项目已留存报告")
                if name not in files:
                    files[name]=trial_digest(f,trial_file(f,docs,name))
                item.update(file=name,digest=files[name])
        if state=="已验证":
            if "file" not in item and statuses is None:
                statuses=trial_status(f,docs,task,verified=verified)
            f.require(trial[1] in ("通过","部分通过") and
                      ("file" in item or "run" in item or trial[1]=="通过" and statuses[num-1] in PROOFS),
                      "已验证须引用同范围有效通过回执或已实测的独立报告")
        old=records.get(title,{})
        if state in ("缺环境","缺数据"):
            f.require(not old.get("confirmed") and old.get("state") not in ("未达标","待取舍","已验证"),
                      "缺少外部条件不能覆盖失败、待定决定或已验证的结果")
        if old.get("confirmed") and dict(item,confirmed=old["confirmed"])==old:
            item=old
        records[title]=item
    head=re.sub(r"^分项结果：.*\n","",head,flags=re.M)
    return head.rstrip()+"\n分项结果："+json.dumps(list(records.values()),ensure_ascii=False)+"\n\n"


def report_key(f, row):
    name = row.get("file", "")
    if (name.startswith(".delivery/evidence/files/") and row.get("digest")
            and Path(name).suffix.lower() in (".md", ".txt", ".csv", ".png")):
        return f.digest((name + "\0" + row["digest"]).encode())


def result_report(f, docs, rid, key, picture=None):
    task = requirements(docs, selected=rid)[rid]
    row = next((x for x in task.get("_results", []) if report_key(f, x) == key), None)
    f.require(row is not None, "报告已变化，请刷新")
    path = trial_file(f, docs, row["file"])
    f.require(path.is_file() and 0 < path.stat().st_size <= 8*1024*1024, "请从本机核对报告")
    blob = path.read_bytes()
    f.require(f.digest(blob) == row["digest"], "报告已变化，请复核")
    images = {}
    text = ""
    if path.suffix.lower() == ".png":
        images[path.name] = path.name
    else:
        text = "\n".join(f.public(line, limit=None) for line in blob.decode().splitlines())
        if path.suffix.lower() == ".md":
            for label, name in re.findall(r"\[([^\]\n]{0,120})\]\((?:\./)?([\w.-]+\.png)\)", text):
                images.setdefault(name, label or name)
    if picture is None:
        return dict(text=text, folder=f.public(path.parent.name), images=[[label,name] for name,label in images.items()])
    name = list(images)[int(picture)]
    if name != path.name:
        image = trial_file(f, docs, str(path.with_name(name).relative_to(docs.parent)))
        f.require(image.is_file() and image.stat().st_size <= 8*1024*1024, "请核对报告附图")
        blob = image.read_bytes()
    f.require(blob.startswith(b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR"), "无效报告附图")
    return blob


def project_results(f, docs, task, view, evidence, verified=None):
    rows=task.get("_results")
    if not rows:
        return
    files={}
    results=[]
    standards=[r[1] for r in task["checks"]]
    sources=[r[0] for r in task["trials"]]
    for row in rows:
        item={k:row[k] for k in ("kind","title","state","note")}
        name=row["source"]
        n=standards.index(row["standard"])+1 if standards.count(row["standard"])==1 else 0
        num=sources.index(name)+1 if name in sources else 0
        item.update(check=n,trial=num)
        valid=(n and num and trial_items(task,name)==[n] and name not in past_trials(task)
               and name not in task["research"] and row["basis"]==result_basis(task,n-1,num-1))
        if "run" in row:
            run = (verified or {}).get(name)
            valid = valid and run and evidence[num-1] in PROOFS and run["run"] == row["run"] and run["standard"] == row["standard"].partition(GOAL)[0]
        if "file" in row:
            path=row["file"]
            item["file"]=path
            if path not in files:
                try:
                    files[path]=trial_digest(f,trial_file(f,docs,path))
                except (ValueError,OSError):
                    files[path]=None
            valid=valid and files[path]==row["digest"]
            if view is task and files[path]==row["digest"] and report_key(f,row):
                item["reportKey"]=report_key(f,row)
        elif item["state"]=="已验证":
            valid=valid and evidence[num-1] in PROOFS
        if not valid:
            item["state"]="待复核"
            if row["state"] in ("未达标","待取舍","缺数据","缺环境") and name not in past_trials(task):
                item["unresolved"]=row["state"]
        elif row.get("confirmed"):
            item["confirmed"]=row["confirmed"]
        results.append(item)
    view["results"]=results
    if view is task:
        view.pop("_results",None)


def group_trials(f, head, task, groups, value):
    # Input indices are revision-checked. Persist full identifiers, never row positions.
    f.require(isinstance(groups, dict), "请按环境提供实测序号列表")
    formal = {i: row[0] for i, row in enumerate(task["trials"], 1)
              if row[0] not in task.get("research", {})}
    labels = {}
    for label, numbers in groups.items():
        f.require(isinstance(label, str) and value(0, source=[label]) == label
                  and label not in ("全部环境", "未分组") and isinstance(numbers, list) and numbers,
                  "环境名称或实测列表无效")
        for number in numbers:
            f.require(type(number) is int and number in formal and formal[number] not in labels,
                      "请核对正式实测序号，不能重复归类")
            labels[formal[number]] = label
    f.require(not groups or len(labels) == len(formal), "请覆盖全部正式实测，清空分组请传空对象")
    head = re.sub(r"^实测环境分组：.*\n", "", head, flags=re.M)
    if not labels:
        return head
    return head.rstrip() + "\n实测环境分组：" + json.dumps(labels, ensure_ascii=False) + "\n\n"


def validate_trials(rows):
    if not isinstance(rows,list) or not rows:
        raise ValueError("请列出实机验收范围")
    seen = set()
    for row in rows:
        if not isinstance(row,list) or len(row)!=4 or any(
                not isinstance(x,str) or len(x)>1200 or x.strip()!=x or len(x.splitlines())>1 for x in row):
            raise ValueError("请填写环境、结果、核对范围与证据")
        name,status,detail,source = row
        if (not name or name in seen or not detail or status not in ("通过","部分通过","失败","待复验","未验证")
                or (status in ("通过","部分通过","失败") and not source)):
            raise ValueError("实机结果须有依据，环境与范围不能重复")
        seen.add(name)
    return rows


# Shared by the CLI, editor and linter. Source rows remain authoritative.
CARD_FIELDS = {
    "phase": ("目标","成果","完成条件","限制"),
    "acceptance": ("场景","操作","预期"),
    "trial": ("版本","操作","预期"),
}
TEMPLATES = {"requirement": ["使用场景","交付目标","已确认范围","明确排除","项目约束","待核对及编号决策"],
             **CARD_FIELDS, "summary":["已完成","未完成","遗留风险","下一步"]}
EXAMPLES = {
    "feature": ("保存筛选条件","下次能直接使用","选择条件后保存并重新打开","显示上次保存的选项"),
    "bugfix": ("修复重复提交","避免生成两份订单","连续两次点击提交","只产生一份订单"),
    "performance": ("缩短检索等待","减少重复检索","相同数据与条件各测五次","结果相同且调用次数不增加"),
    "refactoring": ("统一金额计算","保持各入口金额一致","同一订单分别查看与导出","明细与总计逐项一致"),
    "investigation": ("定位导入失败","区分格式错误和中断","分别上传错误样本和正确样本","错误定位到行，正确样本可导入"),
}


def template(f,args):
    f.require(len(args)<=2,"用法 delivery template [模板名 [类型]]")
    if not args:
        return dict(templates=list(TEMPLATES),examples=list(EXAMPLES))
    kind=args[0]
    if kind.startswith("update/"):
        topics=update_topics()
        f.require(len(args)==1 and kind in topics,"请选择 "+", ".join(topics))
        return dict(topic=kind,guide=topics[kind].splitlines())
    f.require(kind in TEMPLATES,"未知模板，请运行 delivery template")
    result=dict(kind=kind,fields=TEMPLATES[kind])
    if kind in CARD_FIELDS:
        result["write"]="cards 每行依次为模板名、零基序号、上述各字段。原标准、阶段依据、实测结果由原记录提供。"
    else:
        result["write"]="复用 Spec 的单行字段和决策区" if kind=="requirement" else "由阶段、未结项、risk 与 next 汇总"
    if kind == "requirement":
        result.update(needs=[NEED_TEMPLATE], choices=[CHOICE_TEMPLATE])
        result["businessNeed"] = "### 业务需求 · 用户能做什么\n现状：遇到的问题\n期望：可观察的结果\n关联验收：主项唯一开头 ｜ 另一主项唯一开头"
        result["optional"] = "checks 第四列可选核心业务（默认）、技术验证或专项场景。needs 可含 examples 单行文字数组。关联阶段：阶段唯一开头。场景示例：操作 ｜ 期望结果。配套验收：共用回归项唯一开头。多条需求重复小节。"
    if len(args)==2:
        f.require(args[1] in EXAMPLES,"未知示例类型")
        title,goal,action,expect=EXAMPLES[args[1]]
        values={"requirement":[title,goal,action,"不改变其他流程","保留现有访问限制","例外待定"],
                "phase":[goal,"已完成隔离验证",expect,"线上未验"],
                "acceptance":[title,action,expect],"trial":["隔离候选版",action,expect],
                "summary":[title+"的样本核对","线上复验","样本覆盖有限","复核线上差异"]}[kind]
        result["fictionalExample"]=[kind,0,*values] if kind in CARD_FIELDS else dict(zip(TEMPLATES[kind],values))
    return result


def pending_note(contract):
    """Spec notes are not numbered decisions and cannot resolve them."""
    # Numbered decisions have their own projection, even under a pending heading.
    contract=ALTERNATIVE.sub("", DECISION.sub("",contract))
    contract=re.sub(r"^(?:推荐决定|其他选择)：.*$", "", contract, flags=re.M)
    sections=re.split(r"^##[ \t]+",contract,flags=re.M)
    notes=[part.partition("\n")[2].strip() for part in sections[1:]
           if part.partition("\n")[0].strip()=="待核对"]
    text="\n".join(filter(None,notes))
    return text if len(text)<=600 else text[:600]+"…完整待核对内容见 Spec"


def card_refs(checks,phases,trials):
    return dict(acceptance=[title.partition(GOAL)[0] for _,title in checks],
                phase=[row[0] for row in phases],trial=[row[0] for row in trials])


def read_cards(head,refs,orphans):
    rows=json.loads(field(head,"交付模板")) if re.search("^交付模板：",head,re.M) else []
    if not isinstance(rows,list):
        raise ValueError("交付模板应为列表")
    seen=set()
    cards={}
    for row in rows:
        if (not isinstance(row,list) or len(row)<2 or not all(isinstance(s,str) and s.strip() and
                len(s)<=1200 and len(s.splitlines())==1 for s in row)
                or row[0] not in CARD_FIELDS or len(row)!=2+len(CARD_FIELDS[row[0]]) or tuple(row[:2]) in seen):
            raise ValueError("交付模板字段错误或重复")
        kind,ref,*values=row
        seen.add((kind,ref))
        if refs[kind].count(ref)!=1:
            orphans.append({"acceptance":"验收项","phase":"阶段","trial":"实测"}[kind]+
                           ("目标不唯一" if ref in refs[kind] else "原目标已变更或移除")+"，已隐藏失效说明，请按现行记录补充")
            continue
        cards[kind+str(refs[kind].index(ref))]=values
    return cards


def patch_cards(f,head,refs,patch,value,invalid):
    f.require(isinstance(patch,list) and (patch or "交付模板：" in head),"请指定要维护的模板项")
    rows=json.loads(field(head,"交付模板")) if re.search("^交付模板：",head,re.M) else []
    existing={(kind,ref):fields for kind,ref,*fields in rows if refs[kind].count(ref)==1 and (kind,ref) not in invalid}
    seen=set()
    for row in patch:
        f.require(isinstance(row,list) and len(row)>=2 and isinstance(row[0],str) and row[0] in refs
                  and type(row[1]) is int and 0<=row[1]<len(refs[row[0]]),"模板名称或序号无效")
        kind,index=row[:2]
        ref=refs[kind][index]
        f.require((kind,ref) not in seen and refs[kind].count(ref)==1 and len(row)==len(CARD_FIELDS[kind])+2,
                  "模板字段缺失、重复或目标不唯一")
        seen.add((kind,ref))
        existing[kind,ref]=[value(i,source=row) for i in range(2,len(row))]
    line="交付模板："+json.dumps([[k,r,*vals] for (k,r),vals in existing.items()],ensure_ascii=False)
    if not existing:
        return re.sub("^交付模板：.*\n?", "",head,flags=re.M)
    if re.search("^交付模板：",head,re.M):
        return re.sub("^交付模板：.*$",lambda _: line,head,flags=re.M)
    return head.rstrip()+"\n"+line+"\n\n"


def decision_matches(text,quote):
    text=text.strip()
    if not text.startswith("<send_user_message_question_reply>"):
        return text==quote
    # Only the submitted answer is user input. The question can contain unchosen options.
    if not text.endswith("</send_user_message_question_reply>"):
        return False
    try:
        replies=json.loads(text.partition(">")[2].rpartition("<")[0])
    except ValueError:
        return False
    return isinstance(replies,list) and any(
        isinstance(item,dict) and item.get("questionItemId") and isinstance(item.get("answer"),str)
        and item["answer"].strip()==quote for item in replies)


def decision_source(f,docs,rid,thread,quote,*,feedback=False):
    """Verify authorship only on explicit writes. The agent checks meaning and scope."""
    f.require(isinstance(thread,str) and re.fullmatch("[a-f0-9-]{36}",thread)
              and (thread==current_thread() or any(t["id"]==thread and rid in t["tasks"]
                   for t in stored(docs,"threads.json"))),"请引用当前会话或本需求关联会话")
    base=Path(os.environ.get("CODEX_HOME") or Path.home()/".codex")/"sessions"
    latest = None
    exact_feedback = False
    for path in base.glob("*/*/*/rollout-*-"+thread+".jsonl"):
        if path.resolve()!=path:
            continue
        with path.open("rb") as stream:
            for line in stream:
                if b'"response_item"' not in line or b'"user"' not in line:
                    continue
                try:
                    event=json.loads(line)
                except ValueError:
                    continue
                msg=event.get("payload",{})
                if event.get("type")!="response_item" or msg.get("type")!="message" or msg.get("role")!="user":
                    continue
                texts = [part["text"].strip() for part in msg.get("content",[])
                         if part.get("type")=="input_text" and isinstance(part.get("text"),str)]
                if any(decision_matches(text,quote) for text in texts):
                    if not feedback:
                        return event["timestamp"]
                    exact_feedback = True
                latest = texts[0] if len(texts)==1 else None
    # An excerpt locates the full message only for feedback, never for approval.
    if (feedback and latest and not latest.startswith(("<","#")) and len(latest.splitlines())==1
            and len(quote)>=4 and latest.count(quote)==1 and decision_matches(latest,latest)):
        return latest
    if exact_feedback:
        return quote
    raise ValueError("未核对到负责人原话，保留原缺口。先核对关联会话的完整消息或选项卡实际答复，不要求重复确认")


def defer_trials(f,docs,head,task,data,value):
    f.require(isinstance(data,dict) and {"quote","items"}<=data.keys()<={"thread","quote","items"}
              and isinstance(data["items"],list) and data["items"],"请指定负责人原话和暂缓范围")
    quote=value("quote",multiline=True,source=data)
    f.require(len(quote)<=1200 and "## 证据与决定" not in quote and "## 验收项" not in quote,
              "请核对可留存的完整消息或选项卡答复，保留原缺口")
    thread=data.get("thread",current_thread())
    at=decision_source(f,docs,task["id"],thread,quote)
    verified={}
    statuses=trial_status(f,docs,task,verified=verified)
    records=json.loads(field(head,"实测暂缓")) if re.search("^实测暂缓：",head,re.M) else {}
    seen=set()
    for item in data["items"]:
        f.require(isinstance(item,dict) and set(item)=={"trial","scope","resume","remaining"}
                  and type(item["trial"]) is int and 1<=item["trial"]<=len(statuses)
                  and item["trial"] not in seen,"请逐组说明暂缓范围、恢复条件和其他缺口")
        seen.add(item["trial"])
        i=item["trial"]-1
        row=task["trials"][i]
        name=row[0]
        card=task["cards"].get("trial"+str(i))
        f.require(name not in task["research"] and row[1]=="部分通过" and card
                  and statuses[i] in PROOFS and name in verified,"仅有本轮有效证据的正式部分通过项可暂缓未验条件")
        pending="" if item["remaining"]=="" else value("remaining",source=item)
        record=dict(scope=value("scope",source=item),resume=value("resume",source=item),remaining=pending,
                    quote=quote,at=at,thread=thread,run=verified[name]["run"],row=trial_key(row,None),key=trial_key(row,card),
                    basis=review_basis(task["spec"],task["checks"]))
        old=records.get(name)
        f.require(not old or old==record or old["at"]<at,"不得用同一决定改写其他缺口或回放旧决定")
        records[name]=record
    task["conditions"]=current_conditions(task,records)
    line="实测暂缓："+json.dumps(records,ensure_ascii=False)
    if re.search("^实测暂缓：",head,re.M):
        return re.sub("^实测暂缓：.*$",lambda _:line,head,flags=re.M)
    return head.rstrip()+"\n"+line+"\n\n"


def current_conditions(task,records):
    basis=review_basis(task["spec"],task["checks"])
    return {row[0]:c for i,row in enumerate(task["trials"])
            if (c:=records.get(row[0])) and c["basis"]==basis and
            c["key"]==trial_key(row,task["cards"].get("trial"+str(i)))}


def trial_passed(row,conditions=None):
    decision=(conditions or {}).get(row[0])
    return row[1]=="通过" or bool(row[1]=="部分通过" and decision and not decision["remaining"]
                                   and "[实机 "+decision["run"]+"]" in row[3]
                                   and decision["row"]==trial_key(row,None))


def scope_keys(task, runs):
    latest = {r["environment"]: r["run"] for r in runs}
    basis = review_basis(task["spec"], task["checks"])
    return {row[0]: trial_key([basis, row, latest.get(row[0])], task["cards"].get("trial"+str(i)))
            for i,row in enumerate(task["trials"]) if row[0] not in task["research"]}


def trial_items(task, name):
    """Use the same exact title as the board for plans without a run."""
    label = name.partition(" · ")[2]
    matches=[]
    for i,(_,line) in enumerate(task["checks"]):
        card=task["cards"].get("acceptance"+str(i))
        title=card[0].partition(" · ")[0] if card else line.partition(GOAL)[0]
        if label and title==label:
            matches.append(i+1)
    return matches


def current_history(task, records, runs):
    keys = scope_keys(task, runs)
    return {name: {k:record[k] for k in ("status","reason","target","run","at","sources","remaining") if k in record}
            for name,record in records.items()
            if keys.get(name)==record["key"] and
            all(keys.get(source)==key for source,key in record.get("sourceKeys",{}).items()) and
            ("sources" not in record or trial_items(task,name)==[record["item"]]) and
            ("target" not in record or keys.get(record["target"])==record["targetKey"])}


def apply_history(task, records, runs):
    valid=current_history(task,records,runs)
    for key,partial in (("trialCoverage",True),("trialHistory",False)):
        entries={n:v for n,v in valid.items() if bool(v.get("remaining"))==partial}
        if entries:
            task[key]=entries
        else:
            task.pop(key,None)


def checked_scope(task, statuses):
    if not task.get("trialHistory") and not task.get("trialCoverage"):
        return task
    proven = {r[0] for r,s in zip(task["trials"],statuses,strict=True) if r[1]=="通过" and s in PROOFS}
    effective=dict(task)
    for key in ("trialHistory","trialCoverage"):
        if key in task:
            effective[key]={k:v for k,v in task[key].items()
                            if ("target" not in v or v["target"] in proven)
                            and all(n in proven for n in v.get("sources",[]))}
    return effective


def past_trials(task):
    return task.get("research",{}).keys() | task.get("trialHistory",{}).keys()


def record_scope(f, docs, head, task, data, value, ledger):
    """Resolve an earlier failure against a separate proof, or record a scoped owner decision."""
    f.require(isinstance(data,dict) and set(data)<={"coverage","fixed","excluded","external","thread","quote","resolvedProposal"}
              and (data.get("fixed") or data.get("excluded") or data.get("external") or data.get("coverage")), "请指定修复或本次排除的实测组")
    rows = task["trials"]
    runs = ledger.get(task["id"],[])
    latest = {r["environment"]:r for r in runs}
    keys = scope_keys(task,runs)
    records = json.loads(field(head,"实测沿革")) if re.search("^实测沿革：",head,re.M) else {}
    verified = {}
    statuses = trial_status(f,docs,task,ledger=ledger,verified=verified)
    seen = set()
    def name_at(n):
        f.require(type(n) is int and 1<=n<=len(rows) and rows[n-1][0] in keys,"请核对正式实测序号")
        return rows[n-1][0]
    if data.get("excluded") or data.get("external"):
        thread = data.get("thread",current_thread())
        quote = value("quote",source=data,multiline=True) if "quote" in data else ""
        f.require(quote and len(quote)<=1200 and "## 验收项" not in quote and "## 证据与决定" not in quote,
                  "排除范围须引用明确的负责人决定")
        at = decision_source(f,docs,task["id"],thread,quote)
    if data.get("external"):
        f.require(isinstance(data["external"], list) and not task.get("signoff"), "请逐项列明外部条件")
        active = {x["title"]:x for x in task.get("_results", [])}
        removed = []
        for entry in data["external"]:
            f.require(isinstance(entry,list) and len(entry)==2, "请给出原分项标题和无法自行验证的原因")
            title, reason = (value(i,source=entry) for i in range(2))
            row = active.pop(title, None)
            f.require(row and row["state"] in ("缺环境","缺数据") and not row.get("confirmed"),
                      "仅可移出明确依赖外部条件的未确认分项，保留实际失败")
            removed.append(dict(row, reason=reason))
        log = json.loads(field(head,"外部核对")) if re.search("^外部核对：",head,re.M) else []
        log.append(dict(at=at, thread=thread, quote=quote, items=removed))
        head = re.sub(r"^(?:外部核对|分项结果)：.*\n","",head,flags=re.M).rstrip()
        if active:
            head += "\n分项结果："+json.dumps(list(active.values()),ensure_ascii=False)
        head += "\n外部核对："+json.dumps(log,ensure_ascii=False)+"\n\n"
    coverage=data.get("coverage",[])
    f.require(isinstance(coverage,list),"覆盖关系须为列表")
    for item in coverage:
        f.require(isinstance(item,list) and len(item)==4 and isinstance(item[1],list) and item[1],
                  "请指定计划组、凭据组、已覆盖条件和剩余缺口")
        name=name_at(item[0])
        ids=trial_items(task,name)
        sources=[name_at(n) for n in item[1]]
        remaining=value(3,source=item) if item[3]!="" else ""
        f.require(name not in seen and len(ids)==1 and len(set(sources))==len(sources)
                  and name not in latest and rows[item[0]-1][1]=="未验证"
                  and "trial"+str(item[0]-1) in task["cards"] and task.get("trialHistory",{}).get(name,{}).get("status") in (None,"已覆盖"),
                  "仅可关联主项唯一、尚未执行的原计划，不覆盖已有结果或决定")
        standard=task["checks"][ids[0]-1][1].partition(GOAL)[0]
        for number,source in zip(item[1],sources):
            f.require(rows[number-1][1]=="通过" and statuses[number-1] in PROOFS
                      and verified.get(source,{}).get("standard")==standard
                      and "trial"+str(number-1) in task["cards"],
                      "只能复用同一主项本轮核实通过的正式凭据")
        f.require(remaining or name.startswith("[非页面] ") or any(verified[n]["images"] for n in sources),
                  "文件不能替代页面验证，请保留剩余缺口")
        seen.add(name)
        records[name]=dict(key=keys[name],item=ids[0],sources=sources,
                           sourceKeys={n:keys[n] for n in sources},reason=value(2,source=item),
                           status="部分覆盖" if remaining else "已覆盖",remaining=remaining)
    for kind,size in (("fixed",3),("excluded",2)):
        items = data.get(kind,[])
        f.require(isinstance(items,list),"请逐组指定实测沿革")
        for item in items:
            f.require(isinstance(item,list) and len(item)==size,"请核对原组、复验组和覆盖说明")
            name = name_at(item[0])
            f.require(name not in seen,"同一组不能重复处理")
            seen.add(name)
            record = dict(key=keys[name], reason=value(size-1,source=item))
            if kind=="fixed":
                target = name_at(item[1])
                source = latest.get(name)
                proof = latest.get(target)
                f.require(rows[item[0]-1][1]=="失败" and rows[item[1]-1][1]=="通过"
                          and target in verified and statuses[item[1]-1] in PROOFS
                          and "trial"+str(item[1]-1) in task["cards"]
                          and (name.startswith("[非页面] ")==target.startswith("[非页面] "))
                          and (not source or (source["standard"]==proof["standard"]
                                              and runs.index(source)<runs.index(proof))),
                          "修复须指向同类、同验收项的后续通过回执，请核对覆盖范围")
                if not source:
                    # A legacy failure may lack a run. Require a dated, pre-retest snapshot.
                    events = stored(docs,"evolution.json").get(task["id"],[])
                    f.require(any(e["at"]<proof["at"] and rows[item[0]-1] in json.loads(line[5:])
                                  for e in events for line in e.get("before","").splitlines()
                                  if line.startswith("实机验收：")), "未找到早于复验的原失败快照")
                record.update(status="已修复",target=target,targetKey=keys[target],run=proof["run"])
            else:
                if data.get("external"):
                    f.require(rows[item[0]-1][1]!="失败" and not any(x["source"]==name for x in active.values()),
                              "外部核对不能移出实际失败或仍有在验分项的混合组")
                f.require(rows[item[0]-1][1]!="通过","不能排除通过组或复验依据")
                record.update(status="不纳入本次验收",thread=thread,quote=quote,at=at)
            old = records.get(name)
            f.require(not old or old==record or old["key"]!=record["key"] or
                      (kind=="excluded" and old.get("at","")<at) or
                      (kind=="fixed" and old.get("targetKey")!=record["targetKey"]),
                      "不得改写原决定或复验说明")
            records[name] = record
    apply_history(task,records,runs)
    f.require(formal_trials(task),"不能将全部正式实测移出本次验收")
    if "resolvedProposal" in data:
        trade = task.get("tradeoff",{})
        f.require(data.get("excluded") and trade.get("status")=="待负责人决定"
                  and trade.get("scope") and data["resolvedProposal"]==trade["scope"],
                  "仅可按明确决定收起对应的待定建议")
        head = re.sub(r"^交付取舍：.*\n","",head,flags=re.M)
    line = "实测沿革："+json.dumps(records,ensure_ascii=False)
    if re.search("^实测沿革：",head,re.M):
        return re.sub("^实测沿革：.*$",lambda _:line,head,flags=re.M)
    return head.rstrip()+"\n"+line+"\n\n"


def formal_trials(task):
    skip = past_trials(task)
    return [row for row in task["trials"] if row[0] not in skip]


PROOFS = ("已留现场截图","已核对文件摘要")


def formal_ready(trials, statuses, research, conditions=None):
    results=[trial_passed(row,conditions) and proof in PROOFS
             for row,proof in zip(trials,statuses,strict=True) if row[0] not in research]
    return bool(results) and all(results)


def review_reset(phases,trials,research,conditions=None):
    if any(p[1]!="已完成" for p in phases):
        return "进行中"
    if any(not trial_passed(row,conditions) for row in trials if row[0] not in research):
        return "待复验"
    return None


def require_reviewable(f,docs,task):
    f.require(not task["review"]["openDecisions"] and not task.get("completionStale")
              and all(p[1]=="已完成" for p in task["phases"]),"请先核对决定、范围和开发阶段")
    if task["trials"]:
        f.require(trial_finish(f,docs,task)["ready"],
                  "实测结果或本轮证据有变化，请先复验")


def open_steps(task):
    """An empty proof is observable, not evidence that work was missed."""
    counts = {"withEvidence": 0, "withoutEvidence": 0}
    for group in task["steps"]:
        for done, _, proof in group:
            if not done:
                counts["withEvidence" if proof.strip() else "withoutEvidence"] += 1
    return counts if any(counts.values()) else {}


def step_trace(f, docs, task, ref):
    """Follow one uninterrupted standard through existing snapshots, newest first."""
    f.require(re.fullmatch(r"[1-9][0-9]*[.][1-9][0-9]*", ref), "请指定主项.子项，从 1 起算")
    i, j = (int(n)-1 for n in ref.split("."))
    f.require(i < len(task["steps"]) and j < len(task["steps"][i]), "子项不存在")
    title = task["checks"][i][1].partition(GOAL)[0]
    current = task["steps"][i][j]
    result = dict(id=task["id"], step=ref, standard=title, current=current, history=[])
    last = current
    for event in reversed(stored(docs,"evolution.json").get(task["id"], [])):
        _, sep, scope = event.get("before", "").partition("## 验收项\n")
        if not sep:
            continue
        checks, groups = parse_checks(scope, task["id"])
        matches = [row for (_, name), group in zip(checks, groups)
                   if name.partition(GOAL)[0] == title for row in group if row[1] == current[1]]
        if len(matches) != 1:
            break
        old = matches[0]
        if old != last:
            if old[2]:
                result["history"].append(dict(replacedAt=event["at"], done=old[0], proof=old[2]))
            last = old
    return clean_personal(f, result)


def feasibility(task):
    if not task.get("_results") or separated(task) or task.get("signoff"):
        return
    pending = [row["title"] for row in task.get("_results", []) if row["state"] in ("缺数据","缺环境")]
    if pending:
        return ("、".join(pending[:3])+f"（共 {len(pending)} 项）。先复用同版证据，能在授权范围内构造的样本由执行者验证。"
                "无法构造或缺外部环境时，说明原因、影响和可验证的替代路径。"
                "按已有决定用 trialScope.external 移出外部分项，纯外部组用 excluded。"
                "混合组保留可测部分，实际失败不移出，不把现场条件交给负责人解决。")


def planning_review(task, data):
    """Compare pre-development plans with the Dashboard's unique title links, not test results."""
    if task["state"] not in ("待确认","待开发") or not task["checks"]:
        return
    if not ({"reframe","groups","phases","trials","cards","goals"} & data.keys()):
        return
    trials=formal_trials(task)
    if (any(p[1]!="未开始" for p in task["phases"]) or
            any(r[1]!="未验证" or r[3] for r in trials) or
            any(done for done,_ in task["checks"]) or
            any(step[0] for group in task["steps"] for step in group)):
        return
    def brief(ids):
        return "、".join(map(str,ids[:8]))+("等" if len(ids)>8 else "")
    facts=[]
    pending=task["review"]["openDecisions"]
    if pending:
        facts.append("待决 "+brief(pending)+"，核对方案变化对建议的影响，需取舍时主动说明")
    if not task["phases"]:
        facts.append("未登记开发阶段")
    items=range(1,len(task["checks"])+1)
    missing=[n for n in items if not task["steps"][n-1]]
    if missing:
        facts.append("未拆子项 "+brief(missing))
    if not trials:
        facts.append("未登记正式自测计划，先核对数据能否构造、环境能否使用，外部依赖单列说明")
    else:
        # Before any run, proofItems can only associate an exact, unambiguous title.
        titles={}
        for i,(_,line) in enumerate(task["checks"],1):
            scenario=task["cards"].get("acceptance"+str(i-1))
            title=scenario[0].partition(" · ")[0] if scenario else ""
            titles.setdefault(title or line.partition(GOAL)[0],[]).append(i)
        linked=set()
        counts={}
        unmatched=0
        for row in trials:
            label=row[0].partition(" · ")[2]
            ids=titles.get(label,[])
            if label and len(ids)==1:
                linked.add(ids[0])
                counts[ids[0]]=counts.get(ids[0],0)+1
            else:
                unmatched+=1
        missing=[n for n in items if n not in linked]
        if missing:
            facts.append("未关联自测的主项 "+brief(missing))
        if unmatched:
            facts.append(f"{unmatched} 组自测未唯一关联")
        multi=[n for n,count in counts.items() if count>1]
        if multi:
            facts.append("主项 "+brief(multi)+" 含多组验证，独立业务结果分条验收，按核心业务、技术验证、专项场景整理 results，区分正常入口、隔离反例及可复用证据，明确各自完成条件")
        if "trials" in data and any("trial"+str(i) not in task["cards"] for i,r in enumerate(task["trials"]) if r in trials):
            facts.append("核对环境、可构造样本和预期，外部依赖单列说明，涉及承诺取舍时再请负责人决定")
    if facts:
        return ("本轮授权内有依据的遗漏直接补齐，暂不能补的说明原因和后续安排。"
                "简单项不强拆，不代开工。"+"。".join(facts)+"。")


def progress_receipt(task, data):
    """Compare routine writes with the existing post-commit read, never echo private content."""
    fields = [k for k in (*REPORT, "next") if k in data]
    actual = dict(task["owner"], next=task["next"])
    verified = [k for k in fields if actual.get(k) == data[k].strip()]
    receipt = dict(state=task["state"], verified=verified)
    if len(verified) != len(fields):
        receipt["mismatch"] = [k for k in fields if k not in verified]
    if data.get("progress"):
        receipt["verifiedSteps"] = []
        for i, j, done, proof in data["progress"]:
            group = task["steps"][i-1] if i <= len(task["steps"]) else []
            ok = j <= len(group) and group[j-1][::2] == [done, proof]
            receipt.setdefault("verifiedSteps" if ok else "mismatch", []).append(f"{i}.{j}")
    if "validation" in fields or data.get("progress") or data.get("groups"):
        pending = open_steps(task)
        if pending:
            receipt["openSteps"] = pending
    if ("implementation" in fields and task["state"] in ("待确认", "待开发")
            and not {"research", "decisionReview"} & data.keys()):
        receipt["hint"] = "仍为" + task["state"] + "。仅已授权且实际开工才同步阶段或登记开工，调研和原型保持原状。"
    return receipt


def lint_task(f,docs,t,*,files=False):
    rid=t["id"]
    issues=[]
    def issue(code,text,level="warning"):
        issues.append(dict(code=code,level=level,message=text))
    pending=t["review"]["openDecisions"]
    if not separated(t) and not t.get("signoff") and t["trials"]:
        rows = formal_trials(t)
        unresolved = [i for i,r in enumerate(t["trials"],1) if r in rows and len(trial_items(t,r[0])) != 1]
        if unresolved:
            issue("trial.links","核对实测与主项的关联（短名未唯一匹配，有效回执优先）："+"、".join(map(str,unresolved)), "info")
        if hint := feasibility(t):
            issue("trial.feasibility",hint,"info")
        if mixed := split_candidates(t, t.get("results", t.get("_results", []))):
            issue("trial.split","主项 "+"、".join(map(str,mixed))+" 如含独立结果，用 results 分列核心业务、技术验证、专项场景，复用已有证据", "info")
    if pending and t["state"] in ("待开发","待验收","已完成"):
        issue("decision.pending","仍有未决定事项 "+"、".join(pending)+"，请核对当前状态")
    if t["review"].get("previousReview") and t["review"].get("decisionKey"):
        issue("decision.review","上次核对与现行资料不匹配，请按影响核对决定和主验收")
    started=any(row[1] in ("进行中","已完成","待复验") for row in t["phases"])
    if started and t["state"] in ("待确认","待开发") and not all(row[1]=="已完成" for row in t["phases"]):
        issue("progress.stage","阶段已有执行记录，需求仍为"+t["state"]+"，请核对进展")
    if t["state"] in ("待验收","已完成") and any(row[1]!="已完成" for row in t["phases"]):
        issue("progress.incomplete","仍有未完成的开发阶段，请核对验收状态")
    if t.get("completionStale"):
        issue("completion.stale","开发依据与当前范围或阶段不匹配，请核对")
    if t["research"] and not formal_trials(t) and t["state"] in ("待验收","已完成"):
        issue("research.only","只有调研记录，尚无正式实测依据","error")
    for rule in t.get("dependencies",[]):
        if rule["orphan"] or rule["missing"]:
            issue("phase.reference",rule["name"]+" · 阶段或决策引用失效 "+"、".join(rule["missing"]),"error")
        elif rule["pending"] and any(name==rule["name"] and state=="已完成" for name,state,_ in t["phases"]):
            issue("phase.pending",rule["name"]+" 已标完成，仍有依赖未定 "+"、".join(rule["pending"]))
    if hint := grouping_hint(t.get("needs")):
        issue("requirement.grouping", hint, "info")
    for message in t.get("needs", {}).get("warnings", []):
        issue("requirement.links", message)
    for message in t.get("orphanCards",[]):
        issue("template.orphan",message,"error")
    missing=[label for key,label in (("problem","使用场景"),("goal","交付目标")) if not t["owner"].get(key)]
    if not t["boundaries"].get("confirmed"):
        missing.append("已确认范围")
    if missing:
        issue("requirement","缺少"+"、".join(missing))
    if t["phases"] and not t["owner"].get("risk"):
        issue("summary","未记录遗留风险或核对结论")
    refs=card_refs(t["checks"],t["phases"],t["trials"])
    for kind,names in refs.items():
        absent=[str(i+1) for i in range(len(names)) if kind+str(i) not in t["cards"]]
        if absent:
            issue("template."+kind,{"phase":"阶段","acceptance":"验收项","trial":"实测"}[kind]+" "+ "、".join(absent)+" 缺模板说明")
    if t["phases"] and all(r[1]=="已完成" for r in t["phases"]) and t["state"] in ("进行中","待确认","待开发"):
        issue("progress","开发阶段均已完成，请核对当前验收状态")
    if t["phases"] and not formal_trials(t) and all(r[1]=="已完成" for r in t["phases"]):
        issue("trials","尚无实测记录")
    statuses=t.get("trialEvidence")
    if statuses is None:
        statuses=trial_status(f,docs,t)
    pending_runs={}
    skip=past_trials(checked_scope(t,statuses))
    for i,(row,status) in enumerate(zip(t["trials"],statuses,strict=True)):
        if row[0] in skip:
            continue
        if status in PENDING_PROOFS:
            issue("trial.unbound",f"实测 {i+1} {status}，请按本轮回执登记")
        elif status not in PROOFS and (row[1]!="未验证" or row[3] or status not in ("暂无现场截图","暂无文件回执")):
            issue("proof",row[0]+" · "+status)
        if row[1]=="失败":
            issue("trial.failed",row[0]+" · 失败","info")
        elif not trial_passed(row,t.get("conditions")):
            pending_runs[row[1]]=pending_runs.get(row[1],0)+1
    if pending_runs:
        issue("pending","实测记录 · "+"、".join(f"{name} {count}" for name,count in pending_runs.items()),"info")
    for i,((ok,_),group) in enumerate(zip(t["checks"],t["steps"],strict=True)):
        if ok and any(not done for done,_,_ in group):
            issue("steps",f"验收项 {i+1} 已勾选，仍有未完成子项")
        if any(done and not proof for done,_,proof in group):
            issue("evidence",f"验收项 {i+1} 的已完成步骤缺依据","error")
    history=stored(docs,"evolution.json").get(rid,[])
    texts=standard_texts([(title,[s[1] for s in g]) for (_,title),g in zip(t["checks"],t["steps"])])
    if retired_texts(history)&texts:
        issue("scope","已明确退出的原文重新进入清单","error")
    try:
        threads=stored(docs,"threads.json") if (docs/"state/threads.json").exists() else []
    except (ValueError,OSError):
        threads=None
    if not isinstance(threads,list) or any(not isinstance(x,dict) or not isinstance(x.get("tasks"),list) for x in threads):
        issue("threads","state/threads.json 会话关联记录格式无效","error")
    elif not any(rid in x["tasks"] for x in threads):
        issue("session","未关联会话")
    if files:
        manifest=json.loads(personal_text(docs/"evidence/manifest.json")) if (docs/"evidence/manifest.json").exists() else {}
        for label,name in stored(docs,"links.json").get(rid,{}).items():
            path=docs/"evidence"/name
            if (path.resolve()!=path or docs/"evidence/files" not in path.parents or not path.is_file()
                    or f.digest(path.read_bytes())!=manifest.get(name)):
                issue("attachment","证据未登记、丢失或变更 · "+label,"error")
        for shot in stored(docs,"screens.json").get(rid,[]):
            try:
                screenshot_bytes(f,docs,rid,shot["key"])
            except (ValueError,OSError):
                issue("image","现场截图缺失或变更","error")
    return sorted(issues,key=lambda x: ("error","warning","info").index(x["level"]))


def lint(f,root,rid=None):
    docs=root/".delivery"
    f.require(not (docs/"state/manage.pending.json").exists(),"保存中断，请先运行 delivery manage list")
    before=managed_revision(f,root)
    active=requirements(docs,active_only=True,selected=rid)
    f.require(not rid or rid in active,"需求已退出或不存在")
    findings={key:lint_task(f,docs,t,files=True) for key,t in active.items()}
    f.require(before==managed_revision(f,root),"核对期间原件已变化，请重新运行")
    counts={level:sum(x["level"]==level for group in findings.values() for x in group)
            for level in ("error","warning","info")}
    return clean_personal(f,dict(counts=counts,issues=findings))


def validate_phases(rows):
    if not isinstance(rows, list) or not rows:
        raise ValueError("请提供完整开发阶段")
    names = set()
    for row in rows:
        if (not isinstance(row, list) or len(row) != 3 or
                any(not isinstance(s,str) or len(s)>1200 or s.strip()!=s or len(s.splitlines())>1 for s in row)):
            raise ValueError("请核对阶段名、进度和依据")
        name, status, proof = row
        if (not name or name in names or status not in ("未开始","进行中","已完成","待复验","阻塞")
                or (status != "未开始" and not proof)):
            raise ValueError("阶段不可重复，进展须有依据")
        names.add(name)
    return rows


def reframe(f, task, data, value):
    """Move existing steps by reference. Never transfer acceptance to a new standard."""
    f.require(isinstance(data,dict) and set(data)-{"excludeRemoved","restoreBasis","excludeTexts"}=={"basis","spec","items","retire"}, "请提供调整依据、完整规格、验收项和退役清单")
    basis = value("basis", source=data)
    spec = value("spec", True, data) + "\n"
    f.require(spec.startswith("# "+task["title"]+"\n") and boundaries(spec).get("confirmed"), "保留原标题并明确当前范围")
    decisions = {d["key"]:d for d in decision_items(spec)}
    previous = {d["key"]:d for d in task["decisions"]}
    for key,item in decisions.items():
        for k in ("note","answer"):
            f.require(item[k] == previous.get(key,{}).get(k,""), "范围调整不可代填决定或阶段意见")
        if item["answer"]:
            f.require(item["question"]==previous[key]["question"], "不可更换已答问题")
    for old in task["decisions"]:
        for k in ("note","answer"):
            if old[k]:
                f.require(decisions.get(old["key"],{}).get(k)==old[k], "请保留已记录的意见和决定，另用决策操作调整")
    excluded = task["boundaries"].get("excluded")
    if excluded and excluded not in boundaries(spec).get("excluded",""):
        f.require(data.get("restoreBasis"), "替换或撤销明确排除内容须提供负责人变更依据 restoreBasis")
        value("restoreBasis",source=data)
    checks, groups, used = [], [], set()
    def take(ref):
        f.require(isinstance(ref,list) and len(ref)==2 and all(type(i) is int and i>=0 for i in ref)
                  and tuple(ref) not in used, "子项引用重复或无效")
        i,j = ref
        f.require(i<len(task["steps"]) and j<len(task["steps"][i]), "子项不存在")
        used.add(tuple(ref))
        return task["steps"][i][j]
    f.require(isinstance(data["items"],list) and data["items"] and isinstance(data["retire"],list), "请列明保留和退出的内容")
    def identity(title, steps):
        return title.partition(GOAL)[0], tuple(sorted(tuple(row) for row in steps))
    accepted = {identity(title,steps) for (done,title),steps in zip(task["checks"],task["steps"]) if done}
    for item in data["items"]:
        f.require(isinstance(item,dict) and set(item)=={"title","steps"} and isinstance(item["steps"],list), "请列明主项和子项引用")
        title = value("title", source=item)
        f.require(all(t.partition(GOAL)[0]!=title.partition(GOAL)[0] for _,t in checks), "主验收重复")
        rows = [take(ref) for ref in item["steps"]]
        checks.append([identity(title,rows) in accepted,title])
        groups.append(rows)
    for ref in data["retire"]:
        take(ref)
    f.require(len(used)==sum(map(len,task["steps"])), "遗漏原开发子项，请迁移或显式退役")
    retired = data.get("excludeRemoved",[])
    f.require(isinstance(retired,list) and all(type(i) is int and 0<=i<len(task.get("removed",[])) for i in retired),
              "请核对要排除的历史主项序号")
    return spec, checks, groups, basis


def retired_texts(events):
    return next((set(e["retired"]) for e in reversed(events) if "retired" in e),set())


def standard_texts(rows):
    return {text.strip() for title, children in rows for text in [*title.split(GOAL), *children]}


def progress_groups(f, task, entries):
    """Expand only touched groups under the caller's revision lock."""
    f.require(isinstance(entries, list) and entries, "请提供子项进展列表")
    updates, seen = {}, set()
    for entry in entries:
        f.require(isinstance(entry, list) and len(entry) == 4, "请提供主项号、子项号、完成标记和依据")
        i, j, done, proof = entry
        f.require(type(i) is int and type(j) is int and 1 <= i <= len(task["steps"])
                  and 1 <= j <= len(task["steps"][i-1]) and (i,j) not in seen, "子项不存在或重复")
        f.require(isinstance(proof, str) and proof.strip(), "进展须有依据，未完成可写已有结果和缺口")
        seen.add((i,j))
        if i not in updates:
            updates[i] = list(task["steps"][i-1])
        updates[i][j-1] = [done, updates[i][j-1][1], proof]
    return [dict(index=i-1, steps=rows) for i, rows in updates.items()]


def update_steps(f, task, request, history):
    """Validate incremental edits. Reframing is handled independently."""
    f.require(not set(request) - ({"issue","resultAck","results","trialScope","defer","trialTargets","trialRefs","trialEnvironments","started","completion","recommendations","research","decisionReview","cards","trials","scopeReview","reframe","phases","op","id","revision","tradeoff","progress","groups","goals","next","token","supplement","decisions","alternatives"} | REPORT.keys()), "仅支持决策、补充说明、用户目标、子项、阶段说明、实测结果、风险和下一步")
    changes = request.get("groups", [])
    if "progress" in request:
        f.require("groups" not in request and "reframe" not in request, "子项进展与结构变更请分开核对")
        changes = progress_groups(f, task, request["progress"])
    labels = request.get("goals", [])
    f.require(isinstance(labels, list), "用户目标须为列表")
    goals = {}
    for item in labels:
        f.require(isinstance(item, dict) and set(item) == {"index", "goal"}, "请指定主项序号和用户目标")
        index, text = item["index"], item["goal"]
        f.require(type(index) is int and 0 <= index < len(task["checks"]) and index not in goals,
                  "主项不存在或重复")
        f.require(isinstance(text, str) and text.strip() == text and 0 < len(text) <= 1200
                  and len(text.splitlines()) == 1 and f.public(text, limit=None) == text
                  and not any(x in text for x in (GOAL, "## 验收项", "## 证据与决定", "敏感内容已省略", "\x00")),
                  "请填写脱敏单行用户目标")
        goals[index] = text
    f.require(isinstance(changes, list) and ("issue" in request or "resultAck" in request or "results" in request or "trialScope" in request or "defer" in request or "trialTargets" in request or "trialRefs" in request or "trialEnvironments" in request or "tradeoff" in request or "completion" in request or "recommendations" in request or "research" in request or "cards" in request or "trials" in request or "reframe" in request or "phases" in request or changes or goals or request.get("alternatives") or request.get("decisions") or "supplement" in request or "next" in request or REPORT.keys() & request.keys()), "缺少更新内容")
    seen = set()
    for change in changes:
        f.require(isinstance(change, dict) and set(change) == {"index","steps"}, "请指定主项序号与子项")
        i, rows = change["index"], change["steps"]
        f.require(type(i) is int and 0 <= i < len(task["checks"]) and i not in seen
                  and isinstance(rows, list), "主项不存在或重复")
        seen.add(i)
        for row in rows:
            f.require(isinstance(row, list) and len(row) == 3 and type(row[0]) is bool, "子项格式错误")
            for field in row[1:]:
                f.require(isinstance(field, str) and field == field.strip() and len(field) <= 1200
                          and len(field.splitlines()) <= 1 and "\x00" not in field and EVIDENCE not in field
                          and not any(x in field for x in ("## 验收项", "## 证据与决定", "敏感内容已省略"))
                          and f.public(field, limit=None) == field, "子项及依据须为脱敏单行文字")
            f.require(row[1] and (not row[0] or row[2]), "已完成子项请填写可核对依据")
        previous = task["steps"][i]
        for step in previous:
            if step not in rows and step[2]:
                history += f"\n- {f.now()} 原开发子项（主项 {i+1}，仅追溯）{step[1]}{EVIDENCE}{step[2]}\n"
        task["steps"][i] = rows
    return history, seen, goals


# A decision is authored in the Spec. Only an explicit answer closes it.
DECISION = re.compile(
    r"^### 决策 (D[0-9]+) · (.+)\n建议：(.+)\n影响：(.+)(?:\n阶段意见：(.+))?(?:\n负责人决定：(.+))?", re.M)


ALTERNATIVE = re.compile(
    r"^### 建议对照 (D[0-9]+) · (.+)\n备选建议：(.+)\n变更理由：(.+)\n取舍：(.+)", re.M)


def decision_items(spec):
    result = []
    for match in DECISION.finditer(spec):
        key, question, suggestion, impact, note, answer = match.groups()
        if any(item["key"] == key for item in result) or not all(
                x.strip() for x in (question, suggestion, impact)):
            raise ValueError("请核对决策编号或内容 " + key)
        # Only explicitly authored, complete choices may be accepted verbatim.
        options=[]
        for line in spec[match.end():].splitlines()[1:]:
            if not line.startswith(("推荐决定：","其他选择：")):
                break
            primary=line.startswith("推荐决定：")
            text,sep,cost=line.split("：",1)[1].partition(" ｜ ")
            if (primary!= (not options) or not text.strip() or len(text)>1200 or
                    (primary and sep) or (not primary and not cost.strip()) or
                    any(v["text"]==text.strip() for v in options)):
                raise ValueError("请核对推荐决定和其他选择 "+key)
            options.append(dict(text=text.strip(),recommended=primary,impact=impact if primary else cost.strip()))
        result.append(dict(key=key, question=question, suggestion=suggestion, options=options,
                           impact=impact, note=(note or "").strip(), answer=(answer or "").strip(), alternatives=[]))
    if sum(len(item["options"]) for item in result)!=len(re.findall(r"^(?:推荐决定|其他选择)：",spec,re.M)):
        raise ValueError("选项须紧跟对应决策、阶段意见或决定")
    by_key = {item["key"]:item for item in result}
    alternatives = list(ALTERNATIVE.finditer(spec))
    if len(alternatives) != len(re.findall(r"^### 建议对照 D",spec,re.M)):
        raise ValueError("请核对建议对照格式")
    for entry in alternatives:
        key, source, proposal, reason, tradeoff = entry.groups()
        if key not in by_key or not all(x.strip() for x in entry.groups()):
            raise ValueError("建议对照缺少原决策或说明")
        by_key[key]["alternatives"].append(dict(source=source, proposal=proposal,
                                                reason=reason, tradeoff=tradeoff))
    if (len(result) != len(re.findall(r"^### 决策 D\d+ · ", spec, re.M))
            or sum(bool(item["note"]) for item in result) != len(re.findall(r"^阶段意见：",spec,re.M))
            or sum(bool(item["answer"]) for item in result) != len(re.findall(r"^负责人决定：",spec,re.M))):
        raise ValueError("请核对决策项格式和负责人决定")
    return result


def phase_dependencies(spec,phases,decisions):
    """Resolve exact names and keys. A recorded answer never grants permission."""
    known={item["key"]:item for item in decisions}
    names={name for name,_,_ in phases}
    rules=[]
    seen=set()
    for line in re.findall(r"^阶段条件：(.*)$",spec,re.M):
        parts=[part.strip() for part in line.split(" ｜ ")]
        if len(parts)!=4 or not all(parts) or parts[0] in seen:
            raise ValueError("阶段条件须按阶段名、决策编号、可先做、实施前提填写且不重复")
        name,keys,prepare,condition=parts
        seen.add(name)
        refs=[] if keys=="-" else keys.split()
        if len(refs)!=len(set(refs)) or any(not re.fullmatch(r"D[0-9]+",k) for k in refs):
            raise ValueError("阶段条件需使用唯一决策编号，无依赖填 -")
        rules.append(dict(name=name,prepare=prepare,condition=condition,keys=refs,
                          pending=[k for k in refs if k in known and not known[k]["answer"]],
                          missing=[k for k in refs if k not in known],orphan=name not in names))
    return rules


def apply_decision(f, text, history, key, action, answer):
    """Share the decision lifecycle across the browser and project updates."""
    match = next((m for m in DECISION.finditer(text) if m[1] == key), None)
    f.require(match is not None, "请核对决策编号")
    if action == "reopen":
        f.require(match[6], "该项尚未决定")
        block = match[0].split("\n负责人决定：")[0]
        audit = "重新打开 · 原决定 " + match[6]
    else:
        f.require(action in ("note", "decide"), "请选择阶段意见或整项决定")
        if (action == "decide" and match[6] == answer) or (
                action == "note" and not match[6] and match[5] == answer):
            return text, history
        f.require(not match[6], "决策已变化，请重新核对")
        block = match[0].split("\n阶段意见：")[0]
        if action == "note":
            block += "\n阶段意见：" + answer
            audit = "阶段意见（仍待决定） · " + answer
        else:
            block += "\n负责人决定：" + answer
            audit = "记录决定 · " + answer
    return (text[:match.start()] + block + text[match.end():],
            history + f"\n- {f.now()} {key} {match[2]} · {audit}\n")


def priority_index(text, rid, target):
    lines = text.splitlines(keepends=True)
    slots = [i for i,line in enumerate(lines) if line.startswith("| R")]
    entries = [lines[i].rstrip("\n") for i in slots]
    if type(target) is not int or not 0 <= target < len(entries):
        raise ValueError("开发顺序超出活动需求范围")
    pos = next((i for i,row in enumerate(entries) if row.split("|")[1].strip()==rid), None)
    if pos is None:
        raise ValueError("仅能调整活动需求")
    entries.insert(target, entries.pop(pos))
    for i,row in zip(slots,entries):
        lines[i] = row + ("\n" if lines[i].endswith("\n") else "")
    return "".join(lines)


def reading_spec(spec):
    """Render current decisions without changing the editable Spec or its audit trail."""
    answered=set()
    def current(match):
        if not match[6]:
            return match[0]
        answered.add(match[1])
        return f"### 已决定 · {match[1]} {match[2]}\n负责人决定：{match[6]}"
    text=re.sub(DECISION.pattern+r"(?:\n(?:推荐决定|其他选择)：[^\n]+)*",current,spec,flags=re.M)
    return ALTERNATIVE.sub(lambda m:"" if m[1] in answered else m[0],text)


def decision_answers(items):
    return [(i["key"], i["question"], i["answer"]) for i in items]


def review_key(contract, scope, state, next_step, research):
    values=[contract, scope, state, next_step]
    if research:
        values.append(sorted(research.items()))
    raw = json.dumps(values, ensure_ascii=False)
    return hashlib.sha256(raw.encode()).hexdigest()[:16]


def review_basis(contract, checks):
    # This receipt covers the Spec and business standards, not execution progress.
    raw = json.dumps([contract.strip(), [line for _,line in checks]], ensure_ascii=False)
    return "v2-" + hashlib.sha256(raw.encode()).hexdigest()[:16]


def legacy_review_matches(events, task, scope, key):
    """Verify an old receipt against its own snapshot, never against a guessed baseline."""
    for event in reversed(events):
        before=event.get("before","")
        if not re.search(r"^决策核对："+key+" ",before,re.M):
            break
        if "spec" in event and event["spec"] != task["spec"]:
            break
        head,sep,old=before.partition("## 验收项\n")
        if sep:
            scope=old
        try:
            research=json.loads(field(head,"调研依据")) if re.search("^调研依据：",head,re.M) else {}
            if not isinstance(research,dict):
                break
            if review_key(task["spec"],scope,field(head,"状态"),field(head,"下一步"),research) == key:
                old_checks,_=parse_checks(scope,task["id"])
                return [x[1] for x in old_checks]==[x[1] for x in task["checks"]]
        except ValueError:
            break
    return False


def checklist_delta(f, task, events):
    """Use the first saved pre-edit copy since the latest decision, even across multiple saves."""
    baseline = None
    answers = decision_answers(task["decisions"])
    previous_spec = None
    for event in reversed(events):
        # A CLI update can record the final decision and its checklist edits together.
        if "## 验收项\n" in event.get("before", ""):
            baseline = event["before"].split("## 验收项\n", 1)[1]
        if event.get("action") in ("decide", "reopen"):
            break
        if "spec" in event and event["spec"] != previous_spec:
            previous_spec = event["spec"]
            try:
                if decision_answers(decision_items(clean_personal(f, event["spec"]))) != answers:
                    break
            except ValueError:
                break
    if baseline is None:
        return []
    def lines(checks, groups):
        result = []
        for i, ((_, title), group) in enumerate(zip(checks, groups), 1):
            result.append((("主项", title), f"主项 {i}", title))
            for j, (_, text, _) in enumerate(group, 1):
                result.append((("子项", title, text), f"子项 {i}.{j}", text))
        return result
    try:
        old = lines(*parse_checks(clean_personal(f, baseline), task["id"]))
    except ValueError:
        return None
    new = lines(task["checks"], task["steps"])
    match = difflib.SequenceMatcher(None, [x[0] for x in old], [x[0] for x in new], autojunk=False)
    return [{"before": [x[1:] for x in old[a:b]], "after": [x[1:] for x in new[c:d]]}
            for op,a,b,c,d in match.get_opcodes() if op != "equal"]


def requirements(docs, active_only=False, *, selected=None, light=False):
    files = _view_files.get()
    active_key = (docs, "active")
    if files is not None and active_only and not selected and not light and active_key in files:
        return files[active_key]
    evolution=None
    trade_runs = None
    tasks = {}
    indexed = set()
    lines = personal_text(docs / 'CHECKLIST.md').splitlines()
    shelf = stored(docs, "shelved.json")
    if not active_only:
        lines.extend(line.rstrip() for group in shelf.values() for _,line in group)
    for line in lines:
        if not line.startswith('| R'):
            continue
        rid, name, spec, check, refs = map(str.strip, line.strip('|').split('|'))
        if rid in indexed or not re.fullmatch(r'R[0-9]+', rid):
            raise ValueError('需求编号错误或重复 ' + rid)
        indexed.add(rid)
        if selected and selected != rid:
            continue
        folder = requirement_dir(docs,rid)
        for label, link in [('SPEC', spec), ('START' if organized(docs) else 'CHECKLIST', check)]:
            if not link.endswith(f'(requirements/{rid}/{label}.md)'):
                raise ValueError('需求链接不匹配 ' + rid)
        contract = personal_text(folder / 'SPEC.md')
        body = personal_text(check_path(docs,rid))
        head, rest = body.split('## 验收项\n', 1)
        scope, history = rest.split('## 证据与决定\n', 1)
        state = field(head, '状态')
        if state not in REQUIREMENT_STATES or not contract.startswith('# ' + name + '\n'):
            raise ValueError('核对状态或规格标题 ' + rid)
        checks, steps = parse_checks(scope, rid)
        children = [step for group in steps for step in group]
        if not checks or not history.strip():
            raise ValueError('缺验收项或证据说明 ' + rid)
        done = sum(item[0] for item in checks)
        if state in ('已完成','已归档') and done != len(checks):
            raise ValueError('仍有未完成验收项 ' + rid)
        phases = validate_phases(json.loads(field(head,"开发阶段"))) if re.search("^开发阶段：",head,re.M) else []
        trials = validate_trials(json.loads(field(head,"实机验收"))) if re.search("^实机验收：",head,re.M) else []
        research=json.loads(field(head,"调研依据")) if re.search("^调研依据：",head,re.M) else {}
        if not isinstance(research,dict) or set(research)-{x[0] for x in trials} or not all(
                isinstance(x,str) and x.strip() for x in research.values()):
            raise ValueError("请核对调研用途和对应实测记录")
        orphans=[]
        cards=read_cards(head,card_refs(checks,phases,trials),orphans)
        tasks[rid] = dict(id=rid, title=name, research=research, pendingNote=pending_note(contract), cards=cards, orphanCards=orphans, trials=trials, boundaries=boundaries(contract), phases=phases, state=state, next=field(head,'下一步'),
                          steps=steps, development={"done": sum(row[0] for row in children), "total": len(children)},
                          checks=checks, done=done, spec=contract, refs=refs, owner=owner_notes(head, contract), decisions=decision_items(contract),
                          history=history.strip(), archive=field(head,'归档记录') if state=='已归档' else '')
        needs = None if light else business_needs(contract, checks, phases)
        if needs:
            tasks[rid]["needs"] = needs
        if re.search("^摘要待核：",head,re.M):
            tasks[rid]["summaryReview"] = field(head,"摘要待核").split(",")
        if trials and not light and re.search("^被测版本：",head,re.M):
            tasks[rid]["_targets"] = json.loads(field(head,"被测版本"))
        if re.search("^实测沿革：",head,re.M):
            if trade_runs is None:
                trade_runs = stored(docs,"trial-runs.json")
            records = json.loads(field(head,"实测沿革"))
            apply_history(tasks[rid],records,trade_runs.get(rid,[]))
        if re.search("^实测暂缓：",head,re.M):
            tasks[rid]["conditions"]=current_conditions(tasks[rid],json.loads(field(head,"实测暂缓")))
        if re.search("^外部核对：",head,re.M):
            tasks[rid]["externalChecks"] = [dict(title=item["title"],reason=item["reason"],source=item["source"]) for event in json.loads(field(head,"外部核对"))
                                              for item in event["items"]]
        if re.search("^分项结果：",head,re.M):
            tasks[rid]["_results"]=json.loads(field(head,"分项结果"))
        if re.search("^实测环境分组：",head,re.M):
            labels = json.loads(field(head,"实测环境分组"))
            if not isinstance(labels,dict) or not all(isinstance(v,str) and v.strip() and v!="全部环境"
                                                      for v in labels.values()):
                raise ValueError("请核对实测环境分组")
            tasks[rid]["trialEnvironments"] = {row[0]: labels.get(row[0], "未分组")
                                               for row in trials if row[0] not in research}
        if not light and re.search("^实测补证：",head,re.M):
            refs=json.loads(field(head,"实测补证"))
            tasks[rid]["trialRefs"]={str(i+1):refs[key] for i,row in enumerate(trials)
                if (key:=trial_key(row,cards.get("trial"+str(i)))) in refs}
        tasks[rid]["dependencies"]=phase_dependencies(contract,phases,tasks[rid]["decisions"])
        # Describe observable coverage only. An empty group may need no breakdown.
        tasks[rid]["review"] = {
            "withSteps": [i for i, group in enumerate(steps, 1) if group],
            "openDecisions": [d["key"] for d in tasks[rid]["decisions"] if not d["answer"]],
            "stepEvidence": sum(bool(row[2]) for row in children),
            "scope": "子项计数仅含已拆步骤，不代表总体开发进度。按原标准核实证据和实施条件。"
        }
        review = tasks[rid]["review"]
        if tasks[rid]["decisions"] and not review["openDecisions"]:
            key = review_key(contract, scope, state, tasks[rid]["next"], research)
            if (state in ("待确认", "待开发") and all(p[1]=="未开始" for p in phases)
                    and all(row[1]=="未验证" and not row[3] for row in trials if row[0] not in research)):
                review["decisionKey"] = key
            receipt = re.search(r"^决策核对：((?:v2-)?[a-f0-9]{16}) (.+)$", head, re.M)
            if receipt:
                valid=receipt[1] in (key,review_basis(contract,checks))
                if not light and not valid and not receipt[1].startswith("v2-"):
                    if evolution is None:
                        evolution=stored(docs,"evolution.json")
                    valid=legacy_review_matches(evolution.get(rid,[]),tasks[rid],scope,receipt[1])
                review["receiptScope"]="核对回执仅记录当时的决定与验收范围，进展和实测以现行记录为准"
                review["decisionReview" if valid else "previousReview"]=receipt[2]
        completion=field(head,"开发完成依据") if re.search("^开发完成依据：",head,re.M) else ""
        if completion:
            token,_,basis=completion.partition(" ")
            if basis:
                tasks[rid]["completionHistory"]={"scope":"仅反映开发完成登记时的情况，不代表当前部署或验收状态","basis":basis}
            if not phases and state not in ("待开发","待确认","进行中") and basis and token==review_basis(contract,checks):
                tasks[rid]["completion"]="开发已完成"
            else:
                tasks[rid]["completionStale"]=True
        if state in ("已完成","待发布") and re.search("^验收回执：",head,re.M):
            receipt=json.loads(field(head,"验收回执"))
            reset=review_reset(phases,trials,past_trials(tasks[rid]),tasks[rid].get("conditions"))
            if (not reset and receipt["target"]==state and done==len(checks)
                    and receipt["basis"]==review_basis(contract,checks)):
                tasks[rid]["signoff"]=receipt
            else:
                tasks[rid].update(state=reset or "待复验",next="此前验收依据已变化，请重新核对。")
        if re.search("^验收反馈：",head,re.M):
            tasks[rid]["feedback"]=open_feedback(checks,json.loads(field(head,"验收反馈")))
        if re.search("^交付取舍：",head,re.M):
            trade = json.loads(field(head,"交付取舍"))
            if state not in TRADE_STATES:
                trade = {"status":"依据已变，原取舍仅供追溯"}
            elif trade["status"] in TRADE_CHOICES and "context" in trade:
                trade = project_trade(trade,tasks[rid])
            else:
                if trade_runs is None:
                    trade_runs = stored(docs,"trial-runs.json")
                if trade["basis"] != trade_basis(contract,head,scope,trade_runs.get(rid,[])):
                    if trade["status"] in TRADE_CHOICES:
                        trade["review"]="旧版决定的依据有变化，先核对影响，不推定放行。"
                    else:
                        trade = {"status":"依据已变，原取舍仅供追溯"}
            tasks[rid]["tradeoff"] = trade
        metadata = re.findall(r'^管理记录：(.*)$', head, re.M)
        if metadata:
            if len(metadata) != 1:
                raise ValueError('重复管理记录')
            meta = json.loads(metadata[0])
            if set(meta) - {"bin", "reason", "previous", "removed", "at", "archiveAt"} or meta.get("bin", "") not in ("", "archive", "trash"):
                raise ValueError('无效管理记录')
            tasks[rid].update(meta)
    if not active_only and any(k not in tasks or not separated(tasks[k]) for k in shelf if not selected or k == selected):
        raise ValueError('归档索引与原件不一致')
    folders = {p.name for p in (docs/'requirements').glob('R*') if p.is_dir()}
    if organized(docs):
        archived = {p.name for p in (docs/'history').glob('R*') if p.is_dir()}
        if (archived & folders or (archived!=set(shelf) and not (docs/"state/manage.pending.json").exists())):
            raise ValueError("活动与归档目录不一致")
        folders |= archived
    if (not indexed and not shelf) or indexed | set(shelf) != folders:
        raise ValueError('索引与需求目录不一致')
    if files is not None and not selected and not light:
        # Capture the raw index before attaching removed items and projected results.
        files[active_key] = deepcopy({k: t for k, t in tasks.items() if not separated(t)})
    if active_only:
        return {key: t for key, t in tasks.items() if not separated(t)}
    for rid, entries in stored(docs, "removed.json").items():
        if not selected or selected == rid:
            tasks[rid]["removed"] = entries
    return tasks


def personal_model(f, root, checks=None):
    tasks = requirements(root/'.delivery')
    local = root/'.delivery'
    for task in tasks.values():
        if task["trials"]:
            project_trials(f,local,task,task)
    source = local/'state/threads.json'
    records = json.loads(personal_text(source)) if source.exists() else []
    threads = []
    seen = set()
    for thread in records:
        tid = thread['id']
        if not re.fullmatch('[0-9a-f-]{36}',tid) or tid in seen or not thread['tasks'] or set(thread['tasks'])-tasks.keys():
            raise ValueError('会话重复或关联无效')
        datetime.date.fromisoformat(thread['date'])
        threads.append({key: thread[key] for key in ('id','name','date','archived','tasks','basis')})
        seen.add(tid)
    threads.sort(key=lambda item: item['date'], reverse=True)
    config = f.read(f.config_path(root), {})
    for name in config.get('requiredLocal', []):
        path = local / name
        f.require(not Path(name).is_absolute() and path.resolve() == path
                  and local in path.parents and path.is_file(), '缺少个人资料 ' + name)
    evidence = local / 'evidence'
    def load(name):
        path = local / name
        return json.loads(personal_text(path)) if path.exists() else {}

    def proof(name):
        path = evidence / name
        f.require(not Path(name).is_absolute() and path.resolve() == path
                  and evidence in path.parents and path.parts[len(evidence.parts)] == 'files',
                  '证据路径越界')
        return path

    manifest = load('evidence/manifest.json')
    def verify_file(path, name, expected):
        f.require(f.digest(path.read_bytes()) == expected, '证据缺失或摘要变化 ' + name)

    for name, expected in manifest.items():
        path = proof(name)
        f.require(path.is_file(), '证据缺失或摘要变化 ' + name)
        if checks is not None and path.stat().st_size >= 65536:
            pool, pending = checks
            pending.append(pool.submit(verify_file, path, name, expected))
        else:
            verify_file(path, name, expected)
    missing = load('evidence/missing.json')
    entries = load('evidence/index.json')
    f.require(set(missing) == {k for k, v in entries.items() if v is None}, '证据缺口与索引不一致')
    for key, name in entries.items():
        f.require(re.fullmatch(r'[\w.-]+', key), '无效证据编号')
        if name is not None:
            path = proof(name)
            f.require((path.is_file() and name in manifest)
                      or (path.is_dir() and any(k.startswith(name + '/') for k in manifest)),
                      '证据未登记摘要或已缺失 ' + key)
    for rid, links in load('state/links.json').items():
        available = []
        for caption, name in links.items():
            path = proof(name)
            f.require(path.is_file() and name in manifest, '快捷证据缺失或未登记摘要')
            available.append([caption, quote(os.path.relpath(path, local/'dashboard'))])
        tasks[rid]['links'] = available
    batches = []
    index = local/'archives/index.json'
    if index.exists():
        for name in json.loads(personal_text(index))['receipts']:
            if not re.fullmatch(r'[\d-]+/\d+/receipt.json',name):
                raise ValueError('归档路径无效')
            batches.append(dict(path=name, count=len(json.loads(personal_text(local/'archives'/name)))))
    return clean_personal(f, dict(tasks=list(tasks.values()), threads=threads, batches=batches, organized=organized(local),
                      missing=sorted(missing), total=len(entries), files=len(manifest),
                      proofs=[[k, quote('../evidence/' + v)] for k,v in entries.items() if v]))


# Personal editing uses the same project lock, Markdown and evidence reader as the CLI.
def inactive(task):
    return task.get("bin") or task["state"] in {"已完成", "已归档", "已撤回", "暂停", "阻塞"}


class StaleEdit(ValueError):
    pass


def framework_matches(f, root):
    folder = Path(__file__).resolve().parent
    owner = "delivery" if (folder / "install.py").is_file() else folder.parent.name
    return owner in ("agent", "delivery") and f.read(f.config_path(root))["framework"] == owner.capitalize()+" Foundry"


def agent_sources(f, root):
    config = f.config_path(root)
    if not config.is_file() or f.read(config)["framework"] != "Agent Foundry":
        return []
    return [root / name for name in (".delivery/reference/agent.json",
            "docs/agent-quality/behaviors.csv", "docs/agent-quality/capabilities.csv")]


def agent_view(f, root, paths):
    import csv
    index, behaviors, capabilities = paths
    data = f.read(index) if index.is_file() else {}
    # Never expose arbitrary columns from a project table.
    allowed = ["核对条件", "验证方式"]
    extra = data.pop("displayColumns", [])
    if isinstance(extra, list):
        allowed.extend(name for name in extra if isinstance(name, str) and name.strip())
    data["extraLabels"] = []
    for key, path, width in (("beh", behaviors, 8), ("cap", capabilities, 5)):
        rows = []
        if path.is_file():
            with path.open(encoding="utf-8-sig", newline="") as stream:
                reader = csv.reader(stream)
                header = next(reader, [])
                if key == "beh":
                    columns = f.behavior_columns(header)
                    names = [name.strip() for name in header]
                    labels = [name for name in dict.fromkeys(allowed)
                              if names.count(name)==1 and names.index(name)>=8 and name not in f.BEHAVIOR_FIELDS]
                    data["extraLabels"] = labels
                    columns.extend(names.index(name) for name in labels)
                for row in reader:
                    if not row:
                        continue
                    f.require(len(row) >= width, "能力目录列缺失，请核对原表")
                    if key == "beh":
                        fields = [row[i] if i is not None and i < len(row) else "" for i in columns]
                        rows.append(row[:7] + (fields if any(i is not None for i in columns[1:]) else fields[:1]))
                    else:
                        rows.append(row[:width])
        data[key] = rows
    return clean_personal(f, data)


def managed_revision(f, root, selected=None):
    docs = root / ".delivery"
    paths = [docs / name for name in ("project.json", "CHECKLIST.md", "state/threads.json",
             "state/trial-runs.json", "state/screens.json", "state/evolution.json", "state/changes.json", "state/removed.json", "state/shelved.json", "state/links.json", "state/claims.json", "state/sources.json", "evidence/index.json",
             "evidence/manifest.json", "evidence/missing.json", "archives/index.json")]
    paths.append(docs / "project.local.json")
    folders = list((docs / "requirements").glob("R[0-9]*"))
    if organized(docs):
        paths.append(docs/"state/layout.json")
        folders.extend((docs/"history").glob("R[0-9]*"))
    for folder in sorted(folders):
        if selected and folder.name != selected:
            continue
        paths.extend([folder / "SPEC.md", check_path(docs,folder.name)])
        records = record_path(folder/"CHECKLIST.md")
        if records.exists() or records.is_symlink():
            paths.append(records)
    paths.extend(agent_sources(f, root))
    version = {}
    for path in paths:
        f.require(path.resolve() == path and not path.is_symlink(), "资料不可为链接")
        name = str(path.relative_to(docs if docs in path.parents else root))
        if selected and path == docs / "CHECKLIST.md":
            version[name] = [line for line in personal_text(path).splitlines()
                             if line.startswith("| " + selected + " |") or "requirements/" + selected + "/" in line]
        elif selected and name in {"state/screens.json", "state/trial-runs.json", "state/evolution.json",
                                    "state/removed.json", "state/shelved.json", "state/links.json"}:
            version[name] = stored(docs, path.name).get(selected)
        elif selected and name in {"state/changes.json", "state/threads.json"}:
            # Notifications and session membership are not editable by a CLI update.
            continue
        else:
            version[name] = f.digest(path.read_bytes()) if path.exists() else None
    for rid,records in stored(docs,"trial-runs.json").items():
        if not re.fullmatch("R[0-9]+",rid) or (selected and selected != rid):
            continue
        latest={entry["environment"]:entry for entry in records}
        for record in latest.values():
            if record.get("file"):
                try:
                    version[rid+"/"+record["run"]]=trial_file(f,docs,record["file"]).stat().st_mtime_ns
                except (ValueError,OSError):
                    version[rid+"/"+record["run"]]=None
            for key in record["images"]:
                if not re.fullmatch("[a-f0-9]{64}",key):
                    continue
                path=docs/"evidence"/"screens"/rid/(key+".png")
                try:
                    version[rid+"/"+key]=path.stat().st_mtime_ns if path.resolve()==path else None
                except FileNotFoundError:
                    version[rid+"/"+key]=None
    if selected:
        return "req-" + f.digest(f.encode([f.project_key(root), selected, version]).encode())
    return f.digest(f.encode(version).encode())


def current_requirement(f, root, status, model):
    if not status["main"]:
        return None
    source = f.read(f.state(root) / "sources.json", {}).get("continuation", {}).get("quotes", {})
    for key in ("action", "basis", "stop"):
        ref = source.get(key)
        if isinstance(ref, dict):
            for task in model["tasks"]:
                if not inactive(task) and ref.get("file", "").startswith(
                        ".delivery/requirements/" + task["id"] + "/"):
                    return task["id"]
    return None


def spec_references(rid, spec):
    # Only direct Markdown children of this requirement's reference directory.
    return re.findall(r"\]\(\.\./\.\./reference/" + re.escape(rid) + r"/([^/\\()\r\n]+\.md)\)", spec)


def reference_text(f, docs, rid, number):
    spec = personal_text(requirement_dir(docs,rid) / "SPEC.md")
    names = spec_references(rid, spec)
    f.require(0 <= number < len(names), "无效参考资料")
    path = docs / "reference" / rid / names[number]
    f.require(path.resolve() == path and path.is_file() and path.stat().st_size <= 1000000,
              "参考原文缺失、路径不合法或过大")
    return clean_personal(f, personal_text(path))


# Generated in the ignored project directory so the caller can use its own Playwright.
CAPTURE_JS = r"""
const {execFileSync}=require('node:child_process');
const root=require('node:path').resolve(__dirname,'../..');
module.exports=async function observe(page,{item,environment,action,mask=[],target},run){
  const standard=standards[item-1];
  if(!Number.isInteger(item)||!standard||!environment?.trim()||!action?.trim()||typeof run!=='function')
    throw Error('先明确验收项、环境、操作和检查步骤');
  const site=new URL(page.url());
  if(!/^https?:$/.test(site.protocol))throw Error('仅在已打开的业务页面取证');
  let result, failure;
  try{result=await run()}catch(e){failure=e}
  try{
    if(new URL(page.url()).origin!==site.origin || await page.locator('input[type=password]:visible, [data-delivery-manager]').count())
      throw Error('页面已跨站或进入登录页，请重新核对截图范围');
    const image=await (target||page).screenshot({type:'png',timeout:6000,mask:[page.locator('input[type=password], [data-sensitive]'),...mask]});
    const receipt=JSON.parse(execFileSync('delivery',['capture',rid,'--apply'],{cwd:root,
      input:JSON.stringify({standard,environment,action,failed:!!failure,png:image.toString('base64')})}));
    console.log('业务截图已保存',receipt.key);
  }catch(e){
    if(!failure)throw e;
    console.warn('未能留存业务截图，请报告缺口',e.message);
  }
  if(failure)throw failure;
  return result;
};
"""


# Per-run preload, never installed into the user's Node or browser environment.
TRIAL_JS = r"""
const fs = require('node:fs');
const load = require('node:module').createRequire(script);
let pw;
for (const mod of ['playwright','@playwright/test','playwright-core']) {
  try { pw=load(mod); break } catch(e) { if(e.code!=='MODULE_NOT_FOUND') throw e }
}
if(!pw?.chromium)throw Error('验收入口无法加载脚本使用的 Playwright');
const watched=new WeakSet(), browsers=new Set();
let count=0;
function watch(page) {
  if(watched.has(page))return;
  watched.add(page);
  let running=false;
  async function snap(){
    if(running||page.isClosed()||count>=8)return;
    running=true;
    try {
      if(new URL(page.url()).origin!==origin)return;
      const target=page.locator(selector);
      if(!await target.isVisible())return;
      if(await page.locator('input[type=password]:visible,[data-delivery-manager],iframe:visible').count())return;
      const url=page.url();
      const image=await target.screenshot({timeout:3500,type:'png',
        mask:[page.locator('input,textarea,[contenteditable=true],[data-sensitive],'+mask)]});
      if(page.url()!==url||await page.locator('input[type=password]:visible,[data-delivery-manager]').count())return;
      const key=require('node:crypto').createHash('sha256').update(image).digest('hex');
      if(!fs.existsSync(__dirname+'/'+key+'.png')&&count<8){
        fs.writeFileSync(__dirname+'/'+key+'.png',image,{flag:'wx',mode:0o600});
        count++;
      }
    }catch(e){ fs.writeFileSync(__dirname+'/capture-error','1',{mode:0o600}); }
    finally{running=false}
  }
  let queue=Promise.resolve();
  const take=()=>queue=queue.then(snap);
  const close=page.close;
  page.close=async function(...args){await take();return close.apply(this,args)};
  pageShots.set(page,take);
}
const pageShots=new WeakMap();
function attach(context){
  if(watched.has(context))return;
  watched.add(context);
  context.on('page',watch);
  context.pages().forEach(watch);
  const close=context.close;
  context.close=async function(...args){await flush([context]);return close.apply(this,args)};
}
async function flush(contexts){
  for(const ctx of contexts)for(const page of ctx.pages())await pageShots.get(page)?.();
}
for(const type of [pw.chromium,pw.firefox,pw.webkit]){
  if(!type)continue;
  for(const mode of ['launchPersistentContext','connect','connectOverCDP']){
    if(typeof type[mode]==='function')type[mode]=async()=>{throw Error('实机取证仅支持 launch 新建隔离浏览器，未执行 '+mode)};
  }
  const launch=type.launch;
  type.launch=async function(...args){
    const browser=await launch.apply(this,args);
    browsers.add(browser);
    browser.once('disconnected',()=>browsers.delete(browser));
    const create=browser.newContext,close=browser.close;
    browser.newContext=async function(...params){
      const context=await create.apply(this,params);attach(context);return context;
    };
    browser.close=async function(...params){await flush(browser.contexts());return close.apply(this,params)};
    return browser;
  };
}
// Each input line is trusted local Node code, just like the script entry.
// Private stdin avoids REPL history. Never echo commands or exception payloads.
module.exports.interactive=async function(){
  const lines=require('node:readline').createInterface({input:process.stdin,terminal:false});
  const AsyncFunction=(async()=>{}).constructor;
  let done=false;
  console.error('READY · pw 可用，跨行变量放 globalThis，每行执行后取证，.exit 结束');
  try {
    for await(const line of lines){
      if(line.trim()==='.exit'){done=true;break}
      if(!line.trim())continue;
      try {
        await new AsyncFunction('pw','require',line)(pw,load);
      } catch(e) {
        process.exitCode=1;
        console.error('本步执行异常，保留失败，请检查业务操作');
      }
      for(const browser of browsers)await flush(browser.contexts());
      console.error('DONE · 累计有效画面 '+count+(count>=8?'，已达上限，请结束本组':''));
    }
  } finally {
    lines.close();
    if(!done)process.exitCode=1;
    for(const browser of browsers)await browser.close();
  }
};
fs.writeFileSync(__dirname+'/ready','1',{mode:0o600});
console.error('实机取证监听已加载 · 仅支持 launch 新建隔离浏览器');
"""


def condition_view(task,statuses):
    result={}
    for row,status in zip(task["trials"],statuses,strict=True):
        c=task.get("conditions",{}).get(row[0])
        if c and status in PROOFS:
            result[row[0]]=dict(scope=c["scope"],resume=c["resume"],remaining=c["remaining"],
                                status="部分通过" if c["remaining"] else "有条件通过")
    return result


def project_trials(f, docs, task, view):
    verified={}
    ledger=stored(docs,"trial-runs.json")
    evidence=trial_status(f,docs,task,ledger=ledger,verified=verified)
    project_results(f,docs,task,view,evidence,verified)
    effective=checked_scope(task,evidence)
    if task["trials"] and (view is not task or not separated(task)):
        finish=finish_from_proofs(task,evidence,verified,view.get("results",[]),ledger.get(task["id"],[]))
        if view is task:
            view["finish"]=clean_personal(f,finish)
        else:
            for key in ("reviewableItems","reuse","attention","splitReview"):
                if key in finish:
                    view[key]=finish[key]
    for key in ("trialHistory","trialCoverage"):
        if task.get(key):
            view[key]=effective[key]
    groups={}
    skip=past_trials(effective)
    for row,status in zip(task["trials"],evidence):
        name,result,_,_=row
        if name in skip:
            continue
        label=task.get("trialEnvironments",{}).get(name) or name.partition(" · ")[0] or name
        g=groups.setdefault(label,dict(total=0,passed=0,partial=0,failed=0,unverified=0,documented=0,images=0))
        g["total"]+=1
        passed=trial_passed(row,task.get("conditions")) and status in PROOFS
        g["passed"]+=int(passed)
        if passed and result=="部分通过":
            g["conditional"]=g.get("conditional",0)+1
        g["partial"]+=int(result=="部分通过" and not passed)
        g["failed"]+=int(result=="失败")
        if name in effective.get("trialCoverage",{}):
            g["coveredPart"]=g.get("coveredPart",0)+1
        else:
            g["unverified"]+=int(result=="未验证")
        if name in verified:
            g["documented"]+=1
            g["images"]+=len(verified[name]["images"])
    if task.get("summaryReview"):
        view["summaryReview"] = task["summaryReview"]
    if view is task or task.get("_targets"):
        origins, targets = {}, {}
        registered = task.get("_targets", {})
        if view is task:
            view.pop("_targets", None)
        names = {row[0] for row in task["trials"]}
        for run in ledger.get(task["id"], []):
            name = run["environment"]
            if name not in names:
                continue
            origins[name] = run.get("checkout")
            targets.pop(name, None)
            if run["run"] in registered:
                targets[name] = registered[run["run"]]
        if targets:
            view["trialTargets"] = targets
        if view is task and any(origins.values()):
            view["trialOrigins"] = origins
    if groups:
        view["environments"]=groups
        if task.get("trialEnvironments") and view is not task:
            view["trialEnvironments"]=task["trialEnvironments"]
        if view is task:
            view["currentImages"]=verified
    view["trialEvidence"]=evidence
    if task.get("externalChecks") and view is not task:
        view["externalChecks"]=task["externalChecks"]
    if view is not task and (hint := feasibility(task)):
        view["feasibility"]=hint
    if task.get("conditions"):
        view["trialConditions"]=condition_view(task,evidence)
    if task.get("research"):
        view["research"]=task["research"]
    if task["trials"] and not formal_ready(task["trials"],evidence,skip,task.get("conditions")):
        if task.get("signoff") and task["state"]=="待发布":
            view.pop("signoff",None)
            view.update(state="待复验",next="本轮实测依据有变化，发布前请复核。")
        elif task["state"]=="待验收":
            view["state"]="待复验"
            view["reviewHold"]="本轮实测结果或证据尚未核齐，暂不能签收。保留已确认项，核齐后可继续验收。"


def trial_file(f,docs,name):
    f.require(isinstance(name,str) and name.strip() and len(name)<=500 and len(name.splitlines())==1
              and f.public(name,limit=None)==name and not Path(name).is_absolute(),"请使用脱敏的项目相对文件名")
    path=docs.parent/name
    f.require(path.resolve()==path and docs.parent in path.parents
              and not {".git",".."} & set(Path(name).parts)
              and (docs not in path.parents or docs/"evidence"/"files" in path.parents),
              "证据文件不能越界、使用链接或引用工具状态")
    return path


def trial_digest(f,path):
    f.require(path.is_file() and 0<path.stat().st_size<=8*1024*1024,"请提供非空的脱敏报告或日志摘录，最大 8 MiB")
    return f.digest(path.read_bytes())


def trial_status(f, docs, task, *, ledger=None, verified=None):
    """Only a matching, current run with intact artifacts can cover a trial row."""
    rid=task["id"]
    runs=(stored(docs,"trial-runs.json") if ledger is None else ledger).get(rid,[])
    standards=[title.partition(GOAL)[0] for _,title in task["checks"]]
    screens=stored(docs,"screens.json").get(rid,[])
    result=[]
    for i,row in enumerate(task["trials"]):
        last=next((r for r in reversed(runs) if r["environment"]==row[0]),None)
        status="已实测，缺现场截图" if row[1] in ("通过","部分通过","失败") else "暂无现场截图"
        if row[1]=="待复验" and row[3]:
            status="已登记依据，缺现场截图"
        if row[0].startswith("[非页面] "):
            status="暂无文件回执" if row[1]=="未验证" else "未核齐本轮文件证据"
        if last:
            status=last["status"]
            same = last.get("bound",last["trial"])==row
            if "card" in last and last["card"]!=task["cards"].get("trial"+str(i)):
                same=False
            if not last["images"] and status=="已留现场截图":
                status="缺现场截图"
            if "bound" not in last and last["images"] and status=="已留现场截图":
                status="已留图，待核对本轮结果"
            if not same or standards.count(last["standard"])!=1:
                status="记录已变化，待重新核对"
            elif last.get("file"):
                try:
                    path=trial_file(f,docs,last["file"])
                    f.require(row[0].startswith("[非页面] ") and trial_digest(f,path)==last["sha256"],"文件不匹配")
                    status="已核对文件摘要" if "bound" in last else "已留文件，待核对本轮结果"
                    if verified is not None and "bound" in last:
                        verified[row[0]]=dict(run=last["run"],images=[],standard=last["standard"],file=last["file"])
                except (ValueError,OSError):
                    status="证据文件缺失或摘要变化"
            elif last["images"]:
                keys={s["key"] for s in screens if s.get("run")==last["run"] and s["standard"]==last["standard"]}
                try:
                    for key in last["images"]:
                        f.require(key in keys,"截图未关联")
                        screenshot_bytes(f,docs,rid,key)
                    if verified is not None and status in ("已留现场截图","脚本失败，已留现场截图") and "bound" in last:
                        verified[row[0]]=dict(run=last["run"],images=last["images"],standard=last["standard"])
                except (ValueError,OSError):
                    status="截图缺失或已损坏"
        result.append(status)
    return result


def trial_finish(f,docs,task):
    """A complete evidence set never signs off a business acceptance item."""
    runs={}
    ledger=stored(docs,"trial-runs.json")
    statuses=trial_status(f,docs,task,ledger=ledger,verified=runs)
    view={}
    project_results(f,docs,task,view,statuses,runs)
    return finish_from_proofs(task,statuses,runs,view.get("results",[]),ledger.get(task["id"],[]))


def split_candidates(task, results):
    """Find mixed scopes for author review. No inference about business outcomes."""
    mapped = {}
    for row in formal_trials(task):
        ids = trial_items(task, row[0])
        if len(ids) == 1:
            mapped.setdefault(ids[0], []).append(row[1])
    listed = {x["check"] for x in results if x.get("check") and x["state"] != "待复核"}
    for x in results:
        if "standard" in x:
            listed.update(i for i, row in enumerate(task["checks"], 1) if row[1] == x["standard"])
    return [n for n, states in mapped.items() if n not in listed and
            "部分通过" in states and (len(states)>1 or len(task["steps"][n-1])>1)]


def finish_from_proofs(task,statuses,runs,results=(),records=()):
    previous = {r["environment"]:r["standard"] for r in records}
    issues=[]
    proofs=[]
    task=checked_scope(task,statuses)
    skip=past_trials(task)
    standards=[title.partition(GOAL)[0] for _,title in task["checks"]]
    passed_by_item={}
    blocked=set()
    planned={}
    groups={}
    def track(label, number):
        numbers = groups.setdefault(label, [])
        if number not in numbers:
            numbers.append(number)
    for i,(row,status) in enumerate(zip(task["trials"],statuses,strict=True)):
        if row[0] in skip:
            continue
        reasons=[]
        if row[0] in runs:
            run=runs[row[0]]
            proofs.append(dict(number=i+1,item=standards.index(run["standard"])+1,images=len(run["images"])))
            if run.get("file"):
                proofs[-1]["file"]=run["file"]
        if not trial_passed(row,task.get("conditions")) or (status not in PROOFS and row[1]=="部分通过"):
            reasons.append(row[1])
            remaining=task.get("conditions",{}).get(row[0],{}).get("remaining")
            if remaining:
                reasons.append(remaining)
        if "trial"+str(i) not in task["cards"]:
            reasons.append("缺版本、操作和预期")
        if status not in PROOFS:
            reasons.append(status)
        if reasons:
            gap=dict(number=i+1,environment=row[0],reasons=reasons)
            ids=trial_items(task,row[0])
            if row[0] in runs:
                ids=[standards.index(runs[row[0]]["standard"])+1]
            elif row[0] in previous:
                # Stale bindings may hold back a candidate, never grant credit.
                ids = sorted(set(ids) | {n for n, title in enumerate(standards, 1)
                                         if title == previous[row[0]]})
            # Unknown ownership blocks signoff. Only identified candidates block item review.
            blocked.update(ids)
            gap["items"] = ids
            if len(ids) != 1:
                track("待关联", i+1)
            if row[1] == "失败":
                track("实测失败", i+1)
            elif row[1] == "待复验":
                track("待复验", i+1)
            elif row[1] == "未验证":
                track("未验证", i+1)
            elif row[1] == "部分通过":
                track("部分覆盖", i+1)
            if status not in PROOFS and row[1] != "未验证":
                track("证据待核", i+1)
            coverage=task.get("trialCoverage",{}).get(row[0])
            if coverage:
                gap["remaining"]=coverage["remaining"]
            elif len(ids)==1 and row[1]=="未验证" and status in ("暂无现场截图","暂无文件回执"):
                planned[i+1]=ids[0]
            issues.append(gap)
        elif row[1]=="通过" and row[0] in runs:
            passed_by_item.setdefault(standards.index(runs[row[0]]["standard"])+1,[]).append(i+1)
    # An explicit failure or pending choice cannot be hidden by changing its category.
    for item in results:
        # A current, explicitly unfinished sub-result contradicts a broad pass.
        conflict = (item["state"] in ("待验证","部分验证") and item["check"] in passed_by_item
                    and item["trial"] in passed_by_item[item["check"]])
        if (item.get("unresolved") or item["state"]) in ("缺环境","缺数据"):
            track(item.get("unresolved") or item["state"], item["trial"])
            continue
        if not conflict and item["state"] not in ("未达标","待取舍") and not item.get("unresolved"):
            continue
        if item["check"]:
            blocked.add(item["check"])
        if item["trial"]:
            blocked.update(trial_items(task,task["trials"][item["trial"]-1][0]))
        track("分项待核" if conflict else item.get("unresolved") or item["state"], item["trial"])
        gap=next((g for g in issues if g["number"]==item["trial"]),None)
        if gap is None:
            gap=dict(number=item["trial"],items=[item["check"]] if item["check"] else [],environment=task["trials"][item["trial"]-1][0] if item["trial"] else "原实测已变化",reasons=[])
            issues.append(gap)
        gap["reasons"].append(item["state"]+" · "+item["title"])
    ready=bool(formal_trials(task)) and not issues
    result=dict(ready=ready,conclusion="所列实测通过且材料齐全，业务验收仍需单独确认" if ready else
                "实机验收未完成" if formal_trials(task) else "尚无实测记录",gaps=issues,proofs=proofs)
    if groups:
        result["attention"] = groups
    if hint := feasibility(task):
        result["feasibility"] = hint
    if mixed := split_candidates(task, results):
        result["splitReview"] = mixed
    reusable={str(i):passed_by_item[n] for i,n in planned.items() if n in passed_by_item}
    if reusable:
        result["reuse"]=reusable
    if (task.get("state") in ("进行中","待复验","待验收") and not task.get("bin")
            and not task["review"]["openDecisions"] and not task.get("completionStale")):
        available=[i for i in sorted(passed_by_item.keys()-blocked)
                   if all(step[0] for step in task["steps"][i-1])]
        if available and (not ready or task["state"]!="待验收"):
            result["reviewableItems"]=available
    if task.get("trialHistory"):
        result["trialHistory"]={str(i):task["trialHistory"][r[0]]["status"]
                                for i,r in enumerate(task["trials"],1) if r[0] in task["trialHistory"]}
        if ready:
            result["conclusion"]="本次范围实测通过，历史记录保留，业务验收仍需单独确认"
    if task.get("conditions"):
        result["trialConditions"]=condition_view(task,statuses)
        if ready and result["trialConditions"]:
            result["conclusion"]="实测含有条件通过，保留暂缓范围，业务验收仍需单独确认"
    if ready:
        # One acceptance item can have several runs. Count distinct bindings only.
        covered=len({p["item"] for p in proofs})
        result["conclusion"]+=f"。本轮凭据关联 {covered}/{len(standards)} 个验收主项，按原目标核对实际受益范围和例外，不据此认定整体达标"
    return result


def validate_trial_changes(f,docs,task,trials,cards,ledger):
    statuses=trial_status(f,docs,dict(task,trials=trials,cards=cards),ledger=ledger)
    for i,(row,status) in enumerate(zip(trials,statuses,strict=True)):
        if row in task["trials"]:
            continue
        prefix="实测第 "+str(i+1)+" 组 · "
        f.require("trial"+str(i) in cards,prefix+"请同次提交 trial 模板（版本、操作、预期）")
        if row[1]=="未验证":
            continue
        last=next((r for r in reversed(ledger.get(task["id"],[])) if r["environment"]==row[0]),None)
        if last and last.get("bound")==row:
            f.require(last["trial"] in task["trials"],prefix+"不能复用此前实测结果，请重新取证")
        if status in PROOFS:
            continue
        if any(row[:3]==old[:3] for old in task["trials"]) and not (last and last.get("bound")==row):
            f.require(row[1]!="通过",prefix+"仅补引用用 trialRefs，不能用旧回执重新报通过")
        if row[0].startswith("[非页面] "):
            f.require(row[1]!="通过" and re.search(r"缺证：\s*\S",row[3]),
                      prefix+status+"，本轮文件未核齐，不能报通过。其他结果可注明「缺证：具体原因」")
            continue
        f.require(row[1]!="通过",prefix+status+"，不能报通过。用 delivery trial 取证并在依据中附本轮回执")
        f.require(status=="脚本失败，已留现场截图" or re.search(r"缺图：\s*\S",row[3]),
                  prefix+status+"，仅补引用用 trialRefs。新结果请附本轮回执，无法安全留图时在依据写「缺图：具体原因」")


def checkout_stamp(f, checkout):
    return dict(tree=f.data_key(checkout), head=f.git(checkout, "rev-parse", "--verify", "HEAD"),
                branch=f.public(f.git(checkout, "branch", "--show-current")),
                dirty=bool(f.git(checkout, "status", "--porcelain", "--untracked-files=no")))


def browser_script(f,args,checkout):
    from urllib.parse import urlsplit
    interactive=len(args)>=6 and args[5]=="interactive"
    f.require(len(args) in ((7,8) if interactive else (6,7)),
              "用法 delivery trial Rxx 主项序号 实测序号 业务站点 结果区域CSS (脚本路径 | interactive 依赖目录) [额外遮罩CSS]")
    rid,item,number,origin,selector,script,*masks=args
    site=urlsplit(origin)
    f.require(site.scheme in ("http","https") and site.hostname and not site.username and not site.password
              and origin==site.scheme+"://"+site.netloc,"只允许明确的业务站点，不含路径或身份信息")
    f.require(selector.strip() and selector.strip().lower() not in ("body","html","*") and len(selector)<=500,"请限定业务结果区域")
    if interactive:
        folder=(checkout / masks.pop(0)).resolve()
        f.require(folder.is_dir(),"请选择已安装 Playwright 的本机项目目录")
        path=folder/"delivery-interactive.cjs"
    else:
        path=(checkout / script).resolve()
        f.require(path.is_file() and path.suffix in (".js",".cjs",".mjs"),"请提供已核对的本机 Playwright 脚本")
    return path,origin,selector,interactive,masks


def run_trial(f,root,args,*,checkout=None):
    checkout = checkout or root
    import base64
    import subprocess
    import tempfile
    import secrets
    file_mode=len(args)==5 and args[3]=="file"
    if file_mode:
        name=args[4]
        path=trial_file(f,checkout/".delivery",name)
    else:
        path,origin,selector,interactive,masks=browser_script(f,args,checkout)
    rid,item,number=args[:3]
    docs=root/".delivery"
    f.require(re.fullmatch("R[0-9]+",rid) and item.isdecimal() and number.isdecimal(),"请核对需求和序号")
    with f.lock(f.state(root)):
        task=requirements(docs,active_only=True,selected=rid).get(rid)
        f.require(task and 1<=int(item)<=len(task["checks"]) and 1<=int(number)<=len(task["trials"]),"请先核对现行验收项和实测范围")
        row=task["trials"][int(number)-1]
        standards=[title.partition(GOAL)[0] for _,title in task["checks"]]
        standard=standards[int(item)-1]
        f.require(standards.count(standard)==1,"验收项重名，无法确定证据归属")
        record=dict(run=secrets.token_hex(12),standard=standard,environment=row[0],trial=row,
                    at=f.now(),images=[],checkout=checkout_stamp(f, checkout),status="实机取证中，尚未完成")
        card=task["cards"].get("trial"+str(int(number)-1))
        if file_mode:
            record["card"]=card
            f.require(row[0].startswith("[非页面] ") and card and row[0] not in task["research"],
                      "仅已单列的 [非页面] 实测可用文件回执，浏览器范围须保留现场图")
            checksum = trial_digest(f, path)
            if checkout != root:
                # A detached worktree may disappear before review. Keep the exact bytes.
                content = path.read_bytes()
                f.require(f.digest(content) == checksum, "取证期间文件已变化")
                record["source"] = name
                name = f".delivery/evidence/files/{rid}/{record['run']}.bin"
                copy = trial_file(f, docs, name)
                copy.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
                with copy.open("xb") as out:
                    out.write(content)
                copy.chmod(0o600)
            record.update(file=name,sha256=checksum,status="已留文件，待核对本轮结果")
        def save():
            runs=stored(docs,"trial-runs.json")
            entries=runs.setdefault(rid,[])
            for i, previous in enumerate(entries):
                if previous["run"]==record["run"]:
                    entries[i]=record
                    break
            else:
                entries.append(record)
            f.atomic(docs/"state/trial-runs.json",f.encode(runs)+"\n")
        save()
        if file_mode:
            return dict(id=rid,item=int(item),trial=int(number),file=name,sha256=record["sha256"],
                        receipt="[实机 "+record["run"]+"]",status=record["status"],
                        next="按实际版本、操作与结果登记，摘要只校验文件完整性。")
    folder=f.private_dir(root,"tmp")
    folder.mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory(dir=folder) as tmp:
        target=Path(tmp)
        loader=target/"observe.cjs"
        config=dict(script=str(path),origin=origin,selector=selector,mask=masks[0] if masks else "[data-private]")
        loader.write_text("const {script,origin,selector,mask}="+json.dumps(config)+";\n"+TRIAL_JS)
        record["status"]="取证工具未就绪，业务结果未判定"
        try:
            command=(["node","-e","require(process.argv[1]).interactive()",str(loader)] if interactive
                     else ["node","--require",str(loader),str(path)])
            try:
                proc=subprocess.run(command,cwd=checkout)
            except OSError as exc:
                raise ValueError(record["status"]+"。请检查 Node 能否启动") from exc
            with f.lock(f.state(root)):
                current=requirements(docs,active_only=True,selected=rid).get(rid)
                if f.authority(checkout) != root or checkout_stamp(f, checkout)["head"] != record["checkout"]["head"]:
                    record["status"]="取证期间工作树或提交已变化，未关联截图"
                    raise ValueError(record["status"])
                if not current or row not in current["trials"]:
                    record["status"]="实测范围已变更，未关联截图"
                    raise ValueError(record["status"])
                ready=(target/"ready").is_file()
                if ready:
                    record["status"]="取证工具保存中断，业务结果未判定"
                images=sorted(target.glob("*.png"),key=lambda p:p.stat().st_mtime_ns) if ready else []
                for image in images:
                    f.require(image.resolve()==image and image.stat().st_size<=12*1024*1024,"无效截图")
                    receipt=capture(f,root,rid,dict(standard=standard,environment=row[0],
                         action="实机操作 · "+row[0][:140],failed=proc.returncode!=0,
                         png=base64.b64encode(image.read_bytes()).decode()),run=record["run"],checkout=checkout)
                    record["images"].append(receipt["key"])
                if not ready:
                    record["status"]="取证工具未就绪，检查 Node 和 Playwright 依赖，业务结果未判定"
                elif (target/"capture-error").exists() and not record["images"]:
                    record["status"]="取证工具截图异常，业务结果待核对"
                elif record["images"]:
                    record["status"]="脚本失败，已留现场截图" if proc.returncode else "已留现场截图"
                else:
                    record["status"]=("脚本异常，未留图，业务结果待核对" if proc.returncode else
                                      "取证缺图，脚本正常结束，请核对结果区域与关闭时机")
        finally:
            with f.lock(f.state(root)):
                save()
    result=dict(id=rid,item=int(item),trial=int(number),run=record["run"],environment=row[0],images=len(record["images"]),status=record["status"],
                next="本轮尚未登记结果。重读 revision，按实际结果更新实测和模板，再运行 delivery finish "+rid)
    result["finish"]=trial_finish(f,docs,current)
    if record["images"]:
        result["receipt"]="[实机 "+record["run"]+"]"
    if proc.returncode or not record["images"]:
        result["next"]="先核对取证状态与实际断言，不据工具或脚本异常判业务失败。保留已取得的证据。"
        print(f.encode(result),flush=True)
        raise ValueError("取证未完成 · "+record["status"])
    return result


def screenshot_bytes(f, docs, rid, key):
    f.require(re.fullmatch("[0-9a-f]{64}",key),"业务截图摘要无效")
    path = docs/"evidence"/"screens"/rid/(key+".png")
    f.require(path.resolve()==path and path.is_file(), "业务截图缺失或路径无效")
    body = path.read_bytes()
    f.require(f.digest(body)==key, "业务截图摘要变化")
    return body


def capture(f, root, rid, request=None, *, run=None, checkout=None):
    import base64
    import zlib
    docs=root/".delivery"
    task=requirements(docs,active_only=True,selected=rid).get(rid)
    f.require(task and not (docs/"state/manage.pending.json").exists(), "需求已退出或保存未完成")
    standards=[title.partition(GOAL)[0] for _,title in task["checks"]]
    if request is None:
        code="const rid="+json.dumps(rid)+", standards="+json.dumps(standards)+";\n"+CAPTURE_JS
        helper=f.private_dir(root,"tmp")/("capture-"+rid+"-"+f.digest(code.encode())[:12]+".cjs")
        f.require(helper.resolve()==helper,"截图工具路径无效")
        f.atomic(helper,code)
        return dict(helper=str(helper if checkout and checkout != root else helper.relative_to(root)),items=standards)
    f.require(isinstance(request,dict) and type(request.get("failed")) is bool,"缺少操作结果")
    standard=request["standard"]
    f.require(standards.count(standard)==1,"验收标准已变更或重名，请重新核对")
    meta=dict(standard=standard,failed=request["failed"],at=f.now(),checkout=checkout_stamp(f, checkout or root))
    if run:
        meta["run"]=run
    for name in ("action","environment"):
        text=request[name]
        f.require(isinstance(text,str) and 0<len(text.strip())<=180 and len(text.splitlines())==1
                  and f.public(text,limit=None)==text,"环境与操作须为脱敏单行文本")
        meta[name]=text.strip()
    blob=base64.b64decode(request["png"],validate=True)
    f.require(len(blob)<=12*1024*1024 and blob.startswith(b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR"),"需要业务页面 PNG")
    offset=8
    pixels=False
    while offset<len(blob):
        size=int.from_bytes(blob[offset:offset+4],"big")
        end=offset+8+size
        kind=blob[offset+4:offset+8]
        f.require(end+4<=len(blob) and zlib.crc32(blob[offset+4:end])==int.from_bytes(blob[end:end+4],"big"),"截图数据损坏")
        if kind==b"IDAT" and size:
            pixels=True
        offset=end+4
        if kind==b"IEND":
            break
    f.require(pixels and kind==b"IEND" and offset==len(blob),"截图不完整")
    key=f.digest(blob)
    path=docs/"evidence"/"screens"/rid/(key+".png")
    f.require(path.resolve()==path,"业务截图路径无效")
    records=stored(docs,"screens.json")
    path.parent.mkdir(parents=True,exist_ok=True,mode=0o700)
    if path.exists():
        screenshot_bytes(f,docs,rid,key)
    else:
        with path.open("xb") as stream:
            stream.write(blob)
        path.chmod(0o600)
    records.setdefault(rid,[]).append(dict(meta,key=key))
    f.atomic(docs/"state/screens.json",f.encode(records)+"\n")
    return dict(key=key,id=rid)


def editor_view(f, root, *, compact=False):
    rev = managed_revision(f, root)
    token = _view_files.set({})
    try:
        # Hash attachments alongside view preparation, never release an unchecked view.
        with ThreadPoolExecutor(max_workers=2) as pool:
            pending = []
            model = _editor_model(f, root, rev, compact, (pool, pending))
            for job in pending:
                job.result()
    finally:
        _view_files.reset(token)
    if rev != managed_revision(f, root):
        raise StaleEdit("读取期间资料已更新，请重新载入")
    return model


def _editor_model(f, root, rev, compact, checks):
    model = personal_model(f, root, checks)
    config = f.read(f.config_path(root))
    model.update(revision=rev, project=f.public(config["project"]), current=None)
    sources = agent_sources(f, root)
    if sources:
        model["agent"] = agent_view(f, root, sources)
        model["agent"]["pendingEvidence"] = clean_personal(f, evidence_candidates(
            f, root, {t["id"] for t in model["tasks"] if not separated(t)}))
    screens = stored(root/".delivery","screens.json")
    evolution = stored(root/".delivery","evolution.json")
    for task in model["tasks"]:
        if not separated(task):
            task["lint"]=clean_personal(f,lint_task(f,root/".delivery",task))
        task["screens"] = clean_personal(f, screens.get(task["id"],[]))
        events = evolution.get(task["id"], [])
        if compact:
            task["hasTimeline"] = bool(events)
            if sources:
                task["reviews"] = clean_personal(f, [
                    dict(at=e["at"], review=e["review"]) for e in events if e.get("review")])
        else:
            task["timeline"] = clean_personal(f, events)
        folder = requirement_dir(root/".delivery",task["id"])
        if task["decisions"] and not task["review"]["openDecisions"] and not separated(task):
            task["checkDelta"] = checklist_delta(f, task, events)
        retired = set(clean_personal(f, list(retired_texts(events))))
        task["lockedRemoved"] = [i for i,(_,entry) in enumerate(task.get("removed",[]))
                                 if entry[1].partition(GOAL)[0] in retired]
        if any(item["answer"] for item in task["decisions"]):
            task["readingSpec"]=reading_spec(task["spec"])
        task["references"] = spec_references(task["id"], task["spec"])
        task["modified"] = max(path.stat().st_mtime_ns // 1000000
                               for path in (folder/"SPEC.md",check_path(root/".delivery",task["id"])))
    status = f.scan(root)
    model["alerts"] = f.project_view(status["alerts"])
    model["current"] = current_requirement(f, root, status, model)
    return model


def timeline_view(f, root, rid, revision):
    docs = root / ".delivery"
    folder = requirement_dir(docs,rid)
    f.require(re.fullmatch(r"R[0-9]+", rid) and folder.resolve() == folder and folder.is_dir(), "无效需求")
    if revision != managed_revision(f, root):
        raise StaleEdit("资料已更新，请重新载入")
    events = stored(docs, "evolution.json").get(rid, [])
    if revision != managed_revision(f, root):
        raise StaleEdit("读取期间资料已更新，请重新载入")
    return clean_personal(f, events)


# Derived reading views. Only the existing project records participate in business decisions.
def reading_paths(docs, rid):
    if organized(docs):
        folder = requirement_dir(docs,rid)
        return [folder/name for name in ("START.md","OPEN.md","verification.json")] + [
            docs/"history/snapshots"/rid/"snapshot.json"]
    current = docs/"current"/rid
    return [current/name for name in ("START.md","OPEN.md","SPEC.md","verification.json")] + [
        docs/"history"/rid/"snapshot.json"]


def result_summary(rows):
    counts = {}
    for row in rows:
        group = counts.setdefault(row["kind"], {})
        state = row["state"]
        group[state] = group.get(state, 0)+1
    return counts


def reading_text(task, rows):
    rid, title, owner = task["id"], task["title"], task["owner"]
    start = [f"# {rid} · {title} · {task['state']}", owner.get("goal",""), "## 下一步",task["next"]]
    for key in ("implementation","risk"):
        if owner.get(key):
            start.append(("摘要待核 · " if key in task.get("summaryReview",[]) else "")+owner[key])
    if task.get("completionStale"):
        start.append("原完成依据已变化，须复核。")
    for item in task.get("feedback",[]):
        start.append(f"- 主项 {item['item']} 待整改复核 · {item['message']}")
    for item in task["decisions"]:
        if not item["answer"]:
            start.append("- 待决定 · "+item["question"])
    if task.get("pendingNote"):
        start.append(str(task["pendingNote"]))
    if task.get("tradeoff"):
        start.append("取舍 · "+task["tradeoff"]["status"])
    if task.get("signoff"):
        start.append("签收结论 · "+task["signoff"].get("conclusion","见验收回执"))
    start += ["## 分项结果（不代签收）"]
    for kind, counts in result_summary(rows).items():
        start.append(f"- {kind} {sum(counts.values())} 项 · "+ "，".join(f"{s} {n}" for s,n in counts.items()))
    review = sum(r["state"]=="待复核" for r in rows)
    if review:
        start.append(f"合计 {review} 项待复核，按变化核对原依据。")
    held = [r for r in rows if r["state"]=="待验证" and r["note"].startswith("【已决定暂缓】")]
    if held:
        start.append("已登记暂缓，保留未验状态 · "+"、".join(r["title"] for r in held))
    opened = ["# 未结事项 · "+rid]
    for item in task.get("feedback",[]):
        opened.append(f"- 主项 {item['item']} 待整改复核 · {item['message']}")
    for r in rows:
        if r["state"]=="已验证":
            continue
        line = f"- 主项 {r['check'] or '待关联'} · {r['kind']} · {r['state']} · {r['title']} · {r['note']}"
        if r.get("unresolved"):
            line += "（原记录："+r["unresolved"]+"）"
        if r.get("unresolved",r["state"]) in ("未达标","待取舍","失败"):
            start.append(line)
        opened.append(line)
    outside = task.get("externalChecks",[])
    if outside:
        start.append(f"另列 {len(outside)} 项外部条件，不计作通过。")
        opened += ["## 外部条件"]+["- "+r["title"]+" · "+r["reason"] for r in outside]
    opened.append("## 原验收主项 · 未勾选不等于失败")
    for i,(ok,text) in enumerate(task["checks"],1):
        if not ok:
            opened.append(f"- {i}. "+text.partition(GOAL)[0])
    start += ["## 约束", *task["boundaries"].values()]
    spec = task["spec"]
    guide = spec_guide(spec,rid)
    if guide.get("开头摘录"):
        start.append(guide["开头摘录"])
    start.append(f"按需读 OPEN.md、SPEC.md。按主项查 delivery update {rid} --item N，完整原文与原编号见 ../../requirements/{rid}/。")
    contract = [f"# {title}","[完整规格与原始依据](../../requirements/"+rid+"/SPEC.md) · 摘录不替代原文，历史不续权。"]
    if guide.get("开头摘录"):
        contract.append(guide["开头摘录"])
    contract += [owner.get("problem",""),owner.get("goal",""),*task["boundaries"].values()]
    for item in (task.get("needs") or {}).get("items",[]):
        contract.extend(["## "+item["title"],item.get("problem",""),item.get("goal","")])
    for item in task["decisions"]:
        contract.append(f"- {item['key']} {item['question']} · "+(item["answer"] or "待决定"))
    contract += ["## 原文定位"]+[f"- 第 {number} 行 · {label}" for number,label in guide.get("章节起行",[])]
    return tuple("\n".join(filter(None,lines))+"\n" for lines in (start,opened,contract))


def reading_files(f, root, task):
    docs, rid = root/".delivery", task["id"]
    paths = reading_paths(docs,rid)
    snapshot = {k:task[k] for k in ("spec","history","phases","trials","steps","checks","decisions","state","reason") if k in task}
    snapshot["timelineSource"] = ("../../../" if organized(docs) else "../../")+"state/evolution.json"
    def record(data):
        return json.dumps({"generatedBy":"delivery","id":rid,**clean_personal(f,data)},ensure_ascii=False,indent=2)+"\n"
    files = {paths[-1]:record(snapshot)}
    if separated(task):
        return {**files,**dict.fromkeys(paths[:-1])}
    view = {}
    if task["trials"]:
        project_trials(f,docs,task,view)
    rows = view.get("results",[])
    text = reading_text(task, rows)
    for path,body in zip(paths[:-2],text):
        files[path]=clean_personal(f,body)+"\n<!-- delivery:generated · 只读快照，写入或验收前以项目命令复核 -->\n"
    files[paths[-2]]=record(dict(checks=task["checks"],results=rows,
        externalChecks=task.get("externalChecks",[]),feedback=task.get("feedback",[])))
    return files


def publish_reading(f, root, task, journal, pending):
    docs = root/".delivery"
    rid = task["id"]
    edits = {}
    hashes = stored(docs,"reading.json")
    originals = {}
    for path,body in reading_files(f,root,task).items():
        f.require(path.resolve()==path and not path.is_symlink(),"阅读目录不能使用链接")
        before = path.read_bytes() if path.exists() else None
        if before == (body.encode() if body is not None else None):
            continue
        if before is not None:
            expected = hashes.get(rid,{}).get(path.name)
            f.require(expected and f.digest(before)==expected,"阅读文件有独立改动，请先保留并核对 "+path.name)
        originals[path] = before
        edits[path] = body
    if not edits:
        return
    for path,body in edits.items():
        if body is None:
            hashes[rid].pop(path.name,None)
        else:
            hashes.setdefault(rid,{})[path.name]=f.digest(body.encode())
    edits[docs/"state/reading.json"]=json.dumps(hashes,ensure_ascii=False,sort_keys=True)+"\n"
    for path,body in edits.items():
        f.require(path.resolve()==path,"阅读路径异常")
        if path in originals:
            f.require((path.read_bytes() if path.exists() else None)==originals[path],"阅读文件已变化")
        pending["files"][str(path.relative_to(docs))]=dict(
            before=path.read_bytes().decode() if path.exists() else None,
            after=f.digest(body.encode()) if body is not None else None)
    f.save(journal,pending)
    for path,body in edits.items():
        entry=pending["files"][str(path.relative_to(docs))]
        f.require(path.resolve()==path and (path.read_bytes() if path.exists() else None)==
                  (entry["before"].encode() if entry["before"] is not None else None),"阅读文件已变化")
        if body is None:
            path.unlink()
        else:
            f.atomic(path,body)


def recover_edit(f, root):
    """Undo an interrupted save. Never replace divergent third-party edits."""
    journal = f.state(root) / "manage.pending.json"
    f.require(journal.resolve() == journal, "恢复记录不能为链接")
    if not journal.exists():
        return
    data = f.read(journal)
    rid = data["id"]
    f.require(re.fullmatch(r"R[0-9]+", rid) and data["workspace"] == f.project_key(root),
              "恢复记录与项目不匹配")
    docs = root / ".delivery"
    folder = requirement_dir(docs,rid)
    if "move" in data:
        relocate(f,docs,rid,*data["move"])
        folder = requirement_dir(docs,rid)
    f.require(folder.resolve() == folder, "恢复路径不可为链接")
    pending = []
    for name, entry in data["files"].items():
        path = docs / name
        f.require(path in (*reading_paths(docs,rid), docs/"state/reading.json", docs / "CHECKLIST.md", folder / "SPEC.md", check_path(docs,rid), record_path(folder/"CHECKLIST.md"),
                           docs / "state/trial-runs.json", docs / "state/evolution.json", docs / "state/changes.json", docs / "state/removed.json", docs / "state/shelved.json",
                           docs / "state/threads.json")
                  and path.resolve() == path, "恢复路径越界")
        before = entry["before"]
        current = path.read_bytes() if path.exists() else None
        if current == (None if before is None else before.encode()):
            continue
        f.require(entry["after"] is not None or path in reading_paths(docs,rid)[:-1], "恢复删除路径越界")
        f.require((f.digest(current) if current is not None else None) == entry["after"],
                  "中断后原件有其他变动，请先人工核对管理记录")
        f.require(before is not None or path in reading_paths(docs,rid) or (data["new"] and (path.parent == folder or path==check_path(docs,rid))) or path.parent == docs / "state", "不可移除已有原件")
        pending.append((path, before))
    for path, before in reversed(pending):
        if before is None:
            path.unlink()
        else:
            f.atomic(path, before)
    if data["new"] and folder.is_dir():
        folder.rmdir()
        if organized(docs):
            state_dir = check_path(docs,rid).parent
            if state_dir.is_dir() and not any(state_dir.iterdir()):
                state_dir.rmdir()
    journal.unlink()


def commit_edit(f, root, rid, new, changes, request, checkout=None):
    docs = root / ".delivery"
    folder = requirement_dir(docs,rid)
    check = check_path(docs,rid)
    if check in changes and record_path(check) not in changes:
        pack_check(check, changes[check], changes, explicit=new)
    files = {}
    for path, content in changes.items():
        f.require(path.resolve() == path and not path.is_symlink(), "写入路径异常")
        before = path.read_bytes() if path.exists() else None
        if before != content.encode():
            files[str(path.relative_to(docs))] = {
                "before": None if before is None else before.decode(), "after": f.digest(content.encode())
            }
    claims = f.read(f.state(root) / "claims.json", {})
    paths = [".delivery/" + name for name in files if not name.startswith("state/")]
    if organized(docs) and str(check.relative_to(docs)) in files:
        paths.append(f".delivery/requirements/{rid}/CHECKLIST.md")
    supplied = request.get("token")
    matched = False
    for holder in claims.values():
        f.require(holder.get("area") and holder.get("task"), "认领记录不完整")
        covered = [any(p == a or p.startswith(a + "/") for a in holder["area"]) for p in paths]
        owns = bool(supplied and supplied == holder["token"] and holder["tree"] == f.data_key(checkout or root))
        if holder["task"] == rid or any(covered) or owns:
            f.require(owns and all(covered), "写入范围已被认领，请核对持有人和实际文件范围")
            matched = True
    f.require(not supplied or matched, "认领已过期或越界")
    if managed_revision(f, root) != request["revision"]:
        raise StaleEdit("保存前资料已更新，请重新载入")
    journal = f.state(root) / "manage.pending.json"
    f.require(not journal.is_symlink() and not journal.exists(), "上次写入中断，请重新启动管理入口")
    f.require(not new or (not folder.exists() and not check.exists()), "需求目录已存在")
    pending = dict(id=rid,new=new,files=files,workspace=f.project_key(root))
    f.save(journal, pending)
    try:
        if new:
            folder.mkdir(mode=0o700)
        for name, info in files.items():
            path = docs / name
            before = info["before"]
            if (path.resolve() != path or (path.read_bytes() if path.exists() else None)
                    != (None if before is None else before.encode())):
                raise StaleEdit("原件发生变化，已停止保存")
            f.atomic(path, changes[path])
        saved = requirements(docs)
        if rid in saved:
            publish_reading(f,root,saved[rid],journal,pending)
            if organized(docs):
                target=docs/("history" if separated(saved[rid]) else "requirements")/rid
                if target!=folder:
                    f.require(folder.resolve()==folder and target.resolve()==target and not target.exists(),
                              "需求目录已存在或路径异常")
                    pending["move"]=[folder.parent.name,folder.stat().st_ino,check.stat().st_ino]
                    f.save(journal,pending)
                    relocate(f,docs,rid,target.parent.name,*pending["move"][1:])
        journal.unlink()
        if rid in saved and separated(saved[rid]) and not organized(docs):
            current=docs/"current"/rid
            if current.resolve()==current and current.is_dir():
                try:
                    current.rmdir()
                except OSError:
                    pass  # Unmanaged files stay in place.
    except Exception:
        recover_edit(f, root)
        raise


def current_thread():
    import uuid
    value = os.getenv("CODEX_THREAD_ID") or os.getenv("CODEX_SESSION_ID", "")
    try:
        if str(uuid.UUID(value)) == value:
            return value
    except ValueError:
        pass
    return None


NEED_TEMPLATE = dict(title="用户要办成的事", problem="现状", goal="期望",
                     checks=[["场景短名", "操作与对照", "可核实结果"]])
CHOICE_TEMPLATE = ["要你选择的问题", "建议及理由", "两种选择的影响"]


def expand_needs(f, data):
    """Compile one grouped submission into the existing Spec, standards and cards."""
    groups = data["needs"]
    choices = data.get("choices", [])
    f.require(isinstance(groups, list) and groups and isinstance(choices, list)
              and isinstance(data["spec"], str) and data["spec"].strip(), "请提供需求正文、业务目标列表及可选决策列表")
    f.require(not business_needs(data["spec"], [], []) and not (choices and decision_items(data["spec"])),
              "业务目标和决策只需各写一次，请勿同时在正文重复填写")

    def text(value):
        f.require(isinstance(value, str) and value.strip() and len(value.splitlines()) == 1
                  and len(value) <= 1200, "需求、验收及决策字段须为非空单行")
        return value.strip()

    def triple(row, fields):
        f.require(isinstance(row, list) and len(row) == 3, "每项请提供" + "、".join(fields))
        return tuple(map(text, row))

    sections = [data["spec"].strip(), "## 业务需求"]
    cards, standards, seen = [], [], {}
    for group in groups:
        f.require(isinstance(group, dict) and group.keys() - {"examples"} == NEED_TEMPLATE.keys()
                  and isinstance(group["checks"], list) and group["checks"], "每个目标请按 needs 模板提供 title、problem、goal 和 checks")
        examples = group.get("examples", [])
        f.require(isinstance(examples, list), "examples 请用场景示例单行文字列表")
        refs = []
        layers = {}
        for row in group["checks"]:
            kind = "核心业务"
            if isinstance(row, list) and len(row) == 4:
                kind = row[3]
                f.require(kind in LAYERS, "类别请选择核心业务、技术验证或专项场景")
                row = row[:3]
            scene, action, expected = triple(row, CARD_FIELDS["acceptance"])
            ref = scene + "。"
            f.require("｜" not in scene and ref not in refs, "同一目标内场景短名不能重复或含全角竖线")
            refs.append(ref)
            layers.setdefault(kind, []).append(ref)
            if ref in seen:
                f.require(seen[ref] == (action, expected, kind), "不同验收请区分场景短名：" + scene)
                continue
            seen[ref] = (action, expected, kind)
            cards.append(["acceptance", len(standards), scene, action, expected])
            standards.append(ref + expected)
        sections.append(f"### 业务需求 · {text(group['title'])}\n现状：{text(group['problem'])}\n"
                        f"期望：{text(group['goal'])}\n关联验收：" + " ｜ ".join(refs))
        if set(layers) != {"核心业务"}:
            sections.extend(k+"："+" ｜ ".join(v) for k,v in layers.items())
        sections.extend("场景示例：" + text(example) for example in examples)
    if choices:
        sections.append("## 需要负责人决定")
        for number, row in enumerate(choices, 1):
            question, suggestion, impact = triple(row, CHOICE_TEMPLATE)
            sections.append(f"### 决策 D{number:02d} · {question}\n建议：{suggestion}\n影响：{impact}")
    spec = "\n\n".join(sections)
    view = business_needs(spec, [[False, s] for s in standards], [])
    f.require(view and len(view["items"]) == len(groups) and not view["warnings"],
              "业务需求关联不完整，请核对正文格式和场景短名")
    return dict(data, spec=spec, checks=standards, cards=cards)


def grouping_hint(needs):
    items = needs["items"] if needs else []
    if len(items) > 1 and all(len(x["checks"]) == 1 for x in items) and len(
            {x["checks"][0] for x in items}) == len(items):
        return "每个业务目标各对应一项验收。若为同一操作的不同条件，可合并展示并保留各项验收。独立目标无需调整。"


def new_requirement(f, root, data=None):
    """Only the initiating CLI session can link itself. No browser-supplied IDs."""
    docs = root / ".delivery"
    thread = current_thread()
    if data is None:
        revision = managed_revision(f, root)
        active = requirements(docs, active_only=True)
        f.require(revision == managed_revision(f, root), "读取期间项目已变化")
        return dict(revision=revision, canLink=bool(thread), needs=[NEED_TEMPLATE], choices=[CHOICE_TEMPLATE], checkLayers=LAYERS, active=clean_personal(f, {
            rid: dict(title=t["title"], state=t["state"], goal=t["owner"].get("goal", ""))
            for rid, t in active.items()}))
    f.require(thread, "无法识别当前 Codex 会话，请在项目会话中发起，未创建")
    base = {"revision", "title", "spec", "next"}
    f.require(isinstance(data, dict) and set(data) - base in ({"checks"}, {"needs"}, {"needs", "choices"})
              and base <= data.keys(), "请传 revision、title、spec、next 和 needs（可带 choices）或平铺的 checks")
    if "needs" in data:
        data = expand_needs(f, data)
    checks = data["checks"]
    f.require(isinstance(checks, list) and checks and all(isinstance(c,str) for c in checks)
              and len({c.strip() for c in checks}) == len(checks), "请提供不重复的验收项列表")
    request = dict(data, op="create", state="待确认")
    result = edit_requirement(f, root, request, thread=thread)
    needs = business_needs(data["spec"], [[False, c.strip()] for c in checks], [])
    if needs and needs["warnings"]:
        result["needReview"] = needs["warnings"]
    elif not needs:
        result["needReview"] = ["核对是否有独立业务需求，按 delivery template requirement 补充现状、期望和关联验收"]
    elif hint := grouping_hint(needs):
        result["needReview"] = [hint]
    return dict(result, linked=True, state="待确认", total=len(checks))


def spec_guide(spec, rid):
    """Index original lines, without assigning priority to headings or rewriting the contract."""
    lines = spec.rstrip("\n").split("\n")
    headings = []
    intro = []
    fields = ("使用场景：", "交付目标：", *(label+"：" for label in BOUNDARIES.values()))
    fence = ""
    for number, line in enumerate(lines[1:], 2):
        if fence:
            if line.strip().startswith(fence) and not line.strip().strip(fence[0]):
                fence = ""
            continue
        marker = re.match(r" {0,3}(`{3,}|~{3,})", line)
        if marker:
            fence = marker[1]
        elif re.match(r"^#{1,6}\s+", line):
            headings.append([number, line.lstrip("# ").strip()[:60]])
        elif not headings and line.strip() and not line.startswith(fields):
            intro.append(line)
    guide = dict(lines=len(lines), read=f"按需读原文行号 delivery update {rid} --spec-lines 起:止。目录仅定位，历史内容不续权。")
    if intro:
        lead = "\n".join(intro)
        guide["开头摘录"] = lead if len(lead)<=420 else lead[:420]+"…（未完）"
    if headings:
        guide["章节起行"] = headings[:16]
        if len(headings)>16:
            guide["未列章节数"] = len(headings)-16
    return guide


def spec_excerpt(f, spec, span):
    lines = spec.rstrip("\n").split("\n")
    match = re.fullmatch(r"([1-9][0-9]*):([1-9][0-9]*)", span)
    f.require(match, "按 SPEC 原文行号读取，例如 --spec-lines 2:8")
    start, end = map(int, match.groups())
    f.require(start<=end<=len(lines), f"请核对起止行，SPEC 共 {len(lines)} 行")
    return dict(lines=len(lines), span=span, text="\n".join(lines[start-1:end]))


def focus_view(row, rid):
    """Project only current facts. Never infer a pass from a count or a missing link."""
    view = {k:v for k,v in row.items() if k not in {
        "spec","steps","checks","cards","trialRefs","trials","trialEvidence","results",
        "externalChecks","trialHistory","businessScreens","trialEntry","specHash","checkHash"}}
    if row.get("spec"):
        view["specGuide"] = spec_guide(row["spec"], rid)
        for label in ("交付目标","使用场景"):
            match=re.search("^"+label+"：(.+)$",row["spec"],re.M)
            if match:
                view[label]=match[1]
    if row.get("owner"):
        view["owner"]=dict(row["owner"])
        for key,label in (("goal","交付目标"),("problem","使用场景")):
            if label in view and view["owner"].get(key)==view[label]:
                view["owner"].pop(key)
    if row.get("checks"):
        view["items"] = {str(i):row.get("cards",{}).get("acceptance"+str(i-1),[text.partition(GOAL)[0]])[0]
                         for i,(_,text) in enumerate(row["checks"],1)}
    counts = result_summary(row.get("results",[]))
    pending = []
    for item in row.get("results",[]):
        state = item["state"]
        if state!="已验证":
            pending.append([item["check"],item["title"],state])
    if counts:
        view.update(resultCounts=counts, outstanding=pending, reviewTotal=sum(group.get("待复核",0) for group in counts.values()))
    if row.get("externalChecks"):
        view["externalCount"]=len(row["externalChecks"])
    if row.get("trialHistory"):
        view["pastGroups"]=[i for i,r in enumerate(row["trials"],1) if r[0] in row["trialHistory"]]
    if not row.get("trials"):
        view["trials"]=[]
    if row.get("steps"):
        view["openSteps"]=open_steps(row)
    view["details"]=(f"按主项或实测组读标准、当前结果与证据：delivery update {rid} --item N 或 --trial N。"
                     f"主项 0 表示关联待核。子项沿革用 --step N.M，完整资料用 --full。")
    return view


def item_view(f, docs, row, rid, number, by_trial=False):
    trials = row["trials"]
    checks = row["checks"]
    f.require(1<=number<=len(trials if by_trial else checks),"请核对主项或实测组序号，从 1 起算")
    past = row.get("trialHistory",{})
    runs = {x["environment"]:x for x in stored(docs,"trial-runs.json").get(rid,[])}
    standards = [text.partition(GOAL)[0] for _,text in checks]
    links = {}
    for i,(name,*_) in enumerate(trials,1):
        ids = trial_items(row,name)
        if name in runs:
            standard = runs[name]["standard"]
            ids = [standards.index(standard)+1] if standards.count(standard)==1 else []
        links[i]=ids
    items = links[number] if by_trial else [number]
    chosen = [number] if by_trial else [i for i,ids in links.items() if ids==items and trials[i-1][0] not in past]
    view = {k:row[k] for k in ("title","state","boundaries","next","tradeoff","review","pendingNote",
                             "summaryReview","signoff","feedbackGuide") if k in row}
    view["feedback"]=[x for x in row.get("feedback",[]) if x["item"] in items]
    view["items"]={str(n):dict(check=checks[n-1],steps=row["steps"][n-1],
                       card=row.get("cards",{}).get("acceptance"+str(n-1))) for n in items}
    view["results"]=[x for x in row.get("results",[]) if x["trial"] in chosen or not by_trial and x["check"] in items]
    view["groups"]={}
    for n in chosen:
        trial=trials[n-1]
        entry=dict(trial=trial, evidence=row["trialEvidence"][n-1],
                   card=row.get("cards",{}).get("trial"+str(n-1)), refs=row.get("trialRefs",{}).get(str(n),[]))
        for key in ("trialHistory","trialCoverage","trialConditions"):
            if trial[0] in row.get(key,{}):
                entry[key]=row[key][trial[0]]
        view["groups"][str(n)]=entry
    if not items or any(len(ids)!=1 for ids in links.values()):
        view["unmapped"]=[i for i,ids in links.items() if len(ids)!=1 and trials[i-1][0] not in past]
    view["details"]=f"只列当前关联范围，未关联组用 delivery update {rid} --trial N 核对，完整约束用 --full。"
    return view


def resume_view(f, root, rid, link=False, expected_key=None):
    """Read the selected decision brief. Only explicit takeover links this CLI session."""
    docs = root / ".delivery"
    f.require(not (docs / "state/manage.pending.json").exists(), "保存中断，请先运行 delivery manage list")
    task = requirements(docs, active_only=True, selected=rid).get(rid)
    if not task:
        return {"active": {}, "linked": False, "instruction": "不在活动范围，停止接续。"}
    if expected_key is not None:
        f.require(task["review"].get("decisionKey") == expected_key and not task["review"].get("decisionReview"),
                  "推进指令已过期或已核对，未关联会话。请重新打开需求核对。")
    summary = {k:task[k] for k in ("title","state","next","owner","done","development","review","boundaries","phases","trials")}
    project_completion(task,summary)
    project_feedback(task,summary)
    if "decisionKey" not in summary["review"]:
        review=dict(summary["review"])
        review.pop("receiptScope",None)
        for field_name in ("decisionReview","previousReview"):
            if field_name in review:
                review[field_name]="历史说明见 delivery update "+rid
        summary["review"]=review
    if task["orphanCards"]:
        summary["orphanCards"]=task["orphanCards"]
    if task["cards"]:
        summary["owner"]={k:v for k,v in task["owner"].items() if k!="design"}
        for key in ("phases","trials"):
            summary[key]=[row[:2] for row in task[key]]
        summary["templateCount"]=len(task["cards"])
    if task.get("completion"):
        summary["development"]=dict(task["development"],scope="已开发完成，子项含后续验证，不是开发完成率")
    project_trials(f,docs,task,summary)
    if task["trials"]:
        summary["trialEntry"]=TRIAL_ENTRY + ("。trialHistory 仅追溯，不重测、不重问。" if summary.get("trialHistory") else "")
    if task["dependencies"]:
        summary["dependencies"]=task["dependencies"]
    summary["total"] = len(task["checks"])
    summary["pending"] = len(task["review"]["openDecisions"])
    if task["pendingNote"]:
        summary["pendingNote"]=task["pendingNote"]
        summary["pendingScope"]="pending 只统计编号决策，另有待核对原文，未视为已有结论"
    if (any(row[1]=="阻塞" for row in task["phases"]) and not task.get("signoff")
            and f.read(f.config_path(root))["framework"] == "Agent Foundry"):
        summary["remainingReview"] = agent_notice(task) + AGENT_REMAINING
    summary["details"] = "摘要不含完整约束与证据。需要时用 delivery next --id " + rid
    summary["decisions"] = []
    for item in task["decisions"]:
        view=dict(item,alternatives=item["alternatives"][-1:])
        if item["options"]:
            view["alternatives"]=[]
            if item["alternatives"]:
                view["historyCount"]=len(item["alternatives"])
        if item["answer"]:
            view={k:item[k] for k in ("key","question","answer")}
        summary["decisions"].append(view)
    if agent_sources(f, root):
        context = {"agentReview": AGENT_REVIEW}
        peers = {other for row in stored(docs, "threads.json")
                 if not row.get("archived") and rid in row["tasks"]
                 for other in row["tasks"] if other != rid}
        if peers:
            active = set(re.findall(r"^\| (R[0-9]+) \|", personal_text(docs / "CHECKLIST.md"), re.M))
            if peers & active:
                context["同会话需求（核对范围后复用，不继承授权）"] = sorted(peers & active)
        names = evidence_candidates(f, root, [rid]).get(rid)
        if names:
            context["未引用或更新的证据待核"] = names
            context["取证"] = "先核原件和中断状态，已有结果只补引用，不自动重跑或认定通过。"
        recent = stored(docs, "evolution.json").get(rid, [])
        review = next((e for e in reversed(recent) if e.get("review")), None)
        if review:
            context["上次范围记录（仅追溯）"] = [review["at"], review["review"]]
        summary = {**context, **summary}
    summary.update(checks=task["checks"],cards=task["cards"],spec=clean_personal(f, task["spec"]))
    view = focus_view(summary,rid)
    if reading_paths(docs,rid)[0].is_file():
        view["reading"] = f"主仓 {reading_paths(docs,rid)[0].relative_to(root)} 接续，OPEN.md 查缺口，SPEC.md 查契约。快照与实时回执不同时核对原件。"
    data = clean_personal(f, {"active": {rid:view}})
    if not link:
        return data
    thread = current_thread()
    if not thread:
        return dict(data, linked=False, instruction="无法识别当前 Codex 会话，仅返回摘要，未关联。")
    changes = {}
    link_current_thread(f, root, changes, thread, rid, task["title"], resume=True)
    for path, body in changes.items():
        f.atomic(path, body)
    return dict(data, linked=True, added=bool(changes))


def link_current_thread(f, root, changes, thread, rid, title, *, resume=False):
    path = root / ".delivery/state/threads.json"
    f.require(path.resolve() == path and not path.is_symlink(), "会话路径异常")
    records = f.read(path) if path.exists() else []
    f.require(isinstance(records, list), "会话登记格式错误")
    matches = [r for r in records if r["id"] == thread]
    f.require(len(matches) <= 1, "当前会话重复登记")
    if matches:
        record = matches[0]
        f.require(not record["archived"], "会话已归档，不能自动恢复")
        if resume and rid in record["tasks"]:
            return
        f.require(rid not in record["tasks"], "请核对当前会话关联")
        record["tasks"].append(rid)
    else:
        records.append(dict(id=thread, name=("接续 " + rid + " · " if resume else "新建需求 · ") + title, date=f.now()[:10],
                            archived=False, tasks=[rid], basis="本会话接手需求" if resume else "本会话发起新建"))
    changes[path] = f.encode(records) + "\n"


def edit_requirement(f, root, request, *, thread=None, dashboard=False, checkout=None):
    """Called under the project lock. Never accept a file path or evidence from clients."""
    docs = root / ".delivery"
    f.check_layout(root)
    f.require(f.personal(root) and framework_matches(f, root)
              and f.authority(root) == root, "项目绑定已变化")
    revision = request["revision"]
    scoped = checkout is not None and request["op"] == "update" and str(revision).startswith("req-")
    if scoped:
        # Rebase only unrelated activity, under the same lock as the final full-project check.
        baseline = managed_revision(f, root)
        if managed_revision(f, root, request["id"]) != revision:
            raise StaleEdit("本需求已被其他会话修改，请重读核对后再保存")
        request = dict(request, revision=baseline)
    elif managed_revision(f, root) != revision:
        raise StaleEdit("文件已被其他会话修改，请先复制草稿并重新载入")
    tasks = requirements(docs)
    op = request["op"]
    if op=="update" and "trialPatch" in request:
        f.require(request["id"] in tasks,"需求不在活动范围")
        request=dict(request)
        patch=request.pop("trialPatch")
        f.require(not dashboard and isinstance(patch,list) and patch and "trials" not in request
                  and "reframe" not in request, "请单独增量更新已有实测组")
        rows=list(tasks[request["id"]]["trials"])
        changed=set()
        for change in patch:
            f.require(isinstance(change,list) and len(change)==4 and type(change[0]) is int
                      and 1<=change[0]<=len(rows) and change[0] not in changed,"实测组序号无效或重复")
            n=change[0]
            changed.add(n)
            rows[n-1]=[rows[n-1][0],*change[1:]]
        request["trials"]=rows

    def value(key, multiline=False, source=None):
        text = (request if source is None else source)[key]
        f.require(isinstance(text, str) and text.strip() and len(text) <= (100000 if multiline else 1200),
                  "请输入有效内容 " + str(key))
        f.require("\x00" not in text and (multiline or (len(text.splitlines()) == 1 and "## 证据与决定" not in text and "## 验收项" not in text))
                  and all(f.public(line, limit=None) == line for line in text.splitlines())
                  and "敏感内容已省略" not in text, "请使用脱敏文字，单行字段不可换行")
        return text.strip()

    index = docs / "CHECKLIST.md"
    table = personal_text(index)
    new = op == "create"
    if new:
        rid = "R%02d" % (1 + max(int(key[1:]) for key in tasks))
        entries = request["checks"] if thread else [request["check"]]
        task = dict(id=rid, state=value("state"),
                    checks=[[False, value(i, source=entries)] for i in range(len(entries))])
        head = f"# {rid} · 新需求\n\n状态：待开发\n下一步：待确定\n\n"
        history = "\n尚无验收证据。\n"
    else:
        rid = request["id"]
        f.require(rid in tasks, "未知需求")
        task = tasks[rid]
        f.require(task["state"] not in ("已归档", "已撤回"), "正式归档或撤回记录只读")
        if task.get("bin"):
            f.require(op == "restore" or (op == "delete" and task["bin"] == "archive"), "请先恢复需求")
    folder = requirement_dir(docs,rid)
    check, spec = check_path(docs,rid), folder / "SPEC.md"
    if not new:
        head, rest = personal_text(check).split("## 验收项\n", 1)
        original_head = head
        prior_trade = task.get("tradeoff",{})
        if prior_trade.get("status") in TRADE_CHOICES and "context" not in prior_trade:
            legacy_context = decision_context(task,[])
        original_rows = [[c[1], [row[1] for row in g]] for c,g in zip(task["checks"], task["steps"])]
        old_scope, history = rest.split("## 证据与决定\n", 1)
    if op=="update" and "inline" in request:
        f.require(not dashboard and type(request["inline"]) is bool
                  and set(request)<={"op","id","revision","inline","token"}, "只可单独切换清单存储")
        path=record_path(check)
        if request["inline"] and (not path.exists() or path.read_bytes()==_INLINE.encode()):
            return dict(id=rid,revision=revision,unchanged=True)
        changes={check:personal_text(check)}
        if request["inline"]:
            changes[path]=_INLINE
        else:
            pack_check(check,changes[check],changes,explicit=True)
            if changes[check]==check.read_text(encoding="utf-8"):
                return dict(id=rid,revision=revision,unchanged=True)
        commit_edit(f,root,rid,False,changes,request,checkout)
        return dict(id=rid,revision=managed_revision(f,root,rid if scoped else None))
    if op == "priority":
        changes = {index: priority_index(table, rid, request["position"])}
        if changes[index] == table:
            return {"id": rid, "revision": revision, "unchanged": True}
        record_change(f, docs, changes, rid, task, request)
        commit_edit(f, root, rid, False, changes, request)
        return {"id": rid, "revision": managed_revision(f, root)}
    if op in ("create", "edit", "update"):
        for key, label in REPORT.items():
            if key not in request:
                continue
            if op == "edit" and request[key] == "" and task.get("owner", {}).get(key):
                head = re.sub("^" + label + r"：.*\n", "", head, flags=re.M)
                continue
            note = value(key)
            if note == task.get("owner", {}).get(key):
                continue
            pattern = "^" + label + "：.*$"
            line = label + "：" + note
            if re.search(pattern, head, re.M):
                head = re.sub(pattern, lambda _: line, head, flags=re.M)
            else:
                head = head.rstrip() + "\n" + line + "\n\n"
    notes={x["standard"]:dict(at=x["at"],message=x["message"]) for x in task.get("feedback",[])}
    if op=="toggle" and request.get("checked") is True and task["trials"]:
        op="accept"
    if op in ("feedback","signoff","accept"):
        f.require(dashboard,"请从工作台按当前待验收范围操作")
        if op=="signoff":
            f.require(task["state"]=="待验收","整体签收须先满足全部条件")
            require_reviewable(f,docs,task)
        elif task["state"]=="待验收" and (not task["trials"] or trial_finish(f,docs,task)["ready"]):
            if op=="accept":
                require_reviewable(f,docs,task)
        else:
            index=request.get("index")
            f.require(type(index) is int and index+1 in trial_finish(f,docs,task).get("reviewableItems",[]),
                      "本项尚未达到逐项验收条件，请核对实测和开发缺口")
    checks = task["checks"]
    groups = task.setdefault("steps", [[] for _ in checks])
    changes = {}
    if op in ("create", "edit"):
        name = value("title")
        f.require("|" not in name and not any(k != rid and t["title"] == name for k,t in tasks.items()),
                  "需求名称重复或含表格分隔符")
        if thread:
            import unicodedata
            def normalized(title):
                return " ".join(unicodedata.normalize("NFKC",title).casefold().split())
            f.require(all(normalized(t["title"]) != normalized(name) for t in tasks.values()),
                      "已有同名需求，请核对现行及收起的需求")
            link_current_thread(f, root, changes, thread, rid, name)
        state = value("state")
        f.require(state!="待发布" or (not new and task["state"]=="待发布"),
                  "进入待发布请先在工作台确认完成验收")
        if state=="待验收" and task.get("trials"):
            f.require(trial_finish(f,docs,task)["ready"],
                      "实机结果或现场截图未核齐，不能直接改为待验收")
        if state in ("待确认","待开发"):
            f.require(not any(row[1] in ("进行中","已完成") for row in task.get("phases",[])),
                      "已经有实际开发阶段，请先核对阶段依据")
        f.require(state in REQUIREMENT_STATES - {"已完成", "已归档", "已撤回"},
                  "完成与验收归档须单独核实")
        for label, text in [("状态", state), ("下一步", value("next"))]:
            head = re.sub("^" + label + "：.*$", lambda _: label + "：" + text, head, flags=re.M)
        head = re.sub(r"\A# [^\n]*", lambda _: f"# {rid} · {name}", head)
        if new or task["title"] != name:
            if new:
                rows = list(re.finditer(r"^\| R\d+ \|.*$", table, re.M))
                f.require(len(rows) == len(tasks) - len(stored(docs, "shelved.json")), "索引格式异常")
                if not rows:
                    entries = stored(docs, "shelved.json")
                    start = min(pos for group in entries.values() for pos,line in group if line.startswith("| R"))
                    at = len("".join(table.splitlines(keepends=True)[:start]).rstrip("\n"))
                else:
                    at = rows[-1].end()
                line = (f"\n| {rid} | {name} | [Spec](requirements/{rid}/SPEC.md) "
                        f"| [Checklist](requirements/{rid}/CHECKLIST.md) | 待登记 |")
                if organized(docs):
                    line=line.replace(f"[Checklist](requirements/{rid}/CHECKLIST.md)",f"[接续](requirements/{rid}/START.md)")
                changes[index] = table[:at] + line + table[at:]
            else:
                changes[index], count = re.subn(rf"^\| {rid} \|[^|]*\|",
                    lambda _: f"| {rid} | {name} |", table, flags=re.M)
                f.require(count == 1, "索引格式异常")
        if new or "spec" in request:
            changes[spec] = "# " + name + "\n\n" + value("spec", True) + "\n"
            answered = lambda items: [x for x in items if x["answer"] or x["note"] or x["alternatives"]]
            f.require(answered(decision_items(changes[spec])) == answered(task.get("decisions", [])),
                      "已有意见或决定，请在决策区调整")
        elif name != task["title"]:
            changes[spec] = "# " + name + "\n" + task["spec"].split("\n", 1)[1]
    elif op in ("archive", "delete", "restore"):
        if op == "restore":
            f.require(task.get("bin"), "需求未收起")
            task["bin"] = task.pop("previous", "")
            if task["bin"] == "archive" and "archiveAt" in task:
                task["at"] = task.pop("archiveAt")
            if not task["bin"]:
                for key in ("reason", "at", "bin"):
                    task.pop(key, None)
        else:
            if op == "archive":
                task.update(bin="archive", reason=value("reason"))
            else:
                if task.get("bin") == "archive" and task.get("at"):
                    task["archiveAt"] = task["at"]
                task.update(previous=task.get("bin", ""), bin="trash")
            task["at"] = f.now()
    else:
        f.require(task["state"] != "已完成", "请先重新打开已完成需求")
        if op=="signoff":
            f.require(not notes and all(x[0] for x in checks),"请先逐项确认并处理反馈")
            target=request.get("target")
            f.require(target in ("待发布","已完成"),"请选择验收后的状态")
            conclusion=value("conclusion")
            risk=task["owner"].get("risk") or "未登记"
            receipt=dict(at=f.now(),target=target,count=len(checks),conclusion=conclusion,risk=risk,revision=revision,basis=review_basis(task["spec"],checks))
            head=head.rstrip()+"\n验收回执："+json.dumps(receipt,ensure_ascii=False)+"\n\n"
            history+="\n业务验收确认："+json.dumps(receipt,ensure_ascii=False)+"\n"
            head=re.sub("^状态：.*$","状态："+target,head,flags=re.M)
            head=re.sub("^下一步：.*$","下一步："+("业务验收已确认，等待单独授权发布。" if target=="待发布" else "业务验收已确认，交付完成。"),head,flags=re.M)
        elif op in ("note", "decide", "reopen"):
            answer = None if op == "reopen" else value("answer")
            changes[spec], history = apply_decision(f, task["spec"], history, value("key"), op, answer)
        elif op == "update":
            if "issue" in request:
                issue=request["issue"]
                f.require(not dashboard and not task.get("signoff") and isinstance(issue,dict)
                          and set(issue)=={"item","quote"} and type(issue["item"]) is int
                          and 1<=issue["item"]<=len(checks)
                          and set(request)<=({"issue","id","revision","op","token","scopeReview","next",
                                             "progress","groups","phases","cards","trials","trialRefs","trialTargets"} | REPORT.keys()),
                          "请指定未签收需求的主项和当前会话反馈原话")
                n=issue["item"]-1
                standard=checks[n][1].partition(GOAL)[0]
                quote=value("quote",source=issue)
                full=decision_source(f,docs,rid,current_thread(),quote,feedback=True)
                quote=value("quote",source={"quote":full})
                old=notes.get(standard,{}).get("message","")
                if quote not in old.split("\n"):
                    notes[standard]=dict(at=f.now(),message=(old+"\n"+quote).strip())
                    head=re.sub(r"^验收反馈：.*\n","",head,flags=re.M)
                    head=head.rstrip()+"\n验收反馈："+json.dumps(notes,ensure_ascii=False)+"\n\n"
                    history+="\n- "+f.now()+" · "+standard+" · 会话反馈 · "+quote+"\n"
                if checks[n][0]:
                    scope_lines=old_scope.splitlines(keepends=True)
                    line=[i for i,v in enumerate(scope_lines) if v.startswith("- [")][n]
                    old_scope="".join("- [ ]"+v[5:] if i==line else v for i,v in enumerate(scope_lines))
                    checks[n][0]=False
            if "started" in request:
                f.require(request["started"] is True and request.get("implementation")
                          and task["state"] == "待开发" and not task["phases"]
                          and not task["review"]["openDecisions"] and not task["pendingNote"]
                          and not {"phases", "decisionReview", "research", "completion", "reframe",
                                   "decisions", "supplement", "recommendations", "alternatives"} & request.keys(),
                          "仅无阶段、无待定的待开发需求可随实际 implementation 登记 started，已有阶段请更新 phases")
                head = re.sub(r"^状态：.*$", "状态：进行中", head, flags=re.M)
            if "trials" in request:
                trials = validate_trials(request["trials"])
                for row in trials:
                    for i, text in enumerate(row):
                        if text:
                            value(i,source=row)
                f.require({x[0] for x in task["trials"]} <= {x[0] for x in trials} or "reframe" in request,
                          "请保留其他实机范围，退出须说明依据")
                if trials != task["trials"]:
                    head = re.sub(r"^实机验收：.*\n", "", head, flags=re.M)
                    head = head.rstrip()+"\n实机验收："+json.dumps(trials,ensure_ascii=False)+"\n\n"
            if "defer" in request:
                f.require(not dashboard and task["state"] in TRADE_STATES and
                          set(request)<={"op","id","revision","token","defer","scopeReview","next"},
                          "暂缓仅按会话明确决定登记，请先保存实际结果")
                head=defer_trials(f,docs,head,task,request["defer"],value)
                if task["state"] in ("进行中","待复验") and (task.get("completion") or
                        task["phases"] and all(p[1]=="已完成" for p in task["phases"])):
                    if trial_finish(f,docs,task)["ready"]:
                        head=re.sub("^状态：.*$","状态：待验收",head,flags=re.M)
            if "resultAck" in request:
                index=request["resultAck"]
                f.require(dashboard and task["state"] in TRADE_STATES and not task.get("signoff")
                          and set(request)=={"op","id","revision","resultAck"}
                          and type(index) is int and 0<=index<len(task.get("_results",[])),
                          "请从当前工作台逐条核对")
                projected={}
                verified={}
                project_results(f,docs,task,projected,trial_status(f,docs,task,verified=verified),verified)
                item=projected["results"][index]
                f.require(item["kind"]=="核心业务" and item["state"]=="已验证",
                          "仅能确认依据有效的核心业务分项")
                rows=task["_results"]
                if rows[index].pop("confirmed",None) is None:
                    rows[index]["confirmed"]=f.now()
                head=re.sub("^分项结果：.*$",lambda m:"分项结果："+json.dumps(rows,ensure_ascii=False),head,flags=re.M)
            if "results" in request:
                f.require(not dashboard and not task.get("signoff") and
                          set(request)<={"op","id","revision","token","results","scopeReview","next","risk"},
                          "请按当前实测单独整理分项，保留签收和原件")
                head=split_results(f,docs,task,head,request["results"],value)
            if "trialEnvironments" in request:
                f.require(not set(request) & {"trials","research","reframe"},
                          "实测范围和用途请先单独保存，再按新序号分组")
                head=group_trials(f, head, task, request["trialEnvironments"], value)
            if "trialRefs" in request:
                f.require(not set(request)&{"reframe","research"}, "请先核定范围，再补充引用")
                head=append_trial_refs(f,head,request,task,value)
            if "phases" in request:
                phases = validate_phases(request["phases"])
                for row in phases:
                    for i in (0,2):
                        if row[i]:
                            value(i, source=row)
                if task["phases"]:
                    f.require([x[0] for x in phases]==[x[0] for x in task["phases"]] or request.get("reframe"),
                              "调整阶段计划须保留原阶段或提供范围变更依据")
                if phases != task["phases"]:
                    head = re.sub(r"^开发阶段：.*\n", "", head, flags=re.M)
                    head = head.rstrip()+"\n开发阶段："+json.dumps(phases, ensure_ascii=False)+"\n\n"
                    if task["state"] in ("待确认","待开发") and any(x[1] in ("进行中","已完成") for x in phases):
                        head = head.replace("状态："+task["state"]+"\n","状态：进行中\n",1)
            decisions = request.get("decisions", [])
            f.require(isinstance(decisions, list), "决策变更须为列表")
            current = task["spec"]
            seen = set()
            proposals=request.get("recommendations",[])
            f.require(isinstance(proposals,list),"当前建议须为列表")
            for item in proposals:
                fields=("key","proposal","reason","tradeoff")
                f.require(isinstance(item,dict) and set(item)==set(fields),"请提供编号、新建议、依据和影响")
                key,proposal,reason,cost=(value(k,source=item) for k in fields)
                match=next((m for m in DECISION.finditer(current) if m[1]==key),None)
                f.require(match and not match[6] and key not in seen,"仅能更新未决定事项的建议")
                seen.add(key)
                end=match.end()
                options=re.match(r"(?:\n(?:推荐决定|其他选择)：[^\n]+)*",current[end:])[0]
                block=(current[match.start():match.start(3)]+reason+"\n影响："+cost+
                       ("\n阶段意见："+match[5] if match[5] else "")+"\n推荐决定："+proposal)
                current=current[:match.start()]+block+current[end+len(options):]
            for item in decisions:
                f.require(isinstance(item, dict) and set(item) == {"key", "action", "answer"}
                          and item["action"] in ("note", "decide"), "请明确指定决策编号、处理方式和内容")
                key = value("key", source=item)
                f.require(key not in seen, "决策编号重复")
                seen.add(key)
                current, history = apply_decision(f, current, history, key, item["action"],
                                                  value("answer", source=item))
            alternatives = request.get("alternatives", [])
            f.require(isinstance(alternatives,list), "建议对照须为列表")
            for item in alternatives:
                fields = ("key","source","proposal","reason","tradeoff")
                f.require(isinstance(item,dict) and set(item)==set(fields), "请提供对应决策、来源、建议、理由和取舍")
                key,source,proposal,reason,tradeoff = (value(k,source=item) for k in fields)
                target = next((d for d in decision_items(current) if d["key"] == key), None)
                f.require(target and not target["answer"] and proposal != target["suggestion"],
                          "只能对未决定事项提出不同建议")
                extra = (f"### 建议对照 {key} · {source}\n备选建议：{proposal}\n"
                         f"变更理由：{reason}\n取舍：{tradeoff}")
                if extra not in [m[0] for m in ALTERNATIVE.finditer(current)]:
                    current = current.rstrip() + "\n\n" + extra + "\n"
            if "supplement" in request:
                extra = value("supplement", True)
                f.require(not re.search(r"^(?:(?:负责人决定|阶段意见)：|### 建议对照 D)",extra,re.M), "补充说明不能代替负责人决定")
                if extra not in current:
                    current = current.rstrip() + "\n\n" + extra + "\n"
            if current != task["spec"]:
                decision_items(current)
                changes[spec] = current
            history, changed, goals = update_steps(f, task, request, history)
            plan = request.get("phases",task["phases"])
            trials = request.get("trials",task["trials"])
            research=dict(task["research"])
            for row in task["trials"]:
                if row[0] in research:
                    f.require(row in trials, "请保留原调研结果，正式实测另行登记")
            if "research" in request:
                additions=request["research"]
                f.require(isinstance(additions,dict) and additions and task["state"] in ("待开发","待确认")
                          and all(p[1]=="未开始" for p in task["phases"]+plan),
                          "只在开发前登记有依据的调研用途")
                for name in additions:
                    f.require(name in {row[0] for row in trials},"请指定完整实测名称")
                    research[name]=value(name,source=additions)
                if research!=task["research"]:
                    head=re.sub(r"^调研依据：.*\n","",head,flags=re.M)
                    head=head.rstrip()+"\n调研依据："+json.dumps(research,ensure_ascii=False)+"\n\n"
            f.require(set(research)<={r[0] for r in trials},"请保留原调研记录")
            ledger=stored(docs,"trial-runs.json")
            if "trialTargets" in request:
                head = annotate_targets(f, head, ledger.get(rid, []), request["trialTargets"], value)
            bound_runs={}
            if "trials" in request:
                for i,row in enumerate(trials):
                    last=next((r for r in reversed(ledger.get(rid,[])) if r["environment"]==row[0]),None)
                    if (row not in task["trials"] and last and last["trial"] in task["trials"] and (last["images"] or last.get("file")) and "bound" not in last and
                            "[实机 "+last["run"]+"]" in row[3]):
                        last["bound"]=row
                        bound_runs[i]=last
            if plan and ("phases" in request or "trials" in request) and task["state"] in ("进行中","待复验","待验收","待开发","待确认"):
                state = "进行中"
                if all(x[1]=="已完成" for x in plan):
                    proof=trial_status(f,docs,dict(task,trials=trials,checks=checks),ledger=ledger)
                    complete=formal_ready(trials,proof,research.keys() | task.get("trialHistory",{}).keys(),task.get("conditions"))
                    state = "待验收" if complete else "待复验"
                if any(x[1] in ("进行中","已完成","待复验","阻塞") for x in plan):
                    head = re.sub("^状态：.*$", "状态："+state, head, flags=re.M)
            if "next" in request:
                head = re.sub("^下一步：.*$", lambda _: "下一步：" + value("next"), head, flags=re.M)
        elif op == "stageDecision":
            trade = task.get("tradeoff", {})
            f.require(dashboard and trade.get("status")=="待负责人决定"
                      and request.get("choice") in TRADE_CHOICES
                      and set(request)=={"op","id","revision","choice"},
                      "仅负责人可在工作台确认当前交付建议")
            trade = dict(trade,status=request["choice"],decidedAt=f.now(),
                         context=decision_context(task,trade.get("items",[])))
            head = trade_record(head,trade)
            history += "\n- "+trade["decidedAt"]+" 负责人交付决定 · "+trade["status"]+" · "+trade["scope"]+" · 未改变原验收标准\n"
        elif op == "add":
            groups.append([])
            checks.append([False, value("text")])
        else:
            i = request["index"]
            removed = task.get("removed", [])
            if op in ("recover","remove"):
                task["removed"] = removed
            f.require(type(i) is int and 0 <= i < len(removed if op == "recover" else checks),
                      "清单项已变化")
            if op == "recover":
                pos, entry = removed.pop(i)
                at = pos - sum(n < pos for n, _ in removed)
                checks.insert(at, entry[:2])
                groups.insert(at, entry[2] if len(entry) > 2 else [])
            elif op == "remove":
                f.require(len(checks) > 1, "至少保留一条验收项")
                # Positions include hidden items so restoration order is immaterial.
                pos = i
                for hidden, _ in sorted(removed):
                    if hidden <= pos:
                        pos += 1
                removed.append([pos, checks.pop(i) + [groups.pop(i)]])
            elif op == "replace":
                text = value("text")
                if text.partition(GOAL)[0] == checks[i][1].partition(GOAL)[0]:
                    checks[i][1] = text
                else:
                    checks[i] = [False, text]
                    for row in groups[i]:
                        row[0] = False
            elif op in ("feedback","accept"):
                standard=checks[i][1].partition(GOAL)[0]
                if op=="feedback":
                    message=value("message")
                    previous=notes.get(standard,{}).get("message","")
                    if message not in previous.split("\n"):
                        notes[standard]=dict(at=f.now(),message=(previous+"\n"+message).strip())
                    checks[i][0]=False
                    action="提出整改 · "+message
                else:
                    checks[i][0]=True
                    action="整改复核通过" if notes.pop(standard,None) else "业务确认通过"
                history+="\n- "+f.now()+" · "+standard+" · "+action+"\n"
                head=re.sub(r"^验收反馈：.*\n","",head,flags=re.M)
                if notes:
                    head=head.rstrip()+"\n验收反馈："+json.dumps(notes,ensure_ascii=False)+"\n\n"
            elif op == "toggle" and type(request["checked"]) is bool:
                checks[i][0] = request["checked"]
            else:
                raise ValueError("未知清单操作")

    if "removed" in task and op != "update":
        removed = stored(docs, "removed.json")
        removed.pop(rid, None)
        if task["removed"]:
            removed[rid] = task["removed"]
        changes[docs / "state/removed.json"] = f.encode(removed) + "\n"
    if op == "update":
        if "reframe" in request:
            f.require(not ({"goals","groups","supplement","alternatives","decisions","recommendations"} & request.keys()), "范围重排请单独核对")
            current, checks, groups, basis = reframe(f, task, request["reframe"], value)
            if current != task["spec"]:
                changes[spec] = current
            scope = render_checks(checks, groups)
        else:
            scope = patch_steps(old_scope, groups, changed, goals)
    else:
        meta = {k: task[k] for k in ("bin", "previous", "reason", "at", "archiveAt") if task.get(k)}
        head = re.sub(r"^管理记录：.*\n", "", head, flags=re.M)
        if meta:
            head += "管理记录：" + json.dumps(meta, ensure_ascii=False) + "\n"
        scope = old_scope if op in ("stageDecision", "edit", "archive", "delete", "restore", "note", "decide", "reopen") else render_checks(checks, groups)
    if new and thread and "cards" in request:
        head = patch_cards(f, head, card_refs(checks, [], []), request["cards"], value, set())
    if not new and (task["cards"] or task["orphanCards"] or "cards" in request):
        final,_=parse_checks(scope,rid)
        invalid={(kind,row[0]) for kind in ("phase","trial") for row in task[kind+"s"]
                 if row not in request.get(kind+"s",task[kind+"s"])}
        refs=card_refs(final,request.get("phases",task["phases"]),request.get("trials",task["trials"]))
        f.require("cards" not in request or op=="update" and request["cards"],"请指定模板变更")
        head=patch_cards(f,head,refs,request.get("cards",[]),value,invalid)
    if op=="update" and "trials" in request:
        final,_=parse_checks(scope,rid)
        cards=read_cards(head,card_refs(final,plan,trials),[])
        validate_trial_changes(f,docs,dict(task,checks=final),trials,cards,ledger)
        if bound_runs:
            for i,run in bound_runs.items():
                run.setdefault("card",cards["trial"+str(i)])
            changes[docs/"state/trial-runs.json"]=f.encode(ledger)+"\n"
    if op=="update" and "trialScope" in request:
        f.require(not dashboard and task["state"] in TRADE_STATES and
                  set(request)<={"op","id","revision","trialScope","scopeReview","next","risk","validation","outcome",
                                 "trials","cards","trialTargets","trialRefs"},
                  "请按现行验收范围核对实测沿革，不同时改动标准")
        current = dict(task,trials=trials,cards=read_cards(head,card_refs(checks,plan,trials),[]))
        head=record_scope(f,docs,head,current,request["trialScope"],value,ledger)
        for row in trials:
            if row[0] in current.get("trialHistory",{}) or row[0] in current.get("trialCoverage",{}):
                f.require(row in task["trials"],"不能将刚改变的结果直接转为历史")
        for key in ("trialHistory","trialCoverage"):
            task[key]=current.get(key,{})
        if request["trialScope"].get("external"):
            history += "\n- "+f.now()+" 按负责人决定移出外部核对分项（未计通过） · "+"、".join(x[0] for x in request["trialScope"]["external"])+"\n"
        if "resolvedProposal" in request["trialScope"]:
            history += "\n- "+f.now()+" 已按会话决定核对原建议范围，未代签收 · "+task["tradeoff"]["scope"]+"\n"
        if task["state"] in ("进行中","待复验","待验收") and (task.get("completion") or
                plan and all(p[1]=="已完成" for p in plan)):
            proof=trial_status(f,docs,current,ledger=ledger)
            state="待验收" if formal_ready(trials,proof,past_trials(current),current.get("conditions")) else "待复验"
            head=re.sub("^状态：.*$","状态："+state,head,flags=re.M)
    if (op=="edit" and request.get("state") in ("进行中","待开发","待确认")) or (op=="update" and request.get("phases")):
        head=re.sub(r"^开发完成依据：.*\n","",head,flags=re.M)
    if "completion" in request:
        f.require(op=="update" and not plan and "decisionReview" not in request and
                  task["state"] in ("进行中","待复验","待验收"),
                  "仅开发中的无阶段需求可登记开发完成，分阶段请更新 phases")
        head=re.sub(r"^开发完成依据：.*\n","",head,flags=re.M)
        state="进行中"
        if request["completion"] is False:
            f.require(task.get("completion") or task.get("completionStale"),"尚未登记开发完成")
        else:
            basis=value("completion")
            final_checks=parse_checks(scope,rid)[0]
            token=review_basis(changes.get(spec,task["spec"]),final_checks)
            head=head.rstrip()+"\n开发完成依据："+token+" "+basis+"\n\n"
            proof=trial_status(f,docs,dict(task,trials=trials,checks=final_checks),ledger=ledger)
            state="待验收" if formal_ready(trials,proof,research.keys() | task.get("trialHistory",{}).keys(),task.get("conditions")) else "待复验"
        head=re.sub("^状态：.*$","状态："+state,head,flags=re.M)
    elif (op=="update" and task.get("completion") and not plan and "trials" in request
          and task["state"] in ("待复验","待验收") and review_basis(changes.get(spec,task["spec"]),parse_checks(scope,rid)[0])==review_basis(task["spec"],task["checks"])):
        proof=trial_status(f,docs,dict(task,trials=trials,checks=parse_checks(scope,rid)[0]),ledger=ledger)
        state="待验收" if formal_ready(trials,proof,research.keys() | task.get("trialHistory",{}).keys(),task.get("conditions")) else "待复验"
        head=re.sub("^状态：.*$","状态："+state,head,flags=re.M)
    if not new and (op == "reopen" or "decisionReview" in request):
        head = re.sub(r"^决策核对：.*\n", "", head, flags=re.M)
    if "decisionReview" in request:
        receipt = request["decisionReview"]
        f.require(not new and op == "update" and "next" in request and isinstance(receipt, dict)
                  and set(receipt) == {"key","summary"} and receipt["key"]
                  and receipt["key"] == task["review"].get("decisionKey")
                  and not {"decisions","phases","trials"} & request.keys(),
                  "请重新核对当前决策、阶段和下一步")
        final_spec = changes.get(spec, task["spec"])
        f.require(decision_answers(decision_items(final_spec)) == decision_answers(task["decisions"])
                  and field(head,"状态") == task["state"], "核对不能替换负责人决定或改变状态")
        key = review_basis(final_spec,parse_checks(scope,rid)[0])
        head = head.rstrip() + "\n决策核对：" + key + " " + value("summary",source=receipt) + "\n\n"
    if not new and op!="signoff" and re.search("^验收回执：",head,re.M):
        signed=task.get("signoff")
        reset=review_reset(request.get("phases",task["phases"]),request.get("trials",task["trials"]),past_trials(task),task.get("conditions"))
        if (not signed or reset or field(head,"状态")!=signed["target"] or
                not all(x[0] for x in checks) or
                review_basis(changes.get(spec,task["spec"]),checks)!=signed["basis"]):
            head=re.sub(r"^验收回执：.*\n","",head,flags=re.M)
            if field(head,"状态") in ("待发布","已完成"):
                head=re.sub("^状态：.*$","状态："+(reset or "待复验"),head,flags=re.M)
                if field(head,"下一步")==field(original_head,"下一步"):
                    head=re.sub("^下一步：.*$","下一步：验收依据有变化，请重新核对。",head,flags=re.M)
    # Upgrade a still-matching legacy decision on the next real edit, never on read.
    if (not new and prior_trade.get("status") in TRADE_CHOICES
            and not prior_trade.get("review") and "context" not in prior_trade
            and (head!=original_head or scope!=old_scope or spec in changes)):
        head = trade_record(head,dict(prior_trade,context=legacy_context))
    if op=="update" and "tradeoff" in request:
        proposal = request["tradeoff"]
        f.require(isinstance(proposal, dict) and set(proposal)-{"items"}==set(TRADE_FIELDS)
                  and field(head,"状态") in TRADE_STATES
                  and not {"reframe","groups","goals","supplement","decisions","decisionReview"} & request.keys(),
                  "请按现行范围说明阶段成果、依据、验证代价、风险和剩余安排")
        fields = {k:value(k,source=proposal) for k in TRADE_FIELDS}
        if "items" in proposal:
            items = proposal["items"]
            f.require(isinstance(items,list) and items and all(type(i) is int and 1<=i<=len(checks) for i in items)
                      and len(set(items))==len(items),"请核对取舍关联的主验收编号，从 1 起且不重复")
            fields["items"] = sorted(items)
        stamp = trade_basis(changes.get(spec,task["spec"]),head,scope,ledger.get(rid,[]))
        old = task.get("tradeoff",{})
        same = all(old.get(k)==fields.get(k) for k in (*TRADE_FIELDS,"items"))
        risk_changed = "risk" in request and value("risk") != task["owner"].get("risk")
        decided = old.get("status") in TRADE_CHOICES
        if decided and not same:
            f.require(old.get("review") or risk_changed,"负责人已决定，须有新的风险或范围变化才重新提出取舍")
        if not same or (not decided and old.get("basis") != stamp):
            trade = dict(fields,basis=stamp,status="待负责人决定",proposedAt=f.now())
            head = trade_record(head,trade)
            history += "\n- "+trade["proposedAt"]+" 阶段交付建议 · "+fields["scope"]+" · 待负责人决定\n"
    if op=="update" and ("trials" in request or task.get("summaryReview")):
        head = review_summary(head, task, request, trials, research)
    changes[check] = head + "## 验收项\n" + scope + "## 证据与决定\n" + history
    unchanged = op == "update" and spec not in changes and changes[check] == personal_text(check)
    if unchanged and "reframe" not in request:
        return {"id": rid, "revision": revision, "unchanged": True}
    if not new:
        current = changes.get(spec, task["spec"])
        if current!=task["spec"] or "phases" in request:
            deps=phase_dependencies(current,request.get("phases",task["phases"]),decision_items(current))
            f.require(not any(x["orphan"] or x["missing"] for x in deps),"请同步核对阶段名称和关联决策编号")
        limits = boundaries(current)
        final_checks, final_groups = parse_checks(scope, rid)
        open_feedback(final_checks,notes)
        rows = [[c[1], [row[1] for row in g]] for c,g in zip(final_checks,final_groups)]
        reshape = op == "update" and "reframe" in request
        if not reshape and task["boundaries"]:
            f.require(limits == task["boundaries"], "已有范围须通过有依据的 reframe 调整")
        refs_only=op=="update" and set(request)<={"op","id","revision","trialRefs","trialTargets","resultAck","results"}
        # A verified report may reopen the affected item, never change its scope.
        feedback_only = op=="update" and "issue" in request and set(request)<={"op","id","revision","token","issue"}
        if not (refs_only or feedback_only) and (task["boundaries"].get("excluded") or limits.get("excluded")) and (
                reshape or current != task["spec"] or rows != original_rows or op == "recover"
                or (op in ("update","edit") and head != original_head)):
            f.require(request.get("scopeReview"), "请逐项核对明确排除内容并说明核对结果")
            value("scopeReview")
        if reshape or current != task["spec"] or rows != original_rows or head != original_head or scope != old_scope:
            journal = stored(docs,"evolution.json")
            retired = retired_texts(journal.get(rid,[]))
            restored = retired & standard_texts(rows)
            event = dict(at=f.now(), action=op, review=value("scopeReview") if request.get("scopeReview") else "",
                         before=original_head, basis=basis if reshape else "")
            if reshape and request["reframe"].get("restoreBasis"):
                event["restoreBasis"] = value("restoreBasis",source=request["reframe"])
            if "phases" in request:
                event["phaseChanges"] = [name+" · "+state for name,state,proof in request["phases"]
                                         if [name,state,proof] not in task["phases"]]
            if scope != old_scope:
                event["before"] += "## 验收项\n"+old_scope
            if restored:
                f.require(reshape and request["reframe"].get("restoreBasis") and
                          limits.get("excluded") != task["boundaries"].get("excluded"),
                          "该标准已退出范围，须先核实负责人反向决定并调整排除边界")
                retired -= restored
            if reshape:
                excluded = request["reframe"].get("excludeTexts",[])
                f.require(isinstance(excluded,list) and all(isinstance(x,str) and x in standard_texts(original_rows)
                          for x in excluded), "明确排除的条目须逐条引用原标准、用户目标或子项原文")
                f.require(limits.get("excluded") or not (excluded or request["reframe"].get("excludeRemoved")),
                          "请在现行范围记录明确排除内容")
                retired.update(excluded)
                for i in request["reframe"].get("excludeRemoved",[]):
                    entry = task["removed"][i][1]
                    retired |= standard_texts([(entry[1], [x[1] for x in entry[2]] if len(entry)>2 else [])])
                f.require(not retired & standard_texts(rows),"排除内容仍在当前验收中")
                if unchanged and retired == retired_texts(journal.get(rid,[])):
                    return {"id": rid, "revision": revision, "unchanged": True}
                event["retired"] = sorted(retired)
            event["summary"] = ({"feedback":"负责人提出整改","accept":"负责人确认验收项","signoff":"业务验收确认"}[op] if op in ("feedback","accept","signoff") else "开发完成登记" if request.get("completion") else "恢复开发" if "completion" in request else "建议更新 · "+ "、".join(x["key"] for x in request["recommendations"]) if op=="update" and request.get("recommendations") else
                                "调研用途登记" if "research" in request else "补记明确排除项" if unchanged else "主验收 %d → %d" % (len(original_rows),len(rows)) if reshape else
                                "分项确认变更" if "resultAck" in request else "整理分项结果" if "results" in request else "核对本次实测范围" if "trialScope" in request else "负责人暂缓实测条件" if "defer" in request else "实机验收更新" if "trials" in request else "补充被测版本" if "trialTargets" in request else "补充实测引用" if "trialRefs" in request else "实测环境分组" if "trialEnvironments" in request else "开发阶段更新" if "phases" in request else "清单更新" if scope!=old_scope else
                                "需求说明更新" if spec in changes else "模板说明更新" if "cards" in request else "摘要更新")
            if current != task["spec"]:
                event["spec"] = task["spec"]
            if op=="stageDecision":
                event["summary"]="负责人决定 · "+trade["status"]
            elif "tradeoff" in request:
                event["summary"]="核对阶段交付建议"
            journal.setdefault(rid,[]).append(event)
            changes[docs/"state/evolution.json"] = f.encode(journal)+"\n"
    stage_index(docs, changes, rid, task, op)
    record_change(f, docs, changes, rid, task, request, checkout)
    commit_edit(f, root, rid, new, changes, request, checkout=checkout)
    result = {"id": rid, "revision": managed_revision(f, root, rid if scoped else None)}
    if op=="update" and "tradeoff" not in request:
        risk_only = not (request.keys() - {"op","id","revision","token","scopeReview","risk","next"})
        risk = request.get("risk") if risk_only else None
        # Only a changed verification summary or transition into completed development.
        summary = ("validation" in request or "outcome" in request) and (
            "risk" in request and request["risk"].strip()!=task["owner"].get("risk"))
        completed = ("phases" in request and plan and all(p[1]=="已完成" for p in plan)
                     and (not task["phases"] or any(p[1]!="已完成" for p in task["phases"])))
        # A completed phase plan or a changed blocked summary can still leave independent work.
        # A field dependency can stay blocked across successive local verification rounds.
        local_complete = ("phases" in request and plan and all(p[1] in ("已完成","阻塞") for p in plan)
                          and any(p[1] not in ("已完成","阻塞") for p in task["phases"]))
        agent_blocked = ((summary or local_complete) and not task.get("tradeoff")
                         and any(p[1]=="阻塞" for p in plan)
                         and f.read(f.config_path(root))["framework"]=="Agent Foundry")
        unresolved = agent_blocked or (completed or (summary and task["state"]=="阻塞")) and any(
            not step[0] for group in final_groups for step in group)
        previous={r["title"]:(r["state"],r["note"]) for r in task.get("_results",[])}
        choice=any(r[3]=="待取舍" and previous.get(r[2])!=(r[3],r[4]) for r in request.get("results",[]))
        if choice or ((summary or completed or agent_blocked) and not task.get("signoff") and
                (unresolved or any(row[0] not in past_trials(task) and not trial_passed(row,task.get("conditions"))
                                   for row in trials))) or (
                (risk or "trials" in request or "phases" in request)
                and consider_tradeoff(task,plan,trials,research,risk)):
            result["considerTradeoff"]=TRADE_ACTION+"。说明解除什么、还卡在哪、能推进到哪一步。"
    return result


def upgrade_index(f, root):
    """Convert pre-0.11 management records under the normal edit lock, one ID at a time."""
    docs = root / ".delivery"
    recover_edit(f, root)
    revision = managed_revision(f, root)
    tasks = requirements(docs)
    for rid, task in tasks.items():
        changes = {}
        check = check_path(docs,rid)
        head, body = personal_text(check).split("## 验收项\n", 1)
        match = re.search(r"^管理记录：(.*)\n", head, re.M)
        if match:
            meta = json.loads(match[1])
            if "removed" in meta:
                removed = stored(docs, "removed.json")
                f.require(rid not in removed, "同一需求有两份恢复记录，请先核实")
                removed[rid] = meta.pop("removed")
                changes[docs / "state/removed.json"] = f.encode(removed) + "\n"
                line = "管理记录：" + json.dumps(meta, ensure_ascii=False) + "\n" if meta else ""
                changes[check] = head[:match.start()] + line + head[match.end():] + "## 验收项\n" + body
        if separated(task):
            stage_index(docs, changes, rid, task, "upgrade")
        if changes:
            commit_edit(f, root, rid, False, changes, {"revision": revision})
            revision = managed_revision(f, root)


def registration(f, root):
    name = "delivery-foundry-" + f.data_key(root)
    return Path.home() / ".local/state/delivery-foundry" / (name + ".json")


def launcher(root, data):
    # A copied folder must not silently open the original project's editor.
    suffix = json.dumps(str(root / ".delivery/dashboard/index.html")).replace("<", "\\u003c")
    return ('<!doctype html><meta charset="utf-8"><meta name="referrer" content="no-referrer">'
            '<title>Delivery Foundry</title>请在原项目打开。迁移后请重新运行 delivery manage enable。'
            f'<script>if(location.protocol==="file:" && decodeURIComponent(location.pathname).endsWith({suffix}))'
            f'location.replace("http://127.0.0.1:{data["port"]}/#key={data["key"]}")</script>')


def systemctl(*args):
    import subprocess
    result = subprocess.run(["systemctl", "--user", *args], capture_output=True)
    if result.returncode:
        raise ValueError("请核实用户 systemd 和本机监听状态 " + " ".join(args))


def unit_files(f, root, data):
    def escape(path):
        text = str(path)
        f.require(not any(ord(c) < 32 for c in text), "目录含控制字符")
        return text.replace("%", "%%").replace(chr(92), chr(92)*2).replace('"', chr(92)+'"')

    folder = Path.home() / ".config/systemd/user"
    name = registration(f, root).stem
    router = Path(data["router"])
    service = ("[Service]\nUMask=0077\nWorkingDirectory=" + escape(root) +
               '\nExecStart=/usr/bin/python3 -IB "' + escape(router).replace("$","$$") +
               '" manage serve\n')
    listener = ("[Socket]\nListenStream=127.0.0.1:" + str(data["port"]) +
                "\n[Install]\nWantedBy=sockets.target\n")
    return {folder / (name + ".service"): service, folder / (name + ".socket"): listener}


def activation(f, root, action):
    import secrets
    import socket
    path = registration(f, root)
    page = root / f.BOARD
    name = path.stem
    f.check_layout(root)
    f.require(path.resolve() == path and page.resolve() == page, "入口路径异常")
    if action == "enable" and page.exists():
        content = personal_text(page)
        f.require(any(marker in content for marker in ("delivery-board-v06", "delivery-board-v07",
                  "delivery-board-v09", "<title>Delivery Foundry</title>请在原项目打开。"))
                  and page.stat().st_nlink == 1, "保留非工作台文件，请先核对入口")
    if not path.exists():
        f.require(action == "enable", "本项目未启用自动启动")
        systemctl("show", "--property=Version")
        recover_edit(f, root)
        requirements(root / ".delivery")
        router = Path(__file__).resolve()
        if router.parent.parent.name in {"delivery", "agent"} and router.parent.parent.parent.name == "codex-delivery":
            router = router.parents[2] / "flow.py"
        else:
            router = router.with_name("flow.py")
        with socket.socket() as probe:
            probe.bind(("127.0.0.1", 0))
            data = dict(port=probe.getsockname()[1], key=secrets.token_urlsafe(32),
                        workspace=f.project_key(root), router=str(router))
        units = unit_files(f, root, data)
        f.require(all(not p.exists() and not p.is_symlink() for p in units), "已有同名服务，未覆盖")
        f.save(path, data)
    else:
        data = f.read(path)
        f.require(type(data["port"]) is int and 1024 <= data["port"] <= 65535
                  and re.fullmatch("[a-zA-Z0-9_-]{43}", data["key"]), "注册信息异常")
        f.require(data["workspace"] == f.project_key(root), "工作区已变化，请核对注册")
        units = unit_files(f, root, data)
    for p, text in units.items():
        f.require(not p.is_symlink() and (not p.exists() or p.read_text() == text), "服务定义已变化")
    if action == "disable":
        systemctl("disable", "--now", name + ".socket")
        systemctl("stop", name + ".service")
        for p in units:
            p.unlink(missing_ok=True)
        systemctl("daemon-reload")
        if page.exists() and page.read_text() == launcher(root, data):
            page.unlink()
        path.unlink()
        return "已停用本项目自动启动"
    if action == "enable":
        upgrade_index(f, root)
        for p, text in units.items():
            if not p.exists():
                f.atomic(p, text)
        systemctl("daemon-reload")
        systemctl("enable", "--now", name + ".socket")
        if page.exists():
            page.chmod(0o600)
        f.atomic(page, launcher(root, data))
        return str(page)
    f.require(all(p.exists() for p in units) and page.read_text() == launcher(root, data)
              and page.stat().st_mode & 0o077 == 0, "工作台入口已变化，请核实后重新启用")
    if action == "serve":
        return data
    systemctl("is-enabled", name + ".socket")
    systemctl("is-active", name + ".socket")
    next_turn(f, root)
    return "matched"


def manage(f, root, args, no_open):
    import fcntl
    import secrets
    import signal
    import sys
    from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

    docs = root / ".delivery"
    if args in (["enable"], ["disable"]):
        f.require(f.git(root,"rev-parse","--show-toplevel") == str(root), "请从项目根启动")
        with f.lock(f.state(root)):
            return activation(f, root, args[0])
    activated = args == ["serve"]
    if not args:
        f.require(registration(f, root).exists(), "请先在个人项目根运行 delivery manage enable")
        return f.dashboard(root, launch=not no_open)
    if args == ["foreground"]:
        f.require(not registration(f, root).exists(), "本项目已启用自动启动")
        args = []
    if args and not activated:
        with f.lock(f.state(root)):
            recover_edit(f, root)
            if args == ["refresh"]:
                tasks = requirements(docs)
                for rid,task in tasks.items():
                    commit_edit(f,root,rid,False,{},{"revision":managed_revision(f,root)})
                return {"refreshed":len(tasks)}
            if args == ["list"]:
                view = editor_view(f, root)
                return {"revision": view["revision"], "current": view["current"],
                        "alerts": view["alerts"], "tasks": [
                            {k: v for k, v in task.items() if k not in ("history", "links", "removed", "timeline", "lockedRemoved", "screens")}
                            for task in view["tasks"] if not separated(task)]}
            if args == ["apply"]:
                return edit_requirement(f, root, json.load(sys.stdin))
            raise ValueError("用法 delivery manage [list | apply | refresh]")
    f.require(f.git(root, "rev-parse", "--show-toplevel") == str(root), "请从主仓根目录启动")
    # Foreground tests use an ephemeral key. Socket activation uses a project registration.
    key = secrets.token_urlsafe(32)
    page = Path(__file__).with_name("board.html").read_text().split("<!-- delivery-manager -->", 1)[1]
    with f.lock(f.state(root)):
        recover_edit(f, root)
        project = f.public(f.read(f.config_path(root))["project"])
    identity = f.project_key(root)

    class Handler(BaseHTTPRequestHandler):
        def setup(self):
            self.request.settimeout(15)
            super().setup()

        def log_message(self, *_):
            pass

        def send(self, status, content, kind="application/json"):
            data = content if isinstance(content, bytes) else json.dumps(content, ensure_ascii=False).encode()
            self.send_response(status)
            self.send_header("Content-Type", kind + "; charset=utf-8")
            self.send_header("Content-Length", str(len(data)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("Referrer-Policy", "no-referrer")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("Content-Security-Policy",
                             "default-src 'none'; script-src 'unsafe-inline'; style-src 'unsafe-inline'; "
                             "connect-src 'self'; img-src blob:; frame-ancestors 'none'; base-uri 'none'; form-action 'none'")
            self.end_headers()
            self.wfile.write(data)

        def do_GET(self):
            post = self.command == "POST"
            if self.headers.get("Host") != host or self.headers.get("Origin", None if post else origin) != origin:
                return self.send(403, "来源不匹配")
            if not post and self.path == "/":
                return self.send(200, page.encode(), "text/html")
            if not secrets.compare_digest(self.headers.get("X-Delivery-Key", "").encode(), key.encode()):
                return self.send(403, "请从本机启动入口重新打开")
            try:
                if not f.personal(root) or f.project_key(root) != identity or not framework_matches(f, root):
                    return self.send(409, "项目已切换，请停止服务")
                if post:
                    length = int(self.headers.get("Content-Length", 0))
                    if self.path != "/edit" or self.headers.get("Content-Type") != "application/json" or not 0 < length <= 512000:
                        return self.send(400, "无效请求或内容过长")
                    request = json.loads(self.rfile.read(length))
                    with f.lock(f.state(root)):
                        result = edit_requirement(f, root, request, dashboard=True)
                    return self.send(200, result)
                if self.path == "/revision":
                    return self.send(200, managed_revision(f, root))
                if self.path == "/model":
                    with f.lock(f.state(root)):
                        model = editor_view(f, root, compact=self.headers.get("X-Delivery-View") == "compact")
                    return self.send(200, model)
                match = re.fullmatch(r"/timeline/(R[0-9]+)/([0-9a-f]{64})", self.path)
                if match:
                    with f.lock(f.state(root)):
                        events = timeline_view(f, root, *match.groups())
                    return self.send(200, events)
                match = re.fullmatch(r"/reference/(R[0-9]+)/(\d+)", self.path)
                if match:
                    return self.send(200, reference_text(f, docs, match[1], int(match[2])))
                match = re.fullmatch(r"/screen/(R[0-9]+)/([0-9a-f]{64})",self.path)
                if match:
                    rid, digest = match.groups()
                    f.require(any(x["key"]==digest for x in stored(docs,"screens.json").get(rid,[])), "未登记截图")
                    return self.send(200,screenshot_bytes(f,docs,rid,digest),"image/png")
                match = re.fullmatch(r"/report/(R[0-9]+)/([0-9a-f]{64})(?:/(\d+))?", self.path)
                if match:
                    with f.lock(f.state(root)):
                        result = result_report(f, docs, *match.groups())
                    return self.send(200, result, "image/png" if match[3] else "application/json")
                match = re.fullmatch(r"/proof/(R[0-9]+)/(\d+)", self.path)
                if match:
                    links = json.loads(personal_text(docs / "state/links.json"))
                    name = list(links[match[1]].values())[int(match[2])]
                    base = docs / "evidence"
                    path = base / name
                    manifest = json.loads(personal_text(base / "manifest.json"))
                    f.require(path.resolve() == path and base / "files" in path.parents
                              and name in manifest and path.is_file(), "无效证据路径")
                    blob = path.read_bytes()
                    f.require(f.digest(blob) == manifest[name], "证据摘要变化")
                    kind = {".png": "image/png", ".jpg": "image/jpeg", ".jpeg": "image/jpeg",
                            ".md": "text/plain", ".csv": "text/plain", ".txt": "text/plain"}.get(path.suffix.lower())
                    f.require(kind, "请从本机原件核对该格式")
                    return self.send(200, blob, kind)
                return self.send(404, "无此入口")
            except StaleEdit as exc:
                return self.send(409, str(exc))
            except (OSError, KeyError, ValueError, TypeError, IndexError, AttributeError) as exc:
                return self.send(400, f.public(exc) if isinstance(exc, ValueError) else "请核对项目文件和操作字段")

        do_POST = do_GET

    if activated:
        import socket
        f.require(os.getenv("LISTEN_PID") == str(os.getpid()) and os.getenv("LISTEN_FDS") == "1",
                  "仅支持本项目用户套接字启动")
        data = activation(f, root, "serve")
        key = data["key"]
        address = ("127.0.0.1", data["port"])
        with ThreadingHTTPServer(address, Handler, bind_and_activate=False) as server:
            server.socket.close()
            server.socket = socket.socket(fileno=3)
            f.require(server.socket.getsockname() == address, "项目端口不匹配")
            host = "127.0.0.1:" + str(data["port"])
            origin = "http://" + host
            server.timeout = 180
            server.daemon_threads = False
            server.handle_timeout = lambda: setattr(server, "idle", True)
            while not getattr(server, "idle", False):
                server.handle_request()
        return "空闲退出"
    launch = docs / "tmp/manage.html"
    guard = launch.with_suffix(".lock")
    f.require(guard.resolve() == guard and launch.resolve() == launch, "启动入口不可为链接")
    guard.parent.mkdir(exist_ok=True, mode=0o700)
    with guard.open("a") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            print("服务已在运行", file=sys.stderr)
            if not no_open and launch.is_file():
                f.open_page(launch)
            return str(launch)
        with ThreadingHTTPServer(("127.0.0.1", 0), Handler) as server:
            host = "127.0.0.1:" + str(server.server_port)
            origin = "http://" + host
            f.atomic(launch, '<!doctype html><meta charset="utf-8"><title>Delivery Foundry</title>'
                     f'<script>location.replace("{origin}/#key={key}")</script>正在打开本机需求工作台')
            launch.chmod(0o600)
            signal.signal(signal.SIGTERM, signal.default_int_handler)
            print(project, "本机工作台", launch, "· Ctrl+C 停止", flush=True)
            try:
                if not no_open:
                    f.open_page(launch)
                server.serve_forever()
            except KeyboardInterrupt:
                pass
            finally:
                launch.unlink(missing_ok=True)
    return "服务已停止"
