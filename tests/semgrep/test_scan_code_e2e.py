import json
import os
import re
import socket
import subprocess
import sys
from itertools import zip_longest
from pathlib import Path, PureWindowsPath

import pytest

from rastro.code.models import CodeScan
from rastro.code.runner import RULES_DIR
from tests.semgrep.test_spike import PROXY_KEYS, counting_proxy, proxy_env

pytestmark = pytest.mark.semgrep

REPO_ROOT = Path(__file__).resolve().parents[2]
CODE_SAMPLE = REPO_ROOT / "eval" / "code_sample"
EMAIL_LOG = "logger.info(cliente.email)\n"
IGNORED_EMAIL_LOG = "logger.info(cliente.email)  # nosemgrep: rastro.python.logging\n"
INVENTORY_LOG = "logger.info(ref_cliente)\n"


def scan_env(**extra):
    env = {
        key: value
        for key, value in os.environ.items()
        if key not in PROXY_KEYS and not key.upper().startswith("SEMGREP_")
    }
    python_paths = [str(REPO_ROOT / "src")]
    if env.get("PYTHONPATH"):
        python_paths.append(env["PYTHONPATH"])
    env.update(
        PYTHONPATH=os.pathsep.join(python_paths),
        PYTHONIOENCODING="utf-8",
        PYTHONUTF8="1",
    )
    env.update(extra)
    return env


def run_scan_code(args, env, cwd):
    try:
        completed = subprocess.run(
            [sys.executable, "-c", "from rastro.cli import app; app()", "scan-code", *args],
            env=env,
            cwd=cwd,
            capture_output=True,
            timeout=600,
            check=False,
        )
    except subprocess.TimeoutExpired:
        pytest.fail("scan-code excedió 600 s", pytrace=False)
    try:
        stdout = completed.stdout.decode("utf-8").replace("\r\n", "\n")
        stderr = completed.stderr.decode("utf-8").replace("\r\n", "\n")
    except UnicodeError:
        pytest.fail("La salida de scan-code no es UTF-8 válido.", pytrace=False)
    return completed.returncode, stdout, stderr


@pytest.fixture(scope="module")
def semgrep_ready(semgrep_bin, tmp_path_factory):
    work = tmp_path_factory.mktemp("semgrep_ready")
    probe = work / "probe" / "app.py"
    probe.parent.mkdir()
    probe.write_text("x = 1\n", encoding="utf-8")
    try:
        completed = subprocess.run(
            [
                str(semgrep_bin), "scan", "--config", str(RULES_DIR), "--json",
                "--metrics=off", "--disable-version-check", "--quiet", str(probe),
            ],
            env=scan_env(),
            cwd=work,
            capture_output=True,
            timeout=300,
            check=False,
        )
    except OSError:
        pytest.skip("Semgrep no está instalado")
    except subprocess.TimeoutExpired:
        pytest.fail("La sonda de Semgrep excedió 300 s.", pytrace=False)
    if completed.stderr.startswith(b"Fatal error in launcher:"):
        pytest.skip("Semgrep no está instalado")
    if (
        completed.returncode == 2
        and not completed.stdout
        and b"ca_certs_iter_on_anchors" in completed.stderr
        and b"CertOpenSystemStore" in completed.stderr
    ):
        pytest.skip("Semgrep no pudo abrir el almacén de certificados de Windows")


def require_success(code):
    if code != 0:
        pytest.fail(f"scan-code salió con código {code}.", pytrace=False)


def parse_code_scan(payload):
    try:
        return CodeScan.from_json(payload)
    except ValueError:
        pytest.fail("El JSON de salida no cumple el contrato de CodeScan.", pytrace=False)


def read_scan_json(path):
    try:
        return path.read_text(encoding="utf-8")
    except (OSError, UnicodeError):
        pytest.fail("No se pudo leer el archivo JSON de salida.", pytrace=False)


def without_timestamps(payload):
    try:
        data = json.loads(payload)
    except ValueError:
        pytest.fail("La salida de scan-code no es JSON válido.", pytrace=False)
    if not isinstance(data, dict) or not isinstance(data.get("findings"), list):
        pytest.fail("El JSON de salida no contiene una lista de hallazgos.", pytrace=False)
    data.pop("started_at", None)
    data.pop("finished_at", None)
    return data


