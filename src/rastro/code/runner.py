from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import signal
import subprocess
import sys
import tempfile
import time
from collections.abc import Callable, Iterator, Mapping, Sequence
from contextlib import suppress
from dataclasses import dataclass
from pathlib import Path, PureWindowsPath
from typing import Any, Literal, cast

from rastro import DIST_NAME
from rastro.code.models import CodeFindingKind, FilesWithErrors, Language, Sink

MIN_SEMGREP_VERSION = (1, 188, 0)
RULES_DIR: Path = Path(__file__).with_name("rules")
MESSAGE_CAP = 2048
WIN_TMP_SAFE_LEN = 76
GLOBAL_TIMEOUT_S = 300
VERSION_TIMEOUT_S = 30.0

ArgForm = Literal["arg", "key_arg"]
ArgExtractor = Callable[[str, ArgForm, Language], object | None]

_MatchKey = tuple[str, str, int, int]
_LANGUAGES = {
    ".py": Language.PYTHON,
    ".js": Language.JAVASCRIPT,
    ".jsx": Language.JAVASCRIPT,
    ".mjs": Language.JAVASCRIPT,
    ".cjs": Language.JAVASCRIPT,
    ".ts": Language.TYPESCRIPT,
    ".tsx": Language.TYPESCRIPT,
}
_PARSE_ERRORS = (
    "PartialParsing", "ParseError", "LexicalError", "SyntaxError",
    "Syntax error", "Lexical error", "Other syntax error",
)


class SemgrepNotFound(Exception):
    def __init__(self) -> None:
        super().__init__(
            f'Para escanear código instala {DIST_NAME}[code]: pip install "{DIST_NAME}[code]".'
        )


class SemgrepTooOld(Exception):
    def __init__(self, version: str) -> None:
        self.version = version
        minimum = ".".join(map(str, MIN_SEMGREP_VERSION))
        super().__init__(
            f"Semgrep {version} es demasiado antiguo. Se requiere {minimum} o superior."
        )


class SemgrepFailed(Exception):
    def __init__(self, returncode: int) -> None:
        self.returncode = returncode
        super().__init__(f"Semgrep no pudo completar el análisis (código {returncode}).")


class SemgrepTimeout(Exception):
    def __init__(self) -> None:
        super().__init__("Semgrep excedió el tiempo máximo de análisis.")


class SemgrepTempPathTooLong(Exception):
    def __init__(self) -> None:
        super().__init__(
            "Semgrep no pudo arrancar: la ruta de la carpeta temporal (TMP/TEMP) "
            "es demasiado larga. "
            r"Define TMP y TEMP con una ruta corta (por ejemplo C:\Temp) y vuelve a intentarlo."
        )


@dataclass(frozen=True)
class RawMatch:
    rule_id: str
    kind: CodeFindingKind
    sink: Sink
    language: Language
    path: str
    line_start: int
    line_end: int
    call_start: int
    call_end: int
    arg: object
    ignored: bool


@dataclass
class SemgrepOutput:
    files_scanned: int
    errors: FilesWithErrors
    matches: list[RawMatch]
    files_too_large: int


def find_semgrep() -> Path | None:
    executable = "Scripts/semgrep.exe" if sys.platform == "win32" else "bin/semgrep"
    candidate = Path(sys.prefix) / executable
    if candidate.is_file():
        return candidate.absolute()
    fallback = shutil.which("semgrep")
    return Path(fallback).absolute() if fallback else None


def build_args(
    binary: Path, rules_dir: Path, target: Path, excludes: Sequence[str], *, disable_nosem: bool,
) -> list[str]:
    args = [
        str(binary), "scan", "--config", str(rules_dir.resolve()), "--json", "--metrics=off",
        "--disable-version-check", "--verbose", "--no-rewrite-rule-ids", "--timeout", "30",
        "--max-target-bytes", "1MB",
    ]
    if disable_nosem:
        args.append("--disable-nosem")
    for pattern in excludes:
        args.extend(("--exclude", pattern))
    args.append(str(target))
    return args


def build_env(base: Mapping[str, str], private_dir: Path) -> dict[str, str]:
    env = {key: value for key, value in base.items() if not key.upper().startswith("SEMGREP_")}
    env.update(
        SEMGREP_SEND_METRICS="off",
        SEMGREP_ENABLE_VERSION_CHECK="0",
        SEMGREP_SETTINGS_FILE=str(private_dir / "settings.yml"),
        SEMGREP_LOG_FILE=str(private_dir / "semgrep.log"),
    )
    return env


def rules_sha256(rules_dir: Path) -> str:
    digest = hashlib.sha256()
    for rule in sorted(rules_dir.glob("*.yml"), key=lambda path: path.name):
        if rule.is_file():
            digest.update(rule.name.encode("utf-8") + b"\0")
            digest.update(rule.read_bytes())
    return digest.hexdigest()


