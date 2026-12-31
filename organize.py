"""Prepare a new personal .delivery from a private backup, never edit the source."""
import argparse
from pathlib import Path
import re
import shutil
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent / "delivery"))
import flow
import maintenance as m


def prepare(source, dest):
    if source.resolve()!=source or dest.resolve()!=dest or source in dest.parents or dest.exists():
        raise ValueError("请指定独立、尚不存在的新目录")
    if m.organized(source) or (source/"state/manage.pending.json").exists() or m.stored(source,"claims.json"):
        raise ValueError("请先核对布局、未完写入和认领")
    tasks = m.requirements(source)
    hashes = m.stored(source,"reading.json")
    outputs = set()
    for rid in tasks:
        for path in m.reading_paths(source,rid):
            if path.is_file():
                if flow.digest(path.read_bytes())!=hashes.get(rid,{}).get(path.name):
                    raise ValueError("阅读资料有独立修改 "+str(path))
                outputs.add(path)
    for p in source.rglob("*"):
        if p.is_symlink() or not (p.is_dir() or p.is_file()):
            raise ValueError("只支持无链接的本地目录")
        if p.is_file() and p.relative_to(source).parts[0] in {"history","current"} and p not in outputs:
            raise ValueError("有独立历史资料，请核对 "+str(p))
    dest.mkdir(mode=0o700)
    for p in source.iterdir():
        if p.name in {"history","current"}:
            continue
        if p.is_dir():
            shutil.copytree(p,dest/p.name)
        else:
            shutil.copy2(p,dest/p.name)
    (dest/"history").mkdir(mode=0o700)
    flow.atomic(dest/"state/layout.json",'{"layout":"active"}\n')
    (dest/"state/reading.json").unlink(missing_ok=True)
    for rid,task in tasks.items():
        folder=dest/"requirements"/rid
        if m.separated(task):
            folder.rename(dest/"history"/rid)
        else:
            check=m.check_path(dest,rid)
            check.parent.mkdir(mode=0o700)
            (folder/"CHECKLIST.md").rename(check)
    def links(text):
        return re.sub(r'\[([^\]]+)\]\(requirements/(R[0-9]+)/CHECKLIST\.md\)',
                      r'[接续](requirements/\2/START.md)',text)
    index=dest/"CHECKLIST.md"
    flow.atomic(index,links(index.read_text()))
    shelf=m.stored(dest,"shelved.json")
    for entries in shelf.values():
        for entry in entries:
            entry[1]=links(entry[1])
    flow.save(dest/"state/shelved.json",shelf)
    if m.requirements(dest)!=tasks:
        raise ValueError("迁移前后需求事实不一致")
    return len(tasks)


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source",type=Path)
    parser.add_argument("destination",type=Path)
    args=parser.parse_args()
    print(prepare(args.source.absolute(),args.destination.absolute()))
