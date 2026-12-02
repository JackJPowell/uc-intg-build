import json
import subprocess
from pathlib import Path

import pytest

from scripts import release
from scripts.common import BuildError
from scripts.release import preflight, release_plan


@pytest.mark.parametrize(
    "event,ref,inputs,expected",
    [
        ("push", "refs/tags/v1.2.3", {}, True),
        ("push", "refs/heads/main", {}, False),
        ("pull_request", "refs/tags/v1.2.3", {}, False),
        ("pull_request_target", "refs/tags/v1.2.3", {}, False),
        ("release", "refs/tags/v1.2.3", {}, False),
        ("workflow_dispatch", "refs/heads/main", {}, False),
        ("workflow_dispatch", "refs/tags/v1.2.3", {}, False),
        ("workflow_dispatch", "refs/heads/main", {"release-tag": "v1.2.3"}, True),
        ("push", "refs/tags/v1.2.3", {"dry-run": True, "publish-docker": True}, False),
    ],
)
def test_event_gate(metadata, event, ref, inputs, expected):
    assert release_plan(event, ref, inputs, metadata)["publish_release"] is expected


def test_fork(metadata):
    assert not release_plan("push", "refs/tags/v1.2.3", {}, metadata, fork=True)["publish_release"]


def test_invalid(metadata):
    with pytest.raises(BuildError, match="differ"):
        release_plan("push", "refs/tags/v1.2.4", {}, metadata)
    with pytest.raises(BuildError, match="prerelease"):
        release_plan("push", "refs/tags/v1.2.3", {"prerelease": "invalid"}, metadata)
    with pytest.raises(BuildError, match="workflow_dispatch"):
        release_plan("push", "refs/tags/v1.2.3", {"release-tag": "v1.2.3"}, metadata)


def test_prerelease(metadata):
    metadata["version"] = "1.2.3-beta.1"
    plan = release_plan("push", "refs/tags/v1.2.3-beta.1", {"publish-docker": True}, metadata)
    assert plan["prerelease"] and plan["publish_docker"]
    metadata["version"] = "1.2.3+build-with-hyphens"
    assert not release_plan("push", "refs/tags/v1.2.3+build-with-hyphens", {}, metadata)[
        "prerelease"
    ]


def test_preflight_checks_tested_commit_and_existing_releases(metadata, monkeypatch):
    monkeypatch.setenv("GITHUB_REPOSITORY", "owner/example")
    monkeypatch.setenv("GITHUB_SHA", "tested")
    plan = release_plan("push", "refs/tags/v1.2.3", {}, metadata)

    def request(*args):
        return json.dumps({"sha": "tested"}) if "commits" in args[-1] else "[[]]"

    monkeypatch.setattr(release, "gh", request)
    preflight(plan)
    monkeypatch.setenv("GITHUB_SHA", "wrong")
    with pytest.raises(BuildError, match="tested commit"):
        preflight(plan)
    monkeypatch.setenv("GITHUB_SHA", "tested")
    monkeypatch.setattr(
        release,
        "gh",
        lambda *args: (
            json.dumps({"sha": "tested"}) if "commits" in args[-1] else '[[{"tag_name":"v1.2.3"}]]'
        ),
    )
    with pytest.raises(BuildError, match="already exists"):
        preflight(plan)


def test_preflight_does_not_hide_api_errors(metadata, monkeypatch):
    monkeypatch.setenv("GITHUB_REPOSITORY", "owner/example")

    def fail(*args):
        raise subprocess.CalledProcessError(1, "gh api")

    monkeypatch.setattr(release, "gh", fail)
    with pytest.raises(subprocess.CalledProcessError):
        preflight(release_plan("push", "refs/tags/v1.2.3", {}, metadata))


def test_publish_has_no_clobber(tmp_path, metadata, monkeypatch):
    archive = tmp_path / "archive.tar.gz"
    archive.write_bytes(b"validated elsewhere")
    (tmp_path / "example.hash").write_text("checksum")
    (tmp_path / "build-report.json").write_text("{}")
    calls = []
    monkeypatch.setattr(
        release, "gh", lambda *args: calls.append(args) or "https://github.com/release"
    )
    release.publish(release_plan("push", "refs/tags/v1.2.3", {}, metadata), tmp_path)
    command = calls[0]
    assert "--verify-tag" in command and "--clobber" not in command
    assert str(tmp_path / "build-report.json") not in command


