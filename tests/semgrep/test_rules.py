import json
import os
import subprocess
from pathlib import Path

import pytest
import yaml

RULES = Path(__file__).resolve().parents[2] / "src/rastro/code/rules"
TARGETS = Path(__file__).resolve().with_name("rule_targets")
NOT_INSTALLED = "Semgrep no está instalado o su lanzador no arranca"
TIMEOUT = 300


def run_semgrep_tests(semgrep_bin, config, target, tmp_path):
    home = tmp_path / "home"
    home.mkdir(parents=True)
    proxy_keys = {"HTTP_PROXY", "HTTPS_PROXY", "ALL_PROXY", "NO_PROXY"}
    env = {
        key: value
        for key, value in os.environ.items()
        if key.upper() not in proxy_keys and not key.upper().startswith(("SEMGREP_", "GIT_"))
    }
    # La configuración local y las opciones de la CLI desactivan los accesos a red.
    # El proxy cerrado impide que una solicitud accidental salga del equipo.
    closed_proxy = "http://127.0.0.1:1"
    env.update(
        HTTP_PROXY=closed_proxy,
        HTTPS_PROXY=closed_proxy,
        ALL_PROXY=closed_proxy,
        SEMGREP_SETTINGS_FILE=str(tmp_path / "settings.yml"),
        SEMGREP_LOG_FILE=str(tmp_path / "semgrep.log"),
        SEMGREP_SEND_METRICS="off",
        SEMGREP_ENABLE_VERSION_CHECK="0",
        HOME=str(home),
        USERPROFILE=str(home),
        XDG_CONFIG_HOME=str(home),
        XDG_CACHE_HOME=str(home),
        XDG_DATA_HOME=str(home),
        APPDATA=str(home),
        LOCALAPPDATA=str(home),
        PYTHONDONTWRITEBYTECODE="1",
        GIT_CONFIG_NOSYSTEM="1",
        GIT_CONFIG_GLOBAL=os.devnull,
    )

    try:
        completed = subprocess.run(
            [
                str(semgrep_bin.resolve()),
                "--test",
                "--config", str(config),
                "--json",
                "--metrics=off",
                "--disable-version-check",
                "--no-rewrite-rule-ids",
                str(target),
            ],
            cwd=tmp_path,
            env=env,
            capture_output=True,
            timeout=TIMEOUT,
            check=False,
        )
    except OSError:
        pytest.skip(NOT_INSTALLED)
    except subprocess.TimeoutExpired:
        pytest.fail(f"Semgrep excedió {TIMEOUT} s", pytrace=False)
    if completed.returncode and completed.stderr.startswith(b"Fatal error in launcher:"):
        pytest.skip(NOT_INSTALLED)
    if (
        os.name == "nt"
        and completed.returncode == 2
        and not completed.stdout
        and b"ca_certs_iter_on_anchors" in completed.stderr
        and b"CertOpenSystemStore" in completed.stderr
    ):
        pytest.skip("Semgrep no pudo abrir el almacén de certificados de Windows")
    return completed


def parse_semgrep_checks(completed):
    try:
        data = json.loads(completed.stdout)
    except ValueError:
        pytest.fail(
            f"Semgrep no devolvió JSON válido (código {completed.returncode})", pytrace=False
        )

    config_errors = data.get("config_with_errors") if isinstance(data, dict) else None
    if config_errors:
        details = []
        for entry in config_errors:
            error_lines = entry["error"].rstrip().splitlines()
            last_line = error_lines[-1] if error_lines else "sin detalle"
            details.append(f"{entry['filename']}: {last_line}")
        pytest.fail("Semgrep descartó archivos de reglas\n" + "\n".join(details), pytrace=False)

    results = data.get("results") if isinstance(data, dict) else None
    if not isinstance(results, dict):
        pytest.fail("El JSON de semgrep --test no contiene results", pytrace=False)

    checks = [
        (rule_id, check)
        for entry in results.values()
        for rule_id, check in entry.get("checks", {}).items()
    ]
    failed_ids = sorted({rule_id for rule_id, check in checks if check.get("passed") is not True})
    if completed.returncode != 0 or failed_ids:
        pytest.fail(
            f"semgrep --test salió con código {completed.returncode}. "
            f"Reglas con fallos: {', '.join(failed_ids) or 'ninguna identificada'}",
            pytrace=False,
        )
    return checks


