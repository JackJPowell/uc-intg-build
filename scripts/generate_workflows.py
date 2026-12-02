"""Generate reviewed reusable workflow interfaces. Run with the repository's test group."""

import json
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]
PINS = json.loads((ROOT / "scripts/action-pins.json").read_text())


def action(name, **options):
    return {"uses": f"{name}@{PINS[name]['sha']}", **options}


def inp(kind, default, description):
    return {"type": kind, "default": default, "description": description}


INPUTS = {
    "integration-name": inp(
        "string", "", "Package name; defaults to repository suffix or driver_id"
    ),
    "python-version": inp(
        "string", "", "Python version; .python-version in working-directory, then 3.14"
    ),
    "dependency-mode": inp(
        "string", "auto", "auto (uv.lock when present), uv, or requirements; uv is internal tooling"
    ),
    "test-python-versions": inp(
        "string", "[]", "Optional JSON array of additional CI Python versions"
    ),
    "max-glibc-version": inp("string", "2.38", "Highest permitted required GLIBC symbol version"),
    "entrypoint": inp("string", "", "Application entrypoint; auto-detect conventional paths"),
    "driver-json": inp("string", "driver.json", "Metadata path relative to working-directory"),
    "pyinstaller-args": inp("string", "[]", "JSON array of additional PyInstaller arguments"),
    "pyinstaller-spec": inp("string", "", "Custom onedir spec producing dist/driver/driver"),
    "config-file": inp(
        "string", ".uc-build.toml", "Structured integration-specific build settings"
    ),
    "working-directory": inp("string", ".", "Integration directory within the calling repository"),
    "run-tests": inp(
        "string", "auto", "auto runs configured tests; true requires a check; false skips"
    ),
    "run-lint": inp(
        "string",
        "auto",
        "auto runs configured lint and formatting; true requires a check; false skips",
    ),
    "run-type-check": inp(
        "string", "auto", "auto runs configured type checks; true requires a check; false skips"
    ),
    "build-frontend": inp(
        "boolean", False, "Enable deterministic frontend validation and compilation"
    ),
    "frontend-directory": inp("string", "", "Frontend directory relative to working-directory"),
    "node-version": inp("string", "", "Node version; project config then LTS 24"),
    "publish-release": inp("boolean", True, "Publish only for an authorized tag event/ref"),
    "publish-docker": inp(
        "string", "auto", "auto detects dockerfile; true or false explicitly enables/disables GHCR"
    ),
    "docker-platforms": inp("string", "linux/amd64,linux/arm64", "Docker target platforms"),
    "dockerfile": inp("string", "Dockerfile", "Dockerfile relative to working-directory"),
    "docker-image": inp(
        "string", "", "Optional GHCR image name; default ghcr.io/owner/uc-intg-name"
    ),
    "docker-provenance": inp("boolean", True, "Generate BuildKit maximum-mode provenance"),
    "docker-sbom": inp("boolean", False, "Generate an optional BuildKit image SBOM"),
    "max-archive-size-mb": inp("number", 100, "Maximum compressed archive size in decimal MB"),
    "prerelease": inp("string", "auto", "auto, true or false; auto detects hyphenated prerelease"),
    "generate-checksum": inp("boolean", True, "Attach driver_id.hash SHA-256 checksum"),
    "dry-run": inp("boolean", False, "Build and validate without publishing"),
    "release-tag": inp("string", "", "Explicit existing tag required to publish a manual dispatch"),
    "release-notes": inp(
        "string",
        "",
        "Optional notes file; otherwise matching changelog entry or GitHub-generated notes",
    ),
}

