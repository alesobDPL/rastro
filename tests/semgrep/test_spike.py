"""Sondas locales del contrato de Semgrep, con observaciones sin código fuente."""

import json
import os
import shutil
import socket
import socketserver
import subprocess
import sys
from contextlib import contextmanager
from pathlib import Path
from threading import Thread
from time import monotonic

import pytest


def find_semgrep():
    prefix = Path(sys.prefix)
    candidate = prefix / ("Scripts/semgrep.exe" if os.name == "nt" else "bin/semgrep")
    if candidate.is_file():
        return str(candidate)
    fallback = shutil.which("semgrep")
    return os.path.abspath(fallback) if fallback else None


SEMGREP = find_semgrep()
NOT_INSTALLED = "Semgrep no está instalado"
pytestmark = pytest.mark.skipif(SEMGREP is None, reason=NOT_INSTALLED)

PYTHON_RULE = b"""\
rules:
  - id: rastro.probe
    languages: [python]
    severity: INFO
    message: Sondeo
    pattern: $L.info(..., $ARG, ...)
"""
KEYWORD_RULE = b"""\
  - id: rastro.probe.keyword
    languages: [python]
    severity: INFO
    message: Sondeo
    pattern: $L.info(..., $K=$ARG, ...)
"""
JAVASCRIPT_RULE = b"""\
  - id: rastro.probe.js
    languages: [javascript, typescript]
    severity: INFO
    message: Sondeo
    pattern: console.log($ARG)
"""
SCAN_FLAGS = (
    "--json",
    "--metrics=off",
    "--disable-version-check",
    "--quiet",
    "--no-rewrite-rule-ids",
    "--timeout", "30",
    "--max-target-bytes", "1MB",
)
PROXY_KEYS = ("HTTP_PROXY", "HTTPS_PROXY", "http_proxy", "https_proxy")
POSITIONS = ("line", "col", "offset")


def write_bytes(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)


class Probe:
    def __init__(self, tmp_path):
        self.cwd = tmp_path / "work"
        self.home = tmp_path / "home"
        self.rules = tmp_path / "rules"
        self.targets = tmp_path / "targets"
        temp = tmp_path / "temp"
        for directory in (self.cwd, self.home, self.rules, self.targets, temp):
            directory.mkdir(parents=True)

        removed = {
            "SEMGREP_APP_TOKEN", "SEMGREP_RULES", "SEMGREP_SETTINGS_FILE", "SEMGREP_LOG_FILE",
            "HTTP_PROXY", "HTTPS_PROXY", "ALL_PROXY", "NO_PROXY",
        }
        self.env = {
            key: value for key, value in os.environ.items()
            if key.upper() not in removed and not key.upper().startswith(("SEMGREP_REPO_", "GIT_"))
        }
        self.env.update(
            SEMGREP_SEND_METRICS="off",
            SEMGREP_ENABLE_VERSION_CHECK="0",
            HOME=str(self.home),
            USERPROFILE=str(self.home),
            XDG_CONFIG_HOME=str(self.home),
            XDG_CACHE_HOME=str(self.home),
            XDG_DATA_HOME=str(self.home),
            APPDATA=str(self.home),
            LOCALAPPDATA=str(self.home),
            TMPDIR=str(temp),
            TMP=str(temp),
            TEMP=str(temp),
            PYTHONDONTWRITEBYTECODE="1",
            GIT_CONFIG_NOSYSTEM="1",
            GIT_CONFIG_GLOBAL=os.devnull,
        )

    def run(self, *arguments, timeout=300, overrides=None):
        try:
            completed = subprocess.run(
                [SEMGREP, *arguments],
                cwd=self.cwd,
                env=self.env | (overrides or {}),
                capture_output=True,
                timeout=timeout,
                check=False,
            )
        except OSError:
            pytest.skip(NOT_INSTALLED)
        except subprocess.TimeoutExpired:
            pytest.fail(f"Semgrep excedió {timeout} s", pytrace=False)
        if completed.returncode and completed.stderr.startswith(b"Fatal error in launcher:"):
            pytest.skip(NOT_INSTALLED)
        # En Windows el motor puede abortar antes de procesar incluso --version
        # cuando el sandbox deniega la apertura del almacén de certificados.
        if (
            os.name == "nt"
            and completed.returncode == 2
            and not completed.stdout
            and b"ca_certs_iter_on_anchors" in completed.stderr
            and b"CertOpenSystemStore" in completed.stderr
        ):
            print("Semgrep no pudo iniciar el motor de Windows (código 2, sin stdout)")
            pytest.skip(NOT_INSTALLED)
        return completed

    def scan(self, *, config=None, targets=None, flags=(), overrides=None, timeout=300):
        return self.run(
            "scan", "--config", str(config or self.rules), *SCAN_FLAGS, *flags,
            str(targets or self.targets), overrides=overrides, timeout=timeout,
        )