@pytest.fixture(scope="module")
def sample_scan(semgrep_ready, tmp_path_factory):
    work = tmp_path_factory.mktemp("code_sample")
    output = work / "code.json"
    code, _, stderr = run_scan_code([str(CODE_SAMPLE), "-o", str(output)], scan_env(), work)
    return code, stderr, output


@pytest.fixture
def scan_repo(tmp_path):
    repo = tmp_path / "repo"
    repo.mkdir()
    return repo


@pytest.fixture
def inventory_file(tmp_path):
    timestamp = "2026-12-08T00:00:00Z"
    path = tmp_path / "inventory.json"
    path.write_text(json.dumps({
        "schema_version": "4", "rastro_version": "0.1.0",
        "started_at": timestamp, "finished_at": timestamp,
        "source": {"engine": "postgresql", "host": None, "port": None,
                   "database": "sample", "user": "sample"},
        "settings": {"sample_size": 50, "schemas": [], "excluded_tables": [], "layers": []},
        "summary": {"tables": 1, "columns": 1, "personal": 1, "sensitive": 0,
                    "ambiguous": 0, "failed_tables": 0},
        "tables": [{"schema": "public", "name": "clientes", "estimated_rows": 0,
                    "sampled_rows": 0, "error": None, "columns": [{
                        "name": "ref_cliente", "data_type": "text", "nullable": False,
                        "null_ratio": 0, "status": "personal", "sensitive": False,
                        "categories": ["identifier"], "masked_samples": [], "findings": [],
                    }]}],
    }), encoding="utf-8")
    return path


def test_scan_code_sample(sample_scan):
    code, stderr, output = sample_scan
    require_success(code)
    scan = parse_code_scan(read_scan_json(output))
    schema_path = REPO_ROOT / "schemas" / "code-scan-v1.schema.json"
    schema = json.loads(schema_path.read_text(encoding="utf-8"))
    schema_matches = CodeScan.model_json_schema(by_alias=True) == schema
    assert schema_matches, "El esquema exportado difiere del modelo."

    has_findings = scan.summary.findings > 0
    assert has_findings, "Se esperaban más de 0 hallazgos."
    invalid_paths = sum(
        finding.path.startswith("/") or bool(PureWindowsPath(finding.path).drive)
        or "\\" in finding.path or ".." in finding.path.split("/")
        for finding in scan.findings
    )
    paths_are_relative = invalid_paths == 0
    assert paths_are_relative, f"Rutas inválidas: {invalid_paths}."

    summary_matches = re.fullmatch(
        r"Escaneados \d+ archivos; \d+ con errores de análisis; \d+ hallazgos\.\n", stderr,
    ) is not None
    assert summary_matches, "stderr no coincide con el resumen esperado."


def test_scan_code_without_network(sample_scan, tmp_path):
    code, _, baseline = sample_scan
    require_success(code)
    output = tmp_path / "code.json"
    args = [str(CODE_SAMPLE), "-o", str(output)]

    # Un puerto reservado sin listen rechaza conexiones durante todo el escaneo.
    with socket.socket() as closed:
        closed.bind(("127.0.0.1", 0))
        env = scan_env(**proxy_env(closed.getsockname()[1]), SEMGREP_APP_TOKEN="rastro-falso")
        code, _, _ = run_scan_code(args, env, tmp_path)
    require_success(code)

    expected = without_timestamps(read_scan_json(baseline))
    actual = without_timestamps(read_scan_json(output))
    if actual != expected:
        differences = sum(
            first != second
            for first, second in zip_longest(expected["findings"], actual["findings"])
        )
        pytest.fail(f"Hallazgos que difieren: {differences}.", pytrace=False)


def test_scan_code_makes_no_proxy_connections(semgrep_ready, tmp_path):
    with counting_proxy() as proxy:
        env = scan_env(**proxy_env(proxy.server_address[1]), SEMGREP_APP_TOKEN="rastro-falso")
        code, _, _ = run_scan_code([str(CODE_SAMPLE)], env, tmp_path)
    require_success(code)
    connections = proxy.connections
    ok = connections == 0
    assert ok, f"Conexiones al proxy: {connections}."