@pytest.mark.parametrize(
    "heading",
    [
        "## 1.2.3",
        "## v1.2.3 - 2026-12-01",
        "## [1.2.3] - 2026-12-01",
        "## [v1.2.3](https://example.com/compare) (2026-12-01)",
        "## 1.2.3 ##",
    ],
)
@pytest.mark.parametrize("tag", ["1.2.3", "v1.2.3"])
def test_changelog_notes_selects_exact_release(heading, tag):
    changelog = (
        "# Changelog\n\n## Unreleased\n\n- Future work\n\n"
        "## 1.2.30\n\n- Different release\n\n"
        f"{heading}\n\n### Fixed\n\n- Restore state.\n\n"
        "### Changed\n\n- Preserve **Markdown**.\n\n"
        "## 1.2.2\n\n- Old changes\n"
    )
    assert release.changelog_notes(changelog, tag) == (
        "### Fixed\n\n- Restore state.\n\n### Changed\n\n- Preserve **Markdown**."
    )


def test_changelog_notes_prerelease_and_build_metadata():
    changelog = "## 1.2.3-beta.1+build.4\n\n- Preview\n\n## 1.2.3\n\n- Stable\n"
    assert release.changelog_notes(changelog, "v1.2.3-beta.1+build.4") == "- Preview"
    assert release.changelog_notes(changelog, "v1.2.3") == "- Stable"
    assert release.changelog_notes(changelog, "v1.2.3-beta.1") is None


@pytest.mark.parametrize("fence", ["```", "~~~~"])
def test_changelog_notes_ignores_headings_inside_code(fence):
    body = f"- Example:\n\n{fence}markdown\n## 1.2.2\n{fence}\n\n- Still this release."
    changelog = (
        f"{fence}markdown\n## 1.2.3\n{fence}\n\n## 1.2.3\n\n{body}\n\n## 1.2.2\n\n- Previous\n"
    )
    assert release.changelog_notes(changelog, "v1.2.3") == body


@pytest.mark.parametrize(
    "text",
    ["# Changelog\n", "## Unreleased\n- Pending\n", "## 1.2.3\n\n## 1.2.2\n- Old\n"],
)
def test_changelog_notes_missing_or_empty(text):
    assert release.changelog_notes(text, "v1.2.3") is None


@pytest.mark.parametrize("filename", ["CHANGELOG.md", "changelog.md"])
def test_publish_uses_matching_changelog(tmp_path, metadata, monkeypatch, filename):
    monkeypatch.chdir(tmp_path)
    assets = tmp_path / "release-assets"
    assets.mkdir()
    (assets / "archive.tar.gz").write_bytes(b"validated elsewhere")
    (tmp_path / filename).write_text(
        "## Unreleased\n- Future\n\n## v1.2.3 - 2026-12-01\n\n"
        "### Fixed\n\n- Café, `$(literal)` and **formatting**.\n\n## v1.2.2\n- Old\n",
        encoding="utf-8-sig",
    )
    calls = []

    def gh(*args):
        calls.append(args)
        notes = Path(args[args.index("--notes-file") + 1])
        assert notes.read_text(encoding="utf-8") == (
            "### Fixed\n\n- Café, `$(literal)` and **formatting**.\n"
        )
        return "https://github.com/release"

    monkeypatch.setattr(release, "gh", gh)
    release.publish(release_plan("push", "refs/tags/v1.2.3", {}, metadata), assets)
    assert "--generate-notes" not in calls[0]
    assert not Path(calls[0][calls[0].index("--notes-file") + 1]).exists()


def test_publish_explicit_notes_take_precedence(tmp_path, metadata, monkeypatch):
    monkeypatch.chdir(tmp_path)
    (tmp_path / "archive.tar.gz").write_bytes(b"validated elsewhere")
    (tmp_path / "CHANGELOG.md").write_text("## 1.2.3\n\n- Automatic\n")
    notes = tmp_path / "custom.md"
    notes.write_text("Entire custom notes file\n")
    calls = []
    monkeypatch.setattr(release, "gh", lambda *args: calls.append(args) or "release")
    release.publish(release_plan("push", "refs/tags/v1.2.3", {}, metadata), tmp_path, "custom.md")
    assert calls[0][calls[0].index("--notes-file") + 1] == str(notes)
    assert "--generate-notes" not in calls[0]