@pytest.fixture
def probe(tmp_path):
    return Probe(tmp_path)


def json_output(completed):
    try:
        data = json.loads(completed.stdout)
    except ValueError:
        pytest.fail(f"Salida sin JSON válido (código {completed.returncode})", pytrace=False)
    if not isinstance(data, dict):
        pytest.fail("El JSON debe ser un objeto", pytrace=False)
    return data


def results(data):
    entries = data.get("results")
    if not isinstance(entries, list):
        pytest.fail("results debe ser una lista", pytrace=False)
    return entries


def scanned(data):
    paths = data.get("paths")
    if not isinstance(paths, dict):
        pytest.fail("paths debe ser un objeto", pytrace=False)
    entries = paths.get("scanned")
    if not isinstance(entries, list) or any(not isinstance(entry, str) for entry in entries):
        pytest.fail("paths.scanned debe ser una lista de rutas", pytrace=False)
    return [Path(entry).name for entry in entries]


def offsets(metavar):
    return tuple(metavar.get(edge, {}).get("offset") for edge in ("start", "end"))


def position_fields(metavar):
    return {
        edge: {
            field: type(metavar[edge][field]).__name__
            for field in POSITIONS if field in metavar[edge]
        }
        for edge in ("start", "end") if isinstance(metavar.get(edge), dict)
    }


def proxy_env(port):
    return dict.fromkeys(PROXY_KEYS, f"http://127.0.0.1:{port}")


class CountingProxy(socketserver.TCPServer):
    connections = 0

    def get_request(self):
        accepted = super().get_request()
        self.connections += 1
        return accepted


@contextmanager
def counting_proxy():
    with CountingProxy(("127.0.0.1", 0), socketserver.BaseRequestHandler) as server:
        thread = Thread(target=server.serve_forever, kwargs={"poll_interval": 0.01})
        thread.start()
        try:
            yield server
        finally:
            server.shutdown()
            thread.join()
            # Recoger también las conexiones encoladas justo antes del cierre.
            server.socket.setblocking(False)
            while True:
                try:
                    connection, _ = server.get_request()
                except BlockingIOError:
                    break
                server.close_request(connection)


def write_call(probe):
    write_bytes(probe.rules / "probe.yml", PYTHON_RULE)
    write_bytes(probe.targets / "probe.py", b'logger.info("x", email)\n')


def write_parse_targets(probe):
    write_bytes(probe.rules / "probe.yml", PYTHON_RULE)
    for name in ("a.py", "b.py", "c.py"):
        write_bytes(probe.targets / name, b'logger.info("x", email)\n')
    write_bytes(probe.targets / "roto.py", b"def (:\n")


def test_p01_version(probe):
    completed = probe.run("--version", timeout=60)
    has_expected_version = b"1.188.0" in completed.stdout
    print(f"P1 código={completed.returncode}, contiene 1.188.0={has_expected_version}")
    assert completed.returncode == 0
    assert has_expected_version


def test_p02_scan_flags_and_json(probe):
    write_call(probe)
    completed = probe.scan()
    data = json_output(completed)
    fields = {
        key: type(data[key]).__name__ for key in ("results", "errors", "paths") if key in data
    }
    print(f"P2 código={completed.returncode}, campos={fields}")
    assert completed.returncode == 0
    assert fields == {"results": "list", "errors": "list", "paths": "dict"}


