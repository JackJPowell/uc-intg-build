# Implementation report

Status: local implementation preview, updated December 2, 2026. Stable acceptance remains open pending GitHub-hosted execution and physical-device pilots. No external repositories, releases, images or version tags were modified or published.

## Implemented architecture

- Primary `build.yml`: mandatory reusable CI, fresh native ARM64 packaging, read-only publication preflight, optional Docker job, then GitHub release publication. Independent `ci.yml`, `package.yml`, `release.yml` and `docker.yml` stages are included. Release consumes an existing artifact without rebuilding; callers own CI sequencing when using stages independently.
- Version-matched helper checkout resolves the actual centralized SHA from the calling run. Source and tooling checkouts and helper/CI/build Python environments are separate.
- Optional locked uv dependency groups or conventional requirements files, configurable Python (explicit input, then project .python-version, then 3.14), optional extra Python matrix, pytest with opt-in coverage, Ruff formatting/lint and mypy checks for configured groups.
- PyInstaller onedir generation or custom spec, structured collection/data/resource overrides, optional native packages and repository-owned Python preparation/validation hooks.
- ELF architecture/type and required GLIBC validation across the actual delivered files, with a default ceiling of 2.38. Required shared libraries, GLIBCXX/CXXABI, interpreter and runtime paths are reported where available. Corrupt, unsupported or uninspectable ELF fails the build.
- Safe symlink materialization, deterministic archive headers/order, official installation layout checks, metadata/icon/resource checks, size gates, SHA-256 assets and build summaries.
- Deterministic npm/pnpm/Yarn installation, Node version selection, frontend checks, production compilation and expected-asset checks. Conventional integrations perform no Node setup.
- GitHub-native tag/manual/dry-run publishing with GITHUB_TOKEN, no tag creation, no automatic release/asset replacement, stable/prerelease behavior and checked-in or generated notes. Downloaded archives are revalidated before release creation.
- Optional GHCR multi-platform Buildx/QEMU distribution, GHA layer cache, OCI labels, provenance and configurable image SBOM. Images publish before releases, with documented partial-failure recovery.
- Full SHA action pins with version comments, Dependabot configuration, examples, changelog and MIT license.

## Public interface

The authoritative typed interface and complete defaults are in [inputs.md](inputs.md), generated from the workflow definitions. It includes all specification inputs plus structured `config-file`, `working-directory`, extra test versions, explicit manual `release-tag`, release notes, image-name override and optional Docker supply-chain controls. Package and combined outputs are `artifact`, `version`, `source-sha` and `sha256`. CI/package/release/image stages expose scoped inputs.

The default caller remains a single reusable job; see [standard integration](../examples/standard-integration.yml), [independent CI](../examples/ci.yml), [frontend integration](../examples/frontend-integration.yml), and [custom spec](../examples/custom-build.yml). The displayed `@v1` references are future stable usage, not tags published by this work. Pin a reviewed commit SHA for the pilot.

Consumer dependency tooling was subsequently made optional: the workflow still uses uv internally, but requirements-based consumers need neither uv.lock nor pyproject.toml. All quality checks can be independently disabled without installing their optional tool dependencies. Requirements that are not fully pinned cannot provide the same reproducibility guarantees as a lockfile.

## Deviations and rationale

| Decision | Rationale |
| --- | --- |
| Additional `actions: read` caller permission | Resolves the exact helper SHA from GitHub's calling-run metadata, rather than guessing the workflow ref from the caller context. |
| Combined build callers allow both contents/packages write in their permission envelope | GitHub validates nested job permission requests even when publishers will be skipped. Actual validation jobs explicitly use read-only tokens; standalone CI and packaging need no write permission; independent release needs no package-write permission. This differs from granting packages write only when selecting Docker in the caller YAML. |
| Structured TOML and checked-in Python hooks instead of many shell inputs | Supports integration customization without shell interpolation. PyInstaller accepts extra argument arrays with reserved output controls, or a mutually exclusive custom spec. |
| Every manual publish requires an explicit existing release tag | Prevents unexpected publication even when manually dispatching on a tag ref; the tag must point at the tested commit. |
| Custom specs must produce onedir `driver/driver` | Keeps archive executable/layout validation unambiguous and follows the official Python recommendation. |
| Icons must be valid before packaging | Enables early metadata validation and avoids silently rewriting resources. The Manager migration example uses a committed prepared icon. |
| Missing optional Python tool groups are logged and skipped | Enables small conventional projects without forcing unused tools; configured groups must work. |
| Docker uses emulation for nonnative targets | Keeps multi-platform support compact; native Docker matrices are deferred until pilot timings justify manifest orchestration. Remote packaging itself is always native ARM64. |
| Image provenance included; archive attestations/SBOM deferred | Maintains a small caller permission surface while scanner coverage and attestation permissions are evaluated. Image SBOM is optional. |
| No applied pilot migrations or stable tags | Those require actual consumer execution, performance comparison and device results. Migration templates and a test-record checklist are provided. |