@pytest.mark.parametrize("changelog", [None, "## Unreleased\n- Future\n", "## 1.2.3\n"])
def test_publish_falls_back_to_generated_notes(tmp_path, metadata, monkeypatch, changelog):
    monkeypatch.chdir(tmp_path)
    (tmp_path / "archive.tar.gz").write_bytes(b"validated elsewhere")
    if changelog is not None:
        (tmp_path / "CHANGELOG.md").write_text(changelog)
    calls = []
    monkeypatch.setattr(release, "gh", lambda *args: calls.append(args) or "release")
    release.publish(release_plan("push", "refs/tags/v1.2.3", {}, metadata), tmp_path)
    assert "--generate-notes" in calls[0]
    assert "--notes-file" not in calls[0]


def test_publish_missing_explicit_notes_fails(tmp_path, metadata, monkeypatch):
    monkeypatch.chdir(tmp_path)
    (tmp_path / "archive.tar.gz").write_bytes(b"validated elsewhere")

    def gh(*args):
        pytest.fail("Must not publish without requested notes")

    monkeypatch.setattr(release, "gh", gh)
    with pytest.raises(BuildError, match="Release notes not found"):
        release.publish(
            release_plan("push", "refs/tags/v1.2.3", {}, metadata), tmp_path, "missing.md"
        )


def test_preflight_uses_selected_source_commit(metadata, monkeypatch):
    monkeypatch.setenv("GITHUB_REPOSITORY", "owner/example")
    monkeypatch.setenv("GITHUB_SHA", "caller-branch-commit")
    monkeypatch.setenv("UC_SOURCE_SHA", "selected-tag-commit")
    monkeypatch.setattr(
        release,
        "gh",
        lambda *args: (
            json.dumps({"sha": "selected-tag-commit"}) if "commits" in args[-1] else "[[]]"
        ),
    )
    preflight(
        release_plan("workflow_dispatch", "refs/heads/main", {"release-tag": "v1.2.3"}, metadata)
    )


@pytest.mark.parametrize(
    "mode,exists,expected",
    [
        ("auto", False, False),
        ("auto", True, True),
        ("true", False, True),
        ("true", True, True),
        ("false", False, False),
        ("false", True, False),
        (True, True, True),
        (False, True, False),
    ],
)
def test_docker_publication_mode(tmp_path, monkeypatch, mode, exists, expected):
    monkeypatch.chdir(tmp_path)
    if exists:
        (tmp_path / "Dockerfile").write_text("FROM scratch\n")
    assert release.docker_enabled({"publish-docker": mode}) is expected


def test_docker_auto_uses_configured_path(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    (tmp_path / "Dockerfile").write_text("FROM scratch\n")
    assert release.docker_enabled({})
    assert not release.docker_enabled({"dockerfile": "docker/Dockerfile"})
    (tmp_path / "docker").mkdir()
    (tmp_path / "docker/Dockerfile").write_text("FROM scratch\n")
    assert release.docker_enabled({"dockerfile": "docker/Dockerfile"})
    with pytest.raises(BuildError, match="publish-docker"):
        release.docker_enabled({"publish-docker": "yes"})
    with pytest.raises(BuildError):
        release.docker_enabled({"dockerfile": "../Dockerfile"})


@pytest.mark.parametrize(
    "event,ref,dry_run,fork,expected",
    [
        ("push", "refs/tags/v1.2.3", False, False, True),
        ("push", "refs/heads/main", False, False, False),
        ("pull_request", "refs/tags/v1.2.3", False, False, False),
        ("push", "refs/tags/v1.2.3", True, False, False),
        ("push", "refs/tags/v1.2.3", False, True, False),
    ],
)
def test_docker_auto_preserves_publication_gates(
    tmp_path, monkeypatch, metadata, event, ref, dry_run, fork, expected
):
    monkeypatch.chdir(tmp_path)
    (tmp_path / "Dockerfile").write_text("FROM scratch\n")
    plan = release_plan(event, ref, {"dry-run": dry_run}, metadata, fork=fork)
    assert plan["publish_docker"] is expected