def test_p03_local_rules_do_not_connect(probe):
    write_call(probe)
    direct = probe.scan(timeout=60)
    with socket.socket() as closed_port:
        closed_port.bind(("127.0.0.1", 0))
        closed = probe.scan(overrides=proxy_env(closed_port.getsockname()[1]), timeout=60)
    with counting_proxy() as proxy:
        listening = probe.scan(overrides=proxy_env(proxy.server_address[1]), timeout=60)

    codes = (direct.returncode, closed.returncode, listening.returncode)
    print(f"P3 códigos={codes}, conexiones={proxy.connections}")
    assert proxy.connections == 0
    assert codes == (0, 0, 0)
    direct_hits = results(json_output(direct))
    closed_hits = results(json_output(closed))
    listening_hits = results(json_output(listening))
    same_results = direct_hits == closed_hits == listening_hits
    print(f"P3 conteos={(len(direct_hits), len(closed_hits), len(listening_hits))}, "
          f"results iguales={same_results}")
    assert same_results


def test_p04_metavariable_byte_offsets(probe):
    write_bytes(probe.rules / "probe.yml", PYTHON_RULE)
    source = '# ñandú café\r\nlogger.info("x", cliente.email)\r\n'.encode()
    write_bytes(probe.targets / "probe.py", source)
    completed = probe.scan()
    hits = results(json_output(completed))
    metavars = [hit.get("extra", {}).get("metavars", {}).get("$ARG", {}) for hit in hits]
    positions = [position_fields(arg) for arg in metavars]
    ranges = [offsets(arg) for arg in metavars]
    expected = b"cliente.email"
    by_byte = any(
        type(start) is int and type(end) is int and source[start:end] == expected
        for start, end in ranges
    )
    text = source.decode()
    by_character = any(
        type(start) is int and type(end) is int and text[start:end].encode() == expected
        for start, end in ranges
    )
    print(f"P4 código={completed.returncode}, resultados={len(hits)}, posiciones={positions}, "
          f"rango en bytes={by_byte}, en caracteres={by_character}")
    assert completed.returncode == 0
    assert by_byte
    assert any(
        schema == dict.fromkeys(("start", "end"), dict.fromkeys(POSITIONS, "int"))
        and type(start) is int and type(end) is int and source[start:end] == expected
        for schema, (start, end) in zip(positions, ranges, strict=True)
    ), "La metavariable del argumento debe traer line, col y offset en ambos extremos"


def test_p05_one_match_per_argument(probe):
    rule = probe.rules / "probe.yml"
    write_bytes(rule, PYTHON_RULE)
    write_bytes(probe.targets / "probe.py", b'logger.info("%s %s", rut, email)\n')
    completed = probe.scan()
    count = len(results(json_output(completed)))
    print(f"P5 código={completed.returncode}, resultados con mensaje fijo={count}")
    if count == 1:
        write_bytes(rule, PYTHON_RULE.replace(b"message: Sondeo", b"message: Sondeo $ARG"))
        expanded = probe.scan()
        expanded_count = len(results(json_output(expanded)))
        print(f"P5 código={expanded.returncode}, resultados con $ARG en mensaje={expanded_count}")
    assert completed.returncode == 0
    assert count == 3


def test_p06_keyword_argument_binding(probe):
    write_bytes(probe.rules / "probe.yml", PYTHON_RULE + KEYWORD_RULE)
    source = b'log.info("evt", rut=r)\n'
    write_bytes(probe.targets / "probe.py", source)
    completed = probe.scan()
    hits = results(json_output(completed))
    labels = {b'"evt"': "posicional", b"rut=r": "clave y valor", b"r": "solo valor"}
    bindings = {"rastro.probe": [], "rastro.probe.keyword": []}
    for hit in hits:
        rule = hit.get("check_id")
        assert rule in bindings, "Se esperaba un identificador de sonda"
        metavars = hit.get("extra", {}).get("metavars", {})
        start, end = offsets(metavars.get("$ARG", {}))
        valid_offsets = type(start) is int and type(end) is int
        bound = labels.get(source[start:end], "otro rango") if valid_offsets else "sin offsets"
        bindings[rule].append((bound, position_fields(metavars.get("$K", {}))))
    print(f"P6 código={completed.returncode}, ligaduras y campos de $K={bindings}")
    assert completed.returncode == 0


