"""Small genuine ELF64 objects with version-needs sections; no compiler dependency."""

import struct


def elf_bytes(version="2.38", machine=183, *, exported="2.99", elf_type=3, namespace="GLIBC"):
    required_name = f"{namespace}_{version}".encode()
    strings = b"\0libc.so.6\0" + required_name + b"\0GLIBC_" + exported.encode() + b"\0"
    names = b"\0.shstrtab\0.dynstr\0.gnu.version_r\0.gnu.version_d\0.dynamic\0"
    needed = strings.index(required_name)
    defined = strings.rindex(b"GLIBC_" + exported.encode())
    # Elf_Verneed + Elf_Vernaux, followed by a distinct version-definition section.
    needs = struct.pack("<HHIII", 1, 1, 1, 16, 0) + struct.pack("<IHHII", 0, 0, 2, needed, 0)
    definitions = struct.pack("<HHHHIII", 1, 0, 3, 1, 0, 20, 0) + struct.pack("<II", defined, 0)
    dynamic = struct.pack("<QQ", 0x6FFFFFFE, 64 + len(names) + len(strings)) + struct.pack(
        "<QQ", 0, 0
    )
    chunks = [names, strings, needs, definitions, dynamic]
    payload = b"".join(chunks)
    header = struct.pack(
        "<16sHHIQQQIHHHHHH",
        b"\x7fELF\x02\x01\x01" + b"\0" * 9,
        elf_type,
        machine,
        1,
        0,
        0,
        64 + len(payload),
        0,
        64,
        0,
        0,
        64,
        6,
        1,
    )
    sections = bytes(64)
    offset = 64
    for name, kind, link, info, entry_size, chunk in [
        (b".shstrtab", 3, 0, 0, 0, names),
        (b".dynstr", 3, 0, 0, 0, strings),
        (b".gnu.version_r", 0x6FFFFFFE, 2, 1, 0, needs),
        (b".gnu.version_d", 0x6FFFFFFD, 2, 1, 0, definitions),
        (b".dynamic", 6, 2, 0, 16, dynamic),
    ]:
        sections += struct.pack(
            "<IIQQQQIIQQ",
            names.index(name),
            kind,
            0,
            0,
            offset,
            len(chunk),
            link,
            info,
            1,
            entry_size,
        )
        offset += len(chunk)
    return header + payload + sections