def test_scan_code_nosemgrep(semgrep_ready, scan_repo):
    (scan_repo / "app.py").write_text(EMAIL_LOG + IGNORED_EMAIL_LOG, encoding="utf-8")
    code, stdout, _ = run_scan_code([str(scan_repo)], scan_env(), scan_repo.parent)
    require_success(code)
    scan = parse_code_scan(stdout)
    assert scan.summary.findings == 1
    assert scan.summary.nosemgrep_ignored == 1
    assert scan.findings[0].line_start == 1


def test_scan_code_inventory(semgrep_ready, scan_repo, inventory_file):
    (scan_repo / "app.py").write_text(INVENTORY_LOG, encoding="utf-8")
    code, stdout, _ = run_scan_code(
        [str(scan_repo), "--inventory", str(inventory_file)], scan_env(), scan_repo.parent,
    )
    require_success(code)
    scan = parse_code_scan(stdout)
    assert scan.summary.findings == 1
    matched = scan.findings[0].matched_as == "inventory"
    assert matched, "El hallazgo no se clasificó mediante el inventario."
    has_name = "ref_cliente" in scan.findings[0].names
    assert has_name, "El hallazgo no contiene el nombre del inventario."


@pytest.mark.skipif(sys.platform != "win32", reason="Firma de temporales exclusiva de Windows")
def test_scan_code_long_windows_temp_path(semgrep_ready, scan_repo, tmp_path):
    (scan_repo / "app.py").write_text(EMAIL_LOG, encoding="utf-8")
    temp_dir = tmp_path / ("t" * max(1, 99 - len(str(tmp_path))))
    temp_dir.mkdir()
    assert len(str(temp_dir)) >= 100, "La ruta temporal debe tener al menos 100 caracteres."

    code, stdout, stderr = run_scan_code(
        [str(scan_repo)], scan_env(TMP=str(temp_dir), TEMP=str(temp_dir)), tmp_path,
    )
    assert code == 1
    quiet_stdout = stdout == ""
    assert quiet_stdout, "Se esperaba stdout vacío ante un TMP largo."
    exact_message = stderr == (
        "Semgrep no pudo arrancar: la ruta de la carpeta temporal (TMP/TEMP) es demasiado larga. "
        r"Define TMP y TEMP con una ruta corta (por ejemplo C:\Temp) y vuelve a intentarlo."
        "\n"
    )
    assert exact_message, "stderr difiere del mensaje esperado ante un TMP largo."


def test_scan_env(monkeypatch):
    for key in PROXY_KEYS:
        monkeypatch.setenv(key, "http://127.0.0.1:1")
    monkeypatch.setenv("SEMGREP_APP_TOKEN", "token-heredado")
    monkeypatch.setenv("SEMGREP_CUSTOM_SETTING", "valor-heredado")
    previous = os.pathsep.join(("primera", "segunda"))
    monkeypatch.setenv("PYTHONPATH", previous)

    env = scan_env()
    assert not set(PROXY_KEYS).intersection(env)
    assert not any(key.upper().startswith("SEMGREP_") for key in env)
    assert env["PYTHONPATH"].split(os.pathsep) == [str(REPO_ROOT / "src"), "primera", "segunda"]
    assert env["PYTHONIOENCODING"] == "utf-8"
    assert env["PYTHONUTF8"] == "1"

    overrides = scan_env(
        HTTP_PROXY="http://127.0.0.1:2", SEMGREP_APP_TOKEN="token-explicito",
        PYTHONUTF8="0", RASTRO_TEST_ENV="valor-nuevo",
    )
    assert overrides["HTTP_PROXY"] == "http://127.0.0.1:2"
    assert overrides["SEMGREP_APP_TOKEN"] == "token-explicito"
    assert overrides["PYTHONUTF8"] == "0"
    assert overrides["RASTRO_TEST_ENV"] == "valor-nuevo"
