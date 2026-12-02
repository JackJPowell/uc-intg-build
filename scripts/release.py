"""GitHub-native publication, with explicit event/ref gating and no silent replacement."""

import json
import os
import re
import subprocess
import tempfile
from pathlib import Path

import semver

from scripts.common import contained, require


def docker_enabled(inputs):
    mode = inputs.get("publish-docker", "auto")
    # Booleans remain accepted by Python callers; reusable workflow overrides are strings.
    if isinstance(mode, bool):
        return mode
    require(mode in ("auto", "true", "false"), "publish-docker must be auto, true or false")
    if mode != "auto":
        return mode == "true"
    return contained(Path.cwd(), inputs.get("dockerfile", "Dockerfile")).is_file()


def release_plan(event, ref, inputs, metadata, *, fork=False):
    source_tag = ref.removeprefix("refs/tags/") if ref.startswith("refs/tags/") else ""
    tag = source_tag
    explicit = inputs.get("release-tag", "")
    # Every manual publication requires opt-in, even when dispatching on a tag.
    if event == "workflow_dispatch":
        tag = explicit
    eligible = not fork and event in ("push", "workflow_dispatch") and bool(tag)
    if explicit:
        require(event == "workflow_dispatch", "release-tag is only allowed on workflow_dispatch")
        require(not source_tag or explicit == source_tag, "Conflicting release tags")
    if tag or source_tag:
        require(
            (tag or source_tag).removeprefix("v") == metadata["version"],
            "Release tag and metadata version differ",
        )
    prerelease = inputs.get("prerelease", "auto")
    require(prerelease in ("auto", "true", "false"), "prerelease must be auto, true or false")
    publish_docker = docker_enabled(inputs)
    enabled = eligible and not inputs.get("dry-run", False)
    return {
        "tag": tag,
        "eligible": eligible,
        "publish_release": enabled and inputs.get("publish-release", True),
        "publish_docker": enabled and publish_docker,
        "prerelease": bool(semver.Version.parse(metadata["version"]).prerelease)
        if prerelease == "auto"
        else prerelease == "true",
    }


def gh(*args):
    result = subprocess.run(["gh", *args], check=False, text=True, capture_output=True)
    require(result.returncode == 0, f"GitHub command failed: {result.stderr.strip()}")
    return result.stdout


def preflight(plan):
    """Check tag points at the tested source and reject existing releases before GHCR push."""
    if not (plan["publish_release"] or plan["publish_docker"]):
        return
    repository = os.environ["GITHUB_REPOSITORY"]
    tag_commit = json.loads(gh("api", f"repos/{repository}/commits/{plan['tag']}"))["sha"]
    require(
        tag_commit == (os.environ.get("UC_SOURCE_SHA") or os.environ["GITHUB_SHA"]),
        "Release tag does not point to the tested commit",
    )
    releases = json.loads(
        gh("api", "--paginate", "--slurp", f"repos/{repository}/releases?per_page=100")
    )
    require(
        not any(r["tag_name"] == plan["tag"] for page in releases for r in page),
        "Release already exists. No assets were replaced; see documented recovery procedure.",
    )


def changelog_notes(text, tag):
    """Extract one release section, retaining its Markdown subsections and code."""
    version = re.escape(tag.removeprefix("v"))
    release_heading = re.compile(rf"(?:v?{version}|\[v?{version}\](?:\([^)]*\))?)(?:\s+.*)?$")
    level = None
    fence = None
    body = []
    for line in text.splitlines():
        if fence:
            if re.fullmatch(rf" {{0,3}}{fence[0]}{{{fence[1]},}}\s*", line):
                fence = None
            if level is not None:
                body.append(line)
            continue
        opening = re.match(r" {0,3}(`{3,}|~{3,})", line)
        if opening:
            marker = opening.group(1)
            fence = (marker[0], len(marker))
            if level is not None:
                body.append(line)
            continue
        heading = re.match(r" {0,3}(#{1,6})\s+(.+?)\s*$", line)
        if heading:
            depth = len(heading.group(1))
            title = re.sub(r"\s+#+$", "", heading.group(2))
            if level is not None and depth <= level:
                break
            if level is None and release_heading.fullmatch(title):
                level = depth
                continue
        if level is not None:
            body.append(line)
    return "\n".join(body).strip() or None


def publish(plan, assets, notes=""):
    require(plan["publish_release"], "Release publication was not authorized by the event/ref gate")
    args = ["release", "create", plan["tag"], "--verify-tag", "--title", plan["tag"]]
    if plan["prerelease"]:
        args.append("--prerelease")
    args += [str(p) for p in sorted(Path(assets).iterdir()) if p.suffix in (".gz", ".hash")]
    require(any(p.endswith(".tar.gz") for p in args), "No installation archive to publish")
    with tempfile.TemporaryDirectory(prefix="uc-release-notes-") as directory:
        if notes:
            notes = contained(Path.cwd(), notes)
            require(notes.is_file(), f"Release notes not found: {notes}")
            args += ["--notes-file", str(notes)]
        else:
            body = None
            for name in ("CHANGELOG.md", "changelog.md"):
                changelog = contained(Path.cwd(), name)
                if changelog.is_file():
                    body = changelog_notes(changelog.read_text(encoding="utf-8-sig"), plan["tag"])
                    if body:
                        print(f"Using {name} entry for {plan['tag']} as release notes")
                        break
            if body:
                notes = Path(directory) / "notes.md"
                notes.write_text(body + "\n", encoding="utf-8")
                args += ["--notes-file", str(notes)]
            else:
                print(f"No changelog entry for {plan['tag']}; using GitHub-generated notes")
                args.append("--generate-notes")
        print(gh(*args))
