"""Workflow entry point. Inputs arrive as JSON in the environment, never interpolated shell."""

import argparse
import hashlib
import json
import os
import re
import shutil
import subprocess
import tempfile
import time
import tomllib
from pathlib import Path

from packaging.requirements import Requirement

from scripts.common import BuildError, contained, relative_path, require, version_tuple, write_json
from scripts.package_integration import (
    checksum,
    create_archive,
    epoch_from_environment,
    materialize_tree,
    stage_distribution,
    tree_size,
)
from scripts.release import preflight, publish, release_plan
from scripts.validate_archive import validate_archive
from scripts.validate_metadata import validate_metadata


def run(*args, cwd=None, env=None):
    print("+", " ".join(map(str, args)), flush=True)
    subprocess.run(list(map(str, args)), check=True, cwd=cwd, env=env)


def output(name, value):
    if isinstance(value, bool):
        value = str(value).lower()
    require("\n" not in str(value) and "\r" not in str(value), f"Multiline output {name}")
    with open(os.environ.get("GITHUB_OUTPUT", os.devnull), "a") as stream:
        stream.write(f"{name}={value}\n")


def source_paths(inputs, workspace):
    root = Path(workspace) / "source"
    source = contained(root, inputs.get("working-directory", ".")).resolve()
    require(source.is_dir(), f"Source working-directory missing: {source}")
    return {
        "source-path": str(source),
        "assets-path": str(contained(source, "release-assets").resolve()),
    }


def settings():
    inputs = json.loads(os.environ.get("INPUTS_JSON", "{}"))
    config_path = contained(Path.cwd(), inputs.get("config-file", ".uc-build.toml"))
    require(
        config_path.exists() or inputs.get("config-file", ".uc-build.toml") == ".uc-build.toml",
        f"Configured build file does not exist: {config_path}",
    )
    config = tomllib.loads(config_path.read_text()) if config_path.exists() else {}
    require(
        set(config) <= {"packaging", "ci", "frontend", "dependencies"},
        "Unknown configuration table",
    )
    allowed = {
        "packaging": {
            "pyinstaller-args",
            "hidden-imports",
            "collect-all",
            "collect-data",
            "collect-submodules",
            "data",
            "resources",
            "required-resources",
            "native-packages",
            "prepare-script",
            "smoke-test-args",
        },
        "ci": {
            "test-args",
            "lint-args",
            "format-args",
            "type-args",
            "type-checker",
            "validation-script",
            "test-group",
            "lint-group",
            "type-group",
        },
        "frontend": {"lint-script", "type-script", "test-script", "build-script", "assets"},
        "dependencies": {"runtime", "build", "test", "lint", "typing"},
    }
    for table, value in config.items():
        require(
            isinstance(value, dict) and set(value) <= allowed[table],
            f"Unknown {table} configuration key",
        )
        for key, setting in value.items():
            if key in ("data", "resources"):
                require(
                    isinstance(setting, dict)
                    and all(isinstance(s, str) and isinstance(d, str) for s, d in setting.items()),
                    f"{table}.{key} must map source to destination strings",
                )
                for source, destination in setting.items():
                    contained(Path.cwd(), source)
                    relative_path(destination)
            elif key.endswith(("script", "-group")) or key == "type-checker":
                require(isinstance(setting, str), f"{table}.{key} must be a string")
                if key == "type-checker":
                    require(
                        setting in ("auto", "mypy", "ty"),
                        "ci.type-checker must be auto, mypy or ty",
                    )
            else:
                require(
                    isinstance(setting, list) and all(isinstance(item, str) for item in setting),
                    f"{table}.{key} must be an array of strings",
                )
    return inputs, config


