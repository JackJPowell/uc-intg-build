import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

from scripts import pipeline
from scripts.common import BuildError
from scripts.generate_workflows import BOOTSTRAP, ROOT, input_document
from scripts.package_integration import checksum, create_archive
from tests.elf_fixture import elf_bytes


@pytest.fixture
def consumer(tmp_path, monkeypatch):
    source = tmp_path / "consumer"
    shutil.copytree(
        ROOT / "tests/fixtures/minimal",
        source,
        ignore=shutil.ignore_patterns(
            ".venv*", "__pycache__", ".coverage", "coverage.xml", ".ruff_cache"
        ),
    )
    monkeypatch.chdir(source)
    return source


def test_input_docs_current():
    assert (ROOT / "docs/inputs.md").read_text() == input_document()


def test_real_launcher_cannot_be_shadowed(consumer):
    scripts = consumer / "scripts"
    scripts.mkdir()
    (scripts / "__init__.py").write_text('raise RuntimeError("consumer scripts shadowed helpers")')
    environment = {key: value for key, value in os.environ.items() if key != "PYTHONPATH"}
    environment["INPUTS_JSON"] = "{}"
    result = subprocess.run(
        [sys.executable, str(ROOT / "uc_build.py"), "validate"],
        cwd=consumer,
        env=environment,
        capture_output=True,
        text=True,
    )
    assert result.returncode == 0, result.stderr


def test_ci_dependency_isolation(consumer, monkeypatch):
    calls = []
    monkeypatch.setattr(pipeline, "run", lambda *args, **kwargs: calls.append((args, kwargs)))
    pipeline.python_ci({"python-version": "3.14"}, {})
    sync, options = next((args, kw) for args, kw in calls if args[:2] == ("uv", "sync"))
    assert "--locked" in sync and "--no-default-groups" in sync
    assert sync.count("--group") == 2 and "build" not in sync and "dev" not in sync
    assert options["env"]["UV_PROJECT_ENVIRONMENT"].endswith(".venv-ci")
    commands = [args for args, _ in calls if args[:2] == ("uv", "run")]
    assert commands and all("--no-sync" in command for command in commands)
    assert (consumer / "uv.lock").exists()


@pytest.mark.parametrize("mode", ["uv", "requirements"])
def test_all_quality_checks_can_be_disabled(consumer, monkeypatch, mode):
    if mode == "requirements":
        (consumer / "requirements.txt").write_text("")
        (consumer / "requirements-build.txt").write_text("pyinstaller>=6.18\n")
        for group in ("test", "lint", "typing"):
            (consumer / f"requirements-{group}.txt").write_text("deliberately-invalid-package\n")
    calls = []
    monkeypatch.setattr(pipeline, "run", lambda *args, **kwargs: calls.append(args))
    pipeline.python_ci(
        {"dependency-mode": mode, "run-tests": False, "run-lint": False, "run-type-check": False},
        {},
    )
    assert not any(arg in ("pytest", "ruff", "mypy", "ty") for command in calls for arg in command)
    if mode == "uv":
        assert "--group" not in next(command for command in calls if command[:2] == ("uv", "sync"))
    else:
        install = next(command for command in calls if command[:3] == ("uv", "pip", "install"))
        assert not any(
            "requirements-test" in arg or "requirements-lint" in arg or "requirements-typing" in arg
            for arg in install
        )


def test_requirements_project_needs_no_uv_files(consumer, monkeypatch):
    (consumer / "uv.lock").unlink()
    (consumer / "pyproject.toml").unlink()
    (consumer / "requirements.txt").write_text("example==1.0\n")
    (consumer / "requirements-build.txt").write_text("pyinstaller==6.18\n")
    (consumer / "requirements-test.txt").write_text("pytest==9.0\npytest-cov==7.0\n")
    calls = []
    monkeypatch.setattr(pipeline, "run", lambda *args, **kwargs: calls.append((args, kwargs)))
    pipeline.python_ci({}, {})
    install, kwargs = next((args, kw) for args, kw in calls if args[:3] == ("uv", "pip", "install"))
    assert str(consumer / "requirements.txt") in install
    assert str(consumer / "requirements-test.txt") in install
    assert str(consumer / "requirements-build.txt") not in install
    assert kwargs["env"]["UV_PROJECT_ENVIRONMENT"].endswith(".venv-ci")
    pytest_command = next(args for args, _ in calls if "pytest" in args)
    assert "--no-project" in pytest_command and "--no-sync" in pytest_command
    assert not any(args[:2] in (("uv", "lock"), ("uv", "sync")) for args, _ in calls)
    build_env = {"UV_PROJECT_ENVIRONMENT": str(consumer / ".venv-build")}
    pipeline.prepare_environment({}, {}, "3.14", build_env, ["build"])
    build_install = calls[-1][0]
    assert str(consumer / "requirements-build.txt") in build_install
    assert str(consumer / "requirements-test.txt") not in build_install


