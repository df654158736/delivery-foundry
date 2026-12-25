#!/usr/bin/env python3
"""Guided, local-only scaffold. Existing projects are planned, never overwritten."""
import argparse
import hashlib
import json
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
QUESTIONS = {
    "goal": "Who needs what observable result?",
    "scope": "What is in scope and explicitly out of scope?",
    "constraints": "What are the non-negotiable business/security constraints?",
    "acceptance": "What normal result, negative case and evidence would prove success?",
    "authorization": "What environments/actions are authorized and what needs approval?",
}
CORE_SKILLS = ("goal-driven-development", "goal-aligned-design", "codebase-design")
PROJECT_SKILLS = ("delivery-check", "delivery-update", "delivery-new")
TARGETS = ("AGENTS.md", "docs/spec.md", "docs/CHECKLIST.md", "docs/archive/README.md") + tuple(
    f".agents/skills/{name}/SKILL.md" for name in CORE_SKILLS + PROJECT_SKILLS) + (".agents/delivery-skills.json",)

def inventory(root):
    found = []
    for name in TARGETS:
        if (root / name).exists() or (root / name).is_symlink():
            found.append(name)
    if (root / "docs").is_dir() and not (root / "docs").is_symlink():
        found.extend(str(p.relative_to(root)) for p in sorted((root / "docs").rglob("*.md"))
                     if any(word in p.name.lower() for word in ("spec", "checklist", "prd"))
                     and p.is_file() and not p.is_symlink())
    return sorted(set(found))

def render(answers):
    spec = "# Current spec\n\nDescribe the affected user, their difficulty and the observable improvement before implementation details.\n\n" + "\n\n".join(
        f"## {question}\n\n{answers[key]}" for key, question in QUESTIONS.items()) + "\n"
    checklist = """# Current acceptance and work checklist

Lead with the user-visible result. State observed effects, remaining risks and the next step separately. Record stable ID, conditions, normal entry, expected result, negatives, status, version, coverage and evidence. Keep the historical result when related changes require recheck. No criterion is passed without evidence. Separate permanent acceptance from implementation tasks.

| ID | Acceptance criterion and evidence | State |
| --- | --- | --- |
| AC-001 | See confirmed acceptance in [Spec](spec.md); decompose into independent observable criteria before substantive work | Pending |

## Active work
- Confirm baseline and refine acceptance from Spec without lowering scope; select the highest-value authorized stage.
"""
    copies = {name:(HERE / f"delivery/skills/{name}/SKILL.md").read_text() for name in PROJECT_SKILLS}
    hashes = {name:hashlib.sha256(data.encode()).hexdigest() for name,data in copies.items()}
    return dict(zip(TARGETS, [
        (HERE / "templates/AGENTS.md").read_text(), spec, checklist,
        (HERE / "templates/archive.md").read_text(),
        *((HERE / f"skills/{name}/SKILL.md").read_text() for name in CORE_SKILLS),
        *copies.values(), json.dumps(hashes,indent=2)+"\n"
    ],strict=True))

def validate_answers(data):
    if not isinstance(data, dict) or set(data) != set(QUESTIONS):
        raise ValueError("Provide exactly these fields: " + ", ".join(QUESTIONS))
    if any(not isinstance(v, str) or not v.strip() for v in data.values()):
        raise ValueError("All five answers must be nonempty; use explicit undecided constraints rather than inventing them.")
    return data

def safe_target(root, name):
    p = root / name
    if any(x.is_symlink() for x in [p, *p.parents] if x == root or root in x.parents):
        raise ValueError(f"Symlinked target: {name}")
    if p.exists():
        raise ValueError(f"Existing target: {name}")
    if any(x.exists() and not x.is_dir() for x in p.parents):
        raise ValueError(f"Non-directory parent: {name}")
    return p

def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("mode", choices=["plan", "init"])
    ap.add_argument("root", type=Path)
    ap.add_argument("--answers", type=Path, help="JSON answers from the user; otherwise init asks interactively")
    ap.add_argument("--apply", action="store_true", help="explicitly write files in a new/empty target")
    args = ap.parse_args()
    root = args.root.absolute()
    if root.is_symlink() or (root.exists() and not root.is_dir()):
        ap.error("Target must be a real directory")
    root = root.resolve()
    existing = inventory(root)
    if args.mode == "plan":
        print(json.dumps({"target": str(root), "existing_document_candidates": existing,
                          "questions": QUESTIONS, "new_project_files": (*TARGETS, ".delivery/project.json", ".gitignore"),
                          "adoption": "Use docs/adopt.md; reuse current files; do not run init against existing work."},
                         ensure_ascii=False, indent=2))
        return
    # Existing projects are adopted by the owning agent, not automatically rewritten.
    if root.exists() and any(root.iterdir()):
        ap.error("init requires an empty target. Use plan and docs/adopt.md for existing projects.")
    try:
        answers = validate_answers(json.loads(args.answers.read_text()) if args.answers else
                                   {k: input(q+"\n> ") for k, q in QUESTIONS.items()})
        files = render(answers)
        files[".gitignore"] = '/.delivery/*\n!/.delivery/project.json\n'
        files[".delivery/project.json"] = json.dumps({
            "project": root.name, "scope": root.name, "framework": "Delivery Foundry",
            "goal": "See the confirmed goal in docs/spec.md", "limits": [],
            "rules": ["AGENTS.md"], "checklist": "docs/CHECKLIST.md", "specs": ["docs/spec.md"],
            "focus": [{"id": "AC-001", "title": "Initial acceptance", "anchor": "| AC-001 |",
                       "status": "未启动", "next": "Confirm baseline and decompose acceptance with independent evidence."}],
        }, ensure_ascii=False, indent=2) + "\n"
        paths = {n: safe_target(root, n) for n in files}
    except (OSError, ValueError, EOFError) as exc:
        ap.error(str(exc))
    if not args.apply:
        print("Dry run: " + ", ".join(files) + "\nReview answers; rerun with --apply to create files.")
        return
    from delivery.maintenance import skill_conflicts
    conflicts = skill_conflicts(root)
    if conflicts:
        ap.error("同名 Skill 冲突，未写入 " + ", ".join(conflicts))
    for n, p in paths.items():
        p.parent.mkdir(parents=True, exist_ok=True)
        with p.open("x", encoding="utf-8") as out:
            out.write(files[n])
    print(f"Created {len(files)} files. Review Spec and decompose AC-001 before starting.")
if __name__ == "__main__":
    main()
