"""Validate archive members before extracting; revalidate the delivered metadata and ELF files."""

import argparse
import json
import tarfile
import tempfile
from pathlib import Path

from scripts.common import relative_path, require
from scripts.validate_elf import validate_elf
from scripts.validate_metadata import validate_metadata


def validate_archive(
    path, *, maximum_mb=100, max_glibc="2.38", tag="", resources=(), elf_check=True
):
    path = Path(path)
    require(maximum_mb > 0, "max-archive-size-mb must be positive")
    require(
        path.stat().st_size <= maximum_mb * 1_000_000,
        f"Archive is {path.stat().st_size} bytes; limit is {maximum_mb} MB",
    )
    with tarfile.open(path, "r:gz") as archive:
        members = archive.getmembers()
        names = set()
        by_name = {}
        size = 0
        for member in members:
            name = str(relative_path(member.name))
            require(name not in names, f"Duplicate archive member: {name}")
            require(
                member.isfile() or member.isdir(), f"Unsupported archive link/special file: {name}"
            )
            require(not member.mode & 0o7000, f"Unsafe permission bits: {name}")
            if member.isfile() and member.mode & 0o111:
                require(name.startswith("bin/"), f"Executable outside bin: {name}")
            names.add(name)
            by_name[name] = member
            size += member.size
        require(size <= 4_000_000_000, "Uncompressed archive exceeds 4 GB safety limit")
        require(
            "driver.json" in names and "bin/driver" in names, "Missing driver.json or bin/driver"
        )
        for name in names:
            parents = relative_path(name).parents
            for parent in parents:
                if str(parent) in names:
                    require(by_name[str(parent)].isdir(), f"File used as directory: {parent}")
        # All members are now checked. Copy streams explicitly, never extract tar links or devices.
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            for member in members:
                target = root / str(relative_path(member.name))
                if member.isdir():
                    target.mkdir(parents=True, exist_ok=True)
                else:
                    target.parent.mkdir(parents=True, exist_ok=True)
                    with archive.extractfile(member) as stream, target.open("wb") as out:
                        import shutil

                        shutil.copyfileobj(stream, out)
                    target.chmod(member.mode & 0o777)
            data = validate_metadata(
                root / "driver.json", tag=tag, resources=resources, packaged=True
            )
            allowed_root = {"bin", "config", "data", "driver.json"}
            if data["icon"].startswith("custom:"):
                allowed_root.add(data["icon"].removeprefix("custom:"))
            require(
                all(p.name in allowed_root for p in root.iterdir()),
                "Unsupported root resource: put application files in bin, config, or data",
            )
            elf = validate_elf(root, max_glibc) if elf_check else None
    return {"compressed_bytes": path.stat().st_size, "uncompressed_bytes": size, "elf": elf}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("archive")
    parser.add_argument("--max-size-mb", type=float, default=100)
    parser.add_argument("--max-glibc", default="2.38")
    args = parser.parse_args()
    print(
        json.dumps(
            validate_archive(args.archive, maximum_mb=args.max_size_mb, max_glibc=args.max_glibc),
            indent=2,
        )
    )
