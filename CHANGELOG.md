# Changelog

## Unreleased — 0.1.0 preview

- Honor mypy files configured in pyproject.toml without requiring a build-config override; simplify Demo's caller to conventional defaults.

- Resolve source and artifact directories to normalized absolute paths, avoiding upload-artifact rejection of the default source/./release-assets pattern.

- Build optional frontend assets before Python CI in primary and additional-interpreter jobs; reuse the primary frontend dependency installation for checks and compilation.
- Correct Manager's SPA resource paths to static/app/index.html and its prepared icon mapping.

- Add main.py entrypoint discovery alongside driver.py, with ambiguity requiring an explicit selection.
- Default optional CI checks to auto, with explicit required/disabled modes and summary reporting; make coverage opt-in and map existing uv dependency groups.
- Narrow CI to its own inputs and remove its packaging-dependency requirement; retain isolated opt-in frontend support for Manager.

- Align the Manager example with its current zeroconf/Quart/Hypercorn collection and strip flags; document the prepared icon, test-group alias and remaining migration gaps.

- Resolve consumer Python from explicit input, then .python-version in working-directory, then 3.14; use the same selection for primary CI and packaging.
- Default combined Docker publication to Dockerfile detection; publish-docker now accepts strings auto, true or false instead of a boolean.

- Split independent CI, package, GitHub release and GHCR workflows; keep build.yml as the combined entry point.
- Change preview release.yml from a full-build alias to an artifact-consuming publisher.
- Add PyInstaller argument arrays in workflow inputs and TOML, with reserved output controls and explicit spec handling.
- Record package source repository/directory/commit and check them before publication; expose source SHA and archive digest outputs.
- Add complete modular and Release Please callers, scoped input documentation and composition guidance.
- Upload validated Actions artifacts for PR builds without granting publication permissions.

- Populate GitHub release notes from the matching changelog version by default,
  preserving explicit notes-file overrides and generated-note fallback.
- Added reusable native ARM64 build, CI and validated release entry points.
- Added requirements-file support without requiring consumers to adopt uv, plus independent quality-check switches.
- Added isolated locked uv environments and configurable Python 3.14 builds.
- Added metadata, icon, ELF architecture/required-GLIBC, symlink and archive gates.
- Added deterministic archive writing, conventional SHA-256 assets and build diagnostics.
- Added guarded GitHub Releases, optional multi-platform GHCR publication, provenance and optional image SBOM.
- Added frontend package-manager locking, validation, asset checks and structured packaging overrides.
- Added helper tests, an isolated consumer smoke fixture, pinned actions and migration/pilot documentation.

No stable workflow version or successful physical-device validation is claimed.
