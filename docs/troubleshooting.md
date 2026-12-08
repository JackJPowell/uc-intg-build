# Troubleshooting and recovery

## GLIBC rejection

Read the full `build-report.json` on successful runs and the per-file log on failures. A dependency or interpreter built against Ubuntu's glibc 2.39 can fail the default 2.38 gate even when PyInstaller succeeds. Choose a compatible locked wheel/interpreter or rebuild that dependency against an appropriate baseline; native ARM64 is an architecture choice, not a libc compatibility guarantee. Do not raise the ceiling without measuring the deployed firmware. No GLIBCXX/CXXABI ceiling is asserted. Reported needed libraries must still be checked in the device sandbox.

Corrupt ELF, incorrect architecture, ET_REL objects and uninspectable version requirements fail closed. `GLIBC_PRIVATE` is not a portable public ABI; nonnumeric requirements need explicit investigation. Helpers inspect version-needs sections, not definitions. For local diagnostics in this repository:

```sh
uv run --no-sync python -m scripts.validate_elf /path/to/distribution --max-glibc 2.38
uv run --no-sync python -m scripts.validate_archive /path/to/package.tar.gz
```

The distribution must have installation layout, including `bin/driver`. No ARM64 execution is required for these static inspections.

## Lock or Python failures

Choose the intended dependency mode first. Requirements-based projects do not need uv.lock or pyproject.toml: provide runtime/build requirement files and optional quality-tool files. Pin transitive requirements using your preferred local tooling for repeatable builds. For uv-mode projects, generate `uv.lock` locally with a current uv and commit it. Check all selected Python versions satisfy `requires-python` and have compatible locked dependencies. CI's `uv lock --check` / `uv sync --locked` will reject stale locks; no lock is regenerated on CI. Keep PyInstaller current in the build group when adopting a new interpreter. If a build-group tool is missing, correct the lock/group rather than installing it with pip in a workflow step.

Packaging and tests use separate environments. Do not move development tools into project dependencies to fix import failures. Use a checked-in custom validation script when the default pytest/Ruff/mypy/ty conventions differ from the project.

## Helper checkout failures

For standalone CI or packaging, grant `actions: read` and `contents: read` on the calling job. For the combined build.yml entry point, allow `actions: read`, `contents: write` and `packages: write` in the caller envelope so GitHub can validate nested publishers; validation jobs still explicitly use read-only tokens. The workflow resolves its actual SHA from the run's `referenced_workflows`, never from the caller's `github.workflow_sha`. Use one centralized revision per run. Missing or ambiguous revision data fails deliberately. The central repository must be readable to the calling token (the intended distribution is public). Fork PRs must not receive write permissions or secret inheritance.

## Symlinks and archives

Broken links must be fixed at their source. Links outside the staged distribution are rejected rather than copied from the runner filesystem. Directory link cycles are rejected. Materializing aliases increases archive size; the summary records link count and compressed size before/after. The 100 MB default is decimal compressed bytes, matching the official documented maximum conservatively. Keep required application assets inside `bin`, `config` or `data`; executable files are only permitted inside `bin`.

Custom icon validation requires an archive-root 90x90 PNG/JPG at most 16 KiB, referenced as `custom:filename`. Commit a prepared icon or point resources at an already valid file. A script that only creates it later in packaging cannot satisfy early source validation.

## Frontend failures

Check exactly one package manager lockfile is present, the declared packageManager matches it, and package manager versions are exact. npm defaults to the version bundled with selected Node when packageManager is absent. For pnpm/Yarn, declare an exact packageManager version. Ensure all CI scripts terminate. Set frontend.assets to actual post-build paths, include them via a spec/data mapping, and use required-resources for the final installed paths.

## No release from a manual build

Any `workflow_dispatch` without `release-tag` is a build only, including dispatches on tag refs. To publish manually, dispatch at the exact commit referenced by an existing tag and pass that tag explicitly. The tag must agree with driver.json, and prerelease behavior must be `auto`, `true` or `false`. `dry-run` always wins. PRs, branch pushes and release events cannot publish; release events can run validation. Fork repositories cannot publish through this interface.

## Release and GHCR retries

Release runs queue rather than cancelling active runs for the same caller workflow/ref. Use one release caller per integration/tag; duplicate caller workflows can still race. The GitHub API atomically refuses duplicate release creation. GitHub CLI is never called with `--clobber`, and existing releases are rejected even when they are drafts or contain no assets.

- **Build/validation/preflight fails:** nothing has been published by this run. Correct the cause and rerun a tested commit/tag according to the integration's version policy.
- **Docker fails:** the GitHub release job does not run. Inspect GHCR; Buildx may have uploaded some layers or a platform manifest. Rerun after resolving the issue. Container tags are mutable and a retry may update the version tag; preserve and compare image digests when investigating.
- **Docker succeeds, release fails:** the image, possibly including stable `latest`, can already be available. Check whether GitHub created a partial release. If none exists, rerunning is allowed and may rebuild/update the same container tags. If a release exists, automatic retry stops; an authorized maintainer must inspect it and deliberately repair missing assets or remove the incomplete release before another run. Never blindly delete an existing published release.
- **Everything succeeds:** reruns reject the existing release. To replace an asset, first establish the reason, preserve the old digest and follow an explicit maintainer recovery procedure, or publish a new version. Replacement is not part of this workflow's automatic interface.

GitHub Releases and GHCR cannot commit atomically. The ordering minimizes published releases that lack a required image, but cannot prevent all partial external state. If atomic visibility is essential, keep Docker disabled for that release and publish it through a separately reviewed process.

## Artifact path failures

An error rejecting `source/./release-assets/*` indicates an older workflow pin. Updated workflows resolve normalized absolute source/artifact paths in the Paths step. Update the shared workflow SHA and start a new run; the default working-directory remains `.`.

## Independent stages

`release.yml` requires an `artifact` produced in the same run; it no longer rebuilds. If migrating a preview release-alias caller, use `build.yml` for the old full-pipeline behavior. Pass the package's `source-sha` as publication `source-ref` and keep working-directory/config/checksum settings consistent. Source identity and digest mismatches fail publication.

A reserved PyInstaller argument error means the packager owns that output option. Use extra argument arrays for ordinary flags, or a spec for complex behavior; do not combine a spec with nonempty extra argument arrays.

Release Please users should use their own upload job, as shown in the complete example. The standard publisher rejects existing releases. A failed Release Please package can leave a tagged draft: retry the failed jobs after inspection rather than expecting a new release_created output from the planner.
