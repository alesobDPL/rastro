import re
import shlex
from pathlib import Path

import pytest
import yaml

ACTION_PATH = Path(__file__).resolve().parents[2] / "action.yml"
INPUT_DEFAULTS = {
    "fail-on": "none",
    "dialect": "postgres",
    "default-schema": "public",
    "include": "**/*.sql",
    "config": "rastro.yml",
    "comment": "true",
    "github-token": "${{ github.token }}",
}
OUTPUTS = {"outcome", "unclassified", "json-path"}
VENV_PYTHON = '"$RUNNER_TEMP/rastro-venv/bin/python"'
PYTHON_COMMAND = re.compile(r"python(?:3(?:\.\d+)?)?|\$RASTRO_PYTHON")
PIP_COMMAND = re.compile(r"pip(?:3(?:\.\d+)?)?")


def assert_expression_locations(value, path=()):
    if isinstance(value, dict):
        for key, child in value.items():
            assert "${{" not in str(key), "Expresión en una clave YAML"
            assert_expression_locations(child, (*path, key))
    elif isinstance(value, list):
        for index, child in enumerate(value):
            assert_expression_locations(child, (*path, index))
    elif isinstance(value, str) and "${{" in value:
        match path:
            case ("runs", "steps", int(), "env" | "with", _, *_) | (
                "inputs", _, "default"
            ) | ("outputs", _, "value"):
                return
        raise AssertionError("Expresión fuera de env, with, outputs o defaults de inputs")


def assert_safe_commands(script):
    for line in script.splitlines():
        lexer = shlex.shlex(line, posix=True, punctuation_chars=True)
        lexer.whitespace_split = True
        words = list(lexer)
        for index, word in enumerate(words):
            command = word.rsplit("/", 1)[-1]
            if PYTHON_COMMAND.fullmatch(command):
                assert words[index + 1 : index + 2] == ["-I"], "Python sin -I"
            if PIP_COMMAND.fullmatch(command):
                assert words[max(0, index - 2) : index] == ["-I", "-m"], (
                    "Invocación directa de pip"
                )


def assert_action_contract(action):
    assert_expression_locations(action)
    assert action["runs"]["using"] == "composite"
    steps = action["runs"]["steps"]
    for step in steps:
        if "uses" in step:
            assert re.fullmatch(r"[\w.-]+/[\w.-]+@[0-9a-f]{40}", step["uses"]), (
                "Action sin SHA de 40 caracteres"
            )
        if "run" in step:
            assert step["shell"] == "bash"
            assert_safe_commands(step["run"])

    assert {name: spec["default"] for name, spec in action["inputs"].items()} == INPUT_DEFAULTS
    assert {name: spec["value"] for name, spec in action["outputs"].items()} == {
        name: "${{ steps.rastro.outputs." + name + " }}" for name in OUTPUTS
    }
    setup, install, rastro = steps
    assert [step["uses"] for step in steps if "uses" in step] == [setup["uses"]]
    assert setup["id"] == "setup"
    assert setup["uses"].startswith("actions/setup-python@")
    assert setup["with"] == {"python-version": "3.12", "update-environment": False}
    assert install["env"] == {"RASTRO_PYTHON": "${{ steps.setup.outputs.python-path }}"}
    lines = install["run"].splitlines()
    lock_args = shlex.split(lines[2])
    for flag in ("--require-hashes", "--only-binary=:all:", "--no-deps"):
        assert flag in lock_args, f"Falta {flag} al instalar el lock"
    checkout_args = shlex.split(lines[3])
    for flag in ("--no-deps", "--no-build-isolation"):
        assert flag in checkout_args, f"Falta {flag} al instalar el checkout"
    assert lines == [
        "set -euo pipefail",
        '"$RASTRO_PYTHON" -I -m venv "$RUNNER_TEMP/rastro-venv"',
        f"{VENV_PYTHON} -I -m pip install --disable-pip-version-check --no-input "
        "--require-hashes --only-binary=:all: --no-deps -r "
        '"$GITHUB_ACTION_PATH/requirements/action.lock"',
        f"{VENV_PYTHON} -I -m pip install --disable-pip-version-check --no-input "
        '--no-deps --no-build-isolation "$GITHUB_ACTION_PATH"',
    ]
    assert rastro["id"] == "rastro"
    assert rastro["run"] == f"{VENV_PYTHON} -I -m rastro.ci.github"
    assert rastro["env"] == {
        "INPUT_" + name.upper().replace("-", "_"): "${{ inputs." + name + " }}"
        for name in INPUT_DEFAULTS
    }


def test_action_yml():
    action = yaml.safe_load(ACTION_PATH.read_text(encoding="utf-8"))
    assert_action_contract(action)


@pytest.mark.parametrize(
    ("flag", "message"),
    [
        ("--require-hashes", "Falta --require-hashes al instalar el lock"),
        ("--no-build-isolation", "Falta --no-build-isolation al instalar el checkout"),
    ],
)
def test_action_contract_rejects_missing_install_flag(flag, message):
    action = yaml.safe_load(ACTION_PATH.read_text(encoding="utf-8"))
    install = action["runs"]["steps"][1]
    assert install["run"].count(f" {flag} ") == 1
    install["run"] = install["run"].replace(f" {flag} ", " ", 1)

    with pytest.raises(AssertionError, match=message):
        assert_action_contract(action)


@pytest.mark.parametrize(
    ("step_yaml", "message"),
    [
        (
            "shell: bash\nrun: echo '${{ github.event.pull_request.title }}'",
            "Expresión fuera de env",
        ),
        ("shell: bash\nrun: python -m pip", "Python sin -I"),
        ("uses: actions/checkout@v4", "Action sin SHA de 40 caracteres"),
    ],
)
def test_action_contract_rejects_unsafe_steps(step_yaml, message):
    action = {"runs": {"using": "composite", "steps": [yaml.safe_load(step_yaml)]}}

    with pytest.raises(AssertionError, match=message):
        assert_action_contract(action)