def test_custom_requirements_paths(consumer):
    (consumer / "runtime.lock").write_text("")
    assert pipeline.requirement_files(
        {"dependencies": {"runtime": ["runtime.lock"]}}, ["runtime"]
    ) == [str(consumer / "runtime.lock")]


def test_invalid_dependency_mode():
    with pytest.raises(BuildError, match="dependency-mode"):
        pipeline.dependency_mode({"dependency-mode": "unknown"})


def test_native_package_injection_rejected():
    with pytest.raises(BuildError, match="package name"):
        pipeline.install_native({"packaging": {"native-packages": ["libffi-dev; echo wrong"]}})


@pytest.mark.parametrize("explicit,expected", [("3.14", "3.14"), ("", "3.13")])
def test_full_build_orchestration(consumer, tmp_path, monkeypatch, explicit, expected):
    (consumer / ".python-version").write_text("3.13\n")
    calls = []

    def execute(*args, **kwargs):
        calls.append((args, kwargs))
        if "PyInstaller" in args:
            destination = Path(args[args.index("--distpath") + 1]) / "driver"
            destination.mkdir(parents=True)
            (destination / "driver").write_bytes(elf_bytes())
            (destination / "driver").chmod(0o755)
            (destination / "alias.so").symlink_to("driver")

    monkeypatch.setattr(pipeline, "run", execute)
    monkeypatch.setattr(
        pipeline.subprocess, "check_output", lambda *args, **kwargs: "test-version\n"
    )
    monkeypatch.setenv("RUNNER_TEMP", str(tmp_path))
    pipeline.build(
        {
            "integration-name": "example",
            "python-version": explicit,
            "pyinstaller-args": '["--exclude-module", "tkinter"]',
        },
        {"packaging": {"pyinstaller-args": ["--strip"]}},
    )
    command = next(args for args, _ in calls if "PyInstaller" in args)
    assert command[-4:-1] == ("--strip", "--exclude-module", "tkinter")
    report = json.loads((consumer / "release-assets/build-report.json").read_text())
    assert report["elf"]["maximum_glibc"] == "2.38"
    assert report["symlinks_processed"] == 1
    sync, options = next((args, kw) for args, kw in calls if args[:2] == ("uv", "sync"))
    assert sync[-2:] == ("--python", expected)
    assert "test" not in sync and "lint" not in sync and "--no-default-groups" in sync
    assert options["env"]["UV_PROJECT_ENVIRONMENT"].endswith(".venv-build")
    pipeline.verify_artifact({}, {}, {"tag": "v1.2.3"})
    archive = next((consumer / "release-assets").glob("*.tar.gz"))
    archive.write_bytes(archive.read_bytes() + b"tampered")
    with pytest.raises(BuildError, match="checksum"):
        pipeline.verify_artifact({}, {}, {"tag": "v1.2.3"})


@pytest.mark.parametrize("hosted", [False, True])
def test_downloaded_hash_verified(distribution, tmp_path, monkeypatch, hosted):
    monkeypatch.chdir(tmp_path)
    monkeypatch.delenv("UC_SOURCE_SHA", raising=False)
    if hosted:
        monkeypatch.setenv("GITHUB_SHA", "a" * 40)
        monkeypatch.setenv("GITHUB_REPOSITORY", "owner/example")
    else:
        monkeypatch.delenv("GITHUB_SHA", raising=False)
        monkeypatch.delenv("GITHUB_REPOSITORY", raising=False)
    assets = tmp_path / "release-assets"
    assets.mkdir()
    archive = assets / "example.tar.gz"
    create_archive(distribution, archive)
    digest = checksum(archive, assets / "example.hash")
    (assets / "build-report.json").write_text(
        json.dumps(
            {
                "sha256": digest,
                "source_commit": os.environ.get("GITHUB_SHA", ""),
                "source_repository": os.environ.get("GITHUB_REPOSITORY", ""),
                "source_directory": ".",
            }
        )
    )
    pipeline.verify_artifact({}, {}, {"tag": "v1.2.3"})
    (assets / "example.hash").write_text("wrong")
    with pytest.raises(BuildError, match="checksum file"):
        pipeline.verify_artifact({}, {}, {"tag": "v1.2.3"})


