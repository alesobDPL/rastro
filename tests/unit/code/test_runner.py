import hashlib
import json
import os
import subprocess
import sys
import traceback
from dataclasses import fields
from pathlib import Path
from unittest.mock import Mock

import pytest

from rastro.code import runner
from rastro.code.models import CodeFindingKind, FilesWithErrors, Language, Sink

CANARY = "CANARIO-7f3a"


def make_hit(path, message, offset=10, *, javascript=False):
    return {
        "check_id": "rastro.js.console" if javascript else "rastro.python.logging",
        "path": str(path),
        "start": {"line": 2, "offset": offset},
        "end": {"line": 3, "offset": offset + 8},
        "extra": {
            "message": message,
            "metadata": {
                "rastro_category": "pii_in_logs",
                "sink": "console" if javascript else "logging",
                "rastro_message": "arg" if javascript else "key_arg",
            },
            "lines": f"logger.info('{CANARY}')",
            "fingerprint": CANARY,
            "fix": CANARY,
            "metavars": {"$ARG": {"abstract_content": CANARY}},
        },
    }


def make_error(kind, path=None):
    error = {"type": kind, "message": CANARY, "spans": [CANARY]}
    if path is not None:
        error["path"] = path
    return error


def make_output(*hits, errors=(), scanned=(), skipped=()):
    return json.dumps({
        "results": hits, "errors": errors, "paths": {"scanned": scanned, "skipped": skipped},
    }).encode()


@pytest.fixture
def sample_output():
    return make_output(
        make_hit("app/a.py", "$K|cliente.email", 10),
        make_hit("app/a.py", "rut|r", 20),
        make_hit("app/b.js", "user.email", 30, javascript=True),
        make_hit("app/a.py", "vacio", 40),
        errors=[
            make_error(["PartialParsing", [CANARY]], "app/broken.py"),
            make_error(["Timeout"], "app/slow.py"),
            make_error("Otro"),
        ],
        scanned=["app/a.py", "app/b.js", "app/broken.py", "app/slow.py", "app/c.py"],
    )


def assert_private_exception(exc):
    assert CANARY not in str(exc)
    assert CANARY not in repr(exc)
    assert CANARY not in "".join(traceback.format_exception(exc))
    assert exc.__cause__ is None
    assert exc.__suppress_context__
    assert exc.__context__ is None


@pytest.mark.parametrize("disable_nosem", [False, True])
def test_build_args(tmp_path, monkeypatch, disable_nosem):
    monkeypatch.chdir(tmp_path)
    rules_dir = Path("rules")
    rules_dir.mkdir()
    target = tmp_path / "repo"
    binary = tmp_path / "semgrep"
    expected = [
        str(binary), "scan", "--config", str(rules_dir.resolve()), "--json", "--metrics=off",
        "--disable-version-check", "--verbose", "--no-rewrite-rule-ids", "--timeout", "30",
        "--max-target-bytes", "1MB",
    ]
    if disable_nosem:
        expected.append("--disable-nosem")
    expected.extend(["--exclude", "vendor/**", "--exclude", "dist/**", str(target)])

    assert runner.build_args(
        binary, rules_dir, target, ["vendor/**", "dist/**"], disable_nosem=disable_nosem,
    ) == expected
    assert "auto" not in expected


def test_build_env(tmp_path):
    inherited = {"PATH": "ruta", "TMP": "t" * 120, "TEMP": "e" * 120, "TMPDIR": "directorio"}
    base = inherited | {
        "SEMGREP_APP_TOKEN": "tok",
        "SEMGREP_RULES": "p/x",
        "SEMGREP_REPO_URL": "u",
        "SEMGREP_FOO": "x",
        "semgrep_hidden": "x",
        "SEMGREP_SETTINGS_FILE": "ajustes",
        "SEMGREP_LOG_FILE": "log",
    }
    before = base.copy()

    env = runner.build_env(base, tmp_path)

    assert base == before
    assert env.pop("SEMGREP_SEND_METRICS") == "off"
    assert env.pop("SEMGREP_ENABLE_VERSION_CHECK") == "0"
    for key in ("SEMGREP_SETTINGS_FILE", "SEMGREP_LOG_FILE"):
        assert Path(env.pop(key)).parent == tmp_path
    assert env == inherited


def test_rules_sha256(tmp_path):
    (tmp_path / "z.yml").write_bytes(b"last\r\n")
    (tmp_path / "a.yml").write_bytes(b"first\n")
    (tmp_path / "ignored.yaml").write_bytes(b"ignore")
    (tmp_path / "subdir.yml").mkdir()
    expected = hashlib.sha256(b"a.yml\0first\nz.yml\0last\r\n").hexdigest()
    assert runner.rules_sha256(tmp_path) == expected