def test_p07_scanned_files_and_parse_error(probe):
    write_parse_targets(probe)
    completed = probe.scan()
    data = json_output(completed)
    paths = scanned(data)
    errors = data.get("errors")
    if not isinstance(errors, list):
        pytest.fail("errors debe ser una lista", pytrace=False)
    broken_errors = [
        error for error in errors
        if Path(error.get("path") or error.get("location", {}).get("path") or "").name == "roto.py"
    ]
    kinds = [(error.get("type"), error.get("level")) for error in broken_errors]
    print(f"P7 código={completed.returncode}, rutas={len(paths)}, errores={len(errors)}, "
          f"errores del objetivo roto (type, level)={kinds}")
    assert completed.returncode in (0, 1)
    assert sorted(paths) == ["a.py", "b.py", "c.py", "roto.py"]
    assert len(broken_errors) == 1


def test_p08_exit_codes(probe):
    write_call(probe)
    with_matches = probe.scan()
    write_bytes(probe.targets / "probe.py", b"pass\n")
    without_matches = probe.scan()
    missing_config = probe.scan(config=probe.rules / "missing.yml")
    codes = (with_matches.returncode, without_matches.returncode, missing_config.returncode)
    print(f"P8 códigos con y sin hallazgos y sin configuración={codes}")
    counts = (len(results(json_output(with_matches))), len(results(json_output(without_matches))))
    print(f"P8 conteos con y sin hallazgos={counts}")
    assert codes[:2] == (0, 0)
    assert codes[2] >= 2
    assert counts[0] > 0 and counts[1] == 0


def test_p09_nosemgrep(probe):
    write_bytes(probe.rules / "probe.yml", PYTHON_RULE)
    write_bytes(probe.targets / "probe.py", b'logger.info("x", email)  # nosemgrep: rastro.probe\n')
    normal = probe.scan()
    forced = probe.scan(flags=("--disable-nosem",))
    hidden = results(json_output(normal))
    visible = results(json_output(forced))
    ignored = [hit.get("extra", {}).get("is_ignored") for hit in visible]
    states = ["ausente" if value is None else type(value).__name__ for value in ignored]
    flags = [value is True for value in ignored]
    print(f"P9 códigos={(normal.returncode, forced.returncode)}, "
          f"conteos={(len(hidden), len(visible))}, tipos de is_ignored={states}, verdad={flags}")
    assert (normal.returncode, forced.returncode) == (0, 0)
    assert (len(hidden), len(visible)) == (0, 1)
    assert flags == [True]


def test_p10_absolute_paths(probe):
    write_call(probe)
    completed = probe.scan()
    hits = results(json_output(completed))
    paths = [hit.get("path") for hit in hits]
    absolute = sum(isinstance(path, str) and Path(path).is_absolute() for path in paths)
    separators = [separator for separator in ("\\", "/")
                  if any(isinstance(path, str) and separator in path for path in paths)]
    print(f"P10 código={completed.returncode}, rutas={len(paths)}, "
          f"absolutas={absolute}, separadores={separators}")
    assert completed.returncode == 0
    assert len(paths) == absolute > 0


