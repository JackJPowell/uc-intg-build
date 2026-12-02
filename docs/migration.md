# Migration and pilot plan

## Prepare an integration

1. Preserve the existing `driver_id`, semantic version, archive/image name and release tag prefix. Remove version mutation from CI. Compare project.version with driver.json before creating a tag.
2. Choose a dependency format: existing requirements-based projects can keep `requirements.txt`, add PyInstaller in `requirements-build.txt`, and optionally split check tools into test/lint/typing requirement files. No uv adoption is necessary. For uv-mode projects, move runtime requirements to `[project].dependencies`. Add PEP 735 groups for the tools actually used: `test`, `lint`, `typing`, `build`. Put PyInstaller only in `build`. Aggregate local development groups using include-group entries. Generate and commit `uv.lock` locally.
3. Add the [CI caller](../examples/ci.yml) with `contents: read` and `actions: read`. Pin the reusable workflow to a reviewed immutable commit during the pilot. Keep existing required branch checks until the replacement CI is verified.
4. Choose the [modular caller](../examples/modular-integration.yml), [Release Please caller](../examples/release-please.yml), or combined default. Independent package adoption does not require replacing existing CI/release jobs; see [composition](composition.md). Replace packaging/release logic with the [standard caller](../examples/standard-integration.yml). Start with `dry-run: true`, Docker disabled (`publish-docker: "false"`) and the integration's existing supported Python version. Keep the official builder's old workflow available as a comparison, but prevent both from publishing the same tag.
5. Add `.uc-build.toml` only for resources, frontend configuration or simple collection options. Preserve complex specs, adjusting their executable and collection name to `driver`. All final runtime files must be under `bin`, `config` or `data`.
6. Review the archive, checksum and full build report. A newer Python version is a separate change: first prove the native environment change using the existing supported interpreter, then repeat with Python 3.14.
7. Install both pilot builds on Remote Two and Remote 3. Verify discovery, setup, control, reconnection, standby/wake and persistent configuration. Enable release/container publishing only after the relevant checks succeed.

## Plex pilot

Prepare a migration branch in `uc-intg-plex` using explicit `integration-name: plex` to preserve archive and image names. Inspect its actual current supported Python version and packaging requirements before selecting the baseline; do not infer that version from the centralized default. The example caller is a template, not an applied migration.

Record comparable measurements for the official build, native baseline Python, and native Python 3.14:

| Measurement | Official builder | Native baseline | Native 3.14 |
| --- | --- | --- | --- |
| Commit / lock digest | Pending | Pending | Pending |
| Python / PyInstaller versions | Pending | Pending | Pending |
| Cold / warm build duration | Pending | Pending | Pending |
| Compressed / installed bytes | Pending | Pending | Pending |
| Symlinks / materialization size delta | Pending | Pending | Pending |
| Highest required GLIBC / responsible file | Pending | Pending | Pending |
| Remote Two firmware / functional result | Pending | Pending | Pending |
| Remote 3 firmware / functional result | Pending | Pending | Pending |

The specification's measured glibc 2.38 ceiling applies to the tested firmware, not all historical firmware. Keep the measured firmware versions with test records.

## Integration Manager pilot

Use the [Manager caller](../examples/frontend-integration.yml) and copy the [Manager configuration](../examples/manager.uc-build.toml) to `.uc-build.toml` in the integration repository. The example targets the existing Ubuntu 24.04 ARM builder, keeps Node 22, reads `.python-version`, and explicitly selects `intg-manager/driver.py`. It includes all three current collection flags (`zeroconf`, `quart`, `hypercorn`), `--strip`, and `intg-manager/static:static`.

Commit a prepared 90x90 PNG below 16 KiB to `resources/intg-manager.png`; source validation runs before build preparation. The archive keeps that icon at its root, the SPA entrypoint under `bin/_internal/static/app/index.html`, and its executable at `bin/driver`. Internal PyInstaller naming changes from `intg-<driver_id>` followed by a rename to building `driver` directly. Equivalent runtime behavior must be established by a pilot, not inferred from matching flags.

Manager currently puts pytest/pytest-cov in `dev`. The example maps `[ci] test-group = "dev"`, so no group alias or project/lockfile edit is needed. It selects dev tools in CI while packaging still installs runtime plus build dependencies. The example explicitly requests coverage through test-args; coverage is not required by the shared default. Python lint/type checks remain auto and skip without their conventional groups; frontend type checking remains enabled. Frontend setup and compilation remain optional shared functionality, configured only by Manager.

Remaining migration gaps:

- Manager's existing custom release checks reject `_dev` driver IDs and compare driver.json identity with the driver source. Our generic metadata validator does not implement those Manager-specific rules; retain them in caller CI or a checked-in validation script if required.
- Manual releases now name an existing tag at the packaged commit, rather than requesting a new version/tag through Manager's release-metadata shell helper. Update metadata and create the tag before dispatching.
- The Ubuntu 24.04 toolchain must pass the 2.38 required-GLIBC gate for the actual Manager bundle. Matching PyInstaller flags does not establish ABI compatibility.
- Run a GitHub-hosted ARM64 build and compare archive contents, then test startup, Quart/Hypercorn, UI assets, configuration persistence and Docker behavior on the supported remotes. No comparative Manager Linux build or physical-device result is claimed.


## Stable workflow versioning

The repository currently represents a preview, with no stable tags created by this work. Once GitHub workflow execution and the device pilots succeed, review the public input names/types/defaults, record the results, and publish an immutable semantic version such as `v1.0.0` plus a maintained `v1` reference. Never move an immutable version tag. Consumer SHA pins provide the strongest workflow/helper fidelity; verify the SHA belongs to a reviewed release before adopting it.

Maintain `CHANGELOG.md`. Additions with compatible defaults are minor releases; corrections are patches; removed/renamed inputs, changed archive conventions or incompatible defaults require a new major version and migration notes. Maintain the old major reference for a documented support period. Update action pins in both `scripts/action-pins.json` and generated workflows.
