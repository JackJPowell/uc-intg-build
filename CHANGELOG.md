# Changelog

## 1.0.1 - 2026-12-08

### Added

- Detect pytest, Ruff, mypy and ty across all dependency groups, including included groups, and install the group providing each selected tool. Prefer ty when declared or configured, with explicit group/checker overrides and existing check-mode controls.

## 1.0.0 - 2026-12-03

Initial stable interface for reusable Unfolded Circle integration workflows.

### Added

- Independent CI, native ARM64 packaging, GitHub release and GHCR workflows, plus `build.yml` to compose the standard pipeline.
- Python selection from an explicit input, the project's `.python-version`, or a 3.14 fallback. Support for locked uv projects and conventional requirements files without requiring consumers to adopt uv.
- Optional pytest, Ruff and mypy checks with `auto`, required and disabled modes, existing dependency-group mappings, opt-in coverage and job-summary reporting.
- Conventional `driver.py`, `main.py` and `__main__.py` entrypoint discovery, additional PyInstaller argument arrays and custom onedir specs. Normal integrations can use existing project/tool configuration without a `.uc-build.toml` file.
- Optional frontend checks and compilation with locked npm, pnpm or Yarn dependencies, project-specific Node selection and installed-asset validation.
- Required metadata, icon, AArch64 ELF, GLIBC, resource and archive validation. The default required-GLIBC ceiling is 2.38; the compressed archive limit defaults to 100 MB.
- Safe symlink materialization, normalized archive metadata, SHA-256 assets and build reports recording source identity and archive digests. Release jobs verify and publish the same-run artifact without rebuilding.
- Tag/manual publication gates, dry runs, automatic prerelease detection and protection against replacing existing releases or assets. Release notes use the matching changelog entry, an explicit notes file or GitHub-generated notes.
- Dockerfile-based automatic GHCR publication, multi-platform builds, stable-only `latest` tagging, build provenance and optional image SBOMs.
- Commit-pinned actions, exact helper-revision resolution, separate helper/CI/build environments, stage-specific permissions, consumer examples and migration guidance, including Release Please composition.

### Fixed during pilots

- Build frontend assets before Python tests that inspect the compiled SPA, including additional-interpreter CI jobs.
- Normalize source and artifact paths before upload/download, avoiding rejection of `source/./release-assets` paths.
- Honor mypy targets declared in `pyproject.toml` instead of overriding them with `.`.
- Align the Manager example with its Quart/Hypercorn collection, strip option, SPA output paths, prepared icon and existing test dependencies.
- Include source identity in checksum-test fixtures and cover both local and GitHub-hosted environments.

### Validation

- Integration Manager passed hosted frontend checks, Python CI, native ARM64 packaging and artifact upload.
- Demo passed hosted conventional Python CI and packaging, followed by GHCR and GitHub prerelease publication with installation archive and checksum assets.
- Independently verified both pilot archive checksums and installation layouts; inspected ELF requirements did not exceed GLIBC 2.38.
- Physical-device compatibility remains integration- and firmware-specific; hosted build results do not certify remote runtime behavior.