# Stage interfaces deliberately exclude unrelated orchestration controls.
CI_KEYS = {
    "integration-name",
    "python-version",
    "dependency-mode",
    "test-python-versions",
    "driver-json",
    "config-file",
    "working-directory",
    "run-tests",
    "run-lint",
    "run-type-check",
    "build-frontend",
    "frontend-directory",
    "node-version",
}
CI_INPUTS = {key: value for key, value in INPUTS.items() if key in CI_KEYS}
PACKAGE_KEYS = {
    "integration-name",
    "python-version",
    "dependency-mode",
    "max-glibc-version",
    "entrypoint",
    "driver-json",
    "pyinstaller-spec",
    "pyinstaller-args",
    "config-file",
    "working-directory",
    "build-frontend",
    "frontend-directory",
    "node-version",
    "max-archive-size-mb",
    "generate-checksum",
}
RELEASE_KEYS = {
    "integration-name",
    "driver-json",
    "config-file",
    "working-directory",
    "max-glibc-version",
    "max-archive-size-mb",
    "generate-checksum",
    "prerelease",
    "dry-run",
    "release-tag",
    "release-notes",
}
DOCKER_KEYS = {
    "integration-name",
    "driver-json",
    "config-file",
    "working-directory",
    "docker-platforms",
    "dockerfile",
    "docker-image",
    "docker-provenance",
    "docker-sbom",
    "prerelease",
    "dry-run",
    "release-tag",
}
SOURCE_REF = inp("string", "", "Source ref to check out; empty uses the caller commit")
PACKAGE_INPUTS = {key: value for key, value in INPUTS.items() if key in PACKAGE_KEYS}
PACKAGE_INPUTS["source-ref"] = SOURCE_REF
RELEASE_INPUTS = {key: value for key, value in INPUTS.items() if key in RELEASE_KEYS}
RELEASE_INPUTS["source-ref"] = SOURCE_REF
RELEASE_INPUTS["artifact"] = {
    "type": "string",
    "required": True,
    "description": "Validated package artifact from this run",
}
DOCKER_INPUTS = {key: value for key, value in INPUTS.items() if key in DOCKER_KEYS}
DOCKER_INPUTS["source-ref"] = SOURCE_REF


BOOTSTRAP = """import json, os, re, urllib.request
url = f"{os.environ['GITHUB_API_URL']}/repos/{os.environ['GITHUB_REPOSITORY']}/actions/runs/{os.environ['GITHUB_RUN_ID']}"
request = urllib.request.Request(url, headers={"Authorization": "Bearer " + os.environ["GH_TOKEN"], "Accept": "application/vnd.github+json"})
with urllib.request.urlopen(request, timeout=30) as response:
    run = json.load(response)
prefix = "JackJPowell/uc-intg-build/.github/workflows/"
shas = {item["sha"] for item in run.get("referenced_workflows", []) if item["path"].startswith(prefix)}
if len(shas) != 1 or not all(re.fullmatch(r"[0-9a-f]{40}", sha) for sha in shas):
    raise SystemExit("Cannot unambiguously resolve helper version from referenced_workflows; grant actions: read and invoke one uc-intg-build revision per run")
with open(os.environ["GITHUB_OUTPUT"], "a") as output:
    output.write("sha=" + shas.pop() + "\\n")
"""


def step(operation, **extra):
    return {
        "name": operation.capitalize(),
        "run": f'"$GITHUB_WORKSPACE/tooling/.venv/bin/python" "$GITHUB_WORKSPACE/tooling/uc_build.py" {operation}',
        "working-directory": "${{ steps.paths.outputs.source-path }}",
        **extra,
    }


def checkout_source(custom_ref=False):
    options = {"path": "source", "persist-credentials": False}
    if custom_ref:
        options["ref"] = "${{ inputs.source-ref || github.sha }}"
    return action("actions/checkout", **{"with": options})


def bootstrap(custom_ref=False):
    return [
        checkout_source(custom_ref),
        {
            "name": "Record source commit",
            "id": "source",
            "working-directory": "source",
            "run": 'commit=$(git rev-parse HEAD)\necho "UC_SOURCE_SHA=$commit" >> "$GITHUB_ENV"\necho "sha=$commit" >> "$GITHUB_OUTPUT"',
        },
        {
            "name": "Resolve invoked workflow commit",
            "id": "helpers",
            "working-directory": "${{ github.workspace }}",
            "env": {"GH_TOKEN": "${{ github.token }}"},
            "run": "python3 - <<'PY'\n" + BOOTSTRAP + "PY\n",
        },
        action(
            "actions/checkout",
            **{
                "with": {
                    "repository": "JackJPowell/uc-intg-build",
                    "ref": "${{ steps.helpers.outputs.sha }}",
                    "path": "tooling",
                    "persist-credentials": False,
                }
            },
        ),
        action(
            "astral-sh/setup-uv",
            **{
                "with": {
                    "version": "0.13.10",
                    "enable-cache": True,
                    "cache-dependency-glob": "**/uv.lock\n**/*requirements*.txt\n**/*.lock",
                }
            },
        ),
        {
            "name": "Install locked helper environment",
            "working-directory": "${{ github.workspace }}",
            "run": 'uv sync --project "$GITHUB_WORKSPACE/tooling" --locked --no-default-groups --python 3.14',
        },
        step("paths", id="paths", **{"working-directory": "${{ github.workspace }}"}),
    ]