def source_metadata(inputs, config):
    metadata_path = contained(Path.cwd(), inputs.get("driver-json", "driver.json"))
    resources = config.get("packaging", {}).get("resources", {})
    with tempfile.TemporaryDirectory() as temp:
        root = Path(temp)
        shutil.copy2(metadata_path, root / "driver.json")
        data = json.loads(metadata_path.read_text())
        require(isinstance(data, dict), "driver.json must contain an object")
        icon = data.get("icon", "")
        if isinstance(icon, str) and icon.startswith("custom:"):
            name = icon.removeprefix("custom:")
            matches = [src for src, dst in resources.items() if dst == name]
            require(len(matches) <= 1, f"Multiple resources map to icon {name}")
            source = (
                contained(Path.cwd(), matches[0])
                if matches
                else contained(metadata_path.parent, name)
            )
            require(
                source.is_file(), f"Icon {name} missing; map its source in [packaging.resources]"
            )
            shutil.copy2(source, contained(root, name))
        data = validate_metadata(root / "driver.json", project="pyproject.toml")
    return data


def plan_for(inputs, data):
    if os.environ.get("UC_PACKAGE_ONLY") == "true":
        # Packaging is independent of release policy, including the caller's event/tag.
        return release_plan("", "", {"publish-release": False, "publish-docker": False}, data)
    if os.environ.get("UC_DOCKER_ONLY") == "true":
        inputs = {**inputs, "publish-release": False, "publish-docker": True}
    event_file = os.environ.get("GITHUB_EVENT_PATH")
    event = json.loads(Path(event_file).read_text()) if event_file else {}
    fork = bool(event.get("repository", {}).get("fork", False))
    return release_plan(
        os.environ.get("GITHUB_EVENT_NAME", ""),
        os.environ.get("GITHUB_REF", ""),
        inputs,
        data,
        fork=fork,
    )


def identity(inputs, metadata):
    name = inputs.get("integration-name", "")
    if not name:
        repo = os.environ.get("GITHUB_REPOSITORY", "").split("/")[-1]
        name = (
            repo.removeprefix("uc-intg-") if repo.startswith("uc-intg-") else metadata["driver_id"]
        )
    require(bool(re.fullmatch(r"[a-z0-9][a-z0-9_-]*", name)), "Unsafe integration-name")
    return name


def python_version(inputs):
    explicit = inputs.get("python-version", "").strip()
    if explicit:
        version = explicit
    else:
        path = contained(Path.cwd(), ".python-version")
        if path.exists():
            versions = [line.split("#", 1)[0].strip() for line in path.read_text().splitlines()]
            versions = [line for line in versions if line]
            require(len(versions) == 1, ".python-version must contain exactly one Python version")
            version = versions[0]
        else:
            version = "3.14"
    require(
        not version.startswith("-") and not any(char.isspace() for char in version),
        "Python version must be one interpreter request without whitespace or leading options",
    )
    return version


def image_name(inputs, name):
    image = (
        inputs.get("docker-image", "")
        or f"ghcr.io/{os.environ.get('GITHUB_REPOSITORY_OWNER', 'local')}/uc-intg-{name}"
    )
    image = image.lower()
    require(
        bool(re.fullmatch(r"ghcr\.io/[a-z0-9][a-z0-9._/-]*[a-z0-9]", image)),
        "docker-image must be a GHCR image name without a tag",
    )
    return image