@pytest.mark.parametrize(
    "references,success",
    [
        (
            [
                {
                    "path": "JackJPowell/uc-intg-build/.github/workflows/build.yml@v1",
                    "sha": "a" * 40,
                },
                {"path": "JackJPowell/uc-intg-build/.github/workflows/ci.yml@v1", "sha": "a" * 40},
            ],
            True,
        ),
        ([], False),
        (
            [
                {
                    "path": "JackJPowell/uc-intg-build/.github/workflows/build.yml@v1",
                    "sha": "a" * 40,
                },
                {"path": "JackJPowell/uc-intg-build/.github/workflows/ci.yml@v1", "sha": "b" * 40},
            ],
            False,
        ),
    ],
)
def test_bootstrap_contract(tmp_path, monkeypatch, references, success):
    import io
    import urllib.request

    monkeypatch.setattr(
        urllib.request,
        "urlopen",
        lambda *a, **kw: io.BytesIO(json.dumps({"referenced_workflows": references}).encode()),
    )
    for key, value in {
        "GITHUB_API_URL": "https://api.github.com",
        "GITHUB_REPOSITORY": "owner/consumer",
        "GITHUB_RUN_ID": "123",
        "GH_TOKEN": "fake",
        "GITHUB_OUTPUT": str(tmp_path / "output"),
    }.items():
        monkeypatch.setenv(key, value)
    if success:
        exec(BOOTSTRAP, {})
        assert (tmp_path / "output").read_text() == "sha=" + "a" * 40 + "\n"
    else:
        with pytest.raises(SystemExit, match="unambiguously"):
            exec(BOOTSTRAP, {})


def test_frontend_lock_and_assets(consumer, monkeypatch):
    ui = consumer / "ui"
    ui.mkdir(exist_ok=True)
    (ui / "package.json").write_text(
        json.dumps({"scripts": {"typecheck": "check", "build": "build"}})
    )
    (ui / "package-lock.json").write_text("{}")
    calls = []
    monkeypatch.setattr(pipeline, "run", lambda *args, **kw: calls.append(args))
    inputs = {"build-frontend": True, "frontend-directory": "ui"}
    pipeline.frontend(inputs, {})
    assert calls[0] == ("npm", "ci")
    assert ("npm", "run", "typecheck") in calls
    with pytest.raises(BuildError, match="asset missing"):
        pipeline.frontend(inputs, {"frontend": {"assets": ["ui/missing.html"]}}, build=True)
    (ui / "pnpm-lock.yaml").write_text("")
    with pytest.raises(BuildError, match="exactly one"):
        pipeline.frontend(inputs, {})


@pytest.mark.parametrize(
    "manager,lock,expected",
    [
        ("pnpm@10.0.0", "pnpm-lock.yaml", "--frozen-lockfile"),
        ("yarn@1.22.22", "yarn.lock", "--frozen-lockfile"),
        ("yarn@4.0.0", "yarn.lock", "--immutable"),
    ],
)
def test_frontend_package_manager_locking(consumer, monkeypatch, manager, lock, expected):
    ui = consumer / "ui"
    (ui / "package-lock.json").unlink()
    (ui / lock).write_text("fixture")
    (ui / "package.json").write_text(json.dumps({"packageManager": manager}))
    calls = []
    monkeypatch.setattr(pipeline, "run", lambda *args, **kw: calls.append(args))
    pipeline.frontend({"build-frontend": True, "frontend-directory": "ui"}, {})
    assert expected in calls[0]
    if manager.startswith("yarn@4"):
        assert "@yarnpkg/cli-dist@4.0.0" in calls[0]


def test_frontend_requires_pinned_manager(consumer):
    ui = consumer / "ui"
    (ui / "package-lock.json").unlink()
    (ui / "pnpm-lock.yaml").write_text("")
    with pytest.raises(BuildError, match="exact pnpm version"):
        pipeline.frontend({"build-frontend": True, "frontend-directory": "ui"}, {})


