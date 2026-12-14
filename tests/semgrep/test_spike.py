"""Sondas locales del contrato de Semgrep, con observaciones sin código fuente."""

import json
import os
import re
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

from rastro.code.runner import MIN_SEMGREP_VERSION, RULES_DIR, _count_errors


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
    message: '$K|$ARG'
    pattern: $L.info(..., $K=$ARG, ...)
"""
POSITIONAL_RULE = PYTHON_RULE.replace(b"message: Sondeo", b"message: '$ARG'")
EITHER_ARGUMENT_RULE = b"""\
rules:
  - id: rastro.probe.either
    languages: [python]
    severity: INFO
    message: '$K|$ARG'
    pattern-either:
      - pattern: $L.info(..., $ARG, ...)
      - pattern: $L.info(..., $K=$ARG, ...)
  - id: rastro.probe.interpolation.js
    languages: [javascript]
    severity: INFO
    message: '$ARG'
    pattern: console.log($K, $ARG)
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
        for directory in (self.cwd, self.home, self.rules, self.targets):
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


def result_messages(hits):
    messages = [hit.get("extra", {}).get("message") for hit in hits]
    message_types = [type(message).__name__ for message in messages]
    assert all(kind == "str" for kind in message_types), "Revisar el tipo de extra.message"
    return messages


def result_key(hit):
    return hit["check_id"], hit["path"], hit["start"]["offset"], hit["end"]["offset"]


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
    write_bytes(probe.targets / "roto.py", b'x = "abc\nlogger.info(y)\n')


def version_is_supported(output: bytes) -> bool:
    version = output.strip()
    if not re.fullmatch(rb"[0-9]+\.[0-9]+\.[0-9]+", version):
        return False

    parts = tuple(part.lstrip(b"0") or b"0" for part in version.split(b"."))
    minimum = tuple(str(part).encode("ascii") for part in MIN_SEMGREP_VERSION)
    # La longitud y los dígitos preservan el orden numérico sin el límite de int().
    parts_key = tuple((len(part), part) for part in parts)
    minimum_key = tuple((len(part), part) for part in minimum)
    return parts[0] in (b"0", b"1") and parts_key >= minimum_key


@pytest.mark.parametrize(
    ("output", "expected"),
    [
        (b"1.188.0\n", True),
        (b"1.189.0\n", True),
        (b"1.200.5", True),
        (b"1.187.9", False),
        (b"2.0.0", False),
        (b"", False),
        (b"semgrep 1.188.0", False),
    ],
)
def test_version_is_supported(output, expected):
    assert version_is_supported(output) is expected


def test_p01_version(probe):
    completed = probe.run("--version", timeout=60)
    code = completed.returncode
    supported = version_is_supported(completed.stdout)
    print(f"P1 código={code}, versión soportada={supported}")
    assert code == 0, "Revisar el arranque de Semgrep"
    assert supported, "Revisar la versión de Semgrep instalada"


def test_p02_scan_flags_and_json(probe):
    write_call(probe)
    completed = probe.scan()
    code = completed.returncode
    data = json_output(completed)
    fields = {
        key: type(data[key]).__name__ for key in ("results", "errors", "paths") if key in data
    }
    print(f"P2 código={code}, campos={fields}")
    assert code == 0, "Revisar los argumentos del escaneo local"
    assert fields == {"results": "list", "errors": "list", "paths": "dict"}, (
        "Revisar los campos del JSON de Semgrep"
    )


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
    assert proxy.connections == 0, "Revisar el acceso a red con reglas locales"
    assert codes == (0, 0, 0), "Revisar el escaneo local con proxy cerrado o de conteo"
    direct_hits = results(json_output(direct))
    closed_hits = results(json_output(closed))
    listening_hits = results(json_output(listening))
    same_results = direct_hits == closed_hits == listening_hits
    print(f"P3 conteos={(len(direct_hits), len(closed_hits), len(listening_hits))}, "
          f"results iguales={same_results}")
    assert same_results, "Revisar si el proxy altera los resultados de reglas locales"


