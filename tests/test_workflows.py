import re

import yaml

from scripts.generate_workflows import ROOT, generate, serialize


def test_generated_workflows_are_current():
    for name, workflow in generate().items():
        assert (ROOT / ".github/workflows" / name).read_text() == serialize(workflow)


def test_action_pins():
    for name, workflow in generate().items():
        for match in re.findall(r"uses: ([^\s]+)", serialize(workflow)):
            assert match.startswith("./") or re.search(r"@[0-9a-f]{40}$", match), (name, match)


def test_build_validation_cannot_be_bypassed():
    build = generate()["build.yml"]["jobs"]
    assert build["package"]["needs"] == "ci"
    assert build["preflight"]["needs"] == "package"
    assert build["docker"]["needs"] == ["package", "preflight"]
    assert build["release"]["needs"] == ["package", "preflight", "docker"]
    assert "needs.package.result == 'success'" in build["release"]["if"]


def test_helper_revision_bootstrap():
    workflows = generate()
    for job in (
        workflows["package.yml"]["jobs"]["package"],
        workflows["ci.yml"]["jobs"]["validate"],
    ):
        steps = job["steps"]
        resolver = next(step for step in steps if step.get("id") == "helpers")
        assert "referenced_workflows" in resolver["run"]
        checkout = next(step for step in steps if step.get("with", {}).get("path") == "tooling")
        assert checkout["with"]["ref"] == "${{ steps.helpers.outputs.sha }}"


def test_independent_stages_and_permissions():
    workflows = generate()
    package = workflows["package.yml"]
    assert package["permissions"] == {"contents": "read", "actions": "read"}
    job = package["jobs"]["package"]
    assert "needs" not in job
    assert package["env"]["UC_PACKAGE_ONLY"] == "true"
    assert not any(step.get("uses", "").startswith("./.github/workflows/") for step in job["steps"])
    outputs = package["on"]["workflow_call"]["outputs"]
    assert set(outputs) == {"artifact", "version", "source-sha", "sha256"}
    inputs = package["on"]["workflow_call"]["inputs"]
    assert "publish-release" not in inputs and "release-tag" not in inputs
    release = workflows["release.yml"]
    assert release["on"]["workflow_call"]["inputs"]["artifact"]["required"]
    steps = release["jobs"]["release"]["steps"]
    assert any("download-artifact@" in step.get("uses", "") for step in steps)
    assert any(" publish" in step.get("run", "") for step in steps)
    assert not any(" build" in step.get("run", "") for step in steps)
    assert "packages" not in release["jobs"]["release"]["permissions"]
    docker = workflows["docker.yml"]
    assert docker["env"]["UC_DOCKER_ONLY"] == "true"
    checkout = docker["jobs"]["docker"]["steps"][0]
    assert checkout["with"]["ref"] == "${{ needs.plan.outputs.source-sha }}"


def test_local_workflow_calls_match_stage_interfaces():
    workflows = generate()
    for workflow in workflows.values():
        for job in workflow["jobs"].values():
            use = job.get("uses", "")
            if use.startswith("./.github/workflows/"):
                called = workflows[use.rsplit("/", 1)[-1]]["on"]["workflow_call"]
                provided = job.get("with", {})
                assert provided.keys() <= called["inputs"].keys()
                for key, value in called["inputs"].items():
                    assert not value.get("required") or key in provided


def test_example_workflow_calls_match_public_interfaces():
    workflows = generate()
    for path in (ROOT / "examples").glob("*.yml"):
        caller = yaml.safe_load(path.read_text())
        for job in caller["jobs"].values():
            use = job.get("uses", "")
            if use.startswith("JackJPowell/uc-intg-build/.github/workflows/"):
                filename = use.rsplit("/", 1)[-1].split("@", 1)[0]
                interface = workflows[filename]["on"]["workflow_call"]["inputs"]
                provided = job.get("with", {})
                assert provided.keys() <= interface.keys(), path
                assert all(
                    not value.get("required") or key in provided for key, value in interface.items()
                ), path


def test_project_defaults_are_resolved_after_checkout():
    workflows = generate()
    inputs = workflows["build.yml"]["on"]["workflow_call"]["inputs"]
    assert inputs["python-version"]["default"] == ""
    assert inputs["publish-docker"]["default"] == "auto"
    assert inputs["publish-docker"]["type"] == "string"
    primary = workflows["ci.yml"]["jobs"]["validate"]
    assert "strategy" not in primary
    ci_step = next(step for step in primary["steps"] if step.get("name") == "Ci")
    assert "TEST_PYTHON" not in ci_step.get("env", {})


def test_ci_interface_excludes_package_and_publishing_options():
    workflows = generate()
    ci = workflows["ci.yml"]["on"]["workflow_call"]["inputs"]
    for key in (
        "publish-docker",
        "publish-release",
        "dockerfile",
        "release-tag",
        "pyinstaller-args",
        "entrypoint",
        "max-glibc-version",
    ):
        assert key not in ci
    for key in ("run-tests", "run-lint", "run-type-check"):
        assert ci[key]["default"] == "auto" and ci[key]["type"] == "string"
    steps = workflows["ci.yml"]["jobs"]["validate"]["steps"]
    assert any(" validate-ci" in step.get("run", "") for step in steps)


def test_frontend_is_built_before_python_tests_in_all_ci_jobs():
    jobs = generate()["ci.yml"]["jobs"]
    for key, operation in (("validate", "frontend-ci"), ("additional-python", "frontend-build")):
        steps = jobs[key]["steps"]
        names = [step.get("name") for step in steps]
        assert names.index(operation.capitalize()) < names.index("Ci")
        setup = next(step for step in steps if "actions/setup-node@" in step.get("uses", ""))
        assert setup["if"] == "inputs.build-frontend"


def test_artifact_actions_use_normalized_paths():
    workflows = generate()
    for filename, job_name, action, suffix in (
        ("package.yml", "package", "upload-artifact", "/*"),
        ("release.yml", "release", "download-artifact", ""),
    ):
        steps = workflows[filename]["jobs"][job_name]["steps"]
        path_index = next(index for index, step in enumerate(steps) if step.get("id") == "paths")
        artifact_index = next(
            index for index, step in enumerate(steps) if action in step.get("uses", "")
        )
        assert path_index < artifact_index
        assert steps[path_index]["working-directory"] == "${{ github.workspace }}"
        assert (
            steps[artifact_index]["with"]["path"]
            == "${{ steps.paths.outputs.assets-path }}" + suffix
        )
