"""Produce the offline protocol-1 bundle and its reviewable pin."""
import hashlib
import json
from pathlib import Path
import sys
from zipfile import ZipFile, ZipInfo, ZIP_DEFLATED

from router import FILES, version_dir
from install import packaged


def build(out):
    source = Path(__file__).resolve().parent
    version = (source / "VERSION").read_text().strip()
    version_dir(source, version)
    out.mkdir(exist_ok=True, parents=True)
    archive = out / "core.zip"
    with ZipFile(archive, "w") as z:
        for name in (*FILES, "router.py", "install.py"):
            info = ZipInfo(name)
            info.external_attr = 0o100644 << 16
            info.create_system = 3
            z.writestr(info, packaged(name), compress_type=ZIP_DEFLATED)
    pin = dict(source="https://github.com/df654158736/delivery-foundry", protocol=1,
               version=version, sha256=hashlib.sha256(archive.read_bytes()).hexdigest())
    (out / "core.lock.json").write_text(json.dumps(pin, indent=2) + "\n")


if __name__ == "__main__":
    build(Path(sys.argv[1]))