def test_count_too_large_counts_distinct_supported_paths_under_root(tmp_path):
    root = tmp_path / "proyecto"
    (root / "excl").mkdir(parents=True)
    for name in ("a.js", "b.TS", "c.txt", "d.py", "excl/large.py", "sin_extension"):
        (root / name).touch()
    outside = tmp_path / "outside.js"
    outside.touch()
    reason = "exceeded_size_limit"
    skipped = [
        {"path": "a.js", "reason": reason},
        {"path": "b.TS", "reason": reason},
        {"path": "c.txt", "reason": reason},
        {"path": "d.py", "reason": "semgrepignore_patterns_match"},
        {"path": "excl/large.py", "reason": "cli_exclude_flags_match"},
        {"path": "sin_extension", "reason": reason},
        {"path": "a.js", "reason": reason},
        {"path": str(root / "a.js"), "reason": reason},
        {"path": str(outside), "reason": reason},
        "no es un objeto",
        {"path": 42, "reason": reason},
    ]

    assert runner.count_too_large({"paths": {"skipped": skipped}}, root) == 2


@pytest.mark.parametrize("data", [
    {},
    {"paths": {"scanned": []}},
    {"paths": {"skipped": "x"}},
    {"paths": []},
])
def test_count_too_large_handles_missing_or_invalid_paths(data, tmp_path):
    assert runner.count_too_large(data, tmp_path) == 0


def test_parse_output_counts_too_large(tmp_path):
    raw = make_output(skipped=[
        {"path": name, "reason": "exceeded_size_limit"} for name in ("a.js", "b.ts")
    ])

    assert runner.parse_output(raw, tmp_path, extract=Mock()).files_too_large == 2


def test_parse_output(sample_output, tmp_path, capsys, caplog):
    token = object()

    def extract_nonempty(message, form, language):
        return None if message == "vacio" else token

    extract = Mock(side_effect=extract_nonempty)

    output = runner.parse_output(sample_output, tmp_path, extract=extract)

    assert output == runner.SemgrepOutput(
        files_scanned=5,
        errors=FilesWithErrors(parse=1, timeout=1, other=1),
        matches=[
            runner.RawMatch(
                rule_id=rule, kind=CodeFindingKind.PII_IN_LOGS, sink=sink, language=language,
                path=path, line_start=2, line_end=3, call_start=offset, call_end=offset + 8,
                arg=token, ignored=False,
            )
            for rule, sink, language, path, offset in [
                ("rastro.python.logging", Sink.LOGGING, Language.PYTHON, "app/a.py", 10),
                ("rastro.python.logging", Sink.LOGGING, Language.PYTHON, "app/a.py", 20),
                ("rastro.js.console", Sink.CONSOLE, Language.JAVASCRIPT, "app/b.js", 30),
            ]
        ],
        files_too_large=0,
    )
    expected_calls = [
        ("$K|cliente.email", "key_arg", Language.PYTHON),
        ("rut|r", "key_arg", Language.PYTHON),
        ("user.email", "arg", Language.JAVASCRIPT),
        ("vacio", "key_arg", Language.PYTHON),
    ]
    assert [call.args for call in extract.call_args_list] == expected_calls
    captured = capsys.readouterr()
    for secret in (CANARY, "cliente.email", *(args[0] for args in expected_calls)):
        assert secret not in repr(output)
        assert secret not in captured.out + captured.err + caplog.text
        assert all(
            getattr(hit, field.name) != secret for hit in output.matches for field in fields(hit)
        )


def test_message_cap(tmp_path):
    message = "ñ" * 10_000
    extract = Mock(return_value=object())
    runner.parse_output(make_output(make_hit("a.py", message)), tmp_path, extract=extract)
    assert runner.MESSAGE_CAP == 2048
    extract.assert_called_once_with("ñ" * 2048, "key_arg", Language.PYTHON)


def test_match_keys_and_ignored(sample_output, tmp_path):
    extract = Mock(side_effect=[object(), object(), object(), None])
    keys = runner.match_keys(sample_output, tmp_path)
    extract.assert_not_called()
    assert keys == frozenset({
        ("rastro.python.logging", "app/a.py", 10, 18),
        ("rastro.python.logging", "app/a.py", 20, 28),
        ("rastro.js.console", "app/b.js", 30, 38),
        ("rastro.python.logging", "app/a.py", 40, 48),
    })
    output = runner.parse_output(
        sample_output, tmp_path, extract=extract,
        ignored_keys=frozenset({("rastro.python.logging", "app/a.py", 10, 18)}),
    )
    assert [hit.ignored for hit in output.matches] == [False, True, True]