The official installation documentation confirms the 100 MB compressed maximum. No upstream standalone metadata JSON schema was available in the inspected documentation; metadata validation implements documented constraints and checks common required fields rather than claiming schema certification. The reserved-system-identifier rejection list is conservative and not a complete copy of the firmware's account list.

## Verification performed

| Check | Result |
| --- | --- |
| Helper/integration contract tests on local Python 3.14.10 | 196 passed after composition/default/CI/frontend-order/artifact-path/mypy-target updates; includes Python selection in CI/packaging, Dockerfile detection and publication gates, stage contracts, reserved arguments, dry runs and artifact source/digest mismatch rejection |
| Ruff lint and formatting | Passed for helpers, tests and absolute-path launcher |
| Official actionlint 1.7.12 release binary | All six generated workflows and seven consumer YAML examples passed after refactoring |
| Actual locked fixture CI on Python 3.14.10 | Passed interpreter installation, lock check, isolated sync, pytest/coverage, lint and formatting |
| Actual npm frontend fixture | Passed npm ci, lint/type syntax checks, Node tests, production compilation and expected assets |
| Packaging helper end-to-end | Passed with real synthetic AArch64 ELF section fixtures, symlink materialization, archive round-trip, metadata/ELF inspection and checksums |
| Separate-consumer equivalent contract | Passed from an isolated temporary caller tree, including a consumer `scripts` package that cannot shadow helpers; tested locked environment selection, complete build orchestration and downloaded archive/checksum tampering rejection |
| Workflow/helper SHA bootstrap | Passed mocked GitHub API contract cases for matching, missing and ambiguous referenced revisions |
| GitHub-hosted ARM64 PyInstaller execution | Configured in `test.yml` for plain and frontend consumers; not executed in this local workspace |
| GitHub Releases/GHCR publication | Event/ref/preflight behavior tested without publishing; live API write behavior not exercised |
| Physical Remote Two / Remote 3 | Not performed |

Tests include valid/invalid metadata and icons; semantic/project/tag version mismatches; numeric GLIBC comparison; required-versus-exported symbols; compatible/incompatible ELF, wrong architecture and corrupt libraries; GLIBCXX/CXXABI reporting without thresholds; broken/escaping/cyclic/file/directory symlinks; traversal and unsupported archive entries; missing/nonexecutable binaries; oversized archives; deterministic output; invalid release configuration and API failures; frontend lock selection and exact manager versions; and generated-workflow/pin consistency.

## Known limits and remaining acceptance work

Static ELF checks cannot establish device sandbox library availability, hardware compatibility, network behavior or historical firmware support. The 2.38 default reflects the supplied measured devices. The local host is macOS ARM64; no native Linux build or deployment result is inferred from local helper tests. Build report duration measures packaging work, including dependency sync/frontend compilation, and excludes queue time, helper setup and the preceding CI jobs.

The exact-SHA bootstrap requires GitHub to expose one central revision in the run's referenced-workflows metadata; this is tested as an API contract and must be confirmed by the live smoke workflows. One central revision per caller run is supported. Consumer locks, exact Python patches and immutable workflow SHAs improve repeatability, but GitHub runner images, apt repositories and external build toolchains can still change.

GitHub and GHCR cannot publish transactionally. A failed release may leave a published container, and container retries may update mutable tags. Existing GitHub releases are deliberately blocked from automatic repair; see [recovery procedures](troubleshooting.md).

