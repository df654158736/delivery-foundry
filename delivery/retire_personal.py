"""Seal an already migrated standalone personal directory after offline review."""
from pathlib import Path
import shutil
import hashlib
import sys
import tempfile

import flow


def checksum(path):
    with path.open("rb") as stream:
        digest = hashlib.sha256()
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
        return digest.digest()


def seal(old, reviewed):
    marker = flow.HOME / "trees" / flow.data_key(old) / "moved.json"
    flow.require(marker.resolve()==marker and marker.is_file(), "缺少本机迁移记录")
    dest = Path(flow.read(marker)["root"])
    flow.require(dest.resolve()==dest and old!=dest and flow.authority(dest)==dest
                 and flow.personal(old) and flow.personal(dest)
                 and flow.project_key(old)==flow.project_key(dest)
                 and flow.config_path(old)==old/".delivery/project.json"
                 and not (old/".delivery/project.local.json").exists(), "请核对外置个人目录与迁移目标")
    flow.require(all(x not in y.parents and y not in x.parents and x!=y
                     for x,y in ((old,dest),(old,reviewed),(dest,reviewed))), "备份及项目须相互独立")
    flow.require(all((p/".delivery/CHECKLIST.md").is_file() for p in (old,dest,reviewed)),
                 "请先核对两端清单及快照")
    names = [".delivery", ".artifacts"]
    with flow.lock(flow.state(old)), flow.lock(flow.state(dest)):
        for name in names:
            src = old/name
            snapshot = reviewed/name
            flow.require(src.is_dir() and snapshot.is_dir() and not src.is_symlink()
                         and not snapshot.is_symlink(), "须提供已核对的独立目录快照")
            for path in src.rglob("*"):
                copy = snapshot/path.relative_to(src)
                flow.require(not path.is_symlink() and copy.resolve()==copy, "请先核对链接")
                if path.is_dir() or path==old/".delivery/state/lock":
                    continue
                flow.require(path.is_file() and copy.is_file() and checksum(path)==checksum(copy),
                             "旧资料已变化，请重新核对增量")
                if name==".artifacts":
                    current = dest/path.relative_to(old)
                    flow.require(current.resolve()==current and current.is_file()
                                 and checksum(current)==checksum(path), "目标缺少一致的附件")
        archive = Path(tempfile.mkdtemp(prefix="retired-",dir=reviewed.parent))
        for name in names:
            stub = archive/("stub"+name)
            stub.mkdir(mode=0o700)
            if name==".delivery":
                shutil.copyfile(flow.config_path(old),stub/"project.json")
                (stub/"project.json").chmod(0o400)
        try:
            for name in names:
                (old/name).rename(archive/name)
                (archive/("stub"+name)).rename(old/name)
                (old/name).chmod(0o500)
        except OSError:
            for name in reversed(names):
                if (archive/name).exists():
                    if (old/name).exists():
                        (old/name).chmod(0o700)
                        (old/name).rename(archive/("stub"+name))
                    (archive/name).rename(old/name)
            raise
        return archive


if __name__=="__main__":
    old, reviewed = (Path(p).resolve(strict=True) for p in sys.argv[1:])
    print(seal(old,reviewed))