def check_packaged_semgrep_rules(semgrep_bin, tmp_path, rules, targets):
    configs = {path.stem: path for path in sorted(rules.glob("*.yml")) if path.is_file()}
    target_files = sorted(path for path in targets.rglob("*") if path.is_file())
    target_stems = {path.stem for path in target_files}
    without_config = [
        path.relative_to(targets).as_posix() for path in target_files if path.stem not in configs
    ]
    without_target = [path.name for stem, path in configs.items() if stem not in target_stems]
    assert not without_config, f"Objetivos sin archivo de reglas: {', '.join(without_config)}"
    assert not without_target, f"Archivos de reglas sin objetivo: {', '.join(without_target)}"

    checks = []
    for index, target in enumerate(target_files):
        completed = run_semgrep_tests(
            semgrep_bin, configs[target.stem], target, tmp_path / f"semgrep-{index}"
        )
        checks.extend(parse_semgrep_checks(completed))

    expected_ids = {
        rule["id"]
        for config in configs.values()
        for rule in yaml.safe_load(config.read_text(encoding="utf-8"))["rules"]
    }
    matched_targets = {
        Path(path).resolve()
        for _, check in checks
        for path in check.get("matches", {})
    }
    assert expected_ids
    assert target_files
    assert {rule_id for rule_id, _ in checks} == expected_ids
    missing_targets = [
        path.relative_to(targets).as_posix() for path in target_files if path not in matched_targets
    ]
    assert not missing_targets, (
        f"Semgrep dejó objetivos sin comprobar: {', '.join(missing_targets)}"
    )


@pytest.mark.semgrep
def test_packaged_semgrep_rules(semgrep_bin, tmp_path):
    check_packaged_semgrep_rules(semgrep_bin, tmp_path, RULES, TARGETS)


def test_semgrep_reports_discarded_config(monkeypatch, tmp_path):
    data = {
        "results": {},
        "config_with_errors": [
            {
                "filename": "javascript.yml",
                "error": "Traceback (most recent call last):\nPermissionError: Acceso denegado\n",
                "output": "",
            }
        ],
    }
    monkeypatch.setattr(
        subprocess, "run",
        lambda *args, **kwargs: subprocess.CompletedProcess([], 0, json.dumps(data).encode(), b""),
    )

    with pytest.raises(
        pytest.fail.Exception, match=r"javascript\.yml.*PermissionError: Acceso denegado"
    ):
        check_packaged_semgrep_rules(tmp_path / "semgrep", tmp_path, RULES, TARGETS)


@pytest.mark.parametrize("extra_file", [None, "rules/orphan.yml", "targets/orphan.py"])
def test_semgrep_pairs_rules_with_targets(monkeypatch, tmp_path, extra_file):
    rules = tmp_path / "rules"
    targets = tmp_path / "targets"
    rules.mkdir()
    targets.mkdir()
    for name in ("first", "second"):
        (rules / f"{name}.yml").write_text(f"rules:\n  - id: {name}\n", encoding="utf-8")
    for name in ("first.py", "second.js", "second.ts"):
        (targets / name).touch()
    if extra_file:
        (tmp_path / extra_file).touch()

    invocations = []

    def simulate_run(command, *, cwd, env, **kwargs):
        assert command.count("--config") == 1
        config = Path(command[command.index("--config") + 1])
        target = Path(command[-1])
        assert config.is_file()
        assert target.is_file()
        invocations.append((config.name, target.name, cwd))
        assert Path(env["SEMGREP_SETTINGS_FILE"]).parent == cwd
        assert Path(env["SEMGREP_LOG_FILE"]).parent == cwd
        assert Path(env["HOME"]).parent == cwd
        checks = {config.stem: {"passed": True, "matches": {str(target): {}}}}
        data = {"results": {str(config): {"checks": checks}}, "config_with_errors": []}
        return subprocess.CompletedProcess(command, 0, json.dumps(data).encode(), b"")

    monkeypatch.setattr(subprocess, "run", simulate_run)
    if extra_file:
        with pytest.raises(AssertionError, match=Path(extra_file).name):
            check_packaged_semgrep_rules(tmp_path / "semgrep", tmp_path, rules, targets)
        assert not invocations
    else:
        check_packaged_semgrep_rules(tmp_path / "semgrep", tmp_path, rules, targets)
        assert sorted((config, target) for config, target, _ in invocations) == [
            ("first.yml", "first.py"),
            ("second.yml", "second.js"),
            ("second.yml", "second.ts"),
        ]
        assert len({cwd for _, _, cwd in invocations}) == len(invocations)
