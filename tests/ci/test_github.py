import hashlib
import io
import json
import subprocess
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.parse import parse_qs, urlsplit

import pytest

from rastro.ci.github import main
from rastro.migrations.markdown import MARKER

BASE = "a" * 40
HEAD = "b" * 64
REPO = "rastro-test/ejemplo"
EVENT_ERROR = "El evento del PR no es válido."
BASE_WARNING = "::warning::El rastro.yml de la rama base no es válido; se usa una base vacía."
DECLARATION = """version: 1
personal:
  - schema: public
    table: mascotas
    column: diagnostico_mascota
    category: sensitive
    reason: Declaración de prueba
"""


class Git:
    def __init__(self):
        self.base_exists = True
        self.config = None
        self.config_type = b"blob\n"
        self.paths = b""
        self.calls = []

    def __call__(self, args, **kwargs):
        assert isinstance(args, list)
        assert not kwargs.get("shell")
        self.calls.append(args)
        code, output = 0, b""
        if args == ["git", "cat-file", "-e", BASE + "^{commit}"]:
            code = 0 if self.base_exists else 1
        elif args == [
            "git", "-c", "core.quotepath=off", "diff", "-z", "--name-only",
            "--no-ext-diff", "--no-textconv", "--diff-filter=AMR", f"{BASE}...{HEAD}", "--",
        ]:
            output = self.paths
        elif args[:2] == ["git", "cat-file"] and args[3:] == [BASE + ":rastro.yml"]:
            if self.config is None:
                code = 1
            elif args[2] == "-t":
                output = self.config_type
            elif args[2] == "-s":
                output = str(len(self.config)).encode()
            elif args[2] == "blob" and self.config_type.strip() == b"blob":
                output = self.config
            else:
                code = 1
        else:
            pytest.fail(f"Argumentos git inesperados: {args}")
        return subprocess.CompletedProcess(args, code, output, b"detalle privado")


class API:
    def __init__(self):
        self.pages = {}
        self.calls = []
        self.errors = {}

    def open(self, request, timeout):
        assert timeout == 10
        assert request.get_header("Authorization") == "Bearer ghs_prueba_unitaria"
        assert request.get_header("Accept") == "application/vnd.github+json"
        assert request.get_header("X-github-api-version") == "2022-11-28"
        assert request.get_header("User-agent") == "rastro-privacy-ci"
        url = urlsplit(request.full_url)
        method = request.get_method()
        self.calls.append((method, url.path, request.data))
        error = self.errors.get((method, url.path))
        if error == "offline":
            raise URLError("detalle privado")
        if error:
            raise HTTPError(request.full_url, error, "detalle privado", {}, None)
        if url.path == "/user":
            response = {"login": "mi-bot"}
        elif method == "GET":
            query = parse_qs(url.query)
            assert query["per_page"] == ["100"]
            response = self.pages.get(int(query["page"][0]), [])
        else:
            response = {}
        return io.BytesIO(json.dumps(response).encode())


@pytest.fixture
def action(tmp_path):
    event = {
        "number": 7,
        "pull_request": {"base": {"sha": BASE}, "head": {"sha": HEAD, "repo": {"full_name": REPO}}},
    }
    env = {
        "GITHUB_EVENT_NAME": "pull_request", "GITHUB_EVENT_PATH": str(tmp_path / "event"),
        "GITHUB_REPOSITORY": REPO.upper(), "GITHUB_WORKSPACE": str(tmp_path),
        "RUNNER_TEMP": str(tmp_path), "GITHUB_STEP_SUMMARY": str(tmp_path / "summary"),
        "GITHUB_OUTPUT": str(tmp_path / "outputs"), "INPUT_GITHUB_TOKEN": "ghs_prueba_unitaria",
        "GITHUB_API_URL": "http://127.0.0.1:8123",
    }
    git, api = Git(), API()

    def run():
        Path(env["GITHUB_EVENT_PATH"]).write_text(json.dumps(event), encoding="utf-8")
        return main(env, opener=api, run_git=git)

    return env, event, git, api, run


@pytest.mark.parametrize(("name", "value", "message"), [
    ("GITHUB_EVENT_NAME", "push", "Privacy CI solo corre en pull_request."),
    ("INPUT_FAIL_ON", "desconocido", "Input no válido: fail-on."),
    ("INPUT_DIALECT", "desconocido", "Input no válido: dialect."),
    ("INPUT_COMMENT", "desconocido", "Input no válido: comment."),
    ("INPUT_CONFIG", "/privado", "Input no válido: config."),
    ("INPUT_CONFIG", "datos/../privado", "Input no válido: config."),
    ("INPUT_CONFIG", "-privado", "Input no válido: config."),
    ("INPUT_CONFIG", "C:\\privado", "Input no válido: config."),
    ("GITHUB_API_URL", "http://ejemplo", "GITHUB_API_URL no es válida."),
])
def test_invalid_environment(action, capsys, name, value, message):
    env, _, git, api, run = action
    env[name] = value
    assert run() == 2
    assert capsys.readouterr().err.strip() == message
    assert not git.calls and not api.calls


