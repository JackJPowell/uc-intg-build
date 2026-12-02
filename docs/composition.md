# Composing workflows

Start with [modular-integration.yml](../examples/modular-integration.yml) to see the complete caller, or [standard-integration.yml](../examples/standard-integration.yml) for the combined entry point. During the preview, replace every `@v1` reference with the same reviewed commit SHA. No stable `v1` has been published by this work.

## Repository prerequisites

- A valid committed `driver.json`, including an existing valid custom icon when referenced.
- Runtime dependencies plus PyInstaller in either `pyproject.toml`/`uv.lock` with a `build` dependency group, or `requirements.txt`/`requirements-build.txt`. Other dependency tooling can export those files. Test/lint/type requirements or groups are optional.
- An entrypoint at a recognized conventional path, or the `entrypoint` input.
- Optional `.uc-build.toml` for resources, preparation scripts, frontend configuration and PyInstaller options. See [packaging configuration](../examples/packaging.uc-build.toml).
- For tag-based publication, an existing tag whose version matches driver.json and whose commit is the packaged commit. A static project version, when present, must agree. Update and lock versions before tagging; the builder does not mutate them.
- Enable GitHub Actions and allow the called reusable workflows. The default publisher needs no PAT. GitHub-hosted execution and device testing remain pilot requirements.

Python version selection is explicit input, then the `.python-version` file in the integration's working-directory, then `3.14`. The examples omit the input so existing project files are respected. Empty or multiversion files fail; no ancestor-file discovery is performed.

A changelog is optional. The default publisher uses a matching changelog entry when available, then GitHub-generated notes. An explicit notes file overrides both.

## Three independently adoptable stages

The modular caller runs CI and packaging on PRs, main pushes, tags and manual dispatches. Only eligible tag pushes or an explicit manual release tag call the publisher. A manual run without a release tag builds only. For manual publication, select the tagged commit as the dispatch ref, or a branch at that same commit; the publisher rejects a different packaged commit.

`ci.yml` exposes only source/dependency, optional check and frontend inputs. Its check modes default to "auto", with quoted "true" requiring a configured check and "false" disabling it. Existing uv groups can be mapped in TOML; pytest coverage is opt-in. `ci.yml` can be replaced with your own test job. `package.yml` has no dependency on our CI and does not create a tag, GitHub release or image. It always stages and validates the final archive, including metadata, architecture, GLIBC requirements, resources and checksums, then uploads an Actions artifact. PR artifacts are allowed with read-only permissions. Do not use these workflows with `pull_request_target` to execute untrusted PR source.

`package.yml` outputs:

| Output | Meaning |
| --- | --- |
| `artifact` | Actions artifact name for download in this workflow run |
| `version` | Integration version from driver.json |
| `source-sha` | Actual checked-out source commit |
| `sha256` | SHA-256 of the installation `.tar.gz` |

The artifact contains the archive, default `<driver_id>.hash`, and `build-report.json`. The report records repository, source directory and commit. The archive keeps the established `uc-intg-<name>-<version>-aarch64.tar.gz` name. Artifact names must be unique within a run; distinguish integration-name values if packaging multiple variants of one version.

`release.yml` consumes `artifact` from the current run and checks it against the `source-ref` checkout (default caller commit). Pass `needs.package.outputs.source-sha` to preserve the package's exact source. It validates the archive again, verifies its digest and source identity, checks the release tag and rejects an existing release. It does not rerun CI or PyInstaller. Your caller is responsible for any desired CI dependency. A release dry run verifies the artifact without creating a release.

`source-ref` also lets the independent packager build a release tool's selected commit. Prefer an immutable commit SHA. It does not authorize publication: release event/tag checks still apply. The default publisher deliberately supports tag pushes and explicit manual dispatches; other release engines own their publication policy.

Inputs such as working-directory, config-file, driver-json, resource expectations, checksum selection and GLIBC/size limits must agree between package and release calls. Stage-specific input lists are in [inputs.md](inputs.md).

## PyInstaller customization

For a few extra options, set:

```yaml
with:
  pyinstaller-args: '["--strip", "--collect-all", "zeroconf", "--exclude-module", "tkinter"]'
```

Or use `.uc-build.toml`:

```toml
[packaging]
pyinstaller-args = ["--strip", "--exclude-module", "tkinter"]
collect-all = ["zeroconf"]
```

These are argument arrays, with no shell expansion. TOML arguments precede workflow arguments. The packager reserves output naming/paths, contents directory and onedir mode. Complex PyInstaller behavior belongs in `pyinstaller-spec`; nonempty extra argument arrays and a spec are mutually exclusive. Specs must honor the selected dist/work paths and produce onedir `driver/driver`.

The preparation hook is a checked-in Python script executed after build dependencies are installed, before frontend compilation and PyInstaller. Arbitrary custom steps inside a reusable job are not supported. If a project needs a different toolchain or build sequence, it can own its job and invoke the repository's lower-level packaging/validation helpers; those CLI helpers are not yet a stable separately versioned action API.

## Optional Docker publication

In the combined `build.yml`, `publish-docker: "auto"` is the default. A file at the configured `dockerfile` path enables image publication for an eligible tag/manual release; absence skips it. Use `"true"` or `"false"` to override detection. Quote those values: this input is a string, replacing the preview's former boolean type. Package-only and release-only calls never launch Docker jobs automatically.

`docker.yml` publishes the caller's Dockerfile to GHCR; it does not consume the ARM64 integration archive. It uses the same tag/manual publication policy and preflight as the default release path. It accepts `source-ref` and pins its image build to the resolved commit.

In the modular caller, add a Docker job after package with permissions `contents: read`, `actions: read`, `packages: write`, and pass the package source SHA. Use the same tag/manual condition as release. If release must wait for an optional Docker job, give it both needs and an `always()` condition that requires package success and Docker success or a deliberate skip. The combined `build.yml` already handles that ordering and its permission envelope. External release engines can keep their own Docker job.

## Release Please

[release-please.yml](../examples/release-please.yml) demonstrates a single root package. It runs CI, invokes the repository's existing Release Please configuration, packages its returned source SHA, downloads and checks the archive, then attaches it to the existing release. No second tag-triggered workflow is required for the upload.

The example expects a draft release with its tag already created. Configure `draft: true` and `force-tag-creation: true` in Release Please. Uploading to a draft and publishing after asset attachment also works with immutable release settings. The example's final step publishes the completed draft. Existing published releases or existing same-name assets cause failure; it does not clobber them. If a build fails after Release Please creates the draft, inspect that draft and retry the failed package/upload jobs; rerunning only the release planner may no longer return `release_created`.

Keep Release Please's existing project/version rules, ensuring driver.json, the project version and any project-version entry in uv.lock change together. For a JSON metadata updater, its `extra-files` supports `{"type":"json","path":"driver.json","jsonpath":"$.version"}`. Python release strategies normally update pyproject.toml; lockfile handling depends on the existing project configuration. Confirm the release PR passes locked CI rather than rewriting the lock during packaging. Monorepo packages use path-prefixed Release Please outputs and need corresponding caller changes.

Release Please owns its configuration, manifest, version changes and notes; our publisher is not involved. GitHub must allow Actions to create pull requests for Release Please. A PAT/App token is needed only if the repository also requires generated PR/tag events to trigger separate workflows; same-run downstream jobs in this example use GITHUB_TOKEN. Configure that repository policy separately if relying on required PR checks.

References: [Release Please action](https://github.com/googleapis/release-please-action), [manifest configuration](https://github.com/googleapis/release-please/blob/v17.6.0/docs/manifest-releaser.md), [extra-file updaters](https://github.com/googleapis/release-please/blob/v17.6.0/docs/customizing.md).

## Preview migration

`build.yml` remains the combined interface. `release.yml` has changed from a full-build alias to an artifact-consuming publisher: existing preview callers that wanted the complete build should call `build.yml`. Package/release are same-run stages; downloading artifacts from arbitrary earlier runs is intentionally outside the current interface.