def validate(inputs, config, *, ci=False):
    data = source_metadata(inputs, config)
    project = (
        tomllib.loads(Path("pyproject.toml").read_text()) if Path("pyproject.toml").exists() else {}
    )
    if dependency_mode(inputs) == "uv":
        require(Path("uv.lock").is_file(), "dependency-mode uv requires a committed uv.lock")
        require(
            ci or "build" in project.get("dependency-groups", {}),
            "Declare PyInstaller in dependency-groups.build",
        )
    else:
        requirement_files(config, ["runtime"] if ci else ["runtime", "build"])
    version_tuple(inputs.get("max-glibc-version", "2.38"))
    require(inputs.get("max-archive-size-mb", 100) > 0, "max-archive-size-mb must be positive")
    for key in ("entrypoint", "pyinstaller-spec", "release-notes", "dockerfile"):
        if inputs.get(key):
            contained(Path.cwd(), inputs[key])
    if not ci:
        pyinstaller_arguments(inputs, config)
    name = identity(inputs, data)
    plan = (
        release_plan("", "", {"publish-release": False, "publish-docker": False}, data)
        if ci
        else plan_for(inputs, data)
    )
    output("python-version", python_version(inputs))
    output("docker-image", image_name(inputs, name))
    frontend = inputs.get("frontend-directory", "")
    if inputs.get("build-frontend", False):
        require(frontend, "frontend-directory is required when build-frontend is enabled")
        contained(Path.cwd(), frontend)
    node = inputs.get("node-version", "")
    if not node and frontend and inputs.get("build-frontend", False):
        for directory in (Path(frontend), Path.cwd()):
            for file in (".nvmrc", ".node-version"):
                candidate = directory / file
                if candidate.exists():
                    node = candidate.read_text().strip()
                    break
            if node:
                break
        if not node:
            node = (
                json.loads((Path(frontend) / "package.json").read_text())
                .get("engines", {})
                .get("node", "")
            )
    output("node-version", node or "24")
    for key, value in {
        "name": name,
        "version": data["version"],
        "driver-id": data["driver_id"],
        "publish-release": plan["publish_release"],
        "publish-docker": plan["publish_docker"],
        "prerelease": plan["prerelease"],
        "tag": plan["tag"],
    }.items():
        output(key, value)
    return data, project, plan


def dependency_mode(inputs):
    mode = inputs.get("dependency-mode", "auto")
    require(
        mode in ("auto", "uv", "requirements"), "dependency-mode must be auto, uv or requirements"
    )
    return ("uv" if Path("uv.lock").is_file() else "requirements") if mode == "auto" else mode


def requirement_files(config, groups):
    files = []
    for group in groups:
        default = "requirements.txt" if group == "runtime" else f"requirements-{group}.txt"
        paths = config.get("dependencies", {}).get(group, [default])
        require(paths, f"dependencies.{group} must list at least one requirements file")
        for path in paths:
            resolved = contained(Path.cwd(), path)
            require(
                resolved.is_file(),
                f"Requirements file missing: {path}; configure dependencies.{group}",
            )
            files.append(str(resolved))
    return files


def prepare_environment(inputs, config, python, environment, groups):
    run("uv", "python", "install", python)
    if dependency_mode(inputs) == "uv":
        run("uv", "lock", "--check", "--python", python, env=environment)
        flags = [item for group in groups for item in ("--group", group)]
        run(
            "uv",
            "sync",
            "--locked",
            "--no-default-groups",
            *flags,
            "--python",
            python,
            env=environment,
        )
        return ["uv", "run", "--no-sync"]
    venv = environment["UV_PROJECT_ENVIRONMENT"]
    run("uv", "venv", "--clear", "--python", python, venv, env=environment)
    flags = [
        item
        for path in requirement_files(config, ["runtime", *groups])
        for item in ("--requirement", path)
    ]
    run("uv", "pip", "install", "--python", str(Path(venv) / "bin/python"), *flags, env=environment)
    # Explicitly ignore any project metadata/default groups in requirements-based projects.
    return ["uv", "run", "--no-project", "--no-sync", "--python", str(Path(venv) / "bin/python")]


CHECKS = (
    ("test", "run-tests", "test-group"),
    ("lint", "run-lint", "lint-group"),
    ("typing", "run-type-check", "type-group"),
)


def check_mode(inputs, switch):
    mode = inputs.get(switch, "auto")
    if isinstance(mode, bool):
        return "true" if mode else "false"
    require(mode in ("auto", "true", "false"), f"{switch} must be auto, true or false")
    return mode


def dependency_group_tools(project):
    """Resolve declared tool names, including dependency-group inclusions."""
    declarations = project.get("dependency-groups", {})

    def names(group, visiting):
        require(group not in visiting, f"Dependency group inclusion cycle: {group}")
        require(group in declarations, f"Included dependency group missing: {group}")
        result = set()
        for entry in declarations[group]:
            if isinstance(entry, str):
                result.add(Requirement(entry).name.lower().replace("_", "-"))
            elif isinstance(entry, dict) and "include-group" in entry:
                result.update(names(entry["include-group"], visiting | {group}))
        return result

    return {group: names(group, set()) for group in declarations}


