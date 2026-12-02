"""Inspect ELF headers and version *needs*, never version definitions."""

import argparse
import json
from pathlib import Path

from elftools.elf.elffile import ELFFile

from scripts.common import BuildError, require, version_tuple, write_json


def inspect_elf(path):
    with Path(path).open("rb") as stream:
        elf = ELFFile(stream)
        require(
            elf.elfclass == 64 and elf.little_endian and elf.header.e_machine == "EM_AARCH64",
            f"{path}: expected little-endian ELF64 AArch64, found {elf.header.e_machine}",
        )
        require(
            elf.header.e_type in ("ET_EXEC", "ET_DYN"),
            f"{path}: unsupported ELF type {elf.header.e_type}",
        )
        needs = elf.get_section_by_name(".gnu.version_r")
        versions = {"GLIBC": [], "GLIBCXX": [], "CXXABI": []}
        if needs:
            for _, auxiliary in needs.iter_versions():
                for item in auxiliary:
                    name = item.name
                    for prefix in versions:
                        if name.startswith(prefix + "_"):
                            value = name[len(prefix) + 1 :]
                            # GLIBC_PRIVATE and other nonnumeric dependencies cannot be certified.
                            if prefix == "GLIBC":
                                version_tuple(value)
                            versions[prefix].append(value)
        # A damaged/stripped version-needs section must never turn into a silent pass.
        dynamic = elf.get_section_by_name(".dynamic")
        require(
            dynamic is not None
            or not any(p.header.p_type == "PT_DYNAMIC" for p in elf.iter_segments()),
            f"{path}: dynamic ELF has no inspectable dynamic section",
        )
        libraries, paths = [], {}
        if dynamic:
            tags = list(dynamic.iter_tags())
            require(
                not any(t.entry.d_tag == "DT_VERNEED" for t in tags) or needs is not None,
                f"{path}: DT_VERNEED exists but version requirement section is missing",
            )
            for item in tags:
                if item.entry.d_tag == "DT_NEEDED":
                    libraries.append(item.needed)
                for tag, attr in (("DT_RPATH", "rpath"), ("DT_RUNPATH", "runpath")):
                    if item.entry.d_tag == tag:
                        paths[attr] = getattr(item, attr)
        interpreter = [
            p.get_interp_name() for p in elf.iter_segments() if p.header.p_type == "PT_INTERP"
        ]
        return {
            "architecture": elf.header.e_machine,
            "versions": versions,
            "libraries": libraries,
            "interpreter": interpreter,
            **paths,
        }


def validate_elf(root, maximum="2.38", inspector=inspect_elf):
    root = Path(root)
    binary = root / "bin/driver"
    require(binary.is_file() and binary.stat().st_mode & 0o111, "Missing executable bin/driver")
    require(binary.read_bytes()[:4] == b"\x7fELF", "bin/driver must be an ELF executable")
    ceiling = version_tuple(maximum)
    records, errors = [], []
    inspected = 0
    for path in sorted(root.rglob("*")):
        if path.is_symlink():
            errors.append(f"{path}: materialize symlinks before ELF validation")
            continue
        if not path.is_file():
            continue
        try:
            with path.open("rb") as stream:
                magic = stream.read(4)
            if magic != b"\x7fELF":
                require(
                    path.suffix not in (".so", ".o") and ".so." not in path.name,
                    f"{path}: expected ELF but magic is invalid",
                )
                continue
            inspected += 1
            record = {"file": str(path.relative_to(root)), **inspector(path)}
            required = record["versions"]["GLIBC"]
            record["maximum_glibc"] = max(required, key=version_tuple, default="0.0")
            records.append(record)
            require(
                version_tuple(record["maximum_glibc"]) <= ceiling,
                f"{record['file']}: GLIBC_{record['maximum_glibc']} exceeds GLIBC_{maximum}",
            )
            print(f"PASS {record['file']} GLIBC_{record['maximum_glibc']}")
        except Exception as error:
            errors.append(f"{path}: {error}")
    highest = max((r["maximum_glibc"] for r in records), key=version_tuple, default="0.0")
    result = {
        "inspected": inspected,
        "maximum_glibc": highest,
        "highest_files": [r["file"] for r in records if r["maximum_glibc"] == highest],
        "files": records,
        "errors": errors,
    }
    print(json.dumps(result, indent=2))
    require(not errors, "ELF compatibility validation failed:\n" + "\n".join(errors))
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("distribution")
    parser.add_argument("--max-glibc", default="2.38")
    parser.add_argument("--report", default="elf-report.json")
    args = parser.parse_args()
    try:
        write_json(args.report, validate_elf(args.distribution, args.max_glibc))
    except BuildError as error:
        parser.exit(1, str(error) + "\n")