@pytest.mark.parametrize(
    "parse_type", [
        "PartialParsing", "ParseError", "LexicalError", "SyntaxError",
        "Syntax error", "Lexical error", "Other syntax error",
    ],
)
def test_error_counts_by_distinct_path_and_type(tmp_path, parse_type):
    raw = make_output(errors=[
        make_error(parse_type, "broken.py"),
        make_error([parse_type, [CANARY]], "broken.py"),
        make_error(["Timeout"], "slow.py"),
        make_error("Timeout", "slow.py"),
        make_error("Otro"),
        make_error("Otro"),
    ])
    output = runner.parse_output(raw, tmp_path, extract=Mock())
    assert output.errors == FilesWithErrors(parse=1, timeout=1, other=2)


@pytest.mark.parametrize("extension, language", [
    ("py", Language.PYTHON), ("js", Language.JAVASCRIPT), ("jsx", Language.JAVASCRIPT),
    ("mjs", Language.JAVASCRIPT), ("cjs", Language.JAVASCRIPT),
    ("ts", Language.TYPESCRIPT), ("tsx", Language.TYPESCRIPT),
])
def test_language_inferred_from_path(tmp_path, extension, language):
    extract = Mock(return_value=object())
    raw = make_output(make_hit(f"a.{extension}", CANARY))
    output = runner.parse_output(raw, tmp_path, extract=extract)
    assert output.matches[0].language is language
    extract.assert_called_once_with(CANARY, "key_arg", language)


def test_discards_invalid_results_before_extraction(tmp_path):
    bad_metadata = []
    for key, value in [
        ("rastro_category", "invalid"), ("sink", "invalid"),
        ("rastro_message", "invalid"), ("rastro_message", None),
    ]:
        hit = make_hit("a.py", CANARY)
        if value is None:
            del hit["extra"]["metadata"][key]
        else:
            hit["extra"]["metadata"][key] = value
        bad_metadata.append(hit)
    valid = make_hit(str(tmp_path / "app" / "a.py").replace("/", "\\"), "safe")
    extract = Mock(return_value=object())
    output = runner.parse_output(make_output(
        *bad_metadata, make_hit(r"..\fuera.py", CANARY),
        make_hit(tmp_path.parent / "fuera.py", CANARY), make_hit("a.txt", CANARY), valid,
    ), tmp_path, extract=extract)
    assert [hit.path for hit in output.matches] == ["app/a.py"]
    extract.assert_called_once_with("safe", "key_arg", Language.PYTHON)


@pytest.mark.parametrize("raw", [f"{{{CANARY}".encode(), b"\xff", b"null"])
def test_invalid_json_is_private(tmp_path, capsys, caplog, raw):
    def parse_matches(raw, root):
        return runner.parse_output(raw, root, extract=Mock())

    for parse in (runner.match_keys, parse_matches):
        with pytest.raises(ValueError, match="^salida de Semgrep inválida$") as caught:
            parse(raw, tmp_path)
        assert_private_exception(caught.value)
    captured = capsys.readouterr()
    assert CANARY not in captured.out + captured.err + caplog.text


def test_extractor_error_is_private(tmp_path, capsys, caplog):
    def extract(message, form, language):
        raise ValueError(message)

    with pytest.raises(ValueError) as caught:
        runner.parse_output(make_output(make_hit("a.py", CANARY)), tmp_path, extract=extract)
    assert_private_exception(caught.value)
    captured = capsys.readouterr()
    assert CANARY not in captured.out + captured.err + caplog.text


def test_relative_path_rejects_parent(tmp_path):
    assert runner._relative_path(tmp_path, "../fuera.py") is None


def test_relative_path_rejects_symlinks(tmp_path):
    real_dir = tmp_path / "real"
    real_dir.mkdir()
    real_file = real_dir / "app.py"
    real_file.touch()
    try:
        (tmp_path / "link.py").symlink_to(real_file)
        (tmp_path / "linked_dir").symlink_to(real_dir, target_is_directory=True)
    except OSError as exc:
        if sys.platform == "win32" and exc.winerror in {5, 1314}:
            pytest.skip("Windows no permite crear enlaces simbólicos en este entorno")
        raise
    for path in ("link.py", "linked_dir/app.py", "linked_dir/../app.py"):
        assert runner._relative_path(tmp_path, path) is None
        assert not runner.match_keys(make_output(make_hit(path, CANARY)), tmp_path)


