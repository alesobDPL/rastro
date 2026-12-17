import ast
import re
from pathlib import Path

import pytest
import yaml

RELEASE = Path(__file__).resolve().parents[2] / ".github/workflows/release.yml"
PINS = {
    "actions/checkout@3d3c42e5aac5ba805825da76410c181273ba90b1": "v7.0.1",
    "actions/setup-python@6d4fd22b20465ccc0f7354476588e8df7c9ca0e0": "v7.1.0",
    "actions/upload-artifact@cf430e030ddbb5b0abf93d22962f4752f3646cd9": "v7.0.2",
    "actions/download-artifact@9000827ccba6bdab643e8b6fd33ac0654aef8333": "v8.0.2",
    "pypa/gh-action-pypi-publish@7245906fb61fa33a13554f9d5fb856fe61758086": "v1.14.3",
}
SMOKE_WORKFLOW = "./.github/workflows/post-release-smoke.yml"
FINAL = "needs.build.outputs.final == 'true'"
BUILD_VERSION = "${{ needs.build.outputs.version }}"
IMAGE_CONDITION = (
    "always() && needs.build.result == 'success' && needs.publish-testpypi.result == 'success' "
    "&& (needs.publish-pypi.result == 'success' || "
    "(needs.build.outputs.final != 'true' && needs.publish-pypi.result == 'skipped'))"
)
CONDITION_TOKEN = re.compile(
    r"(?P<status>always\(\)|!cancelled\(\))|"
    r"needs\.(?P<job>[\w-]+)\.(?P<field>result|outputs\.[\w-]+)"
    r"\s*(?P<operator>==|!=)\s*'(?P<value>[\w-]+)'|"
    r"&&|\|\||[()]|(?P<unknown>\S)"
)


@pytest.fixture(scope="module")
def workflow():
    return yaml.safe_load(RELEASE.read_text(encoding="utf-8"))


def test_release_trigger_permissions_and_pins(workflow):
    assert workflow[True] == {"push": {"tags": ["v*"]}}
    assert workflow["permissions"] == {}
    jobs = workflow["jobs"]
    assert {name: job["permissions"] for name, job in jobs.items()} == {
        "build": {"contents": "read"},
        "publish-testpypi": {"id-token": "write"},
        "publish-pypi": {"id-token": "write"},
        "image": {"contents": "read", "packages": "write"},
        "smoke-rc": {"contents": "read", "packages": "read"},
    }
    for scope in (workflow, *jobs.values()):
        concurrency = scope.get("concurrency")
        if isinstance(concurrency, dict):
            assert concurrency.get("cancel-in-progress", False) is False

    source = RELEASE.read_text(encoding="utf-8")
    assert source.count("secrets.") == 1
    for action, comment in re.findall(r"^\s*(?:- )?uses: (\S+)([^\n]*)$", source, re.M):
        if not action.startswith("./"):
            assert comment.strip() == f"# {PINS[action]}"
    for job in jobs.values():
        if "steps" in job:
            assert job["runs-on"] == "ubuntu-latest"
        for entry in [job, *job.get("steps", [])]:
            assert "${{" not in entry.get("run", "")
            if "uses" not in entry:
                continue
            action = entry["uses"]
            if action.startswith("./"):
                assert action == SMOKE_WORKFLOW
                continue
            assert action in PINS
            if action.startswith("actions/checkout@"):
                assert entry["with"]["persist-credentials"] is False


def classify_tag(tag, source, patterns):
    match = re.search(patterns["HATCH_PATTERN"], source, re.MULTILINE)
    version = match["version"]
    if tag != f"v{version}":
        raise ValueError("El tag no coincide con __version__.")
    return bool(re.fullmatch(patterns["FINAL_PATTERN"], version))


@pytest.fixture
def patterns(workflow):
    steps = workflow["jobs"]["build"]["steps"]
    return next(step["env"] for step in steps if step.get("id") == "metadata")


@pytest.mark.parametrize(("tag", "final"), [
    ("v0.1.0", True),
    ("v0.1.0rc1", False),
    ("v0.1.0a1", False),
    ("v0.1.0b2", False),
    ("v0.1.0.dev1", False),
    ("v0.1.0.post1", False),
])
def test_tag_classification(patterns, tag, final):
    source = f'"""Versión del paquete."""\n__version__ = "{tag[1:]}"\n'
    assert classify_tag(tag, source, patterns) is final


