"""Shared validation primitives. No shell evaluation of consumer configuration."""

import json
import re
from pathlib import Path, PurePosixPath


class BuildError(ValueError):
    """An actionable, expected build rejection."""


def require(condition, message):
    if not condition:
        raise BuildError(message)


def relative_path(value):
    require(
        isinstance(value, str)
        and value
        and "\\" not in value
        and not any(ord(char) < 32 for char in value),
        f"Invalid path: {value!r}",
    )
    path = PurePosixPath(value)
    require(not path.is_absolute() and ".." not in path.parts, f"Unsafe path: {value}")
    return path


def contained(root, value):
    path = Path(root) / relative_path(value)
    require(path.resolve().is_relative_to(Path(root).resolve()), f"Path escapes root: {value}")
    return path


def version_tuple(value):
    require(bool(re.fullmatch(r"\d+(?:\.\d+)+", value)), f"Invalid ABI version: {value}")
    return tuple(int(v) for v in value.split("."))


def write_json(path, value):
    Path(path).write_text(json.dumps(value, indent=2) + "\n")