@pytest.mark.parametrize(
    "text",
    [
        '[packaging]\ncollect-all = "zeroconf"',
        '[packaging]\ndata = ["wrong"]',
        '[frontend]\nassets = "ui/dist"',
        "[unknown]\nanything = true",
        "[packaging]\nunknown = true",
    ],
)
def test_invalid_configuration(consumer, monkeypatch, text):
    monkeypatch.setenv("INPUTS_JSON", "{}")
    (consumer / ".uc-build.toml").write_text(text)
    with pytest.raises(BuildError):
        pipeline.settings()


def test_explicit_config_missing(consumer, monkeypatch):
    monkeypatch.setenv("INPUTS_JSON", '{"config-file":"missing.toml"}')
    with pytest.raises(BuildError, match="does not exist"):
        pipeline.settings()


@pytest.mark.parametrize(
    "arguments",
    [
        '["--onefile"]',
        '["--onef"]',
        '["--distp=/tmp/wrong"]',
        '["--distpath=/tmp/wrong"]',
        '["-nother"]',
        '["-F"]',
        '["--name", "other"]',
        '["--contents-directory=."]',
        '["--help"]',
        '["--", "other.py"]',
        '["other.spec"]',
        '["-sF"]',
        "[null]",
        "{}",
        '"--strip"',
    ],
)
def test_reserved_or_invalid_pyinstaller_arguments(arguments):
    with pytest.raises(BuildError):
        pipeline.pyinstaller_arguments({"pyinstaller-args": arguments}, {})


def test_spec_and_arguments_are_explicit_alternatives():
    with pytest.raises(BuildError, match="either"):
        pipeline.pyinstaller_arguments(
            {"pyinstaller-spec": "integration.spec"},
            {"packaging": {"pyinstaller-args": ["--strip"]}},
        )
    assert pipeline.pyinstaller_arguments({"pyinstaller-spec": "integration.spec"}, {}) == []


def test_package_policy_ignores_release_event(consumer, monkeypatch):
    monkeypatch.setenv("UC_PACKAGE_ONLY", "true")
    monkeypatch.setenv("GITHUB_EVENT_NAME", "push")
    monkeypatch.setenv("GITHUB_REF", "refs/tags/v9.9.9")
    plan = pipeline.plan_for(
        {"release-tag": "unrelated", "publish-docker": True}, {"version": "1.2.3"}
    )
    assert not plan["publish_release"] and not plan["publish_docker"]
    assert plan["tag"] == ""


def test_docker_policy_does_not_create_release(consumer, monkeypatch):
    monkeypatch.setenv("UC_DOCKER_ONLY", "true")
    monkeypatch.setenv("GITHUB_EVENT_NAME", "push")
    monkeypatch.setenv("GITHUB_REF", "refs/tags/v1.2.3")
    plan = pipeline.plan_for({}, {"version": "1.2.3"})
    assert plan["publish_docker"] and not plan["publish_release"]