@pytest.fixture
def binary(tmp_path, monkeypatch):
    executable = tmp_path / "semgrep"
    monkeypatch.setattr(runner, "find_semgrep", lambda: executable)
    return executable


def test_run_semgrep_two_isolated_runs(tmp_path, monkeypatch, binary):
    monkeypatch.chdir(tmp_path)
    root = tmp_path / "repo"
    root.mkdir()
    target = root / "a.py"
    monkeypatch.setenv("SEMGREP_APP_TOKEN", "tok")
    monkeypatch.setattr(runner, "semgrep_version", Mock(side_effect=AssertionError))
    start = 100
    clock = [start]
    monkeypatch.setattr(runner.time, "monotonic", lambda: clock[0])
    hit_a = make_hit(target, "first")
    hit_b = make_hit(target, "second", 20)
    skipped = [{"path": "big.py", "reason": "exceeded_size_limit"}]
    calls = []

    def run(args, **kwargs):
        private_dir = Path(kwargs["cwd"])
        assert private_dir.is_dir() and private_dir != root
        assert kwargs == {
            "cwd": kwargs["cwd"], "env": runner.build_env(os.environ, private_dir),
            "capture_output": True, "timeout": runner.GLOBAL_TIMEOUT_S - (clock[0] - start),
            "shell": False, "check": False,
        }
        assert args == runner.build_args(
            binary, runner.RULES_DIR, target, ["vendor/**"], disable_nosem=bool(calls),
        )
        calls.append(private_dir)
        if len(calls) == 1:
            clock[0] += 45
            raw = make_output(hit_a)
        else:
            raw = make_output(
                hit_a, hit_b, scanned=[str(target)], errors=[make_error("Timeout")],
                skipped=skipped,
            )
        return subprocess.CompletedProcess(args, 0, raw, CANARY.encode())

    monkeypatch.setattr(runner.subprocess, "run", run)
    extract = Mock(return_value=object())
    output = runner.run_semgrep(
        Path("repo"), Path("repo/a.py"), excludes=["vendor/**"], extract=extract,
    )

    assert len(calls) == 2 and calls[0] == calls[1]
    assert not calls[0].exists()
    assert [hit.ignored for hit in output.matches] == [False, True]
    assert extract.call_count == 2
    assert output.files_scanned == 1
    assert output.files_too_large == 1
    assert output.errors == FilesWithErrors(parse=0, timeout=1, other=0)


@pytest.mark.parametrize("platform, tmp_length, code, raw, error_name", [
    ("linux", 100, 2, b"", "SemgrepFailed"),
    ("win32", 77, 2, b"", "SemgrepTempPathTooLong"),
    ("win32", 40, 2, b"", "SemgrepFailed"),
    ("win32", 76, 2, b"", "SemgrepFailed"),
    ("win32", None, 2, b"", "SemgrepTempPathTooLong"),
    ("win32", 100, 1, b"", "SemgrepFailed"),
    ("win32", 100, 2, make_output(), "SemgrepFailed"),
    ("linux", 40, 0, CANARY.encode(), "ValueError"),
])
def test_run_semgrep_exit_codes(
    tmp_path, monkeypatch, binary, capsys, caplog, platform, tmp_length, code, raw, error_name,
):
    cwd = []
    if tmp_length is None:
        monkeypatch.delenv("TMP", raising=False)
        monkeypatch.setattr(runner.tempfile, "gettempdir", lambda: "t" * 100)
        temporary_directory = runner.tempfile.TemporaryDirectory
        monkeypatch.setattr(
            runner.tempfile, "TemporaryDirectory", lambda: temporary_directory(dir=tmp_path),
        )
    else:
        monkeypatch.setenv("TMP", "t" * tmp_length)
    monkeypatch.setattr(runner.sys, "platform", platform)

    def run(args, **kwargs):
        cwd.append(Path(kwargs["cwd"]))
        (cwd[-1] / "private.log").write_text(CANARY)
        return subprocess.CompletedProcess(args, code, raw, CANARY.encode())

    monkeypatch.setattr(runner.subprocess, "run", run)
    error = ValueError if error_name == "ValueError" else getattr(runner, error_name)
    with pytest.raises(error) as caught:
        runner.run_semgrep(tmp_path, tmp_path, excludes=[], extract=Mock())
    assert_private_exception(caught.value)
    if error is runner.SemgrepFailed:
        assert str(caught.value) == f"Semgrep no pudo completar el análisis (código {code})."
    assert len(cwd) == 1
    assert all(not path.exists() for path in cwd)
    captured = capsys.readouterr()
    assert CANARY not in captured.out + captured.err + caplog.text