def test_tag_mismatch(patterns, tmp_path):
    init = tmp_path / "__init__.py"
    init.write_text('__version__ = "0.1.0"\n', encoding="utf-8")
    with pytest.raises(ValueError, match="El tag no coincide con __version__"):
        classify_tag("v0.1.1", init.read_text(encoding="utf-8"), patterns)


def test_build_validates_tag_and_uploads_tested_distributions(workflow):
    jobs = workflow["jobs"]
    build = jobs["build"]
    checkout, setup, metadata, package, smoke, manifest, upload = build["steps"]
    assert checkout["uses"].startswith("actions/checkout@")
    assert setup["uses"].startswith("actions/setup-python@")
    assert setup["with"] == {"python-version": "3.11"}
    assert build["outputs"] == {
        "version": "${{ steps.metadata.outputs.version }}",
        "final": "${{ steps.metadata.outputs.final }}",
        "sha256sums": "${{ steps.manifest.outputs.sha256sums }}",
    }
    assert metadata["env"]["FINAL_PATTERN"] == r"^[0-9]+\.[0-9]+\.[0-9]+$"
    assert metadata["env"]["HATCH_PATTERN"] == (
        r"""(?i)^(__version__|VERSION) *= *([\'"])v?(?P<version>.+?)\2"""
    )
    for fragment in (
        "python -I", 'Path("src/rastro/__init__.py")', 'os.environ["HATCH_PATTERN"]',
        "re.MULTILINE", 'match["version"]', '"$GITHUB_REF_NAME" != "v$version"',
        "El tag no coincide con __version__.", "exit 1", '"$version" =~ $FINAL_PATTERN',
        "final=false", "final=true", '"version=$version"', '"final=$final"', '"$GITHUB_OUTPUT"',
    ):
        assert fragment in metadata["run"]
    assert sum(
        step.get("run", "").count("-m build ")
        for job in jobs.values() for step in job.get("steps", [])
    ) == 1
    for fragment in (
        "$RUNNER_TEMP", "-I -m venv",
        "pip install --require-hashes --no-deps -r requirements/build.lock",
        "-m build --no-isolation --outdir dist", "twine check --strict dist/*",
        "tests/package/check_dist.py dist --rebuild-from-sdist",
    ):
        assert fragment in package["run"]
    assert smoke["env"]["VERSION"] == "${{ steps.metadata.outputs.version }}"
    for fragment in (
        'cd "$RUNNER_TEMP', "-I -m venv", "pip install", "[code]", "tests/smoke/smoke.py",
        "--fixtures", '--expect-version "$VERSION"', "--python",
        '--forbid-root "$GITHUB_WORKSPACE"', "--code",
    ):
        assert fragment in smoke["run"]
    assert manifest["id"] == "manifest"
    manifest_lines = [
        line.strip() for line in manifest["run"].splitlines() if not line.lstrip().startswith("#")
    ]
    assert "sha256sum dist/*.whl dist/*.tar.gz > SHA256SUMS" in manifest_lines
    assert 'delimiter="$(cat /proc/sys/kernel/random/uuid)"' in manifest_lines
    start = manifest_lines.index('echo "sha256sums<<$delimiter"')
    assert manifest_lines[start + 1:] == [
        "cat SHA256SUMS", "echo", 'echo "$delimiter"', '} >> "$GITHUB_OUTPUT"',
    ]
    assert upload["uses"].startswith("actions/upload-artifact@")
    assert upload["with"] == {
        "name": "distributions", "path": "dist/\nSHA256SUMS\n", "if-no-files-found": "error",
    }


def test_consumers_verify_same_artifact_before_use(workflow):
    jobs = workflow["jobs"]
    checks = []
    for name in ("publish-testpypi", "publish-pypi", "image"):
        steps = jobs[name]["steps"]
        if name == "image":
            assert steps[0]["uses"].startswith("actions/checkout@")
            steps = steps[2:]
        download, verify = steps[:2]
        assert download["uses"].startswith("actions/download-artifact@")
        assert download["with"] == {"name": "distributions"}
        checks.append(verify)
    assert checks[0] == checks[1] == checks[2]
    assert checks[0]["env"] == {"EXPECTED_SUMS": "${{ needs.build.outputs.sha256sums }}"}
    for fragment in (
        """printf '%s' "$EXPECTED_SUMS" | cmp - SHA256SUMS""",
        "sha256sum --check --strict SHA256SUMS", "shopt -s dotglob nullglob",
        "entries=(dist/*)", '"${#entries[@]}" -eq "$(wc -l < SHA256SUMS)"',
    ):
        assert fragment in checks[0]["run"]


