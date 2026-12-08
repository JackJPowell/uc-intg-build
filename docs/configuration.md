# Configuration

The full typed public interface is in [inputs.md](inputs.md) and each workflow's `workflow_call` definition. Packaging and combined workflow outputs are `artifact` (the GitHub Actions artifact name), `version`, `source-sha` and `sha256`. Independent stage input lists are in inputs.md. CI accepts only source/dependency, check and optional frontend inputs; packaging and publication options are excluded. CI does not require a build dependency group or packaging requirements file.

## Dependency formats

Consumer repositories do not need to adopt or install uv. `dependency-mode: auto` uses a committed `uv.lock` when present; otherwise it uses requirements files. Set `dependency-mode: uv` or `requirements` to select explicitly. The workflow installs uv internally for interpreter/environment management in either mode.

Requirements mode needs no `pyproject.toml` or `uv.lock`. Defaults are `requirements.txt` for runtime dependencies and `requirements-build.txt` for packaging dependencies, including PyInstaller. Optional `requirements-test.txt`, `requirements-lint.txt`, and `requirements-typing.txt` enable the corresponding quality checks. Existing pip, pip-tools, Poetry or other tooling can generate these files; no local uv command is required.

Override paths with checked-in configuration:

```toml
[dependencies]
runtime = ["requirements.txt"]
build = ["requirements-build.txt"]
test = ["requirements-test.txt"]
lint = ["requirements-lint.txt"]
typing = ["requirements-typing.txt"]
```

Only runtime plus selected tool files are installed in CI; packaging installs runtime plus build files in a fresh separate environment. Requirements files are never regenerated or modified. For reproducibility, commit fully pinned transitive requirements, preferably including hashes, using your preferred dependency tool. Unpinned requirements remain supported but resolve against the current package index and are not equivalent to a locked build. Keep test/lint/typing dependencies out of runtime/build files if you want them excluded from packaging.

## Optional quality checks

```yaml
with:
  run-tests: "false"       # pytest and frontend tests
  run-lint: "false"        # Ruff lint/format and frontend lint
  run-type-check: "false"  # mypy/ty and frontend type checks
```

Each control is the string `"auto"` (default), `"true"`, or `"false"`. Auto runs configured checks and reports missing checks as skipped. True requires at least one configured Python or enabled frontend check for that category; absence fails before installing Python check tools. False skips that category and does not install its optional tools. If both languages configure a category, both run. Explicitly configured missing dependency groups, requirements files or frontend scripts fail unless that category is disabled. Real check failures always fail CI. Check results/skips are also written to the Actions job summary. Metadata, ELF, resource and archive gates remain independent of optional checks.

Existing uv group names can be mapped without editing dependency declarations:

```toml
[ci]
test-group = "dev"
lint-group = "lint"
type-group = "typing"
```

Mappings select dependencies, not commands: tests still use pytest, lint/format use Ruff, and types use mypy or ty as selected below. Without explicit mappings, tools are detected across all dependency groups, including `include-group` entries: pytest enables tests, Ruff enables lint/format, and mypy or ty enables typing. Conventional groups `test`, `lint`, `typing` are preferred when they provide the selected tool; otherwise the first matching group in declaration order is installed. Shared groups such as `dev` work without mappings. A conventional group still enables its check if no matching tool is declared, preserving existing behavior. Shared mapped groups are installed once; a disabled check does not select its group, although another check can still select that same group. Requirements mode uses `[dependencies]` file lists instead of group mappings. Custom validation scripts remain available for other tooling.

## Optional uv project convention

```toml
[project]
name = "uc-intg-example"
version = "1.0.0"
requires-python = ">=3.11"
dependencies = ["ucapi"]

[dependency-groups]
test = ["pytest", "pytest-asyncio", "pytest-cov"]
lint = ["ruff"]
typing = ["mypy"]
build = ["pyinstaller>=6.18"]
dev = [
  {include-group = "test"},
  {include-group = "lint"},
  {include-group = "typing"},
  {include-group = "build"},
]
```

For uv-mode projects, run `uv lock` locally and commit `uv.lock`. Resolve a PyInstaller release that supports the selected interpreter; CI installs exactly that version. The selected uv release is 0.13.10. An omitted or empty `python-version` reads `.python-version` in `working-directory`, falling back to `3.14` only when that file does not exist. Explicit input takes precedence. The file must contain one interpreter request; blank lines and comments are allowed, but empty files or multiple versions fail. Parent directories are not searched. Both standard CI and packaging resolve this setting; additional CI matrix entries override it for their own checks. Helper tooling retains its own Python version.

`python-version: "3.14"` selects a current patch; use an exact patch plus immutable workflow SHA to strengthen reproducibility. Pin native packages to available package versions when practical. GitHub runner images and apt repositories themselves move over time.

