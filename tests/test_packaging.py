import hashlib
import io
import tarfile

import pytest

from scripts.common import BuildError
from scripts.package_integration import checksum, create_archive, materialize_tree
from scripts.validate_archive import validate_archive


def test_end_to_end(distribution, tmp_path):
    (distribution / "bin/lib.so").symlink_to("driver")
    final = tmp_path / "final"
    assert materialize_tree(distribution, final) == 1
    assert not (final / "bin/lib.so").is_symlink()
    archive = tmp_path / "integration.tar.gz"
    create_archive(final, archive)
    report = validate_archive(archive, tag="v1.2.3")
    assert report["elf"]["inspected"] == 2
    assert (
        checksum(archive, tmp_path / "driver.hash")
        == hashlib.sha256(archive.read_bytes()).hexdigest()
    )
    again = tmp_path / "again.tar.gz"
    create_archive(final, again)
    assert archive.read_bytes() == again.read_bytes()


@pytest.mark.parametrize("target", ["missing", "/etc/passwd", "../..", ".", "loop"])
def test_bad_links(distribution, tmp_path, target):
    (distribution / "bin/loop").symlink_to(target)
    with pytest.raises(BuildError):
        materialize_tree(distribution, tmp_path / "final")


def test_directory_link(distribution, tmp_path):
    (distribution / "bin/shared").mkdir()
    (distribution / "bin/shared/data").write_text("hello")
    (distribution / "bin/alias").symlink_to("shared", target_is_directory=True)
    final = tmp_path / "final"
    assert materialize_tree(distribution, final) == 1
    assert (final / "bin/alias/data").read_text() == "hello"


@pytest.mark.parametrize(
    "name,kind",
    [
        ("../escape", tarfile.REGTYPE),
        ("/absolute", tarfile.REGTYPE),
        ("bin/link", tarfile.SYMTYPE),
        ("bin/hardlink", tarfile.LNKTYPE),
        ("bin/fifo", tarfile.FIFOTYPE),
    ],
)
def test_unsafe_archive(tmp_path, name, kind):
    archive = tmp_path / "bad.tar.gz"
    with tarfile.open(archive, "w:gz") as stream:
        member = tarfile.TarInfo(name)
        member.type = kind
        member.linkname = "driver"
        stream.addfile(member, io.BytesIO())
    with pytest.raises(BuildError):
        validate_archive(archive)


def test_limits(distribution, tmp_path):
    archive = tmp_path / "integration.tar.gz"
    create_archive(distribution, archive)
    with pytest.raises(BuildError, match="limit"):
        validate_archive(archive, maximum_mb=0.000001)
    (distribution / "bin/driver").chmod(0o644)
    create_archive(distribution, archive)
    with pytest.raises(BuildError, match="not executable"):
        validate_archive(archive)
    (distribution / "bin/driver").unlink()
    create_archive(distribution, archive)
    with pytest.raises(BuildError, match="Missing"):
        validate_archive(archive)


def test_existing_dot_prefixed_archive_structure(distribution, tmp_path):
    archive = tmp_path / "existing.tar.gz"
    with tarfile.open(archive, "w:gz") as stream:
        stream.add(distribution, arcname=".")
    assert validate_archive(archive)["elf"]["inspected"] == 1