def test_p04_call_positions_and_interpolated_argument(probe):
    write_bytes(probe.rules / "probe.yml", POSITIONAL_RULE)
    source = '# ñandú café\r\nlogger.info(cliente.email)\r\n'.encode()
    write_bytes(probe.targets / "probe.py", source)
    completed = probe.scan()
    code = completed.returncode
    hits = results(json_output(completed))
    count = len(hits)
    print(f"P4 código={code}, resultados={count}")
    assert code == 0, "Revisar el escaneo del objetivo UTF-8 con CRLF"
    assert count == 1, "Revisar la cantidad de resultados para una llamada de un argumento"

    hit = hits[0]
    positions = {}
    for edge in ("start", "end"):
        location = hit.get(edge, {})
        if isinstance(location, dict):
            positions[edge] = {
                field: location[field] for field in POSITIONS if type(location.get(field)) is int
            }
    has_positions = set(positions) == {"start", "end"} and all(
        len(position) == len(POSITIONS) for position in positions.values()
    )
    extra = hit.get("extra", {})
    has_metavars = "metavars" in extra
    expected_message = extra.get("message") == "cliente.email"
    print(f"P4 posiciones={positions}, extra.metavars presente={has_metavars}, "
          f"extra.message esperado={expected_message}")
    assert not has_metavars, "CE ahora emite metavars: revisar la enmienda 1"
    assert has_positions, "Revisar start y end de la llamada (line, col y offset enteros)"
    assert expected_message, "Revisar la interpolación del argumento en extra.message"


def test_p05_one_match_per_argument(probe):
    rule = probe.rules / "probe.yml"
    write_bytes(rule, POSITIONAL_RULE)
    write_bytes(probe.targets / "probe.py", b'logger.info("%s %s", rut, email)\n')
    expanded = probe.scan()
    messages = result_messages(results(json_output(expanded)))
    write_bytes(rule, PYTHON_RULE)
    fixed = probe.scan()
    fixed_count = len(results(json_output(fixed)))

    codes = (expanded.returncode, fixed.returncode)
    count = len(messages)
    expected_messages = set(messages) == {'"%s %s"', "rut", "email"}
    print(f"P5 códigos={codes}, resultados con interpolación={count}, "
          f"mensajes esperados={expected_messages}, resultados con mensaje fijo={fixed_count}")
    assert codes == (0, 0), "Revisar el escaneo con mensaje interpolado y con mensaje fijo"
    assert count == 3 and expected_messages, "Revisar la interpolación de cada argumento"
    assert fixed_count == 1, "Revisar la deduplicación de resultados con mensaje fijo"


def test_p06_keyword_argument_binding(probe):
    rule = probe.rules / "probe.yml"
    write_bytes(probe.targets / "probe.py", b'log.info("evt", rut=r)\n')
    write_bytes(rule, b"rules:\n" + KEYWORD_RULE)
    keyword = probe.scan()
    keyword_messages = result_messages(results(json_output(keyword)))
    write_bytes(rule, POSITIONAL_RULE)
    positional = probe.scan()
    positional_messages = result_messages(results(json_output(positional)))

    codes = (keyword.returncode, positional.returncode)
    expected_keyword = keyword_messages == ["rut|r"]
    only_positional = positional_messages == ['"evt"']
    print(f"P6 códigos={codes}, conteos={(len(keyword_messages), len(positional_messages))}, "
          f"clave y valor esperados={expected_keyword}, solo posicional={only_positional}")
    assert codes == (0, 0), "Revisar el escaneo de la llamada con un argumento con nombre"
    assert expected_keyword, "Revisar la interpolación de clave y valor del argumento con nombre"
    assert only_positional, "Revisar si la regla posicional captura argumentos con nombre"