def python_type_checker(config, project, tools):
    checker = config.get("ci", {}).get("type-checker", "auto")
    require(checker in ("auto", "mypy", "ty"), "ci.type-checker must be auto, mypy or ty")
    if checker != "auto":
        return checker
    mapped = config.get("ci", {}).get("type-group")
    dependencies = tools.get(mapped, set()) if mapped else set().union(*tools.values(), set())
    return (
        "ty"
        if "ty" in dependencies or "ty" in project.get("tool", {}) or Path("ty.toml").is_file()
        else "mypy"
    )


def python_check_groups(inputs, config, project):
    groups = {}
    settings = config.get("ci", {})
    uv = dependency_mode(inputs) == "uv"
    tools = dependency_group_tools(project) if uv else {}
    for kind, switch, key in CHECKS:
        mode = check_mode(inputs, switch)
        if mode == "false":
            continue
        if uv:
            group = settings.get(key, kind)
            require(bool(re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]*", group)), f"Invalid ci.{key}")
            available = group in project.get("dependency-groups", {})
            require(key not in settings or available, f"Configured ci.{key} group missing: {group}")
            if key not in settings:
                tool = {
                    "test": "pytest",
                    "lint": "ruff",
                    "typing": python_type_checker(config, project, tools),
                }[kind]
                candidates = [name for name, dependencies in tools.items() if tool in dependencies]
                if candidates and tool not in tools.get(group, set()):
                    group = candidates[0]
                    available = True
        else:
            require(
                key not in settings,
                f"ci.{key} is for uv mode; configure dependencies.{kind} instead",
            )
            group = kind
            available = (
                kind in config.get("dependencies", {}) or Path(f"requirements-{kind}.txt").is_file()
            )
        if available:
            groups[kind] = group
    return groups


def frontend_check_names(inputs, config):
    if not inputs.get("build-frontend", False):
        return {}
    directory = contained(Path.cwd(), inputs["frontend-directory"])
    scripts = json.loads((directory / "package.json").read_text()).get("scripts", {})
    settings = config.get("frontend", {})
    result = {}
    for kind, key, default in (
        ("test", "test-script", "test:ci" if "test:ci" in scripts else "test"),
        ("lint", "lint-script", "lint"),
        ("typing", "type-script", "typecheck"),
    ):
        name = settings.get(key, default)
        switch = next(switch for check, switch, _ in CHECKS if check == kind)
        if check_mode(inputs, switch) == "false":
            continue
        require(
            key not in settings or not name or name in scripts,
            f"Configured frontend script missing: {name}",
        )
        if name and name in scripts:
            result[kind] = name
    return result


def require_ci_checks(inputs, python_groups, frontend_names):
    for kind, switch, _ in CHECKS:
        require(
            check_mode(inputs, switch) != "true" or kind in python_groups or kind in frontend_names,
            f"{switch} is true but no Python or frontend {kind} check is configured",
        )


def report_check(message):
    print(message)
    with open(os.environ.get("GITHUB_STEP_SUMMARY", os.devnull), "a") as stream:
        stream.write(f"- {message}\n")


def python_type_command(config, project, tools=None):
    ci = config.get("ci", {})
    checker = python_type_checker(config, project, tools or {})
    if checker == "ty":
        # Leave paths to ty so its configured source selection and exclusions apply.
        return ["ty", "check", *ci.get("type-args", [])]
    # Let mypy use its declared project targets instead of overriding them with '.'.
    defaults = [] if project.get("tool", {}).get("mypy", {}).get("files") else ["."]
    return ["mypy", *ci.get("type-args", defaults)]


def python_ci(inputs, config):
    _, project, _ = validate(inputs, config, ci=True)
    groups = python_check_groups(inputs, config, project)
    require_ci_checks(inputs, groups, frontend_check_names(inputs, config))
    type_command = (
        python_type_command(
            config,
            project,
            dependency_group_tools(project) if dependency_mode(inputs) == "uv" else {},
        )
        if "typing" in groups
        else None
    )
    install_native(config)
    environment = {**os.environ, "UV_PROJECT_ENVIRONMENT": str(Path(".venv-ci").resolve())}
    python = os.environ.get("TEST_PYTHON") or python_version(inputs)
    prefix = prepare_environment(
        inputs, config, python, environment, list(dict.fromkeys(groups.values()))
    )
    ci = config.get("ci", {})
    commands = {
        "test": [["pytest", *ci.get("test-args", [])]],
        "lint": [
            ["ruff", "check", *ci.get("lint-args", ["."])],
            ["ruff", "format", "--check", *ci.get("format-args", ["."])],
        ],
        "typing": [type_command],
    }
    for kind, switch, _ in CHECKS:
        if kind in groups:
            for command in commands[kind]:
                run(*prefix, *command, env=environment)
            report_check(f"Python {kind}: passed (dependency group/file: {groups[kind]})")
        else:
            reason = "disabled" if check_mode(inputs, switch) == "false" else "not configured"
            report_check(f"Python {kind}: skipped ({reason})")
    if ci.get("validation-script"):
        script = contained(Path.cwd(), ci["validation-script"])
        run(*prefix, "python", script, env=environment)


def frontend(inputs, config, *, build=False, install=True):
    if not inputs.get("build-frontend", False):
        return
    directory = contained(Path.cwd(), inputs["frontend-directory"])
    package = json.loads((directory / "package.json").read_text())
    locks = [
        (manager, lock)
        for manager, lock in (
            ("npm", "package-lock.json"),
            ("pnpm", "pnpm-lock.yaml"),
            ("yarn", "yarn.lock"),
        )
        if (directory / lock).exists()
    ]
    require(len(locks) == 1, "Frontend must have exactly one supported package manager lockfile")
    manager, _ = locks[0]
    declared = package.get("packageManager", "")
    if manager == "npm":
        command = ["npm"]
        if declared:
            require(declared.startswith("npm@"), "packageManager and lockfile disagree")
            require(
                re.fullmatch(r"npm@\d+\.\d+\.\d+", declared),
                "Pin packageManager to an exact version",
            )
            command = ["npm", "exec", "--yes", "--package", declared, "--", "npm"]
        if install:
            run(*command, "ci", cwd=directory)
    else:
        require(
            bool(re.fullmatch(rf"{manager}@\d+\.\d+\.\d+(?:\+sha\d+\.[a-f0-9]+)?", declared)),
            f"Set packageManager to an exact {manager} version",
        )
        version = declared.split("+", 1)[0]
        command = ["npm", "exec", "--yes", "--package", version, "--", manager]
        modern_yarn = manager == "yarn" and int(version.split("@")[1].split(".")[0]) >= 2
        if modern_yarn:
            # Modern Yarn is distributed via @yarnpkg/cli-dist, rather than the yarn npm package.
            command = [
                "npm",
                "exec",
                "--yes",
                "--package",
                "@yarnpkg/cli-dist@" + version.split("@")[1],
                "--",
                "yarn",
            ]
        flags = ["--immutable"] if modern_yarn else ["--frozen-lockfile"]
        if manager == "pnpm":
            flags += ["--store-dir", str(Path.home() / ".cache/pnpm")]
        if install:
            run(*command, "install", *flags, cwd=directory)
    settings = config.get("frontend", {})
    scripts = package.get("scripts", {})
    if build:
        name = settings.get("build-script", "build")
        require(name in scripts, "Frontend build script is required")
        run(*command, "run", name, cwd=directory, env={**os.environ, "CI": "true"})
    else:
        names = frontend_check_names(inputs, config)
        project = (
            tomllib.loads(Path("pyproject.toml").read_text())
            if Path("pyproject.toml").exists()
            else {}
        )
        require_ci_checks(inputs, python_check_groups(inputs, config, project), names)
        for kind, switch, _ in CHECKS:
            if kind in names:
                run(*command, "run", names[kind], cwd=directory, env={**os.environ, "CI": "true"})
                report_check(f"Frontend {kind}: passed ({names[kind]})")
            else:
                reason = "disabled" if check_mode(inputs, switch) == "false" else "not configured"
                report_check(f"Frontend {kind}: skipped ({reason})")
    if build:
        assets = settings.get("assets", [])
        require(assets, "Configure frontend.assets with expected output files/directories")
        for asset in assets:
            path = contained(Path.cwd(), asset)
            require(
                path.exists() and (not path.is_dir() or any(path.iterdir())),
                f"Frontend asset missing or empty: {asset}",
            )


def frontend_ci(inputs, config):
    # Python tests can exercise the compiled SPA, so produce assets before pytest.
    frontend(inputs, config)
    frontend(inputs, config, build=True, install=False)


def install_native(config):
    native = config.get("packaging", {}).get("native-packages", [])
    require(
        all(
            re.fullmatch(r"[a-z0-9][a-z0-9+.-]*(?::arm64)?(?:=[a-zA-Z0-9:.+~_-]+)?", p)
            for p in native
        ),
        "Invalid native package name",
    )
    if native:
        run("sudo", "apt-get", "update")
        run("sudo", "apt-get", "install", "--yes", "--no-install-recommends", *native)


def pyinstaller_arguments(inputs, config):
    extra = json.loads(inputs.get("pyinstaller-args", "[]"))
    require(
        isinstance(extra, list) and all(isinstance(value, str) for value in extra),
        "pyinstaller-args must be a JSON array of strings",
    )
    extra = [*config.get("packaging", {}).get("pyinstaller-args", []), *extra]
    require(
        not (inputs.get("pyinstaller-spec") and extra),
        "Use either pyinstaller-spec or pyinstaller-args; configure spec behavior in the spec",
    )
    reserved = {
        "--name",
        "--distpath",
        "--workpath",
        "--specpath",
        "--onefile",
        "--onedir",
        "--help",
        "--version",
        "--",
        "--contents-directory",
    }
    for value in extra:
        require(value and "\0" not in value, "PyInstaller arguments must be nonempty without NUL")
        option = value.split("=", 1)[0]
        require(
            option not in reserved
            and not (option.startswith("--") and any(flag.startswith(option) for flag in reserved))
            and not (
                value.startswith("-")
                and not value.startswith("--")
                and any(flag in value[1:] for flag in "nFDhv")
            )
            and not value.endswith(".spec"),
            f"Reserved PyInstaller argument: {value}; use pyinstaller-spec for advanced builds",
        )
    return extra


def resolve_entrypoint(inputs, name):
    if inputs.get("entrypoint"):
        entrypoint = contained(Path.cwd(), inputs["entrypoint"])
        require(entrypoint.is_file(), f"Entrypoint missing: {inputs['entrypoint']}")
        return entrypoint
    package = f"uc_intg_{name.replace('-', '_')}"
    candidates = [
        f"intg-{name}/driver.py",
        f"intg-{name}/main.py",
        f"{package}/__main__.py",
        f"{package}/main.py",
        f"{package}/driver.py",
        "driver.py",
        "main.py",
        "__main__.py",
    ]
    matches = [path for path in candidates if Path(path).is_file()]
    require(len(matches) == 1, f"Cannot detect entrypoint from {candidates}; set entrypoint")
    return contained(Path.cwd(), matches[0])


def build(inputs, config):
    start = time.monotonic()
    metadata, _, plan = validate(inputs, config)
    name = identity(inputs, metadata)
    packaging = config.get("packaging", {})
    install_native(config)
    environment = {**os.environ, "UV_PROJECT_ENVIRONMENT": str(Path(".venv-build").resolve())}
    python = python_version(inputs)
    prefix = prepare_environment(inputs, config, python, environment, ["build"])
    if packaging.get("prepare-script"):
        run(
            *prefix,
            "python",
            contained(Path.cwd(), packaging["prepare-script"]),
            env=environment,
        )
    frontend(inputs, config, build=True)
    command = [*prefix, "python", "-m", "PyInstaller", "--clean", "--noconfirm"]
    # Explicit dist/work directories prevent stale output from being packaged.
    work = Path(tempfile.mkdtemp(prefix="uc-package-", dir=os.environ.get("RUNNER_TEMP")))
    command += ["--distpath", str(work / "dist"), "--workpath", str(work / "work")]
    spec = inputs.get("pyinstaller-spec", "")
    if spec:
        command.append(str(contained(Path.cwd(), spec)))
    else:
        entrypoint = resolve_entrypoint(inputs, name)
        command += ["--onedir", "--name", "driver", "--specpath", str(work)]
        for key, option in (
            ("hidden-imports", "--hidden-import"),
            ("collect-all", "--collect-all"),
            ("collect-data", "--collect-data"),
            ("collect-submodules", "--collect-submodules"),
        ):
            for value in packaging.get(key, []):
                command += [option, value]
        for source, destination in packaging.get("data", {}).items():
            relative_path(destination)
            command += ["--add-data", f"{contained(Path.cwd(), source)}:{destination}"]
        command += pyinstaller_arguments(inputs, config)
        command.append(str(entrypoint))
    run(*command, env=environment)
    distribution = work / "dist/driver"
    require(distribution.is_dir(), "Custom spec must produce an onedir distribution named driver")
    resources = {
        str(contained(Path.cwd(), s)): d for s, d in packaging.get("resources", {}).items()
    }
    icon = metadata["icon"]
    if icon.startswith("custom:") and icon.removeprefix("custom:") not in resources.values():
        icon_name = icon.removeprefix("custom:")
        icon_source = contained(Path(inputs.get("driver-json", "driver.json")).parent, icon_name)
        resources[str(icon_source)] = icon_name
    stage_distribution(
        distribution, inputs.get("driver-json", "driver.json"), work / "raw", resources
    )
    before = create_archive(work / "raw", work / "before.tar.gz", epoch_from_environment())
    links = materialize_tree(work / "raw", work / "final")
    if "smoke-test-args" in packaging:
        subprocess.run(
            [str(work / "final/bin/driver"), *packaging["smoke-test-args"]],
            cwd=work / "final/bin",
            check=True,
            timeout=45,
        )
    assets = Path("release-assets")
    require(not assets.exists(), "release-assets already exists; use a fresh checkout")
    assets.mkdir()
    archive = assets / f"uc-intg-{name}-{metadata['version']}-aarch64.tar.gz"
    create_archive(work / "final", archive, epoch_from_environment())
    report = validate_archive(
        archive,
        maximum_mb=inputs.get("max-archive-size-mb", 100),
        max_glibc=inputs.get("max-glibc-version", "2.38"),
        tag=plan["tag"],
        resources=packaging.get("required-resources", []),
    )
    digest = checksum(archive, assets / f"{metadata['driver_id']}.hash")
    if not inputs.get("generate-checksum", True):
        (assets / f"{metadata['driver_id']}.hash").unlink()

    def capture(*args):
        return subprocess.check_output(args, env=environment, text=True).strip()

    report.update(
        {
            "python": capture(*prefix, "python", "--version"),
            "pyinstaller": capture(*prefix, "python", "-m", "PyInstaller", "--version"),
            "dependency_mode": dependency_mode(inputs),
            "architecture": os.uname().machine,
            "sha256": digest,
            "source_commit": os.environ.get("UC_SOURCE_SHA", os.environ.get("GITHUB_SHA", "")),
            "source_repository": os.environ.get("GITHUB_REPOSITORY", ""),
            "source_directory": str(Path(inputs.get("working-directory", "."))),
            "symlinks_processed": links,
            "compressed_before_materialization": before,
            "compressed_size_change": archive.stat().st_size - before,
            "distribution_bytes": tree_size(work / "final"),
            "duration_seconds": round(time.monotonic() - start, 2),
        }
    )
    write_json(assets / "build-report.json", report)
    summary = {key: value for key, value in report.items() if key != "elf"}
    summary["maximum_glibc"] = report["elf"]["maximum_glibc"]
    summary["elf_files"] = report["elf"]["inspected"]
    with open(os.environ.get("GITHUB_STEP_SUMMARY", os.devnull), "a") as stream:
        stream.write(
            "### Validated native ARM64 package\n\n```json\n"
            + json.dumps(summary, indent=2)
            + "\n```\nFull ELF diagnostics: build-report.json in the build artifact.\n"
        )
    output("artifact", f"uc-intg-{name}-{metadata['version']}-aarch64")
    output("sha256", digest)


def verify_artifact(inputs, config, plan):
    assets = Path("release-assets")
    archives = list(assets.glob("*.tar.gz"))
    require(len(archives) == 1, "Expected exactly one installation archive")
    archive = archives[0]
    report = json.loads((assets / "build-report.json").read_text())
    expected_commit = os.environ.get("UC_SOURCE_SHA", os.environ.get("GITHUB_SHA", ""))
    if expected_commit:
        require(
            report.get("source_directory") == str(Path(inputs.get("working-directory", "."))),
            "Package source directory differs from publication source directory",
        )
        require(
            report.get("source_commit") == expected_commit,
            "Package source commit differs from publication source commit",
        )
        require(
            report.get("source_repository") == os.environ.get("GITHUB_REPOSITORY", ""),
            "Package source repository differs from publication repository",
        )
    with archive.open("rb") as stream:
        digest = hashlib.file_digest(stream, "sha256").hexdigest()
    require(digest == report["sha256"], "Downloaded archive differs from validated build checksum")
    validate_archive(
        archive,
        maximum_mb=inputs.get("max-archive-size-mb", 100),
        max_glibc=inputs.get("max-glibc-version", "2.38"),
        tag=plan["tag"],
        resources=config.get("packaging", {}).get("required-resources", []),
    )
    hashes = list(assets.glob("*.hash"))
    if inputs.get("generate-checksum", True):
        require(
            len(hashes) == 1 and hashes[0].read_text() == f"{digest}  {archive.name}\n",
            "Downloaded checksum file does not match the archive",
        )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "operation",
        choices=[
            "paths",
            "validate",
            "validate-ci",
            "ci",
            "frontend",
            "frontend-ci",
            "frontend-build",
            "build",
            "preflight",
            "publish",
        ],
    )
    args = parser.parse_args()
    try:
        if args.operation == "paths":
            for key, value in source_paths(
                json.loads(os.environ.get("INPUTS_JSON", "{}")), Path.cwd()
            ).items():
                output(key, value)
            return
        inputs, config = settings()
        if args.operation == "validate":
            validate(inputs, config)
        elif args.operation == "validate-ci":
            validate(inputs, config, ci=True)
        elif args.operation == "ci":
            python_ci(inputs, config)
        elif args.operation == "frontend":
            frontend(inputs, config)
        elif args.operation == "frontend-ci":
            frontend_ci(inputs, config)
        elif args.operation == "frontend-build":
            frontend(inputs, config, build=True)
        elif args.operation == "build":
            build(inputs, config)
        else:
            metadata = source_metadata(inputs, config)
            plan = plan_for(inputs, metadata)
            for key, value in {
                "publish-release": plan["publish_release"],
                "publish-docker": plan["publish_docker"],
                "tag": plan["tag"],
                "prerelease": plan["prerelease"],
                "docker-image": image_name(inputs, identity(inputs, metadata)),
            }.items():
                output(key, value)
            if args.operation == "preflight":
                preflight(plan)
            else:
                preflight(plan)
                verify_artifact(inputs, config, plan)
                if inputs.get("dry-run", False):
                    print("Dry run: archive verified; publication skipped")
                else:
                    publish(plan, "release-assets", inputs.get("release-notes", ""))
    except (BuildError, OSError, ValueError, subprocess.CalledProcessError) as error:
        parser.exit(1, f"Build rejected: {error}\n")


if __name__ == "__main__":
    main()
