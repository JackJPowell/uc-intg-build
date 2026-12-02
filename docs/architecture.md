# Architecture and decisions

The primary `build.yml` composes `ci.yml`, `package.yml`, a publication preflight, optional `docker.yml`, and `release.yml` at the same centralized commit. Packaging runs on a fresh native `ubuntu-24.04-arm` runner. Each stage is independently callable: consumers own CI/release policy when composing stages themselves. Packaging always validates the produced archive; release publication downloads and revalidates it without rebuilding. It checks the checksum and recorded repository, source directory and source commit against the publication checkout, then checks that the release tag names that commit. Artifacts are restricted to the current workflow run. See [composition](composition.md).

## References inspected before implementation

- [Integration Manager build](https://github.com/JackJPowell/uc-intg-manager/blob/main/.github/workflows/build.yml): preserved root metadata, `bin/driver`, onedir runtime, archive naming, driver-id checksum filename, GHCR image naming and stable-only `latest` tag. Replaced its Docker builder, mixed dev environment and release action with native uv environments and GitHub CLI publishing. Icon preparation is an explicit integration-owned resource step.
- [AWOL Valerion release](https://github.com/tinogo/uc-intg-awol-valerion/blob/main/.github/workflows/release-please.yml): retained native ARM64 PyInstaller packaging. Kept Release Please orchestration outside the package builder; examples/release-please.yml demonstrates composition without a PAT for its same-run upload. Did not retain unpinned actions or unrestricted dependency synchronization.
- [Official builder](https://github.com/unfoldedcircle/ucr2-pyinstaller): confirms same-architecture PyInstaller requirements. No builder image is used here.
- [Official installation requirements](https://github.com/unfoldedcircle/core-api/blob/main/doc/integration-driver/driver-installation.md): root metadata, `bin/driver`, allowed runtime directories, 100 MB compressed limit, no symlinks, 90x90 custom icon at most 16 KB, and recommendation to use onedir for Python. The documentation has no published metadata JSON schema. Validation implements its documented metadata constraints and common required fields, and preserves unknown integration extensions.

The official document also describes static native binaries, while recommending PyInstaller for Python. We follow its Python packaging recommendation and the existing Python integration layout; no claim is made that static ELF checks prove sandbox library availability.

## Exact helper version

`actions/checkout` inside a reusable workflow checks out the caller by default. Each runnable helper job therefore:

1. Checks out the caller into `source`, with credentials persistence disabled.
2. Queries the calling run's [referenced workflows](https://docs.github.com/en/rest/actions/workflow-runs#get-a-workflow-run) using `GITHUB_TOKEN` and `actions: read`.
3. Requires exactly one centralized revision and checks out that immutable SHA into `tooling`.
4. Installs the centralized helpers from their own `uv.lock` and runs them in a separate environment.

This preserves tag/SHA fidelity even if a major reference moves during execution. Missing or ambiguous revision information rejects the run. Use one revision of this repository per caller run. The nested local reusable workflow references resolve at their containing workflow commit. The GitHub execution smoke test must confirm the API contract in the actual repository before stable release.

## Dependency isolation

Helpers, CI and packaging use three distinct environments. CI installs only runtime and enabled, configured PEP 735 groups with `--locked --no-default-groups`. Packaging installs runtime plus `build`. Subsequent commands use `uv run --no-sync`, which cannot add an excluded default development group. uv validates the lock against the selected interpreter; CI does not rewrite it. Integrations must keep test tools out of their build group and runtime dependencies.

Requirements-mode consumers use conventional runtime/build and optional quality-tool files without any uv project metadata. uv is installed internally; fresh environments install only the selected requirement files and execution uses `--no-project --no-sync` with the explicit environment interpreter. Fully pinned, hash-bearing exports provide reproducibility; unpinned pip-style requirements can change with the package index.

The requested interpreter runs both default CI and packaging. An optional additional CI matrix runs independently and does not replace validation on the packaging version. Tools used by helpers are not added to the consumer's lock or bundle.

## Packaging gates

Custom specs must produce an onedir distribution `driver/driver`. Structured options cover simple hidden imports, collection and data mappings. The staging tree gets metadata and explicit resources, then symlinks are materialized into a new tree. Resolution is confined to the staged distribution, directory recursion is detected, and broken, cyclic, escaping or special-file links reject the build. Before/after compressed size and processed-link counts are reported.

The deterministic gzip/tar writer normalizes ownership, timestamps and member ordering. PyInstaller/toolchain bytes can still vary. Validation rejects unsafe, duplicate, linked or special tar members, missing resources, wrong executable permissions and oversized output. It extracts only prevalidated regular streams into a temporary directory and checks the actual delivered metadata and all ELF files.

pyelftools reads ELF machine/type, interpreter, needed libraries, RPATH/RUNPATH and `.gnu.version_r`. Version definitions are never treated as requirements. Numeric GLIBC versions are gated; GLIBCXX and CXXABI requirements are reported without unverified thresholds. Corrupt/unsupported ELF and nonnumeric glibc requirements fail closed. Needed-library reporting does not certify that every dependency exists in the remote sandbox.

## Security and supply chain

CI and packaging receive only `contents: read` and `actions: read`. Only running publication jobs receive `contents: write` or `packages: write`. The combined entry point requires the caller to allow both write scopes in its permission envelope even when Docker is disabled; GitHub statically checks nested job requests. Standalone CI and packaging do not require that envelope; the release stage does not request package write access. See [GitHub permission restrictions](https://docs.github.com/en/actions/reference/workflows-and-actions/reusing-workflow-configurations#access-and-permissions-for-nested-workflows). Consumer scripts and dependency build hooks are code execution; use normal fork PR protections, never grant secrets or write permissions to untrusted validation jobs. No PAT or persistent checkout credentials are required. No user input is substituted into shell command bodies; commands receive structured argument arrays or JSON environment values.

Action dependencies use verified full commit pins with version comments. Dependabot updates workflows and uv locks. Because workflows are generated, a Dependabot action update must also update `scripts/action-pins.json` and regenerate; the generated-file test catches drift. `scripts/resolve_action_pins.py` is a maintainer utility for resolving reviewed version tags, not a runtime dependency updater. uv itself is version pinned.

BuildKit image provenance is enabled by default; an image SBOM is optional. Maximum provenance may disclose Docker build arguments: keep secrets in BuildKit secret mounts, never build args. GitHub-native attestations for archives were evaluated and deferred to avoid requiring `id-token: write` and `attestations: write` on the minimal interface. Archive SBOM generation is deferred until a maintained scanner and expected license/dependency coverage are validated against PyInstaller bundles. Checksums provide integrity, not signed provenance.

## Publication ordering

In the combined workflow, validation completes before a read-only preflight checks that the tag resolves to `GITHUB_SHA` and no release already exists. GHCR publishes next, if requested; the release publishes last. Tags are never invented by manual builds. Existing releases and assets are never modified automatically. GitHub and GHCR are separate systems: a container can exist after a release failure. See the recovery procedure in troubleshooting.

Docker uses Buildx/QEMU for multiple platforms with GHA layer caching. This preserves a concise interface and existing Dockerfile runtime behavior. Native per-architecture Docker jobs were evaluated but deferred until pilot timing shows enough benefit to justify manifest assembly and additional runner orchestration. The on-remote build always uses native ARM64.
