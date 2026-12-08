# UC Integration Build

Reusable GitHub Actions workflows for native ARM64 Unfolded Circle integration builds. Uses uv, locked Python dependencies and PyInstaller on `ubuntu-24.04-arm`, with mandatory metadata, ELF and archive validation before publishing.

**Release: 1.0.0.** Use `@v1` for compatible 1.x updates, `@v1.0.0` for this exact release, or a reviewed commit SHA for an immutable source reference. Version tags such as `v1.0.0` remain fixed; the `v1` tag advances to tested, compatible releases. Breaking interface changes require a new major version.

Consumers do not need to use or install uv. The workflow uses uv internally and accepts either `pyproject.toml` plus `uv.lock`, or conventional requirements files: `requirements.txt` and `requirements-build.txt` (including PyInstaller). Quality tools declared in any dependency group (including included groups), or conventional test/lint/typing requirements files, enable checks. Python typing prefers ty when declared or configured, otherwise mypy; `ci.type-checker` can select either explicitly. The `run-tests`, `run-lint`, and `run-type-check` controls default to `"auto"`; `"true"` requires a configured check, and `"false"` disables it. Existing dependency groups can be mapped in TOML; coverage is opt-in. Set `pyinstaller-args` to a JSON argument array for additional flags, or keep them in `.uc-build.toml`. Complex packaging belongs in a checked-in spec file.

```yaml
name: Build and release
on:
  push:
    tags: ["v*"]
  workflow_dispatch:
permissions:
  contents: read
  actions: read
jobs:
  build:
    uses: JackJPowell/uc-intg-build/.github/workflows/build.yml@v1
    permissions:
      contents: write
      actions: read
      packages: write
```

Python selection is explicit `python-version` → `.python-version` in `working-directory` → `3.14`. CI and packaging use the same selection; the helper tooling uses its own pinned environment.

In `build.yml`, `publish-docker` defaults to `auto`: a `Dockerfile` in `working-directory` enables GHCR publication for eligible release events. A custom `dockerfile` path is detected instead when configured. Use `publish-docker: "false"` to disable or `"true"` to require it. These overrides are strings.

GitHub validates the permission envelope of every nested job. The combined `build.yml` entry point requires the caller permissions shown above even when publishing is disabled; validation jobs explicitly reduce their tokens to read-only, and skipped publication jobs receive no runner or token.

Choose your adoption level:

| Workflow | Responsibility | Caller permissions |
| --- | --- | --- |
| `ci.yml` | Standard optional quality checks | `contents: read`, `actions: read` |
| `package.yml` | Build, stage, validate and upload an archive; no CI or publication | `contents: read`, `actions: read` |
| `release.yml` | Verify an artifact from the same run and create a tag-based GitHub release; no rebuild | `contents: write`, `actions: read` |
| `docker.yml` | Independently build/publish a GHCR image for an eligible existing tag | `contents: read`, `actions: read`, `packages: write` |
| `build.yml` | Default CI → package → preflight → optional image → release orchestration | All three scopes above, with write scopes for publication |

Start with the complete [three-stage caller](examples/modular-integration.yml). It includes PR/branch checks, packaging, tag/manual release gating, concurrency and PyInstaller flags. Replace its CI or release job with your own without changing packaging. The [Release Please caller](examples/release-please.yml) uses existing Release Please config and attaches the validated package to the release it creates; it does not invoke our release publisher. See [composition and prerequisites](docs/composition.md).

For independent CI, call `.github/workflows/ci.yml@v1` from pull requests, branch pushes or manual runs with only `contents: read` and `actions: read`. See [CI example](examples/ci.yml). `build.yml` remains the convenient combined interface.

Tag pushes may publish. A manual dispatch builds without publishing unless an explicit `release-tag` names an existing tag at the tested commit. `dry-run: true` always suppresses GitHub Releases and GHCR publication. Pull requests may upload validated Actions artifacts, but never publish releases or images. Call these workflows from `pull_request`, never from `pull_request_target` when checking untrusted code.

GitHub release notes automatically use the matching version section from
`CHANGELOG.md` under `working-directory`, falling back to GitHub-generated notes
when no matching entry exists. Set `release-notes` to override this with a complete
checked-in notes file.

Archives retain the Integration Manager conventions: `uc-intg-<name>-<version>-aarch64.tar.gz`, with `driver.json`, optional custom icon, and `bin/driver` plus its onedir runtime. The checksum is `<driver_id>.hash`, containing SHA-256 and the archive basename. The default required-glibc ceiling is **2.38**; native Ubuntu builds that require 2.39 are rejected. Static checks do not establish complete runtime compatibility.

Hosted pilots cover [Integration Manager's frontend build, CI and ARM64 packaging](https://github.com/JackJPowell/uc-intg-manager/actions/runs/46904140635), [Demo's conventional Python build](https://github.com/JackJPowell/uc-intg-demo/actions/runs/46908778808), and [Demo's GHCR and GitHub prerelease publication](https://github.com/JackJPowell/uc-intg-demo/actions/runs/46934946632). Both inspected pilot archives passed the 2.38 GLIBC ceiling and independent archive/checksum validation. These checks do not certify behavior on a physical Remote Two or Remote 3; validate each integration on its supported firmware before production adoption.

Read [configuration and all inputs](docs/configuration.md), [architecture](docs/architecture.md), [migration](docs/migration.md), [troubleshooting](docs/troubleshooting.md), and [implementation status and pilot checklist](docs/implementation-report.md).

To develop the helpers:

```sh
uv sync --locked --all-groups
uv run --no-sync pytest --cov=scripts
uv run --no-sync ruff check scripts tests uc_build.py
uv run --no-sync ruff format --check scripts tests uc_build.py
uv run --no-sync python scripts/generate_workflows.py
actionlint .github/workflows/*.yml examples/*.yml
```

The repository's `test.yml` runs helper tests and an isolated consumer fixture through the reusable workflow on GitHub ARM64. That fixture tests packaging and startup, not integration behavior on a physical remote.