## Recommended next steps

1. Put this implementation on a reviewed branch in `JackJPowell/uc-intg-build` and run `test.yml`. Confirm nested helper checkout, permission envelopes, combined, frontend and standalone ARM64 packaging smoke jobs and final ABI reports.
2. Prepare the Plex migration using its current supported Python version, compare cold/warm build duration and archive characteristics, then repeat using Python 3.14.
3. Install both builds on physical Remote Two and Remote 3, recording firmware versions and functional results in the [pilot checklist](migration.md).
4. Prepare Integration Manager with its frontend/resource configuration and a committed valid icon. Validate its remote UI and unchanged external Docker runtime.
5. Exercise stable/prerelease GitHub Releases and GHCR against a disposable pilot tag/repository, including failures and reruns. Review the interface and publish immutable `v1.0.0` plus a maintained `v1` reference only after acceptance results are recorded.

## Composition update — December 2, 2026

The package stage now uploads read-only PR Actions artifacts, accepts an explicit source ref and returns the checked-out SHA/digest. Report source identity is checked by the release stage before publication. Complete modular and Release Please callers are included; the latter expects a tagged draft, attaches assets, and publishes the draft using the caller's own GitHub job. No stable tag, external write, hosted workflow run or device validation was performed by this update. The preview release alias changed meaning; use build.yml for the previous full-pipeline behavior.

The combined Docker setting now defaults to Dockerfile detection (`publish-docker: "auto"`). Explicit overrides are quoted strings `"true"` and `"false"`, replacing the preview boolean interface. Examples let project .python-version files select the consumer interpreter.

CI controls now default to strings auto/true/false, report runs and skips in job summaries, and permit explicit dependency-group mappings. The Manager example maps its existing dev group directly, replacing the earlier group-alias migration instruction. Automatic entrypoint discovery now includes main.py; ambiguous candidates require an explicit entrypoint. Frontend support remains opt-in as requested and adds no Node setup to non-frontend integrations.

Manager pilot exposed a CI ordering defect: Python smoke tests require compiled SPA assets. Frontend-enabled primary CI now runs frontend checks and compilation before Python tests, with one dependency installation; extra Python matrix jobs also build assets before pytest. Non-frontend jobs skip both operations. The Manager example now checks static/app/index.html and maps the prepared icon consistently. Manager-specific tests of the former inline workflow must be migrated in the Manager repository; no Manager tests were edited here.

The hosted pilot reached artifact upload and exposed rejection of source/./release-assets by upload-artifact. Bootstrap now resolves source and artifact directories to absolute normalized paths before reading integration configuration; upload and download use those outputs. Tests cover root/subdirectory normalization, traversal rejection and both artifact action interfaces. Hosted rerun remains required after updating the caller pin.

## Hosted Manager pilot — December 2, 2026

[Run 46904140635](https://github.com/JackJPowell/uc-intg-manager/actions/runs/46904140635) passed CI, frontend checks/build, native ARM64 packaging and artifact upload. Docker/release jobs were skipped for the dry run; their live publication remains untested. The artifact report records Python 3.14.10, PyInstaller 6.22.3, 35 inspected ELF files and a maximum required GLIBC of 2.38 (libstdc++.so.6), with no ELF errors. The installation archive is 21,203,986 bytes. Its SHA-256 was independently checked against the report and its archive structure/ELF requirements were revalidated locally. driver.json, bin/driver, static/app/index.html and the prepared root icon are present. No device install/runtime result is inferred.

A [Demo caller](../examples/demo-integration.yml) is prepared for a non-frontend pilot. It uses the existing project lock/build group and original strip/zeroconf flags, uses conventional repository/entrypoint/image defaults and disables publication. The default archive basename is now uc-intg-demo rather than the legacy uc-intg-demo_integration Demo has subsequently adopted test/lint/typing groups and project-level tool settings, so all standard checks are selected automatically. Its hosted pilot remains outstanding.

The default mypy invocation now respects tool.mypy.files in pyproject.toml, falling back to . when no targets are configured. Demo needs no .uc-build.toml. The local fix requires a new shared commit and updated caller pin before trialing the minimal example.