def test_p07_scanned_files_and_parse_error(probe):
    write_parse_targets(probe)
    completed = probe.scan()
    code = completed.returncode
    data = json_output(completed)
    paths = scanned(data)
    errors = data.get("errors")
    if not isinstance(errors, list):
        pytest.fail("errors debe ser una lista", pytrace=False)
    broken_errors = [
        error for error in errors
        if Path(error.get("path") or error.get("location", {}).get("path") or "").name == "roto.py"
    ]
    broken_count = len(broken_errors)
    expected_paths = sorted(paths) == ["a.py", "b.py", "c.py", "roto.py"]
    print(f"P7 código={code}, rutas={len(paths)}, errores={len(errors)}, "
          f"errores del objetivo roto={broken_count}, rutas esperadas={expected_paths}")
    assert code in (0, 1), "Revisar el código de salida cuando un objetivo no se puede parsear"
    assert expected_paths, "Revisar si paths.scanned incluye el objetivo con error de parseo"
    assert broken_count == 1, "Revisar la cantidad de errores asociados al objetivo roto"

    error = broken_errors[0]
    error_type = error.get("type")
    first_type = error_type[0] if isinstance(error_type, list) and error_type else error_type
    level = error.get("level")
    type_label = first_type if isinstance(first_type, str) else type(first_type).__name__
    level_label = level if isinstance(level, str) else type(level).__name__
    partial_parsing = isinstance(error_type, list) and first_type == "PartialParsing"
    has_text_message = isinstance(error.get("message"), str)
    print(f"P7 type ({type(error_type).__name__})={type_label}, level={level_label}, "
          f"type[0] PartialParsing={partial_parsing}, message es str={has_text_message}")
    assert has_text_message, "Revisar la presencia y el tipo de errors[].message"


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
    assert codes[:2] == (0, 0), "Revisar los códigos de salida con y sin hallazgos"
    assert codes[2] >= 2, "Revisar el código de salida cuando falta la configuración"
    assert counts[0] > 0 and counts[1] == 0, "Revisar el contraste de conteos de P8"


def test_p09_nosemgrep(probe):
    write_bytes(probe.rules / "probe.yml", PYTHON_RULE)
    write_bytes(probe.targets / "probe.py", b'logger.info("x", email)  # nosemgrep: rastro.probe\n')
    normal = probe.scan()
    forced = probe.scan(flags=("--disable-nosem",))
    normal_hits = results(json_output(normal))
    forced_hits = results(json_output(forced))
    codes = (normal.returncode, forced.returncode)
    counts = (len(normal_hits), len(forced_hits))
    print(f"P9 códigos={codes}, conteos={counts}")
    assert codes == (0, 0), "Revisar el escaneo con y sin --disable-nosem"
    assert counts == (0, 1), "Revisar la supresión de hallazgos mediante nosemgrep"

    forced_hit = forced_hits[0]
    has_is_ignored = "is_ignored" in forced_hit.get("extra", {})
    found_in_normal = result_key(forced_hit) in {result_key(hit) for hit in normal_hits}
    print(f"P9 extra.is_ignored presente={has_is_ignored}, "
          f"clave en corrida normal={found_in_normal}")
    assert not has_is_ignored, "CE ahora emite is_ignored: revisar la detección de nosemgrep"
    assert not found_in_normal, "Revisar la comparación de las claves de las dos corridas"


def test_p10_absolute_paths(probe):
    write_call(probe)
    completed = probe.scan()
    code = completed.returncode
    hits = results(json_output(completed))
    paths = [hit.get("path") for hit in hits]
    absolute = sum(isinstance(path, str) and Path(path).is_absolute() for path in paths)
    separators = [separator for separator in ("\\", "/")
                  if any(isinstance(path, str) and separator in path for path in paths)]
    print(f"P10 código={code}, rutas={len(paths)}, "
          f"absolutas={absolute}, separadores={separators}")
    assert code == 0, "Revisar el escaneo con objetivo absoluto y cwd separado"
    assert len(paths) == absolute > 0, "Revisar la resolución de results[].path"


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
        setup_code = setup.returncode
        assert setup_code == 0, "Revisar la preparación del repositorio temporal"

    versioned = probe.scan()
    git_paths = scanned(json_output(versioned))
    known = [*files, "tracked.py", "untracked.py", "ignored.py"]
    print(f"P11 con Git código={versioned.returncode}, rutas={len(git_paths)}, rutas conocidas="
          f"{[name for name in known if Path(name).name in git_paths]}")
    codes = (plain.returncode, versioned.returncode)
    assert codes == (0, 0), "Revisar el escaneo con y sin un repositorio Git temporal"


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
    assert codes == [0, 0], "Revisar el emparejamiento de objetivos en semgrep --test"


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
    assert proxy.connections == 0, "Revisar el acceso a red con un token ficticio en settings"
    assert codes == (0, 0, 0), "Revisar el escaneo con ajustes y logs redirigidos"