def frontend_setup():
    return [
        action(
            "actions/setup-node",
            **{
                "if": "inputs.build-frontend",
                "with": {"node-version": "${{ steps.validate.outputs.node-version }}"},
            },
        ),
        action(
            "actions/cache",
            **{
                "if": "inputs.build-frontend",
                "with": {
                    "path": "~/.npm\n~/.cache/pnpm\n~/.yarn/berry/cache\nsource/**/.yarn/cache",
                    "key": "frontend-${{ runner.os }}-${{ runner.arch }}-${{ steps.validate.outputs.node-version }}-${{ hashFiles('source/**/package-lock.json', 'source/**/pnpm-lock.yaml', 'source/**/yarn.lock') }}",
                },
            },
        ),
    ]


def base(name, inputs=None):
    return {
        "name": name,
        "on": {"workflow_call": {"inputs": INPUTS if inputs is None else inputs}},
        "permissions": {"contents": "read", "actions": "read"},
        "defaults": {"run": {"shell": "bash"}},
        "env": {"INPUTS_JSON": "${{ toJSON(inputs) }}"},
    }


def generate():
    ci = base("Integration CI", CI_INPUTS)
    ci["concurrency"] = {
        "group": "uc-ci-${{ github.workflow }}-${{ github.ref }}-${{ inputs.working-directory }}-${{ inputs.integration-name }}",
        "cancel-in-progress": "${{ github.event_name == 'pull_request' || !startsWith(github.ref, 'refs/tags/') }}",
    }
    ci["jobs"] = {
        "validate": {
            "runs-on": "ubuntu-24.04-arm",
            "steps": bootstrap()
            + [step("validate-ci", id="validate")]
            + frontend_setup()
            + [step("frontend-ci"), step("ci")],
        },
        "additional-python": {
            "if": "inputs.test-python-versions != '[]'",
            "runs-on": "ubuntu-24.04-arm",
            "strategy": {
                "fail-fast": False,
                "matrix": {"python": "${{ fromJSON(inputs.test-python-versions) }}"},
            },
            "steps": bootstrap()
            + [step("validate-ci", id="validate")]
            + frontend_setup()
            + [step("frontend-build"), step("ci", env={"TEST_PYTHON": "${{ matrix.python }}"})],
        },
    }

    def forwarded(keys):
        return {key: "${{ inputs." + key + " }}" for key in sorted(keys)}

    def workflow_outputs(workflow, job, values):
        workflow["on"]["workflow_call"]["outputs"] = {
            key: {"description": description, "value": f"${{{{ jobs.{job}.outputs.{key} }}}}"}
            for key, description in values.items()
        }

    package = base("Package integration", PACKAGE_INPUTS)
    package["env"]["UC_PACKAGE_ONLY"] = "true"
    package["jobs"] = {
        "package": {
            "runs-on": "ubuntu-24.04-arm",
            "outputs": {
                "artifact": "${{ steps.build.outputs.artifact }}",
                "version": "${{ steps.validate.outputs.version }}",
                "source-sha": "${{ steps.source.outputs.sha }}",
                "sha256": "${{ steps.build.outputs.sha256 }}",
            },
            "steps": bootstrap(custom_ref=True)
            + [step("validate", id="validate")]
            + frontend_setup()
            + [
                step("build", id="build"),
                action(
                    "actions/upload-artifact",
                    **{
                        "with": {
                            "name": "${{ steps.build.outputs.artifact }}",
                            "path": "${{ steps.paths.outputs.assets-path }}/*",
                            "if-no-files-found": "error",
                            "retention-days": 7,
                        }
                    },
                ),
            ],
        }
    }
    public_outputs = {
        "artifact": "Validated archive artifact name",
        "version": "Integration version",
        "source-sha": "Packaged source commit",
        "sha256": "Archive SHA-256",
    }
    workflow_outputs(package, "package", public_outputs)

    release = base("Publish validated integration release", RELEASE_INPUTS)
    release["jobs"] = {
        "release": {
            "runs-on": "ubuntu-24.04",
            "permissions": {"contents": "write", "actions": "read"},
            "steps": bootstrap(custom_ref=True)
            + [
                action(
                    "actions/download-artifact",
                    **{
                        "with": {
                            "name": "${{ inputs.artifact }}",
                            "path": "${{ steps.paths.outputs.assets-path }}",
                        }
                    },
                ),
                step("publish", env={"GH_TOKEN": "${{ github.token }}"}),
            ],
        }
    }
    docker = base("Publish integration image", DOCKER_INPUTS)
    # This stage publishes images only; GitHub release creation remains separate.
    docker["env"]["UC_DOCKER_ONLY"] = "true"
    plan_outputs = {
        key: "${{ steps.plan.outputs." + key + " }}"
        for key in ("publish-release", "publish-docker", "tag", "prerelease", "docker-image")
    }
    docker["jobs"] = {
        "plan": {
            "runs-on": "ubuntu-24.04",
            "outputs": {**plan_outputs, "source-sha": "${{ steps.source.outputs.sha }}"},
            "steps": bootstrap(custom_ref=True)
            + [step("preflight", id="plan", env={"GH_TOKEN": "${{ github.token }}"})],
        },
        "docker": {
            "needs": "plan",
            "if": "needs.plan.outputs.publish-docker == 'true'",
            "runs-on": "ubuntu-24.04",
            "permissions": {"contents": "read", "packages": "write"},
            "steps": [
                checkout_source(custom_ref=True),
                action("docker/setup-qemu-action"),
                action("docker/setup-buildx-action"),
                action(
                    "docker/login-action",
                    **{
                        "with": {
                            "registry": "ghcr.io",
                            "username": "${{ github.actor }}",
                            "password": "${{ github.token }}",
                        }
                    },
                ),
                action(
                    "docker/metadata-action",
                    id="meta",
                    **{
                        "with": {
                            "images": "${{ needs.plan.outputs.docker-image }}",
                            "tags": "type=raw,value=${{ needs.plan.outputs.tag }}\ntype=raw,value=latest,enable=${{ needs.plan.outputs.prerelease != 'true' }}",
                        }
                    },
                ),
                action(
                    "docker/build-push-action",
                    **{
                        "with": {
                            "context": "source/${{ inputs.working-directory }}",
                            "file": "source/${{ inputs.working-directory }}/${{ inputs.dockerfile }}",
                            "platforms": "${{ inputs.docker-platforms }}",
                            "push": True,
                            "tags": "${{ steps.meta.outputs.tags }}",
                            "labels": "${{ steps.meta.outputs.labels }}",
                            "cache-from": "type=gha",
                            "cache-to": "type=gha,mode=max",
                            "provenance": "${{ inputs.docker-provenance && 'mode=max' || 'false' }}",
                            "sbom": "${{ inputs.docker-sbom }}",
                        }
                    },
                ),
            ],
        },
    }
    # Pin the second job to the commit resolved by the first job.
    docker["jobs"]["docker"]["steps"][0]["with"]["ref"] = "${{ needs.plan.outputs.source-sha }}"

    build = base("Native integration build and release")
    build["concurrency"] = {
        "group": "uc-build-${{ github.workflow }}-${{ github.ref }}-${{ inputs.working-directory }}-${{ inputs.integration-name }}",
        "cancel-in-progress": False,
    }
    workflow_outputs(build, "package", public_outputs)
    read_permissions = {"contents": "read", "actions": "read"}
    build["jobs"] = {
        "ci": {
            "uses": "./.github/workflows/ci.yml",
            "permissions": dict(read_permissions),
            "with": forwarded(CI_KEYS),
        },
        "package": {
            "needs": "ci",
            "uses": "./.github/workflows/package.yml",
            "permissions": dict(read_permissions),
            "with": forwarded(PACKAGE_KEYS),
        },
        "preflight": {
            "needs": "package",
            "runs-on": "ubuntu-24.04",
            "outputs": plan_outputs,
            "steps": bootstrap()
            + [step("preflight", id="plan", env={"GH_TOKEN": "${{ github.token }}"})],
        },
        "docker": {
            "needs": ["package", "preflight"],
            "if": "needs.preflight.outputs.publish-docker == 'true'",
            "uses": "./.github/workflows/docker.yml",
            "permissions": {"contents": "read", "packages": "write", "actions": "read"},
            "with": {
                **forwarded(DOCKER_KEYS),
                "source-ref": "${{ needs.package.outputs.source-sha }}",
            },
        },
        "release": {
            "needs": ["package", "preflight", "docker"],
            "if": "always() && needs.package.result == 'success' && needs.preflight.result == 'success' && needs.preflight.outputs.publish-release == 'true' && (needs.docker.result == 'success' || needs.docker.result == 'skipped')",
            "uses": "./.github/workflows/release.yml",
            "permissions": {"contents": "write", "actions": "read"},
            "with": {
                **forwarded(RELEASE_KEYS),
                "artifact": "${{ needs.package.outputs.artifact }}",
                "source-ref": "${{ needs.package.outputs.source-sha }}",
            },
        },
    }
    checks = {
        "name": "Build system tests",
        "on": {"push": {"branches": ["**"]}, "pull_request": {}, "workflow_dispatch": {}},
        "permissions": {"contents": "read", "actions": "read"},
        "concurrency": {"group": "self-test-${{ github.ref }}", "cancel-in-progress": True},
        "jobs": {
            "scripts": {
                "runs-on": "ubuntu-24.04",
                "steps": [
                    action("actions/checkout", **{"with": {"persist-credentials": False}}),
                    action(
                        "astral-sh/setup-uv",
                        **{"with": {"version": "0.13.10", "enable-cache": True}},
                    ),
                    {"run": "uv sync --locked --all-groups --python 3.14"},
                    {"run": "uv run --no-sync ruff check scripts tests uc_build.py"},
                    {"run": "uv run --no-sync ruff format --check scripts tests uc_build.py"},
                    {"run": "uv run --no-sync pytest --cov=scripts --cov-report=term-missing"},
                    {
                        "run": "go run github.com/rhysd/actionlint/cmd/actionlint@v1.7.12 .github/workflows/*.yml examples/*.yml"
                    },
                ],
            },
            "consumer-smoke": {
                "uses": "./.github/workflows/build.yml",
                "permissions": {"contents": "write", "actions": "read", "packages": "write"},
                "with": {
                    "working-directory": "tests/fixtures/minimal",
                    "integration-name": "example",
                    "python-version": "3.14",
                    "dry-run": True,
                    "publish-release": False,
                },
            },
            "frontend-smoke": {
                "uses": "./.github/workflows/build.yml",
                "permissions": {"contents": "write", "actions": "read", "packages": "write"},
                "with": {
                    "working-directory": "tests/fixtures/minimal",
                    "integration-name": "example-ui",
                    "python-version": "3.14",
                    "dry-run": True,
                    "publish-release": False,
                    "build-frontend": True,
                    "frontend-directory": "ui",
                    "config-file": ".uc-build-frontend.toml",
                },
            },
        },
    }
    checks["jobs"]["package-smoke"] = {
        "uses": "./.github/workflows/package.yml",
        "permissions": {"contents": "read", "actions": "read"},
        "with": {
            "working-directory": "tests/fixtures/minimal",
            "integration-name": "standalone-example",
            "pyinstaller-args": '["--strip", "--exclude-module", "tkinter"]',
        },
    }
    return {
        "ci.yml": ci,
        "package.yml": package,
        "release.yml": release,
        "docker.yml": docker,
        "build.yml": build,
        "test.yml": checks,
    }


