"""Validate the documented UC installation metadata (no upstream JSON schema exists)."""

import argparse
import json
import re
import tomllib
from pathlib import Path

import semver
from packaging.version import InvalidVersion, Version
from PIL import Image

from scripts.common import BuildError, contained, relative_path, require


def validate_metadata(path, *, tag="", project=None, resources=None, packaged=False):
    path = Path(path)
    data = json.loads(path.read_text())
    require(isinstance(data, dict), "driver.json must contain an object")
    for key in ("driver_id", "version", "min_core_api", "name", "icon", "description", "developer"):
        require(key in data, f"driver.json: missing required field {key}")
    identity = data["driver_id"]
    require(
        isinstance(identity, str) and re.fullmatch(r"[a-z][a-z0-9_-]{4,}", identity),
        "driver_id must start with a lowercase letter and contain at least 5 lowercase letters, digits, _ or -",
    )
    require(not identity.startswith("uc_"), "driver_id prefix uc_ is reserved by Unfolded Circle")
    require(
        identity not in {"daemon", "backup", "nobody", "systemd", "messagebus", "www-data"},
        f"Reserved system driver_id: {identity}",
    )
    for key in ("version", "min_core_api"):
        try:
            require(isinstance(data[key], str), f"{key} must be a semantic version string")
            semver.Version.parse(data[key])
        except ValueError as error:
            raise BuildError(f"{key} must be a semantic version string: {data[key]!r}") from error
    for key in ("name", "description"):
        require(
            isinstance(data[key], dict)
            and bool(data[key])
            and all(isinstance(v, str) and v.strip() for v in data[key].values()),
            f"{key} must be a nonempty language-to-text object",
        )
    require(
        isinstance(data["developer"], dict)
        and isinstance(data["developer"].get("name"), str)
        and bool(data["developer"]["name"].strip()),
        "developer.name is required",
    )
    if tag:
        require(
            tag.removeprefix("v") == data["version"],
            f"Release tag {tag} does not match driver.json version {data['version']}",
        )
    if project and Path(project).exists():
        metadata = tomllib.loads(Path(project).read_text()).get("project", {})
        if "version" in metadata:
            try:
                require(
                    Version(metadata["version"]) == Version(data["version"]),
                    f"project.version {metadata['version']} differs from driver.json {data['version']}",
                )
            except InvalidVersion as error:
                raise BuildError(f"Cannot compare project and driver versions: {error}") from error
    # The remote always launches bin/driver; executable is not an official metadata field.
    if "executable" in data:
        require(
            data["executable"] in ("driver", "bin/driver"), "executable must resolve to bin/driver"
        )
    icon = data["icon"]
    require(
        isinstance(icon, str)
        and icon.startswith(("uc:", "custom:"))
        and bool(icon.split(":", 1)[1]),
        "icon must use uc: or custom: prefix",
    )
    required = list(resources or [])
    if icon.startswith("custom:"):
        filename = icon.removeprefix("custom:")
        require(
            len(relative_path(filename).parts) == 1, "Custom icon must be an archive-root filename"
        )
        required.append(filename)
        icon_path = contained(path.parent, filename)
        require(icon_path.is_file(), f"Custom icon missing: {icon_path}; map it using resources")
        require(icon_path.stat().st_size <= 16 * 1024, "Custom icon exceeds 16 KB")
        with Image.open(icon_path) as image:
            require(
                image.size == (90, 90) and image.format in ("PNG", "JPEG"),
                "Custom icon must be a 90x90 PNG or JPG",
            )
            image.verify()
    for item in required:
        require(contained(path.parent, item).exists(), f"Required resource missing: {item}")
    if packaged:
        binary = path.parent / "bin/driver"
        require(binary.is_file(), "Packaged executable bin/driver is missing")
        require(binary.stat().st_mode & 0o111, "Packaged bin/driver is not executable")
    return data


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("metadata")
    parser.add_argument("--tag", default="")
    parser.add_argument("--project")
    args = parser.parse_args()
    print(
        json.dumps(validate_metadata(args.metadata, tag=args.tag, project=args.project), indent=2)
    )