@pytest.mark.parametrize(("field", "value"), [
    ("base", "--output=x"), ("head", HEAD + "\n"), ("head", "A" * 40),
    ("number", True), ("number", "7"), ("number", 0), ("number", -1),
])
def test_invalid_event(action, capsys, field, value):
    _, event, git, api, run = action
    if field == "number":
        event[field] = value
    else:
        event["pull_request"][field]["sha"] = value
    assert run() == 2
    assert capsys.readouterr().err.strip() == EVENT_ERROR
    assert not git.calls and not api.calls


def test_missing_base(action, capsys):
    _, _, git, _, run = action
    git.base_exists = False
    assert run() == 2
    assert capsys.readouterr().err.strip() == "Haz checkout con fetch-depth: 0."


@pytest.mark.parametrize("directory", [False, True])
def test_symlink_config(action, tmp_path, capsys, directory):
    env, _, _, _, run = action
    target = tmp_path / "real"
    target.mkdir()
    (target / "config").write_bytes(b"version: 1")
    link = tmp_path / "enlace"
    try:
        link.symlink_to(target if directory else target / "config", target_is_directory=directory)
    except OSError as error:
        pytest.skip(f"El sistema no permite crear el enlace: {error.strerror}")
    env["INPUT_CONFIG"] = "enlace/config" if directory else "enlace"
    assert run() == 2
    assert capsys.readouterr().err.strip() == "rastro.yml no puede ser un enlace simbólico."


def migration(git, tmp_path):
    git.paths = b"001.sql\0README.md\0"
    (tmp_path / "001.sql").write_bytes(b"ALTER TABLE mascotas ADD COLUMN diagnostico_mascota TEXT;")


@pytest.mark.parametrize("base", [None, b"version: privado", b" " * 1048577, DECLARATION.encode()],
                         ids=["ausente", "invalida", "grande", "valida"])
def test_base_classification_and_outputs(action, tmp_path, capsys, base):
    env, _, git, api, run = action
    migration(git, tmp_path)
    git.config = base
    (tmp_path / "rastro.yml").write_text(DECLARATION, encoding="utf-8")
    (tmp_path / "summary").write_bytes(b"previo\n")
    env["INPUT_INCLUDE"] = "**/*.sql\n\n**/*.ddl"
    assert run() == 0
    path = tmp_path / "rastro-migration-check.json"
    report = json.loads(path.read_bytes())
    same = base == DECLARATION.encode()
    assert report["settings"]["base_config_sha256"] == (hashlib.sha256(base).hexdigest()
                                                       if same else None)
    assert report["settings"]["include"] == ["**/*.sql", "**/*.ddl"]
    assert report["columns"][0]["classified_in_this_pr"] is (not same)
    assert (tmp_path / "outputs").read_text(encoding="utf-8").splitlines() == [
        "outcome=pass", "unclassified=0", f"json-path={path}",
    ]
    assert (tmp_path / "summary").read_text(encoding="utf-8").startswith("previo\n" + MARKER)
    if same:
        assert [call[0] for call in api.calls] == ["GET", "GET"]
    else:
        method, url, data = api.calls[-1]
        assert (method, url) == ("POST", f"/repos/{REPO.upper()}/issues/7/comments")
        assert "Clasificadas en este PR" in json.loads(data)["body"]
    assert (BASE_WARNING in capsys.readouterr().out.splitlines()) == (base is not None and not same)


def test_non_blob_base_warns_and_uses_empty_base(action, tmp_path, capsys):
    _, _, git, _, run = action
    migration(git, tmp_path)
    git.config_type = b"tree\n"
    git.config = b""
    assert run() == 0
    assert BASE_WARNING in capsys.readouterr().out.splitlines()
    report = json.loads((tmp_path / "rastro-migration-check.json").read_bytes())
    assert report["settings"]["base_config_sha256"] is None
    assert report["summary"]["outcome"] == "warn"
    assert ["git", "cat-file", "blob", BASE + ":rastro.yml"] not in git.calls


@pytest.mark.parametrize(("content", "expected"), [
    ("SELECT 1;".encode("utf-16"), "Sin pendientes en lo analizado · 1 archivo omitido"),
    (b"CREATE TABLE ;", "Sin pendientes en lo analizado · 1 sentencia no reconocida"),
    (b"CREATE TABLE items (id INTEGER);", None),
])
def test_comment_creation_for_coverage_on_pass(action, tmp_path, content, expected):
    _, _, git, api, run = action
    git.paths = b"001.sql\0"
    (tmp_path / "001.sql").write_bytes(content)
    assert run() == 0
    report = json.loads((tmp_path / "rastro-migration-check.json").read_bytes())
    assert report["summary"]["outcome"] == "pass"
    if expected is None:
        assert [method for method, _, _ in api.calls] == ["GET", "GET"]
    else:
        if report["files"][0]["status"] == "analyzed":
            assert report["files"][0]["unrecognized"] == [{"line": 1, "kind": "unparsed"}]
        assert api.calls[-1][:2] == ("POST", f"/repos/{REPO.upper()}/issues/7/comments")
        assert f"**{expected}**" in json.loads(api.calls[-1][2])["body"]


