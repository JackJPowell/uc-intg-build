"""Safely materialize PyInstaller trees and create reproducible installation archives."""

import gzip
import hashlib
import os
import shutil
import tarfile
from pathlib import Path

from scripts.common import BuildError, contained, require


def materialize_tree(source, destination):
    source, destination = Path(source).resolve(), Path(destination)
    require(not destination.exists(), f"Destination must be new: {destination}")
    require(not destination.resolve().is_relative_to(source), "Destination is inside source")
    links = 0

    def copy(node, target, ancestors):
        nonlocal links
        if node.is_symlink():
            links += 1
        try:
            resolved = node.resolve(strict=True)
        except (OSError, RuntimeError) as error:
            raise BuildError(f"Broken or recursive link: {node}: {error}") from error
        require(resolved.is_relative_to(source), f"Symlink escapes distribution: {node}")
        if resolved.is_dir():
            require(resolved not in ancestors, f"Recursive directory link: {node}")
            target.mkdir()
            for child in sorted(resolved.iterdir()):
                copy(child, target / child.name, ancestors | {resolved})
            shutil.copystat(resolved, target)
        else:
            require(resolved.is_file(), f"Unsupported special file: {node}")
            shutil.copy2(resolved, target)

    copy(source, destination, set())
    return links


def create_archive(root, output, epoch=0):
    """Stable member order, ownership, timestamps, and gzip header (same inputs/toolchain)."""
    root, output = Path(root), Path(output)
    with output.open("wb") as raw:
        with gzip.GzipFile(filename="", fileobj=raw, mode="wb", mtime=epoch) as compressed:
            with tarfile.open(fileobj=compressed, mode="w", format=tarfile.PAX_FORMAT) as archive:
                for path in sorted(root.rglob("*")):
                    info = archive.gettarinfo(str(path), arcname=str(path.relative_to(root)))
                    require(
                        info.isfile() or info.isdir() or info.issym(), f"Unsupported file: {path}"
                    )
                    info.uid = info.gid = 0
                    info.uname = info.gname = ""
                    info.mtime = epoch
                    info.pax_headers = {}
                    if info.isfile():
                        with path.open("rb") as stream:
                            archive.addfile(info, stream)
                    else:
                        archive.addfile(info)
    return output.stat().st_size


def stage_distribution(distribution, metadata, destination, resources):
    destination = Path(destination)
    destination.mkdir()
    shutil.copytree(distribution, destination / "bin", symlinks=True)
    require((destination / "bin/driver").is_file(), "PyInstaller output must include driver")
    shutil.copy2(metadata, destination / "driver.json")
    for source, target in resources.items():
        dest = contained(destination, target)
        require(not dest.exists(), f"Resource would overwrite packaged content: {target}")
        dest.parent.mkdir(parents=True, exist_ok=True)
        if Path(source).is_dir():
            shutil.copytree(source, dest, symlinks=True)
        else:
            shutil.copy2(source, dest, follow_symlinks=False)
    return destination


def checksum(archive, output):
    archive = Path(archive)
    with archive.open("rb") as stream:
        digest = hashlib.file_digest(stream, "sha256").hexdigest()
    Path(output).write_text(f"{digest}  {archive.name}\n")
    return digest


def tree_size(root):
    return sum(p.stat().st_size for p in Path(root).rglob("*") if p.is_file())


def epoch_from_environment():
    return int(os.environ.get("SOURCE_DATE_EPOCH", "0"))