Python type checks automatically select ty when it is declared in any dependency group, the working directory contains a `ty.toml` file, or pyproject.toml has a `[tool.ty]` table; otherwise they select mypy. With an explicit `ci.type-group`, dependency detection is limited to that group and its included groups. If both tools are declared, ty takes precedence. Set `ci.type-checker = "mypy"` or `"ty"` to choose explicitly. For example, `[dependency-groups]` with `typing = ["ty"]` is sufficient: no `[tool.ty]`, `ty.toml`, or .uc-build.toml is required. Dependencies remain installed from the project lockfile. Requirements mode retains its existing file selection and uses tool configuration or `ci.type-checker` to select the checker; provide the executable in `requirements-typing.txt` or mapped files.

The ty command is `ty check`, with no default path arguments, so [ty source selection](https://docs.astral.sh/ty/configuration/) applies. `ci.type-args` supplies arguments after `ty check`. By default, mypy honors `tool.mypy.files` in pyproject.toml; without configured targets it checks `.`. Explicit `ci.type-args` overrides that selection. No .uc-build.toml is required for projects using conventional layout and tool configuration.

Defaults run pytest without coverage flags, `ruff check`, `ruff format --check`, and the selected Python type checker only when a matching dependency group or requirements file exists and its switch is enabled. Missing optional groups are logged as skipped. A configured group with a missing executable fails. `test-python-versions` is a JSON string array for additional checks; the packaging interpreter is always checked. If the integration uses different tools, disable that standard check and run a checked-in Python validation script.

Entrypoint discovery accepts root `driver.py`, `main.py`, or `__main__.py`; `intg-<name>/driver.py` or `main.py`; and `uc_intg_<name_with_underscores>/__main__.py`, `driver.py`, or `main.py`. Exactly one candidate must exist; otherwise set `entrypoint` explicitly. Any other source path can be supplied explicitly. `integration-name` defaults to the `uc-intg-` repository suffix, otherwise `driver_id`; it changes package/image names, never metadata identity. Use an explicit name to preserve an existing release convention.

## Structured overrides

All paths are relative to `working-directory`. Absolute and parent-traversing paths are rejected by helpers. Runtime resources belong in `bin`, `config` or `data`; custom icons belong at the archive root. No metadata identity or version is rewritten.

```toml
[packaging]
pyinstaller-args = ["--strip", "--exclude-module", "tkinter"]
hidden-imports = ["example.plugins.network"]
collect-all = ["zeroconf"]
collect-data = ["certifi"]
collect-submodules = ["example.plugins"]
native-packages = ["libffi-dev", "libssl-dev"]
required-resources = ["bin/_internal/static/index.html", "example.png"]
prepare-script = "scripts/prepare_build.py"
smoke-test-args = ["--self-test"]

[packaging.data]
"app/static" = "static"

[packaging.resources]
"resources/example.png" = "example.png"
"defaults/settings.json" = "config/settings.json"

[ci]
# Optional dependency-group mappings for uv projects:
test-group = "test"
lint-group = "lint"
type-group = "typing"
type-checker = "auto" # auto detects ty dependencies/configuration; or choose "mypy" / "ty"
# Coverage is opt-in; include pytest-cov in the mapped group when using --cov.
test-args = ["tests", "--cov=app", "--cov-report=xml"]
lint-args = ["app", "tests"]
format-args = ["app", "tests"]
type-args = ["app"]
validation-script = "scripts/check_integration.py"

[frontend]
lint-script = "lint"
type-script = "typecheck"
test-script = "test:ci"
build-script = "build"
assets = ["app/static/index.html"]
```

Together with the dependency-file settings above, these are all supported TOML keys; unknown tables/keys reject the build. Mappings are source to destination. Additional PyInstaller arguments can be configured through the `pyinstaller-args` workflow input (a JSON array of strings) or `packaging.pyinstaller-args` (a TOML array). TOML arguments precede workflow arguments; values are passed directly without shell evaluation. The packager owns name, dist/work/spec paths, contents directory and onedir mode: attempts to override those options, including abbreviated flags, fail. Help/version flags, option terminators and additional spec files are also rejected. Use a custom spec for more complex PyInstaller behavior; generated command-line collection/data options are ignored with a spec. A spec cannot be combined with nonempty extra argument arrays; put its options in the spec itself. The spec must name its executable and onedir collection `driver` and honor PyInstaller's selected dist/work paths. Onefile specs fail because there is no expected directory. Required resources are checked in the final archive, not just the source checkout.

`prepare-script` runs in the isolated build environment after dependency sync, before frontend compilation and PyInstaller. Put any tools it needs in `build`. `validation-script` runs in the CI environment. Both are checked-in Python paths, not arbitrary shell command inputs. `smoke-test-args`, if present, runs the materialized executable on the build runner with a 45-second timeout; the program must provide a safe exit path. It does not replace device validation.

Custom icons are validated, not silently resized. Provide a prebuilt 90x90 PNG/JPG at most 16 KiB or use a preparation script. The source icon must already be available and valid for early source metadata validation; a preparation script should prepare other packaging resources, or validate and commit its icon output before CI.

## Frontends

Set `build-frontend: true` and `frontend-directory`. Node setup is otherwise skipped entirely. Node version precedence is workflow input, frontend `.nvmrc`, frontend `.node-version`, root `.nvmrc`/`.node-version`, `package.json` engines.node, then LTS 24.

Exactly one of `package-lock.json`, `pnpm-lock.yaml` and `yarn.lock` is required. npm uses `npm ci`; pnpm uses `--frozen-lockfile`; modern Yarn uses `--immutable`. pnpm/Yarn require an exact `packageManager` version in package.json, preventing an implicit package-manager upgrade. An exact npm version is also honored when declared. Yarn 2+ is obtained from its official `@yarnpkg/cli-dist` distribution. Download stores are cached; node_modules is not cached.

Configured frontend lint/type/test scripts run during CI; conventional scripts run when present. Tests prefer `test:ci` when present, otherwise `test`. The same auto/true/false controls apply; frontend support remains opt-in and performs no Node setup in other projects. In primary CI, frontend checks and compilation run before Python tests, so tests can inspect the compiled UI. Additional Python matrix jobs also build frontend assets before pytest. Packaging compiles again in its fresh job. `frontend.assets` must list expected output paths, which must exist and be nonempty after compilation. A spec or `packaging.data` must include those assets; use `required-resources` to check their installed paths. CI scripts must terminate (`test:ci`, rather than an interactive watcher).

## Releases and images

The combined `build.yml` entry point requires a caller permission envelope of `contents: write`, `packages: write` and `actions: read`, because GitHub checks all nested job permission requests before execution, including skipped publishers. Actual validation jobs explicitly reduce their tokens to read-only; only a running release or container publisher receives the respective write permission. Use independent `ci.yml` or `package.yml` with only `contents: read` and `actions: read`. `release.yml` needs `contents: write` and `actions: read`, and consumes an existing artifact without rerunning CI or packaging. `docker.yml` needs `packages: write`, `contents: read` and `actions: read`. See [composition](composition.md). A tag push must match driver.json verbatim after removing an optional `v`. PEP 440 project versions are compared using packaging's version normalization; e.g. `1.2.3b1` can match `1.2.3-beta.1`. Dynamic project versions are not evaluated by helpers. Archive executable is always `bin/driver`; there is no official executable metadata field. An optional consumer `executable` extension must agree with this path.

`prerelease` is the string `auto`, `true`, or `false`. Auto detects a hyphen in the semantic version. Build metadata alone does not make a prerelease. Stable images get the exact release tag and `latest`; prereleases get only the exact release tag. The default image is `ghcr.io/<owner>/uc-intg-<name>`, lowercased. Override `docker-image` to preserve a different GHCR repository. `publish-docker` is the string `auto` (default), `true`, or `false`. Auto detects a regular file at `dockerfile` (default `Dockerfile`) relative to `working-directory`; a missing file skips the combined workflow's Docker job. Explicit `"false"` disables it even when the file exists; `"true"` requests publication and the image build fails if its Dockerfile is missing. Quote boolean-looking overrides in YAML. This preview changes the former boolean input to a string. Tag/manual authorization, fork restrictions and dry-run suppression still apply. The independent `docker.yml` explicitly requests publication when called, so its Dockerfile must exist.

Dockerfile/context remain owned by the integration; no runtime behavior is injected. Docker provenance and SBOM are controlled by `docker-provenance` and `docker-sbom`.

Release notes use the section matching the release tag in `CHANGELOG.md` (or
`changelog.md`) under `working-directory`. Headings such as `## 1.2.3`,
`## v1.2.3 - 2026-12-01`, and `## [1.2.3](compare-url)` are supported, including
prerelease versions. Subsections and Markdown formatting are preserved; Unreleased
and other versions are excluded. If no matching nonempty entry exists, GitHub
generates notes and the release log reports the fallback. An explicit
`release-notes` path overrides changelog extraction and publishes that entire
checked-in file; a missing explicit file fails publication.

`generate-checksum: false` omits the `.hash` asset, but the build report still contains the SHA-256. The report is retained in the Actions artifact and not attached as a release asset. Every manual publication, including a dispatch on a tag ref, requires both an explicit existing `release-tag` and matching tested commit; there is no default version/tag creation.