def test_p14_scan_time(probe):
    write_parse_targets(probe)
    started = monotonic()
    completed = probe.scan(timeout=60)
    elapsed = monotonic() - started
    code = completed.returncode
    print(f"P14 código={code}, duración={elapsed:.2f} s")
    json_output(completed)
    assert code in (0, 1), "Revisar la finalización del escaneo con error de parseo"
    assert elapsed < 60, "Revisar el tiempo del escaneo de cuatro objetivos"


def test_p15_argument_interpolation_fidelity(probe):
    write_bytes(probe.rules / "probe.yml", EITHER_ARGUMENT_RULE)
    failures = []

    def check(case, passed, detail):
        if not passed:
            failures.append(f"P15{case} {detail}")

    def scan_case(case, source, suffix=".py"):
        target = probe.targets / f"p15{case}{suffix}"
        write_bytes(target, source)
        completed = probe.scan(targets=target)
        code = completed.returncode
        print(f"P15{case} código={code}")
        check(case, code == 0, "revisar el escaneo del objetivo de interpolación")
        return result_messages(results(json_output(completed)))

    messages = scan_case("a", b"logger.info(cliente.email)\n")
    print(f"P15a mensajes={messages!r}")
    check("a", messages in (["$K|cliente.email"], ["|cliente.email"]),
          "revisar la interpolación cuando $K no está ligado")

    messages = scan_case("b", b'log.info("evt", rut=cliente.rut)\n')
    expected_keyword = messages.count("rut|cliente.rut") == 1
    print(f"P15b conteo={len(messages)}, mensaje con nombre esperado={expected_keyword}")
    check("b", expected_keyword, "revisar la interpolación de argumentos con nombre")

    messages = scan_case(
        "c",
        b'logger.info({\r\n    "primera": 1,\r\n    "segunda": 2,\r\n    "tercera": 3,\r\n})\r\n',
    )
    has_keys = any(all(key in message for key in ('"primera"', '"segunda"', '"tercera"'))
                   for message in messages)
    has_crlf = any("\r\n" in message for message in messages)
    has_lf = any("\n" in message.replace("\r\n", "") for message in messages)
    print(f"P15c conteo={len(messages)}, tres claves={has_keys}, CRLF={has_crlf}, LF={has_lf}")
    check("c", has_keys, "revisar la preservación de claves en argumentos multilínea")

    messages = scan_case(
        "d", b'logger.info({"relleno": "' + b"a" * 5000 + b'", "email": "x"})\n',
    )
    lengths = [len(message) for message in messages]
    has_final_key = any("email" in message for message in messages)
    print(f"P15d longitudes={lengths}, clave final presente={has_final_key}, "
          f"fuera del intervalo 1800–2300={any(not 1800 <= length <= 2300 for length in lengths)}")
    assert lengths, "Revisar si CE emite un message para el argumento largo"
    assert all(length < 4000 for length in lengths), (
        "CE ya no trunca el message interpolado: revisar MESSAGE_CAP = 2048"
    )
    assert not has_final_key, "Revisar si el message truncado conserva la clave final"

    messages = scan_case("e", 'logger.info(teléfono_año, "ñandú")\n'.encode())
    has_identifier = any(message.endswith("|teléfono_año") for message in messages)
    has_literal = any(message.endswith('|"ñandú"') for message in messages)
    print(f"P15e conteo={len(messages)}, identificador intacto={has_identifier}, "
          f"literal intacto={has_literal}")
    check("e", has_identifier and has_literal, "revisar la fidelidad de caracteres no ASCII")

    messages = scan_case("f", b'logger.info(a | b)\nlog.info("e", flags=a | b)\n')
    named_pipe_message = "flags|a | b"
    positional_pipe = any(message.endswith("|a | b") and message != named_pipe_message
                          for message in messages)
    keyword_pipe = named_pipe_message in messages
    print(f"P15f conteo={len(messages)}, barra en posicional={positional_pipe}, "
          f"barra en argumento con nombre={keyword_pipe}")
    check("f", positional_pipe and keyword_pipe, "revisar si se conserva | dentro de $ARG")

    messages = scan_case("g", b"logger.info(x, x)\n")
    one_message = messages in (["$K|x"], ["|x"])
    print(f"P15g conteo={len(messages)}, mensaje esperado={one_message}")
    check("g", one_message, "revisar la deduplicación de argumentos idénticos")

    messages = scan_case("h", b"console.log(usuario, correo);\nconsole.log(usuario, $K);\n", ".js")
    print(f"P15h mensajes={messages!r}, interpolación recursiva={'usuario' in messages}, "
          f"referencia literal preservada={'$K' in messages}")

    messages = scan_case(
        "i", b'logger.info("12.345.678-5")\nlog.info("e", rut="12.345.678-5")\n',
    )
    positional_rut = any(message in ('$K|"12.345.678-5"', '|"12.345.678-5"')
                         for message in messages)
    keyword_rut = 'rut|"12.345.678-5"' in messages
    print(f"P15i valor tipo RUT en posicional={positional_rut}, "
          f"en argumento con nombre={keyword_rut}")
    check("i", positional_rut and keyword_rut,
          "el valor tipo RUT no llegó al mensaje, revisar la política de privacidad")

    assert not failures, "\n".join(failures)