@pytest.mark.parametrize("scope", ["table", "column"])
def test_comment_creation_for_existing_mark(action, tmp_path, scope):
    _, _, git, api, run = action
    migration(git, tmp_path)
    config = ("version: 1\nnot_personal:\n  - schema: public\n"
              "    table: mascotas\n    reason: Prueba\n")
    if scope == "column":
        config += "    column: diagnostico_mascota\n"
    git.config = config.encode()
    (tmp_path / "rastro.yml").write_bytes(git.config)
    assert run() == 0
    report = json.loads((tmp_path / "rastro-migration-check.json").read_bytes())
    assert report["summary"]["outcome"] == "pass"
    assert report["columns"][0]["classified_in_this_pr"] is False
    if scope == "table":
        assert api.calls[-1][0] == "POST"
        assert "### Cubiertas por marca de tabla" in json.loads(api.calls[-1][2])["body"]
    else:
        assert [method for method, _, _ in api.calls] == ["GET", "GET"]


@pytest.mark.parametrize("repo", [None, {"full_name": "otro/ejemplo"}])
def test_fork(action, tmp_path, repo):
    _, event, _, api, run = action
    event["pull_request"]["head"]["repo"] = repo
    assert run() == 0
    assert not api.calls
    assert "PR desde un fork: sin comentario (GitHub da token de solo lectura)." in (
        tmp_path / "summary").read_text(encoding="utf-8")


def test_comment_disabled_and_optional_outputs(action):
    env, _, _, api, run = action
    env["INPUT_COMMENT"] = "false"
    del env["GITHUB_OUTPUT"]
    assert run() == 0
    assert not api.calls


def comment(login, number):
    return {"user": {"login": login}, "id": number, "body": MARKER}


@pytest.mark.parametrize("fallback", [False, True])
def test_edit_oldest_matching_author_even_on_pass(action, fallback):
    _, _, _, api, run = action
    author = "github-actions[bot]" if fallback else "mi-bot"
    if fallback:
        api.errors["GET", "/user"] = 401
    api.pages[1] = [comment("otro", 1)] * 100
    api.pages[2] = [comment(author, 2), comment(author, 3)]
    assert run() == 0
    assert api.calls[0][:2] == ("GET", "/user")
    assert api.calls[-1][:2] == ("PATCH", f"/repos/{REPO.upper()}/issues/comments/2")
    assert json.loads(api.calls[-1][2])["body"].startswith(MARKER)


def test_page_limit_and_no_comment_on_pass(action):
    _, _, _, api, run = action
    api.pages = {n: [comment("otro", 1)] * 100 for n in range(1, 11)}
    api.pages[11] = [comment("mi-bot", 2)]
    assert run() == 0
    assert [call[0] for call in api.calls] == ["GET"] * 11


def test_edit_skips_comments_without_author_or_text(action, capsys):
    _, _, _, api, run = action
    api.pages[1] = [
        {"user": None, "body": None, "id": 1},
        {"user": {}, "body": MARKER, "id": 2},
        {"user": {"login": 42}, "body": MARKER, "id": 3},
        {"user": {"login": "mi-bot"}, "body": None, "id": 4},
        comment("mi-bot", 5),
    ]
    assert run() == 0
    assert api.calls[-1][:2] == ("PATCH", f"/repos/{REPO.upper()}/issues/comments/5")
    assert capsys.readouterr().out == ""


@pytest.mark.parametrize(("error", "detail"), [(403, "HTTP 403"), (302, "HTTP 302"),
                                              ("offline", "sin respuesta")])
@pytest.mark.parametrize(("policy", "code"), [("none", 0), ("sensitive", 3)])
def test_comment_failure_keeps_policy(action, tmp_path, capsys, error, detail, policy, code):
    env, _, git, api, run = action
    migration(git, tmp_path)
    env["INPUT_FAIL_ON"] = policy
    api.errors["POST", f"/repos/{REPO.upper()}/issues/7/comments"] = error
    assert run() == code
    output = capsys.readouterr()
    assert not output.err
    assert "::warning::No se pudo comentar en el PR (" + detail + ")." in output.out.splitlines()
    assert "file=001.sql,line=1" in output.out
    assert [call[0] for call in api.calls] == ["GET", "GET", "POST"]


def test_io_failure_has_fixed_message(action, tmp_path, capsys):
    env, _, _, api, run = action
    env["GITHUB_STEP_SUMMARY"] = str(tmp_path / "privado" / "summary")
    assert run() == 1
    assert capsys.readouterr().err.strip() == "No se pudo completar la operación de E/S."
    assert not api.calls