@pytest.mark.parametrize("environment", ["testpypi", "pypi"])
def test_trusted_publishing(workflow, environment):
    job = workflow["jobs"][f"publish-{environment}"]
    assert job["environment"] == environment
    download, verify, publish = job["steps"]
    assert download["uses"].startswith("actions/download-artifact@")
    assert "uses" not in verify
    assert publish["uses"].startswith("pypa/gh-action-pypi-publish@")
    inputs = {"packages-dir": "dist/"}
    if environment == "testpypi":
        assert job["needs"] == "build"
        assert "if" not in job
        inputs["repository-url"] = "https://test.pypi.org/legacy/"
    else:
        assert job["needs"] == ["build", "publish-testpypi"]
        assert job["if"] == FINAL
    assert publish["with"] == inputs


def test_image_sets_up_python_before_smoke(workflow):
    steps = workflow["jobs"]["image"]["steps"]
    setup_index, = (
        index for index, step in enumerate(steps)
        if step.get("uses", "").startswith("actions/setup-python@")
    )
    assert steps[setup_index]["with"] == {"python-version": "3.12"}
    assert setup_index < next(
        index for index, step in enumerate(steps) if "python -I" in step.get("run", "")
    )


def test_image_smoke_uses_writable_fixture_copy(workflow):
    steps = workflow["jobs"]["image"]["steps"]
    smoke = next(step["run"] for step in steps if "tests/smoke/smoke.py" in step.get("run", ""))
    fragments = (
        'fixtures="$RUNNER_TEMP/rastro-fixtures"', 'cp -R tests/smoke/fixtures "$fixtures"',
        'chmod -R a+rwX "$fixtures"', 'docker run --rm -v "$fixtures:/work" -w /work',
        'python -I tests/smoke/smoke.py --fixtures "$fixtures" --expect-version "$VERSION"',
        '--rastro-cmd "$command" --code',
    )
    for fragment in fragments:
        assert fragment in smoke
    positions = [smoke.index(fragment) for fragment in fragments]
    assert positions == sorted(positions)
    assert "docker/image/third_party_notices.py" not in smoke


def test_image_build_notices_login_push_and_digest(workflow):
    image = workflow["jobs"]["image"]
    assert image["needs"] == ["build", "publish-testpypi", "publish-pypi"]
    assert image["if"] == IMAGE_CONDITION
    assert image["env"] == {"IMAGE": "ghcr.io/alesobdpl/rastro", "VERSION": BUILD_VERSION}
    assert image["outputs"] == {"digest": "${{ steps.push.outputs.digest }}"}
    build, _, notices, login, push, latest = image["steps"][4:]
    assert "cp SHA256SUMS dist/" in build["run"]
    assert 'DOCKER_BUILDKIT=1 docker build --platform linux/amd64' in build["run"]
    assert '--build-arg VERSION="$VERSION" -t "$IMAGE:$VERSION" .' in build["run"]
    for fragment in (
        "docker run --rm -i --entrypoint python",
        "--check /usr/share/doc/rastro/THIRD_PARTY_NOTICES.txt",
        "docker/image/third_party_notices.py", '--entrypoint id "$IMAGE:$VERSION" -u', "10001",
    ):
        assert fragment in notices["run"]
    assert login["env"] == {"GHCR_TOKEN": "${{ secrets.GITHUB_TOKEN }}"}
    assert login["run"].strip() == (
        """printf '%s' "$GHCR_TOKEN" | docker login ghcr.io -u "$GITHUB_ACTOR" --password-stdin"""
    )
    assert push["id"] == "push"
    run = push["run"]
    assert run.index('docker push "$IMAGE:$VERSION"') < run.index("docker inspect")
    for fragment in (
        "--format '{{index .RepoDigests 0}}'", 'digest="${repo_digest#*@}"',
        "^sha256:[0-9a-f]{64}$", "exit 1", '"digest=$digest"', '"$GITHUB_OUTPUT"',
        'echo "$IMAGE@$digest" >> "$GITHUB_STEP_SUMMARY"',
    ):
        assert fragment in run
    assert all(":latest" not in step.get("run", "") for step in image["steps"][:-1])
    assert latest["if"] == FINAL
    assert latest["run"].splitlines() == [
        'docker tag "$IMAGE:$VERSION" "$IMAGE:latest"', 'docker push "$IMAGE:latest"',
    ]