def test_publication_checks_artifact_source(distribution, tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    assets = tmp_path / "release-assets"
    assets.mkdir()
    archive = assets / "example.tar.gz"
    create_archive(distribution, archive)
    digest = checksum(archive, assets / "example.hash")
    report = {
        "sha256": digest,
        "source_commit": "a" * 40,
        "source_repository": "owner/example",
        "source_directory": ".",
    }
    (assets / "build-report.json").write_text(json.dumps(report))
    monkeypatch.setenv("GITHUB_REPOSITORY", "owner/example")
    monkeypatch.setenv("UC_SOURCE_SHA", "b" * 40)
    with pytest.raises(BuildError, match="source commit"):
        pipeline.verify_artifact({}, {}, {"tag": "v1.2.3"})
    monkeypatch.setenv("UC_SOURCE_SHA", "a" * 40)
    monkeypatch.setenv("GITHUB_REPOSITORY", "other/example")
    with pytest.raises(BuildError, match="source repository"):
        pipeline.verify_artifact({}, {}, {"tag": "v1.2.3"})
    monkeypatch.setenv("GITHUB_REPOSITORY", "owner/example")
    with pytest.raises(BuildError, match="source directory"):
        pipeline.verify_artifact({"working-directory": "another"}, {}, {"tag": "v1.2.3"})
    pipeline.verify_artifact({}, {}, {"tag": "v1.2.3"})


def test_release_dry_run_verifies_without_publishing(consumer, monkeypatch):
    monkeypatch.setattr(sys, "argv", ["uc_build.py", "publish"])
    monkeypatch.setattr(pipeline, "settings", lambda: ({"dry-run": True}, {}))
    calls = []
    monkeypatch.setattr(pipeline, "preflight", lambda plan: calls.append("preflight"))
    monkeypatch.setattr(pipeline, "verify_artifact", lambda *args: calls.append("verify"))
    monkeypatch.setattr(pipeline, "publish", lambda *args: pytest.fail("Must not publish"))
    pipeline.main()
    assert calls == ["preflight", "verify"]


@pytest.mark.parametrize(
    "explicit,file_text,expected",
    [
        ("3.12.9", "3.13\n", "3.12.9"),
        ("", "3.13\n", "3.13"),
        ("", "# Project interpreter\n\n3.13.2 # pinned patch\n", "3.13.2"),
        ("", None, "3.14"),
        ("3.12", "invalid\nmultiple\n", "3.12"),
    ],
)
def test_python_version_precedence(consumer, explicit, file_text, expected):
    if file_text is not None:
        (consumer / ".python-version").write_text(file_text)
    assert pipeline.python_version({"python-version": explicit}) == expected


@pytest.mark.parametrize(
    "text", ["", "# comment only\n", "3.12\n3.13\n", "3.13 --system\n", "--help\n"]
)
def test_invalid_python_version_file(consumer, text):
    (consumer / ".python-version").write_text(text)
    with pytest.raises(BuildError, match="version"):
        pipeline.python_version({})


@pytest.mark.parametrize("matrix,expected", [("", "3.13"), ("3.12", "3.12")])
def test_ci_uses_project_python_unless_matrix_override(consumer, monkeypatch, matrix, expected):
    (consumer / ".python-version").write_text("3.13\n")
    monkeypatch.setenv("TEST_PYTHON", matrix)
    calls = []
    monkeypatch.setattr(pipeline, "run", lambda *args, **kw: calls.append(args))
    pipeline.python_ci({"python-version": ""}, {})
    assert ("uv", "python", "install", expected) in calls


@pytest.mark.parametrize(
    "path",
    ["driver.py", "main.py", "__main__.py", "intg-example/main.py", "uc_intg_example/main.py"],
)
def test_entrypoint_discovery_supports_driver_and_main(consumer, path):
    (consumer / "driver.py").unlink()
    target = consumer / path
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text("print('hello')\n")
    assert pipeline.resolve_entrypoint({}, "example") == target


def test_entrypoint_ambiguity_requires_explicit_choice(consumer):
    (consumer / "main.py").write_text("print('hello')\n")
    with pytest.raises(BuildError, match="set entrypoint"):
        pipeline.resolve_entrypoint({}, "example")
    assert pipeline.resolve_entrypoint({"entrypoint": "main.py"}, "example") == consumer / "main.py"
    with pytest.raises(BuildError, match="Entrypoint missing"):
        pipeline.resolve_entrypoint({"entrypoint": "absent.py"}, "example")


@pytest.mark.parametrize("mode", ["auto", "true", "false"])
def test_ci_modes_with_configured_test_group(consumer, monkeypatch, mode):
    calls = []
    monkeypatch.setattr(pipeline, "run", lambda *args, **kw: calls.append(args))
    pipeline.python_ci({"run-tests": mode, "run-lint": "false"}, {})
    commands = [args for args in calls if "pytest" in args]
    assert bool(commands) == (mode != "false")
    assert all(not any(str(arg).startswith("--cov") for arg in command) for command in commands)


@pytest.mark.parametrize("switch", ["run-tests", "run-lint", "run-type-check"])
def test_required_ci_checks_fail_when_absent(consumer, monkeypatch, switch):
    monkeypatch.setattr(pipeline, "run", lambda *args, **kw: pytest.fail("Must fail before setup"))
    config = {"dependencies": {"runtime": ["requirements.txt"]}}
    (consumer / "requirements.txt").write_text("")
    with pytest.raises(BuildError, match=f"{switch} is true"):
        pipeline.python_ci({"dependency-mode": "requirements", switch: "true"}, config)


def test_ci_group_mapping_preserves_existing_dev_group(consumer, monkeypatch):
    calls = []
    monkeypatch.setattr(pipeline, "run", lambda *args, **kw: calls.append(args))
    pipeline.python_ci(
        {}, {"ci": {"test-group": "dev", "lint-group": "dev", "test-args": ["--cov"]}}
    )
    sync = next(args for args in calls if args[:2] == ("uv", "sync"))
    assert sync.count("--group") == 1
    assert sync[sync.index("--group") + 1] == "dev"
    assert any("pytest" in args and "--cov" in args for args in calls)
    with pytest.raises(BuildError, match="group missing"):
        pipeline.python_check_groups({}, {"ci": {"test-group": "absent"}}, {})
    assert (
        pipeline.python_check_groups({"run-tests": "false"}, {"ci": {"test-group": "absent"}}, {})
        == {}
    )


def test_ci_group_mapping_configuration_is_accepted(consumer, monkeypatch):
    monkeypatch.setenv("INPUTS_JSON", "{}")
    (consumer / ".uc-build.toml").write_text('[ci]\ntest-group = "dev"\n')
    _, config = pipeline.settings()
    assert config["ci"]["test-group"] == "dev"
    with pytest.raises(BuildError, match="for uv mode"):
        pipeline.python_check_groups({"dependency-mode": "requirements"}, config, {})


def test_ci_validation_does_not_require_packaging_dependencies(consumer):
    project = consumer / "pyproject.toml"
    project.write_text(project.read_text().replace('build = ["pyinstaller>=6.18"]', "other = []"))
    pipeline.validate({}, {}, ci=True)
    with pytest.raises(BuildError, match="dependency-groups.build"):
        pipeline.validate({}, {})


def test_frontend_check_modes_and_ci_test_preference(consumer, monkeypatch):
    ui = consumer / "ui"
    (ui / "package.json").write_text(json.dumps({"scripts": {"test": "watch", "test:ci": "once"}}))
    calls = []
    monkeypatch.setattr(pipeline, "run", lambda *args, **kw: calls.append(args))
    inputs = {"build-frontend": True, "frontend-directory": "ui", "run-tests": "true"}
    pipeline.frontend(inputs, {})
    assert ("npm", "run", "test:ci") in calls
    assert ("npm", "run", "test") not in calls
    calls.clear()
    pipeline.frontend({**inputs, "run-tests": "false"}, {})
    assert not any("run" in args for args in calls)
    assert pipeline.frontend_check_names({"run-tests": "true"}, {}) == {}


def test_invalid_ci_mode_is_rejected():
    with pytest.raises(BuildError, match="run-tests"):
        pipeline.check_mode({"run-tests": "yes"}, "run-tests")


def test_auto_ci_skips_are_written_to_summary(consumer, monkeypatch, tmp_path):
    (consumer / "requirements.txt").write_text("")
    summary = tmp_path / "summary.md"
    monkeypatch.setenv("GITHUB_STEP_SUMMARY", str(summary))
    calls = []
    monkeypatch.setattr(pipeline, "run", lambda *args, **kw: calls.append(args))
    pipeline.python_ci({"dependency-mode": "requirements"}, {})
    assert not any(tool in args for args in calls for tool in ("pytest", "ruff", "mypy", "ty"))
    assert summary.read_text().count("skipped (not configured)") == 3
    assert not any("requirements-build" in str(arg) for args in calls for arg in args)


def test_frontend_ci_checks_then_builds_assets_with_one_install(consumer, monkeypatch):
    calls = []

    def execute(*args, **kwargs):
        calls.append(args)
        if args == ("npm", "run", "build"):
            (consumer / "ui/result.html").write_text('<div id="root"></div>')

    monkeypatch.setattr(pipeline, "run", execute)
    pipeline.frontend_ci(
        {"build-frontend": True, "frontend-directory": "ui"},
        {"frontend": {"assets": ["ui/result.html"]}},
    )
    assert calls.count(("npm", "ci")) == 1
    assert calls.index(("npm", "run", "typecheck")) < calls.index(("npm", "run", "build"))
    assert (consumer / "ui/result.html").is_file()
    calls.clear()
    pipeline.frontend_ci({}, {})
    assert not calls


@pytest.mark.parametrize(
    "directory,normalized",
    [(".", ""), ("./", ""), ("integration", "integration"), ("./integration/.", "integration")],
)
def test_artifact_paths_are_normalized(tmp_path, directory, normalized):
    root = tmp_path / "source"
    (root / "integration").mkdir(parents=True)
    result = pipeline.source_paths({"working-directory": directory}, tmp_path)
    assert result["source-path"] == str((root / normalized).resolve())
    assert result["assets-path"] == str((root / normalized / "release-assets").resolve())
    assert "." not in Path(result["assets-path"]).parts
    assert ".." not in Path(result["assets-path"]).parts


@pytest.mark.parametrize("directory", ["../tooling", "/tmp", "missing"])
def test_artifact_paths_reject_invalid_directories(tmp_path, directory):
    (tmp_path / "source").mkdir()
    with pytest.raises(BuildError):
        pipeline.source_paths({"working-directory": directory}, tmp_path)


def test_path_resolution_precedes_reading_custom_config(tmp_path, monkeypatch):
    (tmp_path / "source/integration").mkdir(parents=True)
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv(
        "INPUTS_JSON",
        json.dumps({"working-directory": "integration", "config-file": "custom.toml"}),
    )
    monkeypatch.setenv("GITHUB_OUTPUT", str(tmp_path / "outputs"))
    monkeypatch.setattr(sys, "argv", ["uc_build.py", "paths"])
    pipeline.main()
    assert (
        f"assets-path={tmp_path / 'source/integration/release-assets'}"
        in (tmp_path / "outputs").read_text()
    )


@pytest.mark.parametrize(
    "project_targets,override,expected",
    [
        (True, None, ("mypy",)),
        (False, None, ("mypy", ".")),
        (True, ["other"], ("mypy", "other")),
    ],
)
def test_mypy_honors_project_targets(consumer, monkeypatch, project_targets, override, expected):
    project = consumer / "pyproject.toml"
    text = project.read_text().replace(
        "[dependency-groups]", '[dependency-groups]\ntyping = ["mypy"]'
    )
    if project_targets:
        text += '\n[tool.mypy]\nfiles = ["intg-example"]\n'
    project.write_text(text)
    calls = []
    monkeypatch.setattr(pipeline, "run", lambda *args, **kw: calls.append(args))
    config = {} if override is None else {"ci": {"type-args": override}}
    pipeline.python_ci({}, config)
    command = next(args for args in calls if "mypy" in args)
    assert command[command.index("mypy") :] == expected


@pytest.mark.parametrize("mode", ["uv", "requirements"])
@pytest.mark.parametrize("configuration", ["pyproject", "ty.toml", "explicit"])
@pytest.mark.parametrize("switch", ["auto", "true", "false"])
def test_ty_ci(consumer, monkeypatch, mode, configuration, switch):
    project = consumer / "pyproject.toml"
    project.write_text(
        project.read_text().replace("[dependency-groups]", '[dependency-groups]\ntyping = ["ty"]')
        + ("\n[tool.ty]\n" if configuration == "pyproject" else "")
    )
    if configuration == "ty.toml":
        (consumer / "ty.toml").write_text("")
    if mode == "requirements":
        (consumer / "requirements.txt").write_text("")
        (consumer / "requirements-typing.txt").write_text("ty\n")
        if configuration != "pyproject":
            project.unlink()
    config = {"ci": {"type-checker": "ty"}} if configuration == "explicit" else {}
    calls = []
    monkeypatch.setattr(pipeline, "run", lambda *args, **kw: calls.append(args))
    pipeline.python_ci({"dependency-mode": mode, "run-type-check": switch}, config)
    commands = [args for args in calls if "ty" in args]
    assert bool(commands) == (switch != "false")
    assert not any("mypy" in args for args in calls)
    for command in commands:
        assert command[command.index("ty") :] == ("ty", "check")
        assert "--no-sync" in command
        assert ("--no-project" in command) == (mode == "requirements")


@pytest.mark.parametrize("checker", ["ty>=1.0", "mypy[reports]>=1.0"])
@pytest.mark.parametrize("included", [False, True])
def test_tools_are_detected_in_any_dependency_group(consumer, monkeypatch, checker, included):
    project = consumer / "pyproject.toml"
    project.write_text(
        '[project]\nname = "example"\nversion = "1.2.3"\n'
        '[dependency-groups]\nquality = ["pytest>=9", "ruff>=0.14", '
        f'"{checker}"]\n' + ('dev = [{include-group = "quality"}]\n' if included else "")
    )
    calls = []
    monkeypatch.setattr(pipeline, "run", lambda *args, **kw: calls.append(args))
    pipeline.python_ci({}, {})
    sync = next(args for args in calls if args[:2] == ("uv", "sync"))
    assert sync.count("--group") == 1
    assert sync[sync.index("--group") + 1] == "quality"
    assert any("pytest" in args for args in calls)
    assert any("ruff" in args for args in calls)
    name = "ty" if checker.startswith("ty") else "mypy"
    assert any(name in args for args in calls)
    calls.clear()
    pipeline.python_ci({switch: "false" for _, switch, _ in pipeline.CHECKS}, {})
    assert not any(tool in args for args in calls for tool in ("pytest", "ruff", "ty", "mypy"))
    assert "--group" not in next(args for args in calls if args[:2] == ("uv", "sync"))


def test_ty_dependency_selects_its_group_over_mypy(consumer, monkeypatch):
    project = consumer / "pyproject.toml"
    project.write_text(
        project.read_text().replace(
            "[dependency-groups]", '[dependency-groups]\ntyping = ["mypy"]\nquality = ["ty"]'
        )
    )
    calls = []
    monkeypatch.setattr(pipeline, "run", lambda *args, **kw: calls.append(args))
    pipeline.python_ci({}, {})
    assert any("ty" in args for args in calls)
    assert not any("mypy" in args for args in calls)
    sync = next(args for args in calls if args[:2] == ("uv", "sync"))
    assert "quality" in sync and "typing" not in sync
    calls.clear()
    pipeline.python_ci({}, {"ci": {"type-group": "typing"}})
    assert any("mypy" in args for args in calls)
    assert not any("ty" in args for args in calls)


def test_dependency_group_inclusion_resolution():
    project = {"dependency-groups": {"dev": [{"include-group": "typing"}], "typing": ["ty"]}}
    assert pipeline.dependency_group_tools(project)["dev"] == {"ty"}
    project["dependency-groups"]["typing"] = [{"include-group": "dev"}]
    with pytest.raises(BuildError, match="cycle"):
        pipeline.dependency_group_tools(project)


def test_ty_arguments_and_checker_override(consumer, monkeypatch):
    project = consumer / "pyproject.toml"
    project.write_text(project.read_text() + '\n[tool.ty]\n\n[tool.mypy]\nfiles = ["app"]\n')
    calls = []
    monkeypatch.setattr(pipeline, "run", lambda *args, **kw: calls.append(args))
    pipeline.python_ci(
        {}, {"ci": {"type-group": "dev", "type-args": ["app", "--error-on-warning"]}}
    )
    command = next(args for args in calls if "ty" in args)
    assert command[command.index("ty") :] == ("ty", "check", "app", "--error-on-warning")
    calls.clear()
    pipeline.python_ci({}, {"ci": {"type-group": "dev", "type-checker": "mypy"}})
    assert any(args[-1] == "mypy" for args in calls)
    assert not any("ty" in args for args in calls)


@pytest.mark.parametrize("checker", ["auto", "mypy", "ty", "invalid", ["ty"]])
def test_type_checker_setting(consumer, monkeypatch, checker):
    monkeypatch.setenv("INPUTS_JSON", "{}")
    (consumer / ".uc-build.toml").write_text(f"[ci]\ntype-checker = {json.dumps(checker)}\n")
    if checker in ("auto", "mypy", "ty"):
        _, config = pipeline.settings()
        assert config["ci"]["type-checker"] == checker
    else:
        with pytest.raises(BuildError, match="ci.type-checker"):
            pipeline.settings()


def test_demo_identity_defaults_need_no_overrides(consumer, monkeypatch):
    monkeypatch.setenv("GITHUB_REPOSITORY", "JackJPowell/uc-intg-demo")
    monkeypatch.setenv("GITHUB_REPOSITORY_OWNER", "JackJPowell")
    name = pipeline.identity({}, {"driver_id": "demo_integration"})
    assert name == "demo"
    assert pipeline.image_name({}, name) == "ghcr.io/jackjpowell/uc-intg-demo"
    (consumer / "driver.py").unlink()
    (consumer / "intg-demo").mkdir()
    (consumer / "intg-demo/driver.py").write_text("pass\n")
    assert pipeline.resolve_entrypoint({}, name) == consumer / "intg-demo/driver.py"
