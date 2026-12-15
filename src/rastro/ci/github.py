from __future__ import annotations

import json
import os
import re
import stat
import subprocess
import sys
from collections.abc import Mapping
from datetime import UTC, datetime
from functools import partial
from http.client import HTTPException
from pathlib import Path, PureWindowsPath
from tempfile import TemporaryDirectory
from urllib.error import HTTPError
from urllib.parse import urlsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener

from rastro.config import ConfigError, LoadedConfig, config_keys, load_config
from rastro.migrations.annotations import render_annotations, sanitize_text
from rastro.migrations.check import build_check, exit_code
from rastro.migrations.files import PathError, collect_files, parse_files_from
from rastro.migrations.markdown import MARKER, coverage_counts, render_markdown, table_mark_columns
from rastro.migrations.models import Dialect, FailOn, MigrationCheck, Outcome
from rastro.migrations.records import CheckOptions
from rastro.migrations.sql_reader import read_sql

_SHA = re.compile(r"[0-9a-f]{40}(?:[0-9a-f]{24})?")
_BASE_WARNING = "::warning::El rastro.yml de la rama base no es válido; se usa una base vacía."
_FORK_NOTE = "PR desde un fork: sin comentario (GitHub da token de solo lectura)."
_HTTP_FAILURES = (OSError, HTTPException, ValueError)


class InputError(Exception):
    pass


def _event(env, repository):
    if env.get("GITHUB_EVENT_NAME") != "pull_request":
        raise InputError("Privacy CI solo corre en pull_request.")
    try:
        data = json.loads(Path(env["GITHUB_EVENT_PATH"]).read_bytes())
        pr = data["pull_request"]
        number = data["number"]
        base, head = pr["base"]["sha"], pr["head"]["sha"]
        if type(number) is not int or number <= 0:
            raise ValueError
        if not _SHA.fullmatch(base) or not _SHA.fullmatch(head):
            raise ValueError
        repo = pr["head"]["repo"]
        fork = repo is None or repo["full_name"].casefold() != repository.casefold()
    except (ValueError, TypeError, KeyError, AttributeError, RecursionError):
        raise InputError("El evento del PR no es válido.") from None
    return number, base, head, fork


def _options(env):
    try:
        policy = FailOn(env.get("INPUT_FAIL_ON", "none"))
    except ValueError:
        raise InputError("Input no válido: fail-on.") from None
    try:
        dialect = Dialect(env.get("INPUT_DIALECT", "postgres"))
    except ValueError:
        raise InputError("Input no válido: dialect.") from None
    comment = env.get("INPUT_COMMENT", "true")
    if comment not in ("true", "false"):
        raise InputError("Input no válido: comment.")
    include = tuple(line.strip() for line in env.get("INPUT_INCLUDE", "**/*.sql").splitlines()
                    if line.strip())
    options = CheckOptions(dialect, env.get("INPUT_DEFAULT_SCHEMA", "public"), policy, include)
    return options, comment == "true"


def _config_path(value):
    windows = PureWindowsPath(value)
    if (not windows.parts or windows.anchor or ".." in windows.parts
            or value.startswith("-") or "\0" in value):
        raise InputError("Input no válido: config.")
    return Path(value)


def _pr_config(root, relative):
    path = root
    for part in relative.parts:
        path = path / part
        try:
            info = path.lstat()
        except FileNotFoundError:
            return None
        if (stat.S_ISLNK(info.st_mode)
                or getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT):
            raise InputError("rastro.yml no puede ser un enlace simbólico.")
    if not stat.S_ISREG(info.st_mode):
        raise InputError("rastro.yml: no se pudo leer el archivo.")
    return load_config(path)


def _base_config(git, base, relative, temp) -> LoadedConfig | None:
    blob = f"{base}:{relative.as_posix()}"
    kind = git(["git", "cat-file", "-t", blob])
    if kind.returncode:
        return None
    if kind.stdout.strip() != b"blob":
        print(_BASE_WARNING)
        return None
    size = git(["git", "cat-file", "-s", blob])
    if size.returncode:
        return None
    if int(size.stdout) > 1_048_576:
        print(_BASE_WARNING)
        return None
    result = git(["git", "cat-file", "blob", blob])
    if result.returncode:
        raise OSError
    # load_config lee un archivo. Ciérralo antes de abrirlo de nuevo en Windows.
    with TemporaryDirectory(dir=temp) as folder:
        path = Path(folder) / "rastro.yml"
        path.write_bytes(result.stdout)
        try:
            return load_config(path)
        except ConfigError:
            print(_BASE_WARNING)
            return None


def _api_url(value):
    try:
        url = urlsplit(value)
        valid_scheme = url.scheme == "https" or (
            url.scheme == "http" and url.hostname in ("localhost", "127.0.0.1")
        )
        if (not valid_scheme or not url.hostname or url.username is not None or url.query
                or url.fragment or "\\" in value or re.search(r"[\x00-\x20\x7f]", value)):
            raise ValueError
        # La propiedad también valida el rango y el formato del puerto.
        _ = url.port
    except ValueError:
        raise InputError("GITHUB_API_URL no es válida.") from None
    return value.rstrip("/")