def serialize(value):
    text = yaml.safe_dump(value, sort_keys=False, width=110)
    for repository, pin in PINS.items():
        text = text.replace(
            f"uses: {repository}@{pin['sha']}\n",
            f"uses: {repository}@{pin['sha']} # {pin['version']}\n",
        )
    return (
        "# Generated by scripts/generate_workflows.py; edit the generator, then regenerate.\n"
        + text
    )


def input_document():
    lines = [
        "# Workflow inputs",
        "",
        "Generated from the public workflow interface.",
        "",
        "| Input | Type | Default | Purpose |",
        "| --- | --- | --- | --- |",
    ]
    for key, value in INPUTS.items():
        default = json.dumps(value["default"])
        lines.append(f"| `{key}` | {value['type']} | `{default}` | {value['description']} |")
    lines += [
        "",
        "## Independent stage interfaces",
        "",
        "`build.yml` accepts the common inputs above. Each independent stage accepts only:",
        "",
    ]
    for filename, stage_inputs in (
        ("ci.yml", CI_INPUTS),
        ("package.yml", PACKAGE_INPUTS),
        ("release.yml", RELEASE_INPUTS),
        ("docker.yml", DOCKER_INPUTS),
    ):
        lines += [f"### `{filename}`", "", ", ".join(f"`{key}`" for key in stage_inputs), ""]
    lines += [
        "`source-ref` (string, default empty) selects the source checkout for independent stages; empty uses the caller commit.",
        "`release.yml` additionally requires `artifact`, the package artifact name in the current run.",
        "Package outputs: `artifact`, `version`, `source-sha`, `sha256`. The combined workflow forwards these outputs.",
        "Packaging never publishes a release/image and does not require a tag or run CI.",
    ]
    return "\n".join(lines) + "\n"


if __name__ == "__main__":
    directory = ROOT / ".github/workflows"
    directory.mkdir(parents=True, exist_ok=True)
    for name, value in generate().items():
        (directory / name).write_text(serialize(value))
    (ROOT / "docs/inputs.md").write_text(input_document())