def _kill_process_tree(proc: subprocess.Popen) -> None:
    if sys.platform == "win32":
        system_dir = Path(os.environ.get("SystemRoot", r"C:\Windows")) / "System32"
        with suppress(OSError):
            taskkill = subprocess.Popen(
                [str(system_dir / "taskkill.exe"), "/PID", str(proc.pid), "/T", "/F"],
                stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                shell=False,
            )
            try:
                taskkill.wait(timeout=5)
            except subprocess.TimeoutExpired:
                taskkill.kill()
    else:
        with suppress(ProcessLookupError):
            os.killpg(proc.pid, signal.SIGKILL)
    with suppress(OSError):
        proc.kill()
    with suppress(OSError, subprocess.TimeoutExpired):
        proc.wait(timeout=5)


def _invoke(
    args: list[str], cwd: Path, env: dict[str, str], timeout: float,
) -> tuple[int, bytes]:
    if timeout <= 0:
        raise SemgrepTimeout() from None
    group = (
        {"creationflags": subprocess.CREATE_NEW_PROCESS_GROUP} if sys.platform == "win32"
        else {"start_new_session": True}
    )
    try:
        with tempfile.TemporaryFile(dir=cwd) as stdout:
            proc = subprocess.Popen(
                args, cwd=cwd, env=env, stdout=stdout, stderr=subprocess.DEVNULL,
                stdin=subprocess.DEVNULL, shell=False, **group,
            )
            try:
                returncode = proc.wait(timeout=timeout)
            except subprocess.TimeoutExpired:
                _kill_process_tree(proc)
            else:
                stdout.seek(0)
                return returncode, stdout.read()
    except FileNotFoundError:
        error = SemgrepNotFound()
    except OSError:
        error = SemgrepFailed(1)
    else:
        error = SemgrepTimeout()
    raise error from None


def semgrep_version(binary: Path) -> str:
    with tempfile.TemporaryDirectory() as directory:
        cwd = Path(directory)
        env = build_env(os.environ, cwd)
        code, stdout = _invoke([str(binary.absolute()), "--version"], cwd, env, VERSION_TIMEOUT_S)
    version = stdout.strip()
    if code or not re.fullmatch(rb"[0-9]+\.[0-9]+\.[0-9]+", version):
        raise SemgrepFailed(code) from None
    try:
        parts = tuple(map(int, version.split(b".")))
    except ValueError:
        parts = ()
    if not parts:
        raise SemgrepFailed(code) from None
    text = version.decode("ascii")
    if parts < MIN_SEMGREP_VERSION:
        raise SemgrepTooOld(text) from None
    return text


def _relative_path(root: Path, path: str) -> str | None:
    try:
        root = root.resolve()
        candidate = Path(path.replace("\\", "/"))
        if candidate.is_absolute():
            candidate = candidate.relative_to(root)
        elif candidate.anchor or PureWindowsPath(path).drive:
            return None

        current = root
        # Revisa los enlaces antes de que resolve() pueda ocultarlos.
        for part in candidate.parts:
            if part == "..":
                if current == root:
                    return None
                current = current.parent
            else:
                current /= part
                if current.is_symlink():
                    return None
        return current.resolve().relative_to(root).as_posix()
    except (OSError, RuntimeError, ValueError):
        return None


def count_too_large(data: dict[str, Any], root: Path) -> int:
    paths = data.get("paths") if isinstance(data, dict) else None
    skipped = paths.get("skipped") if isinstance(paths, dict) else None
    if not isinstance(skipped, list):
        return 0

    relative_paths = set()
    for entry in skipped:
        if not isinstance(entry, dict) or entry.get("reason") != "exceeded_size_limit":
            continue
        path = entry.get("path")
        if not isinstance(path, str) or Path(path).suffix.lower() not in _LANGUAGES:
            continue
        relative_path = _relative_path(root, path)
        if relative_path is not None:
            relative_paths.add(relative_path)
    return len(relative_paths)


def _decode_output(raw: bytes) -> dict[str, Any] | None:
    try:
        data = json.loads(raw)
    except (ValueError, RecursionError):
        return None
    return data if isinstance(data, dict) else None


def _load_output(raw: bytes) -> dict[str, Any]:
    data = _decode_output(raw)
    if data is None:
        raise ValueError("salida de Semgrep inválida") from None
    return data


def _keyed_results(
    data: dict[str, Any], root: Path,
) -> Iterator[tuple[_MatchKey, dict[str, Any], dict[str, Any], dict[str, Any]]]:
    results = data.get("results")
    if not isinstance(results, list):
        return
    for hit in results:
        if not isinstance(hit, dict):
            continue
        rule_id, path = hit.get("check_id"), hit.get("path")
        start, end = hit.get("start"), hit.get("end")
        if not isinstance(rule_id, str) or not isinstance(path, str):
            continue
        if not isinstance(start, dict) or not isinstance(end, dict):
            continue
        call_start, call_end = start.get("offset"), end.get("offset")
        if type(call_start) is not int or type(call_end) is not int:
            continue
        relative_path = _relative_path(root, path)
        if relative_path is not None:
            yield (rule_id, relative_path, call_start, call_end), hit, start, end