@pytest.mark.parametrize("code", [1, 2, 7])
@pytest.mark.parametrize("failed_run", [1, 2])
def test_nonzero_with_findings_aborts_either_run(tmp_path, monkeypatch, binary, code, failed_run):
    raw = make_output(make_hit("app.py", f"$K|{CANARY}"), scanned=["app.py"])
    invoke = Mock(side_effect=[(0, raw)] * (failed_run - 1) + [(code, raw)])
    monkeypatch.setattr(runner, "_invoke", invoke)
    extract = Mock()

    with pytest.raises(runner.SemgrepFailed) as caught:
        runner.run_semgrep(tmp_path, tmp_path, excludes=[], extract=extract)

    assert caught.value.returncode == code
    assert_private_exception(caught.value)
    assert invoke.call_count == failed_run
    extract.assert_not_called()


def test_run_semgrep_timeout_cleans_up(tmp_path, monkeypatch, binary, capsys, caplog):
    cwd = []

    def run(args, **kwargs):
        cwd.append(Path(kwargs["cwd"]))
        raise subprocess.TimeoutExpired(args, kwargs["timeout"], CANARY.encode(), CANARY.encode())

    monkeypatch.setattr(runner.subprocess, "run", run)
    with pytest.raises(runner.SemgrepTimeout) as caught:
        runner.run_semgrep(tmp_path, tmp_path, excludes=[], extract=Mock())
    assert_private_exception(caught.value)
    assert len(cwd) == 1 and not cwd[0].exists()
    captured = capsys.readouterr()
    assert CANARY not in captured.out + captured.err + caplog.text


def test_run_semgrep_does_not_start_second_run_when_budget_expires(tmp_path, monkeypatch, binary):
    clock = [1]
    monkeypatch.setattr(runner.time, "monotonic", lambda: clock[0])

    def run(args, **kwargs):
        clock[0] += runner.GLOBAL_TIMEOUT_S
        return subprocess.CompletedProcess(args, 0, make_output(), b"")

    mock_run = Mock(side_effect=run)
    monkeypatch.setattr(runner.subprocess, "run", mock_run)
    with pytest.raises(runner.SemgrepTimeout) as caught:
        runner.run_semgrep(tmp_path, tmp_path, excludes=[], extract=Mock())
    assert_private_exception(caught.value)
    mock_run.assert_called_once()


def test_run_semgrep_missing_binary(tmp_path, monkeypatch):
    monkeypatch.setattr(runner, "find_semgrep", lambda: None)
    run = Mock()
    monkeypatch.setattr(runner.subprocess, "run", run)
    with pytest.raises(runner.SemgrepNotFound) as caught:
        runner.run_semgrep(tmp_path, tmp_path, excludes=[], extract=Mock())
    assert_private_exception(caught.value)
    run.assert_not_called()


@pytest.mark.parametrize("version", ["1.187.9", "1.188.0"])
def test_semgrep_version_uses_sanitized_environment(tmp_path, monkeypatch, binary, version):
    cwd = []
    monkeypatch.setenv("SEMGREP_APP_TOKEN", "tok")

    def run(args, **kwargs):
        assert args == [str(binary), "--version"]
        cwd.append(Path(kwargs["cwd"]))
        assert cwd[-1].is_dir() and cwd[-1] != tmp_path
        assert kwargs["env"] == runner.build_env(os.environ, cwd[-1])
        assert kwargs["shell"] is False and kwargs["capture_output"] is True
        return subprocess.CompletedProcess(args, 0, f"{version}\n".encode(), CANARY.encode())

    monkeypatch.setattr(runner.subprocess, "run", run)
    if version == "1.187.9":
        with pytest.raises(runner.SemgrepTooOld) as caught:
            runner.semgrep_version(binary)
        assert version in str(caught.value)
        assert_private_exception(caught.value)
    else:
        assert runner.semgrep_version(binary) == version
    assert len(cwd) == 1 and not cwd[0].exists()


def test_find_semgrep_prefers_own_environment_then_path(tmp_path, monkeypatch):
    prefix = tmp_path / "venv"
    monkeypatch.setattr(sys, "prefix", str(prefix))
    candidate = prefix / ("Scripts/semgrep.exe" if sys.platform == "win32" else "bin/semgrep")
    candidate.parent.mkdir(parents=True)
    candidate.touch()
    fallback = tmp_path / candidate.name
    fallback.touch(mode=0o755)
    monkeypatch.setenv("PATH", str(tmp_path))

    assert runner.find_semgrep() == candidate
    candidate.unlink()
    assert runner.find_semgrep() == fallback
