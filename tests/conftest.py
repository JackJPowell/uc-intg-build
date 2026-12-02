import json

import pytest

from tests.elf_fixture import elf_bytes


@pytest.fixture
def metadata():
    return {
        "driver_id": "example_driver",
        "version": "1.2.3",
        "min_core_api": "0.20.0",
        "name": {"en": "Example"},
        "description": {"en": "Example integration"},
        "developer": {"name": "Example"},
        "icon": "uc:custom",
    }


@pytest.fixture
def distribution(tmp_path, metadata):
    root = tmp_path / "distribution"
    (root / "bin").mkdir(parents=True)
    (root / "driver.json").write_text(json.dumps(metadata))
    executable = root / "bin/driver"
    executable.write_bytes(elf_bytes())
    executable.chmod(0o755)
    return root
