import re
from pathlib import Path

import pytest
import yaml

WORKFLOW = Path(__file__).resolve().parents[2] / ".github/workflows/post-release-smoke.yml"
CHECKOUT = "actions/checkout@3d3c42e5aac5ba805825da76410c181273ba90b1"
SETUP = "actions/setup-python@6d4fd22b20465ccc0f7354476588e8df7c9ca0e0"
CONDITIONS = {
    "pip-testpypi": "inputs.source == 'testpypi'",
    "pip-pypi": "inputs.source == 'pypi'",
    "image": "inputs.image-digest != ''",
}


@pytest.fixture(scope="module")
def workflow():
    return yaml.safe_load(WORKFLOW.read_text(encoding="utf-8"))


def test_triggers_and_inputs(workflow):
    triggers = workflow[True]
    assert set(triggers) == {"workflow_call", "workflow_dispatch"}
    assert "secrets" not in triggers["workflow_call"]
    for trigger, config in triggers.items():
        inputs = config["inputs"]
        assert set(inputs) == {"version", "source", "image-digest"}
        assert inputs["version"]["type"] == inputs["image-digest"]["type"] == "string"
        assert inputs["version"]["required"] is inputs["source"]["required"] is True
        assert inputs["image-digest"].get("required", False) is False
        if trigger == "workflow_call":
            assert inputs["source"]["type"] == "string"
            assert inputs["image-digest"]["default"] == ""
        else:
            assert inputs["source"]["type"] == "choice"
            assert set(inputs["source"]["options"]) == {"testpypi", "pypi"}


def test_validation_precedes_conditional_jobs(workflow):
    assert workflow["permissions"] == {"contents": "read"}
    jobs = workflow["jobs"]
    assert set(jobs) == {"validate", *CONDITIONS}
    assert "if" not in jobs["validate"]
    for name, job in jobs.items():
        permissions = {"contents": "read"}
        if name == "image":
            permissions["packages"] = "read"
        assert job["permissions"] == permissions
        if name != "pip-pypi":
            assert job["runs-on"] == "ubuntu-latest"
        if name in CONDITIONS:
            assert job["if"] == CONDITIONS[name]
            needs = job["needs"]
            assert "validate" in ([needs] if isinstance(needs, str) else needs)


@pytest.mark.parametrize(("variable", "input_name", "valid", "invalid"), [
    ("VERSION", "version", ["0.1.0", "0.1.0rc1", "0.1.0.dev1", "0.1.0.post1"],
     ["0.1.0; rm -rf /", "v0.1.0", "latest", ""]),
    ("SOURCE", "source", ["testpypi", "pypi"], ["pypi2", "PYPI", ""]),
    ("DIGEST", "image-digest", ["", "sha256:" + "0a" * 32],
     ["latest", "sha256:abc", "sha256:" + "A" * 64]),
])
def test_input_rules(workflow, variable, input_name, valid, invalid):
    step, = workflow["jobs"]["validate"]["steps"]
    assert step["env"][variable] == "${{ inputs." + input_name + " }}"
    rule = step["env"][variable + "_PATTERN"]
    guard = f'! "${variable}" =~ ${variable}_PATTERN'
    if variable == "DIGEST":
        guard = f'-n "$DIGEST" && {guard}'
    assert f'if [[ {guard} ]]; then' in step["run"]
    assert f"echo 'Input no válido: {input_name}.' >&2\n  exit 1" in step["run"]
    for value in valid:
        assert (variable == "DIGEST" and value == "") or re.search(rule, value)
    for value in invalid:
        assert not re.search(rule, value)


@pytest.mark.parametrize("name", CONDITIONS)
def test_isolated_smoke_sources_and_actions(workflow, name):
    job = workflow["jobs"][name]
    actions = [step for step in job["steps"] if "uses" in step]
    expected_actions = [CHECKOUT] if name == "image" else [CHECKOUT, SETUP]
    assert [step["uses"] for step in actions] == expected_actions
    checkout = actions[0]["with"]
    assert checkout["path"] == "smoke-src"
    assert "ref" not in checkout
    assert checkout["persist-credentials"] is checkout["sparse-checkout-cone-mode"] is False
    assert set(checkout["sparse-checkout"].splitlines()) == {
        "/tests/smoke/", "/requirements/image.lock",
    }
    if name != "image":
        setup = actions[1]["with"]
        version = "3.12" if name == "pip-testpypi" else "${{ matrix.python }}"
        assert setup["python-version"] == version
        assert "cache" not in setup
    runs = [step["run"] for step in job["steps"] if "run" in step]
    smoke, = [run for run in runs if "smoke.py" in run]
    assert 'mv smoke-src "$RUNNER_TEMP/smoke-src"' in runs[:runs.index(smoke)]
    assert 'cd "$RUNNER_TEMP"' in smoke
    assert '--fixtures "$RUNNER_TEMP/fixtures"' in smoke
    for arg in ('--expect-version "$VERSION"', '--forbid-root "$RUNNER_TEMP/smoke-src"', "--code"):
        assert arg in smoke
    assert ("--rastro-cmd" if name == "image" else "--python") in smoke


def test_install_sources_and_retries(workflow):
    for name in ("pip-testpypi", "pip-pypi"):
        job = workflow["jobs"][name]
        run, = [step["run"] for step in job["steps"] if "pip install" in step.get("run", "")]
        assert "for attempt in {1..10}" in run
        assert "if (( attempt == 10 )); then\n    exit 1\n  fi\n  sleep 30" in run
        if name == "pip-testpypi":
            lock = '--require-hashes --no-deps -r "$RUNNER_TEMP/smoke-src/requirements/image.lock"'
            package = (
                '--no-cache-dir --no-deps --index-url https://test.pypi.org/simple/ '
                '"rastro-cl==$VERSION"'
            )
            assert run.index(lock) < run.index(package)
        else:
            assert '--no-cache-dir "rastro-cl[code]==$VERSION"' in run
            assert "--index-url" not in run
            assert job["runs-on"] == "${{ matrix.os }}"
            assert job["strategy"]["matrix"] == {
                "os": ["ubuntu-latest", "windows-latest"], "python": ["3.11", "3.13"],
            }
            assert job["defaults"]["run"]["shell"] == "bash"
    assert "--extra-index-url" not in WORKFLOW.read_text(encoding="utf-8")


def test_registry_login_and_digest(workflow):
    steps = workflow["jobs"]["image"]["steps"]
    login, = [step for step in steps if "docker login" in step.get("run", "")]
    assert login["if"] == CONDITIONS["pip-testpypi"]
    assert login["env"] == {"GHCR_TOKEN": "${{ secrets.GITHUB_TOKEN }}"}
    assert login["run"].strip() == (
        'printf \'%s\' "$GHCR_TOKEN" | docker login ghcr.io -u "$GITHUB_ACTOR" --password-stdin'
    )
    assert WORKFLOW.read_text(encoding="utf-8").count("secrets.") == 1
    assert any('docker pull "ghcr.io/alesobdpl/rastro@$DIGEST"' in step.get("run", "")
               for step in steps)