def test_p11_default_exclusions_and_gitignore(probe):
    write_bytes(probe.rules / "probe.yml", PYTHON_RULE + JAVASCRIPT_RULE)
    files = {"tests/x.py": b"pass\n", "node_modules/y.js": b"void 0;\n", "app/z.py": b"pass\n"}
    for name, source in files.items():
        write_bytes(probe.targets / name, source)
    plain = probe.scan()
    plain_paths = scanned(json_output(plain))
    print(f"P11 sin Git código={plain.returncode}, rutas={len(plain_paths)}, rutas conocidas="
          f"{[name for name in files if Path(name).name in plain_paths]}")

    git = shutil.which("git")
    assert git is not None, "Se requiere Git para el repositorio temporal de P11"
    write_bytes(probe.targets / ".gitignore", b"ignored.py\n")
    for name in ("tracked.py", "untracked.py", "ignored.py"):
        write_bytes(probe.targets / name, b"pass\n")
    commands = (("init", "--quiet", "--template="), ("add", "--", ".gitignore", "tracked.py"))
    for arguments in commands:
        setup = subprocess.run(
            [git, *arguments], cwd=probe.targets, env=probe.env, capture_output=True,
            check=False, timeout=30,
        )
        assert setup.returncode == 0, "Falló la preparación del repositorio temporal"

    versioned = probe.scan()
    git_paths = scanned(json_output(versioned))
    known = [*files, "tracked.py", "untracked.py", "ignored.py"]
    print(f"P11 con Git código={versioned.returncode}, rutas={len(git_paths)}, rutas conocidas="
          f"{[name for name in known if Path(name).name in git_paths]}")
    assert (plain.returncode, versioned.returncode) == (0, 0)


def test_p12_semgrep_test_separate_target_directory(probe):
    write_bytes(probe.rules / "probe.yml", PYTHON_RULE + JAVASCRIPT_RULE)
    targets = {
        "probe.py": b'# ruleid: rastro.probe\nlogger.info(email)\n# ok: rastro.probe\npass\n',
        "probe.ts": b"// ruleid: rastro.probe.js\nconsole.log(email);\n"
                    b"// ok: rastro.probe.js\nvoid 0;\n",
        "other.py": b"# ruleid: rastro.probe\npass\n",
    }
    codes = []
    for folder, label in ((probe.targets, "targets"), (probe.targets.parent / "tests", "tests")):
        for name, source in targets.items():
            write_bytes(folder / name, source)
        completed = probe.run(
            "--test", "--config", str(probe.rules), "--json", "--metrics=off",
            "--disable-version-check", "--no-rewrite-rule-ids", str(folder),
        )
        codes.append(completed.returncode)
        data = json_output(completed)
        checks = [check for entry in data.get("results", {}).values()
                  for check in entry.get("checks", {}).values()]
        matched_names = {Path(path).name for check in checks for path in check.get("matches", {})}
        print(f"P12 {label} código={completed.returncode}, comprobaciones={len(checks)}, "
              f"aprobadas={sum(check.get('passed') is True for check in checks)}, "
              f"objetivos emparejados={[name for name in targets if name in matched_names]}")
    assert codes == [0, 0]


def test_p13_semgrep_writes_and_token(probe, tmp_path):
    write_call(probe)
    default = probe.scan()
    home_files = {path.relative_to(probe.home).as_posix()
                  for path in probe.home.rglob("*") if path.is_file()}
    private = tmp_path / "priv"
    private.mkdir()
    isolated = Probe(tmp_path / "isolated")
    write_call(isolated)
    settings = private / "settings.yml"
    log = private / "semgrep.log"
    redirected = isolated.scan(overrides={
        "SEMGREP_SETTINGS_FILE": str(settings),
        "SEMGREP_LOG_FILE": str(log),
    })
    isolated_files = {path.relative_to(isolated.home).as_posix()
                      for path in isolated.home.rglob("*") if path.is_file()}
    write_bytes(probe.home / ".semgrep" / "settings.yml", b"api_token: rastro-falso\n")
    with counting_proxy() as proxy:
        token = probe.scan(overrides=proxy_env(proxy.server_address[1]), timeout=60)

    codes = (default.returncode, redirected.returncode, token.returncode)
    print(f"P13 códigos={codes}, archivos en home={sorted(home_files)}, "
          f"settings redirigido={settings.is_file()}, log redirigido={log.is_file()}, "
          f"archivos en home redirigido={sorted(isolated_files)}, conexiones={proxy.connections}")
    assert proxy.connections == 0
    assert codes == (0, 0, 0)


def test_p14_scan_time(probe):
    write_parse_targets(probe)
    started = monotonic()
    completed = probe.scan(timeout=60)
    elapsed = monotonic() - started
    print(f"P14 código={completed.returncode}, duración={elapsed:.2f} s")
    json_output(completed)
    assert completed.returncode in (0, 1)
    assert elapsed < 60
