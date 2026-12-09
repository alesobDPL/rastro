import json
import os
import subprocess
from pathlib import Path

import pytest
import yaml

pytestmark = pytest.mark.semgrep

RULES = Path(__file__).resolve().parents[2] / "src/rastro/code/rules"
TARGETS = Path(__file__).resolve().with_name("rule_targets")
NOT_INSTALLED = "Semgrep no está instalado o su lanzador no arranca"
TIMEOUT = 300


def run_semgrep_tests(semgrep_bin, tmp_path):
    home = tmp_path / "home"
    home.mkdir()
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
                "--config", str(RULES),
                "--json",
                "--metrics=off",
                "--disable-version-check",
                "--no-rewrite-rule-ids",
                str(TARGETS),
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


def test_packaged_semgrep_rules(semgrep_bin, tmp_path):
    completed = run_semgrep_tests(semgrep_bin, tmp_path)
    try:
        data = json.loads(completed.stdout)
    except ValueError:
        pytest.fail(
            f"Semgrep no devolvió JSON válido (código {completed.returncode})", pytrace=False
        )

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

    expected_ids = {
        rule["id"]
        for config in RULES.glob("*.yml")
        for rule in yaml.safe_load(config.read_text(encoding="utf-8"))["rules"]
    }
    matched_targets = {
        Path(path).resolve()
        for _, check in checks
        for path in check.get("matches", {})
    }
    expected_targets = {path for path in TARGETS.rglob("*") if path.is_file()}

    assert expected_ids
    assert expected_targets
    assert {rule_id for rule_id, _ in checks} == expected_ids
    unmatched = expected_targets - matched_targets
    missing_targets = sorted(path.relative_to(TARGETS).as_posix() for path in unmatched)
    assert not missing_targets, "Semgrep dejó objetivos sin comprobar"