class _NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def _comment(opener, api_url, repository, number, token, markdown, create):
    def request(method, suffix):
        headers = {
            "Authorization": f"Bearer {token}",
            "Accept": "application/vnd.github+json",
            "X-GitHub-Api-Version": "2022-11-28",
            "User-Agent": "rastro-privacy-ci",
        }
        data = None
        if method != "GET":
            headers["Content-Type"] = "application/json"
            data = json.dumps({"body": markdown}).encode("utf-8")
        req = Request(api_url + suffix, method=method, data=data, headers=headers)
        try:
            response = opener.open(req, timeout=10)
        except HTTPError as error:
            if error.fp is not None:
                error.fp.close()
            raise
        with response:
            if method == "GET":
                return json.load(response)

    try:
        try:
            user = request("GET", "/user")
            login = user.get("login") if isinstance(user, dict) else None
        except _HTTP_FAILURES:
            login = None
        author = login or "github-actions[bot]"
        issues = f"/repos/{repository}/issues"
        comments = f"{issues}/{number}/comments"
        # GitHub devuelve los comentarios en orden de creación, del más antiguo al más reciente.
        for page in range(1, 11):
            items = request("GET", f"{comments}?per_page=100&page={page}")
            if not isinstance(items, list):
                raise ValueError
            for item in items:
                if not isinstance(item, dict):
                    continue
                user, body = item.get("user"), item.get("body")
                if (isinstance(user, dict) and isinstance(user.get("login"), str)
                        and user["login"] == author and isinstance(body, str)
                        and body.startswith(MARKER) and type(item.get("id")) is int
                        and item["id"] > 0):
                    request("PATCH", f"{issues}/comments/{item['id']}")
                    return
            if len(items) < 100:
                break
        if create:
            request("POST", comments)
    except HTTPError as error:
        print(f"::warning::No se pudo comentar en el PR (HTTP {error.code}).")
    except (*_HTTP_FAILURES, KeyError, TypeError, AttributeError, RecursionError):
        print("::warning::No se pudo comentar en el PR (sin respuesta).")


def _write_outputs(env, check: MigrationCheck, markdown, fork):
    path = Path(env["RUNNER_TEMP"]) / "rastro-migration-check.json"
    path.write_text(check.to_json() + "\n", encoding="utf-8")
    with Path(env["GITHUB_STEP_SUMMARY"]).open("a", encoding="utf-8") as stream:
        stream.write(markdown + "\n")
        if fork:
            stream.write("\n" + _FORK_NOTE + "\n")
    if env.get("GITHUB_OUTPUT"):
        with Path(env["GITHUB_OUTPUT"]).open("a", encoding="utf-8") as stream:
            stream.write(f"outcome={check.summary.outcome.value}\n")
            stream.write(f"unclassified={check.summary.unclassified}\njson-path={path}\n")
    for annotation in render_annotations(check):
        print(annotation)


def _run(env, opener, run_git):
    started = datetime.now(UTC)
    repository = env.get("GITHUB_REPOSITORY", "")
    number, base, head, fork = _event(env, repository)
    options, comment = _options(env)
    api_url = _api_url(env.get("GITHUB_API_URL", "https://api.github.com"))
    relative = _config_path(env.get("INPUT_CONFIG", "rastro.yml"))
    root = Path(env.get("GITHUB_WORKSPACE", "."))
    git_env = {k: v for k, v in os.environ.items()
               if k.upper() not in ("INPUT_GITHUB_TOKEN", "GITHUB_TOKEN", "GH_TOKEN")}
    git = partial(run_git, cwd=root, env=git_env, capture_output=True, check=False)
    if git(["git", "cat-file", "-e", base + "^{commit}"]).returncode:
        raise InputError("Haz checkout con fetch-depth: 0.")
    diff = git([
        "git", "-c", "core.quotepath=off", "diff", "-z", "--name-only", "--no-ext-diff",
        "--no-textconv", "--diff-filter=AMR", f"{base}...{head}", "--",
    ])
    if diff.returncode:
        raise OSError
    config = _pr_config(root, relative)
    base_config = _base_config(git, base, relative, env["RUNNER_TEMP"])
    files = collect_files(parse_files_from(diff.stdout), root=root, include=options.include)
    read = partial(read_sql, dialect=options.dialect, default_schema=options.default_schema)
    check = build_check(files, read=read, options=options, config=config, base_config=base_config,
                        compare_with_base=True, started_at=started)
    column_marks = config_keys(config).column_marks if config is not None else None
    markdown = render_markdown(check, column_marks=column_marks)
    _write_outputs(env, check, markdown, fork)
    if comment and not fork:
        create = (
            check.summary.outcome != Outcome.PASS
            or any(column.classified_in_this_pr for column in check.columns)
            or any(coverage_counts(check))
            or bool(table_mark_columns(check, column_marks))
        )
        _comment(opener or build_opener(_NoRedirect()), api_url, repository, number,
                 env.get("INPUT_GITHUB_TOKEN", ""), markdown, create)
    return exit_code(check.summary.outcome)


def main(environ: Mapping[str, str] | None = None, *, opener=None, run_git=None) -> int:
    try:
        return _run(os.environ if environ is None else environ, opener, run_git or subprocess.run)
    except (InputError, ConfigError, PathError) as error:
        print(sanitize_text(str(error)), file=sys.stderr)
        return 2
    except (OSError, KeyError):
        print(sanitize_text("No se pudo completar la operación de E/S."), file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