@pytest.mark.skipif(sys.platform != "win32", reason="Firma de temporales exclusiva de Windows")
def test_p16_long_windows_temp_path(probe, tmp_path):
    write_call(probe)
    temp_dir = tmp_path / ("t" * max(1, 99 - len(str(tmp_path))))
    temp_dir.mkdir()
    temp_overrides = {"TMP": str(temp_dir), "TEMP": str(temp_dir)}
    temp_length = len(temp_overrides["TMP"])
    signature_message = "la firma de TMP largo cambió: revisar SemgrepTempPathTooLong del runner"
    assert temp_length >= 100, signature_message
    completed = probe.scan(overrides=temp_overrides)
    code = completed.returncode
    try:
        json.loads(completed.stdout)
    except ValueError:
        valid_json = False
    else:
        valid_json = True
    has_socketpair = b"socketpair" in completed.stderr
    print(f"P16 código={code}, longitud del temporal={temp_length}, "
          f"stdout JSON válido={valid_json}, stderr contiene socketpair={has_socketpair}")
    assert code == 2, signature_message
    assert not valid_json, signature_message


@pytest.mark.semgrep
def test_p17_broken_yaml_alongside_packaged_rules(probe):
    for rule in RULES_DIR.glob("*.yml"):
        write_bytes(probe.rules / rule.name, rule.read_bytes())
    write_bytes(probe.rules / "broken.yml", b"rules: [\n")
    write_bytes(probe.targets / "target.py", b"logger.info(email)\n")
    code = probe.scan().returncode
    assert code != 0, "Una regla YAML rota debe hacer fallar el escaneo"


@pytest.mark.semgrep
def test_p18_binary_python_counts_as_parse_error(probe):
    write_bytes(probe.targets / "binary.py", b"\x00\xff\x00\xff\n")
    completed = probe.scan(config=RULES_DIR)
    assert completed.returncode == 0, "El error de un archivo no debe abortar el escaneo"
    assert _count_errors(json_output(completed).get("errors")).parse == 1
