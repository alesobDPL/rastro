import re
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[2]
WORKFLOWS = ROOT / ".github/workflows"
REMOTE_ACTION = re.compile(r"[\w.-]+/[\w.-]+(/[\w./-]+)?@[0-9a-f]{40}")
VERSION_COMMENT = re.compile(r"\s+# v[0-9]+\.[0-9]+\.[0-9]+\s*$")


def fields(node):
    return {key.value: value for key, value in node.value}


def assert_workflow_pins(path):
    source = path.read_text(encoding="utf-8")
    lines = source.splitlines()
    # Los nodos de PyYAML conservan la posición del valor junto a su comentario.
    document = fields(yaml.compose(source, Loader=yaml.SafeLoader))
    jobs = (list(fields(document["jobs"]).values()) if "jobs" in document
            else [document["runs"]])
    for job in jobs:
        job_fields = fields(job)
        steps = job_fields["steps"].value if "steps" in job_fields else []
        for entry in [job_fields, *(fields(step) for step in steps)]:
            if "uses" not in entry:
                continue
            node = entry["uses"]
            uses = node.value
            if uses.startswith("./"):
                continue
            assert REMOTE_ACTION.fullmatch(uses), f"Action sin SHA de 40 caracteres: {path}: {uses}"
            mark = node.end_mark
            assert VERSION_COMMENT.search(lines[mark.line][mark.column:]), (
                f"Action sin comentario de versión: {path}: {uses}"
            )


@pytest.mark.parametrize("path", [*sorted(WORKFLOWS.glob("*.yml")), ROOT / "action.yml"],
                         ids=lambda path: path.name)
def test_workflow_pins(path):
    assert_workflow_pins(path)


@pytest.mark.parametrize(("uses", "comment", "message"), [
    ("actions/checkout@v4", "  # v4.0.0", "Action sin SHA de 40 caracteres"),
    ("actions/checkout@" + "a" * 39, "  # v4.0.0", "Action sin SHA de 40 caracteres"),
    ("actions/checkout@" + "a" * 40, "", "Action sin comentario de versión"),
])
def test_rejects_invalid_pin(tmp_path, uses, comment, message):
    path = tmp_path / "workflow.yml"
    path.write_text(f"jobs:\n  example:\n    steps:\n      - uses: {uses}{comment}\n",
                    encoding="utf-8")
    with pytest.raises(AssertionError, match=re.escape(f"{message}: {path}: {uses}")):
        assert_workflow_pins(path)


def test_job_references(tmp_path):
    path = tmp_path / "workflow.yml"
    path.write_text("jobs:\n  local:\n    uses: ./.github/workflows/build.yml\n"
                    "  remote:\n    uses: owner/repo/.github/workflows/build.yml@v1\n",
                    encoding="utf-8")
    with pytest.raises(AssertionError, match="Action sin SHA de 40 caracteres: .*owner/repo/"):
        assert_workflow_pins(path)


def test_ci_contract():
    workflow = yaml.safe_load((WORKFLOWS / "ci.yml").read_text(encoding="utf-8"))
    assert workflow[True] == ["push", "pull_request"]
    assert workflow.get("permissions") == {"contents": "read"}
    jobs = workflow["jobs"]
    assert {"tests", "package", "image", "locks"} <= jobs.keys()

    steps = jobs["tests"]["steps"]
    commands = [step.get("run") for step in steps]
    install_command = 'pip install -e ".[dev,code,mysql]"'
    assert install_command in commands
    assert "docker compose --profile mysql up -d mysql" in commands
    assert "pytest -rs" in commands
    checkout = next(index for index, step in enumerate(steps)
                    if step.get("uses", "").startswith("actions/checkout@"))
    start_mysql = commands.index("docker compose --profile mysql up -d mysql")
    run_tests = commands.index("pytest -rs")
    assert checkout < start_mysql < run_tests

    connection_steps = [step for step in steps[start_mysql + 1:run_tests]
                        if "pymysql.connect(" in step.get("run", "")]
    assert len(connection_steps) == 1, "Falta la comprobación de conexión a MySQL antes de pytest"
    (connection_step,) = connection_steps
    assert commands.index(install_command) < steps.index(connection_step)
    assert not connection_step.get("continue-on-error")
    connection_check = connection_step["run"]
    for required in ('host="127.0.0.1"', "port=33069", 'user="rastro"',
                     'password="rastro_dev"', 'database="rastro"', "time.sleep(",
                     "if ! timeout 120s python", "docker compose --profile mysql logs mysql",
                     "exit 1"):
        assert required in connection_check
    assert steps[run_tests]["env"]["RASTRO_TEST_MYSQL_URL"] == (
        "mysql://rastro:rastro_dev@localhost:33069/rastro"
    )

    image = "\n".join(step["run"] for step in jobs["image"]["steps"] if "run" in step)
    for required in ("--platform linux/amd64", "docker run --rm -i --entrypoint python",
                     "--no-cache", "El SHA-256 del wheel no coincide con SHA256SUMS."):
        assert required in image
    assert "docker push" not in image
    assert "docker login" not in image
    assert any("git diff --exit-code requirements/" in step.get("run", "")
               for step in jobs["locks"]["steps"])