def match_keys(raw: bytes, root: Path) -> frozenset[tuple[str, str, int, int]]:
    return frozenset(key for key, _, _, _ in _keyed_results(_load_output(raw), root))


def _count_errors(errors: object) -> FilesWithErrors:
    parse: set[str | int] = set()
    timeout: set[str | int] = set()
    other: set[str | int] = set()
    if isinstance(errors, list):
        for index, error in enumerate(errors):
            if not isinstance(error, dict):
                continue
            kind = error.get("type")
            if isinstance(kind, list):
                kind = kind[0] if kind else None
            path = error.get("path")
            key = path if isinstance(path, str) and path else index
            if kind in _PARSE_ERRORS:
                parse.add(key)
            elif kind == "Timeout":
                timeout.add(key)
            else:
                other.add(key)
    return FilesWithErrors(parse=len(parse), timeout=len(timeout), other=len(other))


def _extract_arg(
    extra: dict[str, Any], form: ArgForm, language: Language, extract: ArgExtractor,
) -> object | None:
    message = extra.get("message")
    if not isinstance(message, str):
        return None
    try:
        return extract(message[:MESSAGE_CAP], form, language)
    except Exception:
        # El extractor puede incluir el argumento en su excepción.
        pass
    del message
    raise ValueError("No se pudo extraer el argumento de Semgrep.") from None


def parse_output(
    raw: bytes, root: Path, *, extract: ArgExtractor, ignored_keys: frozenset | None = None,
) -> SemgrepOutput:
    data = _load_output(raw)
    matches = []
    for key, hit, start, end in _keyed_results(data, root):
        rule_id, path, call_start, call_end = key
        language = _LANGUAGES.get(Path(path).suffix.lower())
        line_start, line_end = start.get("line"), end.get("line")
        if language is None or type(line_start) is not int or type(line_end) is not int:
            continue
        extra = hit.get("extra")
        metadata = extra.get("metadata") if isinstance(extra, dict) else None
        if not isinstance(metadata, dict):
            continue
        form = metadata.get("rastro_message")
        if form not in ("arg", "key_arg"):
            continue
        try:
            kind = CodeFindingKind(metadata.get("rastro_category"))
            sink = Sink(metadata.get("sink"))
        except ValueError:
            continue
        arg = _extract_arg(extra, cast(ArgForm, form), language, extract)
        if arg is not None:
            matches.append(RawMatch(
                rule_id=rule_id, kind=kind, sink=sink, language=language, path=path,
                line_start=line_start, line_end=line_end, call_start=call_start, call_end=call_end,
                arg=arg, ignored=ignored_keys is not None and key not in ignored_keys,
            ))

    paths = data.get("paths")
    scanned = paths.get("scanned") if isinstance(paths, dict) else None
    return SemgrepOutput(
        files_scanned=len(scanned) if isinstance(scanned, list) else 0,
        errors=_count_errors(data.get("errors")),
        matches=matches,
        files_too_large=count_too_large(data, root),
    )


def _scan(args: list[str], cwd: Path, env: dict[str, str], deadline: float) -> bytes:
    code, stdout = _invoke(args, cwd, env, deadline - time.monotonic())
    if code == 0:
        return stdout
    if code == 2 and sys.platform == "win32" and _decode_output(stdout) is None:
        tmp = env["TMP"] if "TMP" in env else tempfile.gettempdir()
        if len(tmp) > WIN_TMP_SAFE_LEN:
            raise SemgrepTempPathTooLong() from None
    raise SemgrepFailed(code) from None


def run_semgrep(
    root: Path, target: Path, *, excludes: Sequence[str], extract: ArgExtractor,
) -> SemgrepOutput:
    binary = find_semgrep()
    if binary is None:
        raise SemgrepNotFound() from None
    root = root.resolve()
    target = target.resolve()
    deadline = time.monotonic() + GLOBAL_TIMEOUT_S
    with tempfile.TemporaryDirectory() as directory:
        cwd = Path(directory)
        env = build_env(os.environ, cwd)
        args_a = build_args(binary, RULES_DIR, target, excludes, disable_nosem=False)
        keys_a = match_keys(_scan(args_a, cwd, env, deadline), root)
        args_b = build_args(binary, RULES_DIR, target, excludes, disable_nosem=True)
        stdout = _scan(args_b, cwd, env, deadline)
        return parse_output(stdout, root, extract=extract, ignored_keys=keys_a)
