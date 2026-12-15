import json
import os
import subprocess
import sys
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from uuid import uuid4

import pytest

from rastro.migrations.markdown import MARKER

REPO = "rastro-test/clinica"
COMMENTS = f"/repos/{REPO}/issues/7/comments"
EXISTING = f"/repos/{REPO}/issues/comments/41"
SQL = """CREATE TABLE mascotas (
    id SERIAL PRIMARY KEY,
    nombre_mascota TEXT,
    especie TEXT
);

ALTER TABLE mascotas ADD COLUMN diagnostico_mascota TEXT;
"""
CONFIG = """version: 1
personal:
  - schema: public
    table: mascotas
    column: diagnostico_mascota
    category: sensitive
    reason: Diagnóstico clínico asociado al dueño de la mascota
"""


@pytest.fixture
def api_server():
    calls, comments = [], []
    redirects = set()

    class Handler(BaseHTTPRequestHandler):
        def respond(self):
            data = self.rfile.read(int(self.headers.get("Content-Length", 0)))
            body = json.loads(data)["body"] if data else None
            calls.append((self.command, self.path, body))
            if self.path in redirects:
                self.send_response(302)
                self.send_header("Location", "/redirected")
                self.end_headers()
                return
            if self.path == "/user":
                payload = {"login": "rastro-test"}
            elif self.path.partition("?")[0] == COMMENTS and self.command == "GET":
                payload = comments
            elif self.path == COMMENTS and self.command == "POST":
                payload = {"id": 41, "user": {"login": "rastro-test"}, "body": body}
                comments.append(payload)
            elif self.path == EXISTING and self.command == "PATCH":
                comments[0]["body"] = body
                payload = comments[0]
            else:
                self.send_error(404)
                return
            self.send_response(200)
            self.end_headers()
            self.wfile.write(json.dumps(payload).encode())

        do_GET = do_POST = do_PATCH = respond

        def log_message(self, *args):
            pass

    with ThreadingHTTPServer(("127.0.0.1", 0), Handler) as server:
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            yield f"http://127.0.0.1:{server.server_port}", calls, comments, redirects
        finally:
            server.shutdown()
            thread.join()


def test_local_pull_request(tmp_path, api_server):
    api, calls, comments, redirects = api_server
    repo = tmp_path / "repo"
    repo.mkdir()
    runner = tmp_path / "runner"
    runner.mkdir()
    git_env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
    git_env.update(GIT_CONFIG_NOSYSTEM="1", GIT_CONFIG_GLOBAL=os.devnull,
                   GIT_AUTHOR_NAME="rastro-test", GIT_COMMITTER_NAME="rastro-test",
                   GIT_AUTHOR_EMAIL="rastro-test@example.invalid",
                   GIT_COMMITTER_EMAIL="rastro-test@example.invalid")

    def git(*args):
        return subprocess.run(["git", *args], cwd=repo, env=git_env, check=True,
                              capture_output=True).stdout.decode().strip()

    def commit(message):
        git("add", ".")
        git("commit", "-qm", message)
        return git("rev-parse", "HEAD")

    git("init", "-q")
    (repo / "README.md").write_bytes(b"Clinica\n")
    base = commit("Base")
    (repo / "migrations").mkdir()
    (repo / "migrations" / "001_clinica.sql").write_text(SQL, encoding="utf-8")
    planted = "from pathlib import Path\nPath('PLANTED').touch()\n"
    (repo / "rastro").mkdir()
    (repo / "rastro" / "__init__.py").write_text(planted, encoding="utf-8")
    (repo / "yaml.py").write_text(planted, encoding="utf-8")
    head = commit("Migración")

    src = Path(__file__).resolve().parents[2] / "src"
    bootstrap = (f"import sys, runpy; sys.path.insert(0, {str(src)!r}); "
                 "runpy.run_module('rastro.ci.github', run_name='__main__')")
    token = "ghs_prueba_" + uuid4().hex

    def run(expected_code, expected_outcome, *, policy="none", origin=REPO):
        calls.clear()
        event = {"number": 7, "pull_request": {
            "base": {"sha": base}, "head": {"sha": head, "repo": {"full_name": origin}},
        }}
        event_path = runner / "event.json"
        event_path.write_text(json.dumps(event), encoding="utf-8")
        summary, output = runner / "summary", runner / "output"
        report = runner / "rastro-migration-check.json"
        for path in (summary, output, report):
            path.unlink(missing_ok=True)
        env = {k: v for k, v in git_env.items() if not k.startswith("INPUT_")}
        env.update(GITHUB_EVENT_NAME="pull_request", GITHUB_EVENT_PATH=str(event_path),
                   GITHUB_WORKSPACE=str(repo), GITHUB_REPOSITORY=REPO, GITHUB_API_URL=api,
                   GITHUB_STEP_SUMMARY=str(summary), GITHUB_OUTPUT=str(output),
                   RUNNER_TEMP=str(runner), INPUT_GITHUB_TOKEN=token, INPUT_FAIL_ON=policy)
        process = subprocess.run([sys.executable, "-I", "-c", bootstrap], cwd=repo, env=env,
                                 capture_output=True, timeout=60)
        assert token.encode() not in process.stdout + process.stderr
        assert process.returncode == expected_code, process.stderr
        assert not (repo / "PLANTED").exists()
        for path in tmp_path.rglob("*"):
            if path.is_file():
                assert token.encode() not in path.read_bytes(), path.name
        assert json.loads(report.read_bytes())["summary"]["outcome"] == expected_outcome
        assert f"outcome={expected_outcome}" in output.read_text(encoding="utf-8").splitlines()
        assert MARKER in summary.read_text(encoding="utf-8")
        return process.stdout

    run(0, "warn")
    assert calls[-1][:2] == ("POST", COMMENTS)
    assert calls[-1][2].startswith(MARKER)
    run(0, "warn")
    assert calls[-1][:2] == ("PATCH", EXISTING)
    assert calls[-1][2].startswith(MARKER)
    assert len(comments) == 1
    run(3, "fail", policy="sensitive")
    run(0, "warn", origin="fork/clinica")
    assert not calls

    comments.clear()
    redirects.add(COMMENTS)
    assert b"::warning::No se pudo comentar en el PR (HTTP 302)." in run(0, "warn")
    assert calls[-1][:2] == ("POST", COMMENTS)
    redirects.clear()

    (repo / "rastro.yml").write_text(CONFIG, encoding="utf-8")
    head = commit("Declara la columna")
    run(0, "pass")
    assert calls[-1][:2] == ("POST", COMMENTS)
    assert "Clasificadas en este PR" in calls[-1][2]

    comments.clear()
    base = head
    (repo / "README.md").write_bytes(b"Clinica de prueba\n")
    head = commit("Solo README")
    run(0, "pass")
    assert [method for method, _, _ in calls] == ["GET", "GET"]

    base = head
    (repo / "migrations" / "002.sql").write_text(SQL, encoding="utf-16")
    head = commit("Migración en UTF-16")
    run(0, "pass")
    assert calls[-1][:2] == ("POST", COMMENTS)
    assert "**Sin pendientes en lo analizado · 1 archivo omitido**" in calls[-1][2]
