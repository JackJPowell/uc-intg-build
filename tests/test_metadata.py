import json
import random

import pytest
from PIL import Image

from scripts.common import BuildError
from scripts.validate_metadata import validate_metadata


def test_valid(distribution):
    assert (
        validate_metadata(distribution / "driver.json", tag="v1.2.3", packaged=True)["version"]
        == "1.2.3"
    )


@pytest.mark.parametrize(
    "change",
    [
        {"driver_id": "Bad"},
        {"driver_id": "uc_reserved"},
        {"driver_id": "daemon"},
        {"version": "bad"},
        {"icon": "custom:../bad.png"},
        {"name": "Example"},
        {"developer": {}},
        {"executable": "wrong"},
        {"version": "1.2.3-.."},
        {"version": "1.2.3-01"},
        {"icon": "uc:"},
    ],
)
def test_invalid(distribution, metadata, change):
    metadata.update(change)
    path = distribution / "driver.json"
    path.write_text(json.dumps(metadata))
    with pytest.raises(BuildError):
        validate_metadata(path)


def test_missing_field(distribution, metadata):
    del metadata["driver_id"]
    path = distribution / "driver.json"
    path.write_text(json.dumps(metadata))
    with pytest.raises(BuildError, match="missing required field"):
        validate_metadata(path)


def test_versions(distribution, tmp_path):
    with pytest.raises(BuildError, match="tag"):
        validate_metadata(distribution / "driver.json", tag="v1.2.4")
    project = tmp_path / "pyproject.toml"
    project.write_text('[project]\nversion="1.2.4"\n')
    with pytest.raises(BuildError, match="project.version"):
        validate_metadata(distribution / "driver.json", project=project)


def test_icon(distribution, metadata):
    metadata["icon"] = "custom:example.png"
    path = distribution / "driver.json"
    path.write_text(json.dumps(metadata))
    with pytest.raises(BuildError, match="icon missing"):
        validate_metadata(path)
    Image.new("RGB", (90, 90)).save(distribution / "example.png")
    validate_metadata(path)
    Image.new("RGB", (100, 100)).save(distribution / "example.png")
    with pytest.raises(BuildError, match="90x90"):
        validate_metadata(path)


def test_oversized_icon(distribution, metadata):
    metadata["icon"] = "custom:example.png"
    path = distribution / "driver.json"
    path.write_text(json.dumps(metadata))
    Image.frombytes("RGB", (90, 90), random.Random(42).randbytes(90 * 90 * 3)).save(
        distribution / "example.png"
    )
    with pytest.raises(BuildError, match="16 KB"):
        validate_metadata(path)