def test_non_final_calls_post_release_smoke(workflow):
    smoke = workflow["jobs"]["smoke-rc"]
    assert {key: value for key, value in smoke.items() if key != "if"} == {
        "needs": ["build", "image"],
        "permissions": {"contents": "read", "packages": "read"},
        "uses": SMOKE_WORKFLOW,
        "with": {
            "version": BUILD_VERSION,
            "source": "testpypi",
            "image-digest": "${{ needs.image.outputs.digest }}",
        },
    }


def direct_needs(job):
    needs = job.get("needs", [])
    return [needs] if isinstance(needs, str) else needs


def ancestors(jobs, name):
    upstream = set()
    for need in direct_needs(jobs[name]):
        upstream.add(need)
        upstream.update(ancestors(jobs, need))
    return upstream


def condition_tokens(job):
    expression = job.get("if", "").strip()
    if expression.startswith("${{"):
        assert expression.endswith("}}"), "Expresión de Actions sin cierre"
        expression = expression[3:-2]
    tokens = list(CONDITION_TOKEN.finditer(expression))
    assert not any(token["unknown"] for token in tokens), f"Condición no admitida: {expression}"
    return tokens


def test_jobs_with_conditional_ancestors_check_direct_results(workflow):
    jobs = workflow["jobs"]
    for name, job in jobs.items():
        if any("if" in jobs[parent] for parent in ancestors(jobs, name)):
            tokens = condition_tokens(job)
            assert any(token["status"] for token in tokens), f"{name} sin función de estado"
            checked = {token["job"] for token in tokens if token["field"] == "result"}
            assert set(direct_needs(job)) <= checked, f"{name} no consulta todos sus needs"


def boolean_value(node):
    match node:
        case ast.Constant(value=bool() as value):
            return value
        case ast.BoolOp(op=operator, values=operands):
            values = [boolean_value(operand) for operand in operands]
            return all(values) if isinstance(operator, ast.And) else any(values)
        case ast.Compare(left=ast.Constant(value=str() as left), ops=[operator],
                         comparators=[ast.Constant(value=str() as right)]):
            assert isinstance(operator, (ast.Eq, ast.NotEq))
            return left == right if isinstance(operator, ast.Eq) else left != right
    raise AssertionError(f"Operación no admitida: {ast.dump(node)}")


def job_runs(jobs, name, scenario):
    job = jobs[name]
    tokens = condition_tokens(job)
    translated = []
    for token in tokens:
        if token["status"]:
            translated.append("True")
        elif token["job"]:
            need = token["job"]
            assert need in direct_needs(job), f"Referencia fuera de needs: {need}"
            value = scenario[need]
            for field in token["field"].split("."):
                value = value[field]
            translated.append(f'{value!r} {token["operator"]} {token["value"]!r}')
        else:
            symbol = token.group()
            translated.append({"&&": "and", "||": "or"}.get(symbol, symbol))
    expression = " ".join(translated) or "True"
    condition = boolean_value(ast.parse(expression, mode="eval").body)
    if not any(token["status"] for token in tokens):
        return condition and all(
            scenario[parent]["result"] == "success" for parent in ancestors(jobs, name)
        )
    return condition


@pytest.mark.parametrize(("name", "final", "overrides", "expected"), [
    ("smoke-rc", "false", {}, True),
    ("smoke-rc", "true", {"publish-pypi": "success"}, False),
    ("smoke-rc", "false", {"image": "failure"}, False),
    ("smoke-rc", "false", {"image": "skipped"}, False),
    ("smoke-rc", "false", {"build": "failure"}, False),
    ("image", "false", {}, True),
    ("image", "true", {"publish-pypi": "success"}, True),
    ("image", "true", {}, False),
    ("image", "false", {"publish-pypi": "failure"}, False),
])
def test_release_job_conditions(workflow, name, final, overrides, expected):
    results = {
        "build": "success", "publish-testpypi": "success", "publish-pypi": "skipped",
        "image": "success", **overrides,
    }
    scenario = {job: {"result": result} for job, result in results.items()}
    scenario["build"]["outputs"] = {"final": final}
    assert job_runs(workflow["jobs"], name, scenario) is expected
