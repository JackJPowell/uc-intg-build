# Workflow inputs

Generated from the public workflow interface.

| Input | Type | Default | Purpose |
| --- | --- | --- | --- |
| `integration-name` | string | `""` | Package name; defaults to repository suffix or driver_id |
| `python-version` | string | `""` | Python version; .python-version in working-directory, then 3.14 |
| `dependency-mode` | string | `"auto"` | auto (uv.lock when present), uv, or requirements; uv is internal tooling |
| `test-python-versions` | string | `"[]"` | Optional JSON array of additional CI Python versions |
| `max-glibc-version` | string | `"2.38"` | Highest permitted required GLIBC symbol version |
| `entrypoint` | string | `""` | Application entrypoint; auto-detect conventional paths |
| `driver-json` | string | `"driver.json"` | Metadata path relative to working-directory |
| `pyinstaller-args` | string | `"[]"` | JSON array of additional PyInstaller arguments |
| `pyinstaller-spec` | string | `""` | Custom onedir spec producing dist/driver/driver |
| `config-file` | string | `".uc-build.toml"` | Structured integration-specific build settings |
| `working-directory` | string | `"."` | Integration directory within the calling repository |
| `run-tests` | string | `"auto"` | auto runs configured tests; true requires a check; false skips |
| `run-lint` | string | `"auto"` | auto runs configured lint and formatting; true requires a check; false skips |
| `run-type-check` | string | `"auto"` | auto runs configured type checks; true requires a check; false skips |
| `build-frontend` | boolean | `false` | Enable deterministic frontend validation and compilation |
| `frontend-directory` | string | `""` | Frontend directory relative to working-directory |
| `node-version` | string | `""` | Node version; project config then LTS 24 |
| `publish-release` | boolean | `true` | Publish only for an authorized tag event/ref |
| `publish-docker` | string | `"auto"` | auto detects dockerfile; true or false explicitly enables/disables GHCR |
| `docker-platforms` | string | `"linux/amd64,linux/arm64"` | Docker target platforms |
| `dockerfile` | string | `"Dockerfile"` | Dockerfile relative to working-directory |
| `docker-image` | string | `""` | Optional GHCR image name; default ghcr.io/owner/uc-intg-name |
| `docker-provenance` | boolean | `true` | Generate BuildKit maximum-mode provenance |
| `docker-sbom` | boolean | `false` | Generate an optional BuildKit image SBOM |
| `max-archive-size-mb` | number | `100` | Maximum compressed archive size in decimal MB |
| `prerelease` | string | `"auto"` | auto, true or false; auto detects hyphenated prerelease |
| `generate-checksum` | boolean | `true` | Attach driver_id.hash SHA-256 checksum |
| `dry-run` | boolean | `false` | Build and validate without publishing |
| `release-tag` | string | `""` | Explicit existing tag required to publish a manual dispatch |
| `release-notes` | string | `""` | Optional notes file; otherwise matching changelog entry or GitHub-generated notes |

## Independent stage interfaces

`build.yml` accepts the common inputs above. Each independent stage accepts only:

### `ci.yml`

`integration-name`, `python-version`, `dependency-mode`, `test-python-versions`, `driver-json`, `config-file`, `working-directory`, `run-tests`, `run-lint`, `run-type-check`, `build-frontend`, `frontend-directory`, `node-version`

### `package.yml`

`integration-name`, `python-version`, `dependency-mode`, `max-glibc-version`, `entrypoint`, `driver-json`, `pyinstaller-args`, `pyinstaller-spec`, `config-file`, `working-directory`, `build-frontend`, `frontend-directory`, `node-version`, `max-archive-size-mb`, `generate-checksum`, `source-ref`

### `release.yml`

`integration-name`, `max-glibc-version`, `driver-json`, `config-file`, `working-directory`, `max-archive-size-mb`, `prerelease`, `generate-checksum`, `dry-run`, `release-tag`, `release-notes`, `source-ref`, `artifact`

### `docker.yml`

`integration-name`, `driver-json`, `config-file`, `working-directory`, `docker-platforms`, `dockerfile`, `docker-image`, `docker-provenance`, `docker-sbom`, `prerelease`, `dry-run`, `release-tag`, `source-ref`

`source-ref` (string, default empty) selects the source checkout for independent stages; empty uses the caller commit.
`release.yml` additionally requires `artifact`, the package artifact name in the current run.
Package outputs: `artifact`, `version`, `source-sha`, `sha256`. The combined workflow forwards these outputs.
Packaging never publishes a release/image and does not require a tag or run CI.
