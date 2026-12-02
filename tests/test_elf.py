import pytest

from scripts.common import BuildError, version_tuple
from scripts.validate_elf import inspect_elf, validate_elf
from tests.elf_fixture import elf_bytes


def test_numeric_comparison():
    assert version_tuple("2.9") < version_tuple("2.38") < version_tuple("2.100")


def test_version_needs_only(distribution):
    record = inspect_elf(distribution / "bin/driver")
    assert record["versions"]["GLIBC"] == ["2.38"]
    assert "2.99" not in record["versions"]["GLIBC"]
    assert validate_elf(distribution)["maximum_glibc"] == "2.38"


@pytest.mark.parametrize(
    "version,machine,kind,message",
    [
        ("2.39", 183, 3, "exceeds"),
        ("2.38", 62, 3, "AArch64"),
        ("2.38", 183, 1, "unsupported ELF type"),
        ("PRIVATE", 183, 3, "Invalid ABI version"),
    ],
)
def test_rejected(distribution, version, machine, kind, message):
    (distribution / "bin/driver").write_bytes(elf_bytes(version, machine, elf_type=kind))
    with pytest.raises(BuildError, match=message):
        validate_elf(distribution)


def test_every_shared_library(distribution):
    (distribution / "bin/library.so").write_bytes(elf_bytes("2.39"))
    with pytest.raises(BuildError, match="library.so"):
        validate_elf(distribution)


def test_inspection_errors(distribution):
    (distribution / "bin/library.so").write_bytes(b"\x7fELFbroken")
    with pytest.raises(BuildError, match="library.so"):
        validate_elf(distribution)


def test_corrupt_library(distribution):
    (distribution / "bin/library.so").write_text("broken")
    with pytest.raises(BuildError, match="magic"):
        validate_elf(distribution)


def test_missing_driver(distribution):
    (distribution / "bin/driver").unlink()
    with pytest.raises(BuildError, match="Missing executable"):
        validate_elf(distribution)


@pytest.mark.parametrize("namespace,version", [("GLIBCXX", "3.4.99"), ("CXXABI", "TM_1")])
def test_cxx_requirements_are_reported_without_threshold(distribution, namespace, version):
    (distribution / "bin/driver").write_bytes(elf_bytes(version, namespace=namespace))
    assert inspect_elf(distribution / "bin/driver")["versions"][namespace] == [version]
    assert validate_elf(distribution)["maximum_glibc"] == "0.0"
