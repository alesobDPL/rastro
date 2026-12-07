# F5 · Plan de implementación: escaneo de código con Semgrep

Estado: **Aprobado** el 2026-12-06. El propietario decidió DN-1 (aislar el estado de Semgrep), DN-2 (leer `$K` si P6 lo exige) y DN-3 (aceptar y documentar las exclusiones por defecto si P11 las confirma), las tres como las recomienda el plan, y autorizó instalar Semgrep 1.188.0 en `.venv`. Las decisiones de margen DP1–DP12 las aprobó Claude según la instrucción del propietario para F5. Redactado como Propuesto el 2026-12-06 por el subagente Opus.

- **Objetivo:** `rastro scan-code RUTA` localiza datos personales que llegan a logs y a SDKs de terceros en Python y JavaScript/TypeScript, entrega un `CodeScan` v1 sin código fuente, se mide contra un repo de ejemplo sembrado y aparece en los reportes de F3.
- **Arquitectura:** Semgrep CE solo localiza el sumidero y liga cada argumento como `$ARG` (enfoque A, D10). rastro lee únicamente el rango de bytes de `$ARG`, extrae nombres con un tokenizador propio y los clasifica con `detect_column` de F1 (umbral 0,6), con `--inventory` y la regla de objetos completos. Nada del texto de Semgrep ni del código llega a la salida.
- **Stack:** Python ≥ 3.11, Typer, Pydantic 2, Jinja2, PyYAML, Semgrep CE (extra `rastro[code]`), pytest y ruff.
- **Spec:** [2026-12-06-escaneo-codigo-semgrep-design.md](../specs/2026-12-06-escaneo-codigo-semgrep-design.md) (Aprobado 2026-12-06). D1–D9 están aprobadas y D10–D15 resueltas. Este plan no las reabre.

## Restricciones globales

- **Codex** implementa cada tarea como un encargo autocontenido. Puede haber hasta 3 encargos en paralelo y, dentro de un lote, ninguno comparte archivo con otro. Se aplica AGENTS.md: la prueba va primero, solo se tocan los archivos permitidos, Codex no hace commit y no edita `docs/`.
- **Antes de lanzar encargos**, este plan aprobado se versiona en la rama `feat/escaneo-codigo`, porque Codex no ve documentos sin commit. Tampoco ve `docs/privado/`: ningún encargo puede depender de esa carpeta.
- **F5 no usa base de datos.** Ninguna tarea necesita Docker, PostgreSQL ni MySQL. El sandbox de Codex no tiene Docker y eso no afecta a F5. Las pruebas con la marca `integration` o `mysql` no se tocan.
- **Semgrep en el sandbox de Codex:** Claude lo instala antes del lote 0, con el sí del propietario porque es una descarga de unos 61 MB. Se usa `semgrep==1.188.0` en el entorno del proyecto.
  - Si el sandbox impide ejecutarlo (sin red o sin escritura en el home), las pruebas con la marca `semgrep` se saltan en Codex.
  - En ese caso las corren Claude en Windows y la CI en Linux. El encargo debe informar qué pruebas se saltaron.
- **Privacidad:** ningún texto de código fuente, literal, línea, mensaje de Semgrep ni ruta absoluta sale en el JSON, la salida estándar, stderr, los reportes ni los informes de Codex. Solo salen nombres normalizados que validan `^[a-z0-9_]{1,64}$`.
- **Suite y contrato existentes:**
  - Sin cambios en `src/rastro/models.py`, `schemas/scan-v*.schema.json` ni las pruebas existentes.
  - La única prueba de apoyo que cambia es `tests/conftest.py`: la tarea T3 le agrega un fixture.
  - El reporte de base sin `--code` debe quedar idéntico byte a byte. Lo garantiza el golden de T3.
- **Reglas:** 100 % propias. No se copia ninguna regla del registro de Semgrep, porque su licencia (Semgrep Rules License v1.0) prohíbe redistribuirlas.
- **Sin merge a `main`, push ni publicación** sin un sí explícito del propietario.

## Comandos

| Para qué | Comando |
| --- | --- |
| Suite completa | `python -m pytest` |
| Solo pruebas que requieren Semgrep | `python -m pytest -m semgrep` |
| Unitarias del módulo | `python -m pytest tests/unit/code` |
| Lint | `ruff check .` |
| Exportar el schema | `python -m rastro.code.models` (escribe `schemas/code-scan-v1.schema.json`) |
| Pruebas nativas de reglas | `semgrep --test --config src/rastro/code/rules tests/semgrep/rule_targets` (forma exacta según el spike, P12) |
| Escaneo del ejemplo | `rastro scan-code eval/code_sample -o eval/results/code.json` |
| Evaluación | `python -m eval.evaluate_code eval/results/code.json eval/code_sample` |

## Review Focus

Claude revisa estos puntos en cada lote y Opus los revisa en la revisión final.

1. **Fuga de texto:**
   - `runner` descarta `extra.lines`, `message`, `abstract_content`, `fix` y el texto de `errors[]`.
   - Ninguna excepción ni mensaje incluye código, stderr de Semgrep o rutas absolutas.
   - `names` sale solo de identificadores normalizados.
2. **Subproceso:**
   - Se llama con una lista de argumentos, sin shell, con `cwd` en un temporal propio.
   - `--config` es siempre la ruta absoluta de las reglas empaquetadas y nunca `auto`.
   - El entorno se sanea según §7.3 (y DN-1 si se aprueba). Hay un tiempo máximo global.
3. **Lectura de rangos:**
   - Toda ruta se resuelve y debe quedar dentro de la raíz.
   - Se rechazan los enlaces simbólicos, incluido un directorio padre que sea enlace.
   - El tope es de 4 KB.
   - El texto vive solo en memoria.
4. **Reportes:**
   - Hay autoescape y ningún `|safe` sobre datos.
   - Markdown se escapa con `_escape` de F3, y el CSV con `_safe_cell` contra inyección de fórmulas.
   - El reporte de base sin `--code` queda idéntico.
5. **Contrato:**
   - `CodeScan` con `extra="forbid"`.
   - Orden estable de los hallazgos.
   - Los invariantes del resumen se validan.
   - El schema exportado coincide con el versionado.
6. **Medición honesta:**
   - `eval/code_sample/holdout/**` no cambia tras T10 (manifiesto con hash).
   - Las reglas no se ajustan mirando el holdout.
7. **Códigos de salida de D7** y mensajes en español exactos.
8. **Inventario:** solo amplía, nunca quita hallazgos. Guarda el sha256 y la cantidad de nombres, nunca los nombres.

## Resultados del spike

**Pendiente.** Claude anota aquí y en la bitácora las respuestas a P1–P14 (T1) después de confirmarlas en Windows. Hasta entonces, ningún encargo del lote 1 se lanza.

---

## Lote 0 · Spike, contrato y archivos compartidos

### Tarea T1 · Spike de Semgrep (Codex; Claude confirma en Windows)

**Lecturas del encargo:**
- este plan (§ Restricciones globales y esta tarea);
- spec §7.3, §7.4 y §13;
- `pyproject.toml`.

**Files:**
- Create (test): `tests/semgrep/test_spike.py`. Es el único archivo. Las reglas de sondeo y los archivos objetivo se escriben como bytes dentro de `tmp_path` para evitar la normalización de fin de línea de git y el lint de ruff.

**Interfaces:**
- Consume `semgrep` 1.188.0 instalado en el entorno.
- Localiza el binario igual que §7.3: primero `<sys.prefix>/Scripts/semgrep.exe` o `<sys.prefix>/bin/semgrep`, después `shutil.which("semgrep")`.
- Todas las pruebas del archivo llevan `pytest.mark.skipif(binario ausente, reason="Semgrep no está instalado")`. No usan la marca `semgrep`, que registra T3 en paralelo.
- Produce pruebas permanentes que fijan el comportamiento de la versión mínima. Si una actualización de Semgrep lo cambia, la CI lo detecta.

**Preguntas que el spike responde.** Cada pregunta es una prueba con el resultado esperado. Si la prueba falla, el encargo informa lo observado (estructura y campos, nunca contenido de código) y no «arregla» la expectativa.

| # | Pregunta | Prueba y resultado esperado |
| --- | --- | --- |
| P1 | ¿Instala y corre? | `semgrep --version` sale con código 0 en menos de 60 s y la salida contiene `1.188.0` |
| P2 | ¿Acepta los argumentos de §7.3? | `semgrep scan --config <dir> --json --metrics=off --disable-version-check --quiet --no-rewrite-rule-ids --timeout 30 --max-target-bytes 1MB <dir_objetivo>` sale con código 0 y el JSON tiene las claves `results`, `errors` y `paths` |
| P3 | ¿Hay llamadas de red con reglas locales? | Dos variantes, ambas con el entorno saneado de §7.3. (a) `HTTP_PROXY`/`HTTPS_PROXY`/`http_proxy`/`https_proxy` apuntan a `127.0.0.1:<puerto cerrado>`: código 0 y los mismos `results` que sin proxy. (b) Apuntan a un servidor TCP local de la prueba que solo cuenta conexiones: **0 conexiones** *(decisión de Claude/Opus: el proxy que registra prueba más que el puerto cerrado)* |
| P4 | ¿Cómo sale la ubicación de `$ARG`? | Regla `$L.info(..., $ARG, ...)` sobre un archivo UTF-8 con CRLF y un comentario `# ñandú café` antes de la llamada `logger.info("x", cliente.email)`. `extra.metavars["$ARG"]` trae `start`/`end` con `line`, `col` y `offset`, y `datos[start.offset:end.offset] == b"cliente.email"` (offsets en bytes) |
| P5 | ¿Varios `$ARG` en una llamada? | `logger.info("%s %s", rut, email)` con la regla de P4. Se cuenta cuántos resultados salen. Esperado: 3 (uno por argumento). Si sale 1 (deduplicación por rango), se repite con `$ARG` dentro de `message` y se informa cuál forma da uno por argumento |
| P6 | ¿Argumentos con nombre? | `log.info("evt", rut=r)` con `$L.info(..., $ARG, ...)` y con `$L.info(..., $K=$ARG, ...)`. Se informa si `$ARG` liga `rut=r` completo o solo `r`, y si `$K` trae `start`/`end`/`offset` |
| P7 | ¿Archivos analizados y errores? | Un directorio con 3 archivos válidos y `roto.py` (`def (:`). `paths.scanned` lista 4 rutas. `errors[]` trae una entrada para `roto.py`; se informan los valores de `type` y `level` (nunca `message`). Esperado: código 0 o 1 con un JSON válido |
| P8 | ¿Códigos de salida? | Código 0 con hallazgos y sin hallazgos. Con `--config` a una ruta inexistente: código ≥ 2 |
| P9 | ¿`nosemgrep`? | `logger.info("x", email)  # nosemgrep: rastro.probe`. Sin `--disable-nosem`: 0 resultados. Con `--disable-nosem`: 1 resultado con `extra.is_ignored == true` |
| P10 | ¿Rutas? | Con el objetivo absoluto y `cwd` en otro temporal, `results[].path` es absoluto. Se informa el separador en Windows (`\` o `/`) |
| P11 | ¿Exclusiones por defecto? | Archivos en `tests/x.py`, `node_modules/y.js` y `app/z.py`, sin `.semgrepignore`: se informa cuáles aparecen en `paths.scanned`. Se repite dentro de un repo git con un archivo sin versionar y otro ignorado por `.gitignore` |
| P12 | ¿`semgrep --test` con objetivos fuera del directorio de reglas? | `semgrep --test --config <tmp>/rules <tmp>/targets` con `rules/probe.yml`, `targets/probe.py` (`# ruleid: rastro.probe` y `# ok: rastro.probe`) y `targets/probe.ts`. Código 0. Se informa la regla de emparejamiento por nombre y si un directorio llamado `tests/` en la ruta de los objetivos lo afecta |
| P13 | ¿Qué escribe Semgrep fuera de `cwd`? | Con `HOME`, `USERPROFILE` y `XDG_CONFIG_HOME` apuntando a `<tmp>/home`: se listan los archivos creados allí. Se repite con `SEMGREP_SETTINGS_FILE=<tmp>/priv/settings.yml` y `SEMGREP_LOG_FILE=<tmp>/priv/semgrep.log` y se informa si se respetan. Con un `settings.yml` que contiene `api_token: rastro-falso` en el home de la prueba y el proxy de P3(b): **0 conexiones** |
| P14 | ¿Tiempo? | El escaneo de P7 tarda menos de 60 s (se informa la duración) |

**Pasos:**
1. Escribir las 14 pruebas. Las reglas de sondeo usan ids `rastro.probe*` con `languages: [python]` y `[javascript, typescript]`.
2. Ejecutar `python -m pytest tests/semgrep/test_spike.py -v`.
3. Informar en el encargo una tabla P1–P14 con el resultado y lo observado: nombres de campos y tipos, conteos, códigos de salida y separadores. Nunca contenido de código.
4. `ruff check tests/semgrep/test_spike.py`.
5. No tocar otros archivos.

**Después del encargo (Claude):**
- corre el mismo archivo en Windows;
- si hay WSL, corre P3 con `strace -f -e trace=connect` como evidencia extra;
- anota los resultados en § Resultados del spike.

**Criterios de aceptación:** las 14 pruebas existen, la tabla P1–P14 está completa y `ruff` queda limpio. Una prueba fallida no invalida el encargo: es un dato. Lo que cuenta es la política de abajo.

**Política si el spike falla** (la aplica Claude, sin inventar alternativas fuera del spec):

| Resultado | Qué pasa | Quién decide |
| --- | --- | --- |
| P3 o la variante con token de P13 detecta **cualquier** conexión, o el escaneo no termina con el proxy cerrado | **Alto de F5** (antiobjetivo §4). No se lanza el lote 1 | Opus dictamina y el propietario elige entre las alternativas del spec: Opengrep (alternativa de D2) o analizador propio con `ast` (enfoque C, alternativa de D1) |
| P4 sin ubicación de `$ARG` (ni offset ni línea y columna) | **Alto de F5**: el enfoque A depende de esa ubicación | Opus y el propietario |
| P4 con línea y columna pero sin offset, o con offset en caracteres | Se sigue. T6 calcula los bytes desde línea y columna o convierte los caracteres; Claude ajusta el encargo de T6 | Claude (margen) |
| P2 rechaza un argumento de §7.3 | Pausa de T6 y T11. Usar solo la variable de entorno equivalente reduce las «tres vías» de §7.3 | El propietario, con la recomendación de Claude |
| P1 falla solo en Windows | No es un alto. Linux (CI) es la referencia, se sigue y se documenta WSL/Docker como vía (CA8) | Claude informa al propietario |
| P5, P10, P11, P12 o P14 difieren de lo esperado | Se sigue. Claude ajusta la forma de las reglas (T5), la normalización de rutas (T6) o el comando de `--test` | Claude (margen) |
| P6: `$ARG` no incluye la clave y `$K` sí trae ubicación | Se sigue. Leer el rango de `$K` es DN-2 | El propietario (DN-2) |
| P9 sin `extra.is_ignored` | Pausa de T6: no hay forma de contar `nosemgrep_ignored` sin leer más código que los rangos de `$ARG` | Opus y el propietario |
| P13: Semgrep no respeta las variables de archivos | DN-1 pasa a la alternativa (redirigir `HOME`/`USERPROFILE`/`XDG_CONFIG_HOME` solo para el subproceso) | El propietario (DN-1) |

### Tarea T2 · Contrato `CodeScan` v1 (Codex)

**Lecturas del encargo:**
- spec §7.7 y §7.9;
- `src/rastro/models.py`, solo como patrón (`_ContractModel`, `export_json_schema`, `__main__`);
- `tests/unit/test_contract_v4.py`, como patrón de la prueba del schema.

**Files:**
- Create: `src/rastro/code/__init__.py` (vacío), `src/rastro/code/models.py` y `schemas/code-scan-v1.schema.json` (generado con `python -m rastro.code.models`).
- Create (test): `tests/unit/code/test_models.py`.

**Interfaces (Produces):** todas en `rastro.code.models`.
- `SCHEMA_VERSION = "1"`.
- Enums `StrEnum`:
  - `CodeFindingKind`: `pii_in_logs`, `pii_to_third_party`.
  - `Sink`: `logging`, `console`, `print`, `segment`, `mixpanel`, `posthog`, `sentry`, `amplitude`, `gtag`, `meta_pixel`, `data_layer`.
  - `Language`: `python`, `javascript`, `typescript`.
  - `MatchedAs`: `name`, `inventory`, `whole_object`.
- Modelos con `ConfigDict(extra="forbid", hide_input_in_errors=True)`, en una base propia `_CodeContract`:
  - `CodeSource(root_name: str)`, con largo de 1 a 255.
  - `InventoryRef(sha256: str, patrón ^[0-9a-f]{64}$; names: int ≥ 0)`.
  - `CodeSettings(semgrep_version: str; rules_sha256: str, patrón hex 64; languages: list[Language]; excluded: list[str]; inventory: InventoryRef | None)`.
  - `FilesWithErrors(parse, timeout, other: int ≥ 0)`.
  - `ByCategory(pii_in_logs, pii_to_third_party: int ≥ 0)`.
  - `CodeSummary(files_scanned, files_with_errors, findings, by_category, sensitive_findings, nosemgrep_ignored)`.
  - `CodeFinding`:
    - `rule_id`: patrón `^rastro\.(python|js)\.[a-z0-9_]+$`;
    - `kind`, `sink`, `path`, `line_start` (≥ 1), `line_end` (≥ `line_start`) y `language`;
    - `data_categories`: `list[Category]` de `rastro.models`, mínimo 1 y sin repetidos;
    - `sensitive` y `confidence` (de 0 a 1);
    - `matched_as`;
    - `names`: lista de máximo 5, cada uno con `^[a-z0-9_]{1,64}$` y sin repetidos;
    - `recommendations`: lista de ids con `^[a-z_]{1,64}$`.
  - `CodeScan`:
    - `kind: Literal["code"]` y `schema_version: Literal["1"]`;
    - `rastro_version: str`, `started_at: datetime` y `finished_at: datetime`;
    - `source`, `settings`, `summary` y `findings: list[CodeFinding]`;
    - `recommendations: list[rastro.models.Recommendation]`, reutilizado sin modificar `models.py`.
    - Métodos `to_json() -> str` (`indent=2`) y `from_json(text) -> CodeScan`.
- Validadores de `CodeFinding.path`: relativa con «/», no vacía, sin `/` inicial, sin `\`, sin segmentos `..`, `.` ni vacíos y sin prefijo de unidad `^[A-Za-z]:`.
- Validadores de `CodeScan` *(decisión de Claude/Opus: invariantes que el schema no expresa)*:
  - `summary.findings == len(findings)`;
  - `by_category` suma `findings` y coincide por `kind`;
  - `sensitive_findings` es el número de hallazgos con `sensitive`;
  - `findings` está ordenado por `(path, line_start, rule_id)`;
  - los ids de `recommendations` son únicos y cubren todos los ids citados por los hallazgos (y solo esos).
- `export_json_schema(path: Path) -> None`, igual que en `models.py`. `if __name__ == "__main__":` exporta a `schemas/code-scan-v1.schema.json`.

**Pasos:**
1. Escribir `tests/unit/code/test_models.py` con estos casos:
   - un `CodeScan` mínimo válido (0 hallazgos) y otro con 2 hallazgos (`app/a.py:3` `pii_in_logs`, `web/b.ts:7` `pii_to_third_party`) que pasan ida y vuelta por `to_json`/`from_json`;
   - rechazos:
     - campo extra `evidence` en `CodeFinding`;
     - `names=["Rut"]`, `["a"*65]` o 6 nombres;
     - `path` igual a `/abs.py`, `a\\b.py`, `a/../b.py`, `C:/x.py` o `./a.py`;
     - `kind="code2"` y `schema_version="2"`;
     - hallazgos desordenados;
     - `summary.findings` incoherente;
     - un id de recomendación citado y ausente del nivel superior;
   - el schema exportado (normalizando CRLF) es igual a `schemas/code-scan-v1.schema.json`;
   - ninguna propiedad del schema, a cualquier profundidad, se llama `evidence`, `lines`, `snippet`, `code` ni `message`;
   - `CodeScan.from_json` de un `Scan` v4 válido (construido con `tests/unit/report/scans.make_scan`) falla.
2. Ejecutar y ver que fallan.
3. Implementar `models.py` y exportar el schema.
4. Ejecutar `python -m pytest tests/unit/code/test_models.py tests/unit/test_contract_v4.py tests/unit/test_models.py` y `ruff check .`.
5. Informar.

**Criterios de aceptación:** las pruebas pasan, el schema v4 queda intacto y `models.py` no cambia.

### Tarea T3 · Archivos compartidos y red de seguridad (Codex)

**Lecturas del encargo:**
- este plan;
- `pyproject.toml`, `.github/workflows/ci.yml` y `tests/conftest.py`;
- `src/rastro/risk/recommendations.yml` (formato);
- `tests/unit/report/scans.py`, `tests/unit/test_packaging.py` y `src/rastro/report/command.py`.

**Files:**
- Modify:
  - `pyproject.toml`: extra `code = ["semgrep>=1.188.0,<2"]`, marca `"semgrep: pruebas que requieren Semgrep"` y `[tool.ruff] extend-exclude = ["eval/code_sample", "tests/semgrep/rule_targets"]`.
  - `.github/workflows/ci.yml`: instalar `.[dev,code]` en lugar de `.[dev]` y agregar un paso `semgrep --version` antes de `pytest`.
  - `tests/conftest.py`: agregar el fixture de sesión `semgrep_bin() -> Path`. Localiza el binario como §7.3 y, si no está, llama a `pytest.skip("Semgrep no está instalado")`.
- Create:
  - `src/rastro/code/recommendations.yml`, con el texto exacto de abajo.
  - `tests/unit/report/golden/base_report.html`, `base_report.md` y `base_report.csv`.
- Create (test): `tests/unit/report/test_base_report_golden.py` y `tests/unit/code/test_recommendations_data.py`.

**Texto de `recommendations.yml`** (spec §7.7, mismo estilo que F3):

```yaml
- id: redact_logs
  title: No registres el objeto completo
  text: Registra un identificador interno o enmascara el dato antes de escribirlo en el log.
- id: log_allowlist
  title: Usa una lista de campos permitidos
  text: Configura el formateador de logs para que solo escriba los campos permitidos.
- id: review_third_party
  title: Revisa el envío al proveedor
  text: Envía al proveedor un identificador seudónimo en vez del dato y revisa el contrato de encargo de tratamiento.
- id: sensitive_out_of_logs
  title: Saca los datos sensibles de los logs
  text: No registres datos sensibles ni de menores; si necesitas trazabilidad, registra solo un identificador interno.
```

**Golden del reporte de base** *(decisión de Claude/Opus: congela hoy el byte a byte que exige §7.8 antes de tocar `report/`)*:
1. Construir tres escaneos con los helpers de `tests/unit/report/scans.py`:
   - `make_scan(make_table())`;
   - un escaneo con dos tablas, una de ellas con una columna llamada `ODD_NAME`;
   - un escaneo sin tablas.
2. Generar con `CliRunner` y `rastro report` los formatos HTML, MD y CSV del segundo escaneo, y HTML del primero y del tercero.
3. Guardar los archivos en `tests/unit/report/golden/`, uno por combinación, desde el `main` actual sin cambios en `report/`.
4. La prueba compara bytes, normalizando `\r\n` → `\n` en ambos lados. En el CSV además exige que la salida real use CRLF.

**Pasos:**
1. Escribir las pruebas:
   - el golden se compara contra los archivos;
   - `recommendations.yml` carga con `yaml.safe_load` y tiene exactamente esos 4 ids, únicos, con `title` y `text` no vacíos;
   - el archivo está en las fuentes del wheel (mismo método que `test_report_data_in_wheel_sources`, en un archivo nuevo);
   - el fixture `semgrep_bin` se salta si se fuerza un `sys.prefix` y un `PATH` vacíos.
2. Generar el golden.
3. Ejecutar `python -m pytest` (suite completa) y `ruff check .`.
4. `python -m pip install -e ".[dev,code]"` lo corre Claude, no Codex.
5. Informar.

**Criterios de aceptación:**
- la suite completa queda verde y ninguna prueba existente se modificó;
- el golden pasa sobre el `main` actual;
- `ruff` queda limpio con las exclusiones nuevas.

---

## Lote 1 · Reglas, ejecución y extracción

Empieza solo cuando § Resultados del spike está anotado y la política no marcó un alto. Claude actualiza en cada encargo lo que el spike fijó: forma de `$ARG`, offsets, `--disable-nosem`, separadores y comando de `--test`.

### Tarea T5 · Reglas empaquetadas y sus pruebas nativas (Codex)

**Lecturas del encargo:**
- spec §7.4 (tabla de sumideros) y §7.9;
- § Resultados del spike (P4–P6, P9 y P12).

**Files:**
- Create:
  - `src/rastro/code/rules/python.yml`
  - `src/rastro/code/rules/javascript.yml`
  - `tests/semgrep/rule_targets/python.py`
  - `tests/semgrep/rule_targets/javascript.js`
  - `tests/semgrep/rule_targets/javascript.ts` (nombres según P12)
- Create (test):
  - `tests/semgrep/test_rules.py`, con la marca `semgrep`. Corre el comando de `--test` y exige código 0.
  - `tests/unit/code/test_rules_data.py`, sin Semgrep: carga los YAML y comprueba ids, metadatos, `$ARG`, ausencia de solapes declarados y que los archivos estén en las fuentes del wheel.

**Interfaces (Produces):**
- **Ids** *(decisión de Claude/Opus)*:
  - Python: `rastro.python.logging` (`logging.<nivel>` y `$L.<nivel>`), `rastro.python.print`, `rastro.python.segment`, `rastro.python.mixpanel`, `rastro.python.posthog` y `rastro.python.sentry`.
  - JS/TS: `rastro.js.console`, `rastro.js.logger` (pino y winston, con `pattern-not` de `console.*`), `rastro.js.segment`, `rastro.js.mixpanel`, `rastro.js.posthog`, `rastro.js.sentry`, `rastro.js.amplitude`, `rastro.js.gtag`, `rastro.js.meta_pixel` (`fbq`) y `rastro.js.data_layer`.
- Cada regla tiene `metadata.rastro_category` (`pii_in_logs` o `pii_to_third_party`) y `metadata.sink` (un valor de `Sink`). También tiene un `message` fijo, sin metavariables salvo `$ARG` si P5 lo exigió, y `severity: INFO`.
- Las reglas JS declaran `languages: [javascript, typescript]`, salvo que P12 indique otra forma.
- **Sin solapes:** cada llamada coincide con una sola regla. `rastro.python.mixpanel` excluye `analytics.*` y `posthog.*`, y `rastro.js.logger` excluye `console.*`. Los objetivos llevan casos `ok:` que lo prueban.
- Objetivos (sintéticos, datos inventados):
  - al menos un `ruleid:` por cada sumidero de la tabla §7.4;
  - al menos un `ok:` por regla (por ejemplo `analytics.page()` sin argumentos en Python, `console.log` en un archivo con `pattern-not`, o `mi_log(email)`);
  - un caso `# nosemgrep` según P9;
  - `.jsx` y `.tsx` si P12 lo permite.

**Pasos:**
1. Escribir las pruebas.
2. Escribir las reglas.
3. Ejecutar `python -m pytest tests/semgrep/test_rules.py tests/unit/code/test_rules_data.py -v` y `ruff check .`.
4. Informar.

**Criterios de aceptación:**
- `semgrep --test` sale con código 0 en Linux (CI) y lo confirma Claude en Windows;
- todas las reglas tienen `rastro_category` y `sink` válidos;
- no queda ningún id fuera del prefijo `rastro.`.

### Tarea T6 · Runner de Semgrep (Codex)

**Lecturas del encargo:**
- spec §7.2 (códigos de salida) y §7.3 completa;
- § Resultados del spike;
- `src/rastro/code/models.py` (T2).

**Files:**
- Create: `src/rastro/code/runner.py`.
- Create (test): `tests/unit/code/test_runner.py`, sin Semgrep: usa JSON de prueba y `subprocess.run` simulado.

**Interfaces (Produces):** todas en `rastro.code.runner`.
- Constantes:
  - `MIN_SEMGREP_VERSION = (1, 188, 0)`;
  - `RULES_DIR: Path`, el directorio `rules` junto al módulo;
  - `RANGE_CAP = 4096`;
  - `GLOBAL_TIMEOUT_S = 300`.
- Excepciones:
  - `SemgrepNotFound`;
  - `SemgrepTooOld(version: str)`;
  - `SemgrepFailed(returncode: int)`, cuyo `str` no incluye stderr;
  - `SemgrepTimeout`.
- Funciones de localización y versión:
  - `find_semgrep() -> Path | None`, con el orden de §7.3;
  - `semgrep_version(binary: Path) -> str`, que lanza `SemgrepTooOld` si la versión es menor que la mínima.
- `build_args(binary, rules_dir, target, excludes) -> list[str]` devuelve exactamente `[binary, "scan", "--config", str(rules_dir.resolve()), "--json", "--metrics=off", "--disable-version-check", "--quiet", "--no-rewrite-rule-ids", "--timeout", "30", "--max-target-bytes", "1MB"]`. Además:
  - agrega `"--disable-nosem"` si P9 lo confirmó *(decisión de Claude/Opus: es la única forma de contar `nosemgrep_ignored` sin leer más código)*;
  - agrega `["--exclude", p]` por cada patrón;
  - termina con `str(target)`.
- `build_env(base: Mapping[str, str], private_dir: Path) -> dict[str, str]`:
  - copia `base`;
  - elimina `SEMGREP_APP_TOKEN`, `SEMGREP_RULES` y toda clave que empiece con `SEMGREP_REPO_`;
  - fija `SEMGREP_SEND_METRICS=off` y `SEMGREP_ENABLE_VERSION_CHECK=0`;
  - con DN-1 aprobada, además elimina toda otra `SEMGREP_*` y fija `SEMGREP_SETTINGS_FILE` y `SEMGREP_LOG_FILE` dentro de `private_dir` (o la alternativa de P13).
- `rules_sha256(rules_dir) -> str`: sha256 de la concatenación, en orden por nombre, de `nombre + "\0" + bytes` de cada `*.yml` *(decisión de Claude/Opus)*.
- `RawMatch` (dataclass congelada):
  - `rule_id`, `kind: CodeFindingKind` y `sink: Sink`, tomados de `extra.metadata`;
  - `language: Language`, por la extensión: `.py`; `.js`, `.jsx`, `.mjs` y `.cjs`; `.ts` y `.tsx`;
  - `path` (relativa con «/») y `line_start`/`line_end` de la llamada;
  - `call_start` (offset de la llamada) y `arg_start`/`arg_end` (bytes);
  - `key_start`/`key_end` (bytes o `None`, solo con DN-2 aprobada);
  - `ignored: bool`.
- `SemgrepOutput`: `files_scanned: int`, `errors: FilesWithErrors` y `matches: list[RawMatch]`.
- `parse_output(raw: bytes, root: Path) -> SemgrepOutput`:
  - usa solo `check_id`, `path`, `start`/`end`, `extra.metadata`, `extra.metavars["$ARG"]` (`start`/`end`), `extra.is_ignored`, `paths.scanned` y el `type` de `errors[]`;
  - cuenta `errors[]` por archivo distinto en `parse`, `timeout` u `other` según el mapeo de P7;
  - descarta los resultados con metadatos fuera de los enums, extensión desconocida, sin `$ARG` o con ruta fuera de `root`;
  - lanza `ValueError` sin texto del JSON si el JSON es inválido.
- `run_semgrep(root: Path, target: Path, *, excludes: Sequence[str]) -> SemgrepOutput`:
  - crea un `TemporaryDirectory` propio para `cwd` y `private_dir`;
  - llama a `subprocess.run(args, cwd=…, env=…, capture_output=True, timeout=GLOBAL_TIMEOUT_S, shell=False, check=False)`;
  - con `TimeoutExpired` lanza `SemgrepTimeout`;
  - si el JSON es inválido y el código es ≥ 1, lanza `SemgrepFailed(code)`;
  - nunca devuelve ni registra stderr.
- `read_range(root: Path, rel_path: str, start: int, end: int) -> str | None`:
  - resuelve `root / rel_path`;
  - devuelve `None` si la ruta sale de `root.resolve()`, si algún componente desde `root` es un enlace simbólico o si no es un archivo;
  - lee como máximo `RANGE_CAP` bytes desde `start` *(decisión de Claude/Opus: un `$ARG` mayor se trunca en lugar de descartarse)*;
  - decodifica con UTF-8 y `errors="replace"`.

**Pruebas con valores concretos:**
- `build_args` contiene `--metrics=off` y `--disable-version-check`. No contiene `auto` en ningún elemento. `--config` va seguido de una ruta absoluta existente. El objetivo es el último elemento y `["--exclude", "vendor/**"]` aparece cuando se pasa.
- `build_env`:
  - recibe `SEMGREP_APP_TOKEN=tok`, `SEMGREP_RULES=p/x`, `SEMGREP_REPO_URL=u` y `PATH=…`;
  - devuelve `PATH` intacto, sin esas tres claves y con `SEMGREP_SEND_METRICS == "off"` y `SEMGREP_ENABLE_VERSION_CHECK == "0"`.
- `parse_output` con un JSON de prueba:
  - 2 resultados válidos, uno con `is_ignored`;
  - `extra.lines`, `message`, `abstract_content` y `fix` con el texto `CANARIO-7f3a` y una línea completa;
  - `errors[]` con `message` que contiene `CANARIO-7f3a`, un error de tipo parse y otro timeout;
  - `paths.scanned` de 5 archivos;
  - el resultado: `files_scanned == 5`, `errors == FilesWithErrors(parse=1, timeout=1, other=0)`, 2 `RawMatch` con un solo `ignored` y `"CANARIO-7f3a" not in repr(output)`.
- `run_semgrep` con `subprocess.run` simulado:
  - código 2, stdout vacío y stderr `CANARIO-7f3a` → `SemgrepFailed`, y el canario no aparece en `str(exc)` ni en `repr(exc)`;
  - con `TimeoutExpired` → `SemgrepTimeout`;
  - se verifica `shell=False`, que `cwd` no es `root` y que `env` sale de `build_env`.
- `read_range`:
  - `../fuera.py` → `None`;
  - un enlace simbólico a un archivo dentro de la raíz → `None` (se salta en Windows si no se puede crear el enlace);
  - un directorio padre que es enlace → `None`;
  - un rango de 10 000 bytes → texto de 4096 bytes;
  - un archivo con `ñ` y CRLF → el texto exacto del rango en bytes.
- `semgrep_version`: la salida `1.187.9` → `SemgrepTooOld`; `1.188.0` → `"1.188.0"`.
- `find_semgrep`: con `sys.prefix` y `PATH` simulados, prefiere el binario del entorno sobre el del `PATH`.

**Pasos:** las pruebas van primero. Luego la implementación. Cierra con `python -m pytest tests/unit/code/test_runner.py` y `ruff check .`.

**Criterios de aceptación:**
- las pruebas pasan;
- ninguna función devuelve ni registra texto de Semgrep;
- `subprocess` se usa sin shell.

### Tarea T7 · Extractor de nombres (Codex)

**Lecturas del encargo:**
- spec §7.5 (tabla de formas y objetos completos);
- `src/rastro/code/models.py` (`Language`).

**Files:**
- Create: `src/rastro/code/extract.py`.
- Create (test): `tests/unit/code/test_extract.py`.

**Interfaces (Produces):**
- `ExtractedName(name: str, context: str | None)` (congelada). `name` y `context` son identificadores del código o claves de diccionario u objeto con forma de identificador. Validan `^[A-Za-z_$][A-Za-z0-9_$-]{0,63}$`; si no, se descartan.
- `ExtractedArg(names: tuple[ExtractedName, ...], whole_object: str | None)`.
- `extract_arg(text: str, language: Language) -> ExtractedArg`.
  - **Funciones puras.** Nunca lanzan excepciones: con una entrada mal formada devuelven lo reconocido hasta ese punto.
  - Usan un tokenizador liviano para cadenas (comillas simples, dobles, triples, prefijos `f`/`r`/`b` y plantillas con acento grave), comentarios (`#`, `//` y `/* */`), identificadores y la puntuación `. ?. [ ] { } ( ) , : = * %`.
- **Gramática** *(decisión de Claude/Opus, dentro de §7.5)*:
  - identificador suelto → nombre sin contexto;
  - cadena de acceso `a.b.c` o `a?.b` → nombre `c`, contexto `b`;
  - subíndice con literal `x["k"]` → nombre `k`, contexto `x`;
  - claves de `{...}` (literal o forma abreviada `{ email }`) → nombres sin contexto, y también los valores;
  - `k=v` → `k` y `v`;
  - `**d` y `...d` → `d`;
  - interpolaciones `{...}` de f-strings y `${...}` de plantillas → la misma gramática;
  - con `%` y `.format(...)` → los operandos y argumentos;
  - el texto literal fuera de las interpolaciones se ignora;
  - el nombre de la función en una llamada `f(x)` o `a.b(x)` no se extrae, solo sus argumentos;
  - los comentarios se ignoran.
- `whole_object`:
  - el texto, sin espacios en los extremos, es exactamente `req.body`, `request.json`, `request.data`, `request.POST` o `request.form`;
  - o es un único identificador sin acceso a atributo;
  - en ambos casos se devuelve el texto canónico. Decidir si es persona le corresponde a T8.

**Pruebas (entrada → salida esperada):**

| Lenguaje | Texto | `names` (name, context) | `whole_object` |
| --- | --- | --- | --- |
| python | `rut` | (rut, None) | `rut` |
| python | `email_cliente` | (email_cliente, None) | `email_cliente` |
| python | `cliente.rut` | (rut, cliente) | None |
| python | `self.user.email` | (email, user) | None |
| python | `data["rut"]` | (rut, data) | None |
| python | `{"rut": x, "email": y}` | (rut, None), (x, None), (email, None), (y, None) | None |
| python | `rut=r` | (rut, None), (r, None) | None |
| python | `f"cliente {cliente.email} ok"` | (email, cliente) | None |
| python | `"enviando correo a %s" % cliente.email` | (email, cliente) | None |
| python | `"{}".format(paciente.diagnostico)` | (diagnostico, paciente) | None |
| python | `"enviando correo"` | — | None |
| python | `str(cliente.rut)` | (rut, cliente) | None |
| python | `**datos` | (datos, None) | None |
| python | `request.json` | (json, request) | `request.json` |
| python | `"CANARIO-7f3a"` | — | None |
| javascript | `user?.email` | (email, user) | None |
| javascript | `req.body.email` | (email, body) | None |
| javascript | `` `hola ${user.email}` `` | (email, user) | None |
| javascript | `{ email }` | (email, None) | None |
| javascript | `{ email: u.correo }` | (email, None), (correo, u) | None |
| typescript | `req.body` | (body, req) | `req.body` |
| javascript | `'email enviado' // CANARIO-7f3a` | — | None |

- Robustez: el mismo `extract_arg` sobre 500 cadenas aleatorias de hasta 4096 caracteres (semilla fija) nunca lanza.
- **Privacidad:** para toda entrada de la tabla, ningún `name` ni `context` contiene un espacio ni el texto `CANARIO`.

**Pasos:** las pruebas van primero. Luego la implementación. Cierra con `python -m pytest tests/unit/code/test_extract.py` y `ruff check .`.

**Criterios de aceptación:** pasa la tabla completa, la prueba de robustez pasa y no se usa `eval`, `ast.literal_eval` ni importación de código.

---

## Lote 2 · Clasificación y repo de ejemplo

### Tarea T8 · Clasificación e inventario (Codex)

**Lecturas del encargo:**
- spec §7.5 y §7.6;
- `src/rastro/detection/detect.py`, `classify.py`, `normalize.py` y `thresholds.py`;
- `src/rastro/models.py` (`Scan`, `Column` y `Category`);
- `src/rastro/code/extract.py` (T7).

**Files:**
- Create: `src/rastro/code/classify.py`.
- Create (test): `tests/unit/code/test_classify.py`.

**Interfaces (Produces):**
- `Inventory`:
  - `sha256: str`;
  - `names: dict[str, InventoryEntry]`, con clave `"_".join(normalize_name(columna))`;
  - `InventoryEntry(categories: tuple[Category, ...], sensitive: bool, tables: frozenset[str])`.
- `load_inventory(scan: Scan, raw: bytes) -> Inventory`:
  - aporta las columnas con `status == personal` y `dismissal is None`;
  - si un mismo nombre aparece en varias tablas, une categorías y tablas.
- `normalized(name: str) -> str | None` devuelve `"_".join(normalize_name(name))` si valida `^[a-z0-9_]{1,64}$`; si no, `None`.
- `ArgVerdict(categories: list[Category], sensitive: bool, confidence: float, matched_as: MatchedAs, names: list[str])`.
- `classify_arg(arg: ExtractedArg, inventory: Inventory | None) -> ArgVerdict | None`:
  - Por nombre: para cada `ExtractedName`, ejecuta `detect_column(table=context or "", column=name, samples=[])` y `classify_column(..., column=name, is_text=False, samples=[])`. Si el estado es `personal`, aporta las categorías y la confianza máxima de las detecciones ≥ `CONFIDENCE_THRESHOLD`.
  - Se descartan los nombres cuyo último token normalizado es `id` (`cliente_id`, `customerId`).
  - Con inventario: un nombre normalizado igual a una clave del inventario aporta sus categorías y su sensibilidad con confianza 0,7, o 0,8 si el contexto coincide con alguna de sus tablas.
    - **Coincidencia de contexto** *(decisión de Claude/Opus)*: `normalize_name(context) == normalize_name(tabla)`, o el último token del contexto está entre los `singular_candidates` del último token de la tabla.
  - Objeto completo:
    - si `arg.whole_object` es una de las cinco formas de solicitud, o un identificador cuyo nombre normalizado está en {`user`, `usuario`, `customer`, `cliente`, `paciente`, `alumno`, `apoderado`, `empleado`, `patient`};
    - aporta `identifier` con confianza 0,6 y `whole_object`, con nombre `normalized(texto)` (`req_body`, `cliente`).
  - **Combinación** *(decisión de Claude/Opus)*:
    - unión de categorías en el orden del enum `Category`;
    - `sensitive` si alguna categoría es `sensitive` o `minors`, o si una entrada de inventario es sensible;
    - `confidence` es la máxima;
    - `matched_as` viene de la fuente de la confianza máxima (empates: `name` > `inventory` > `whole_object`);
    - `names` son los nombres que aportaron, normalizados, en orden de aparición, sin repetidos y como máximo 5.
  - Devuelve `None` si nada aporta.

**Pruebas con valores concretos.** Codex verifica cada nombre contra `src/rastro/detection/names.yml`. Si uno no da `personal`, elige otro del mismo tipo que sí lo dé y lo anota en el informe.
- (`rut`, None) → `identifier`, `name`, `names=["rut"]`.
- (`email`, `cliente`) → `contact`.
- (`diagnostico`, `paciente`) → `sensitive=True`.
- (`nombre`, `mascota`) → `None` (anulación de contexto de F1).
- (`cliente_id`, None), (`total`, None), (`email_template_id`, None) → `None`.
- `whole_object="req.body"` → `identifier`, 0,6, `whole_object`, `names=["req_body"]`.
- `whole_object="cliente"` → el resultado contiene `identifier`.
- `whole_object="pedido"` → `None`.
- Inventario de un `Scan` con la tabla `clientes`, columna `ref_cliente` personal `identifier` y sin `dismissal`:
  - (`ref_cliente`, None) → 0,7, `inventory`;
  - (`ref_cliente`, `cliente`) → 0,8.
- Inventario con `productos.nombre` marcada (`dismissal`): (`nombre`, `cliente`) mantiene el resultado que da sin inventario (solo amplía).
- `load_inventory` guarda `sha256(raw)` y la cantidad de claves.
- Seis nombres personales distintos → `names` de largo 5.

**Pasos:** las pruebas van primero. Cierra con `python -m pytest tests/unit/code/test_classify.py` y `ruff check .`.

**Criterios de aceptación:** las pruebas pasan, `detect_column` se reutiliza sin modificar `detection/` y el inventario nunca reduce un resultado.

### Tarea T9 · Repo de ejemplo `dev` (Codex)

**Lecturas del encargo:** spec §7.4 (solo la tabla de sumideros), §7.5 y §7.10.

**Prohibido leer:**
- `src/rastro/code/rules/` y `tests/semgrep/rule_targets/`: las etiquetas no se escriben mirando las reglas;
- `eval/code_sample/holdout/`.

**Files:**
- Create: `eval/code_sample/README.md` (qué es el ejemplo y la gramática de etiquetas), `eval/code_sample/vet/**` (Python, Flask o Django) y `eval/code_sample/shop/**` (TypeScript/Express y un front en JS/TSX con analítica).
- Create (test): `tests/eval/test_code_sample_dev.py`.

**Contenido:**
- **Gramática de etiquetas** *(decisión de Claude/Opus, D13)*:
  - un comentario en la **primera línea** de la llamada sumidero: `# expect: pii_in_logs`, `# expect: pii_to_third_party`, `# expect: none` u `# expect: out_of_scope` (en JS/TS, con `//`);
  - se puede agregar ` sensitive` tras el `kind` positivo;
  - regex `(?:#|//)\s*expect:\s*(pii_in_logs|pii_to_third_party|none|out_of_scope)(\s+sensitive)?\s*$`.
- Mínimos:
  - ≥ 30 positivos, con ≥ 11 por categoría y ≥ 6 sensibles (salud de mascotas y de dueños, menores en el colegio);
  - ≥ 18 trampas `none` que cubran todas las de §7.10;
  - ≥ 3 `out_of_scope`, como el flujo `data = req.body; logger.info(data)`.
- Cubre todas las formas de §7.5 y todos los sumideros de §7.4 al menos una vez entre `dev` y `holdout`. En `dev` va al menos uno por sumidero.
- **Canarios:** al menos 6 apariciones de `CANARIO-7f3a`, en literales de log, comentarios, cadenas de f-strings o plantillas y valores de diccionarios. Nunca como nombre de identificador.
- Datos inventados y correos `@example.com`. Nada copiado de proyectos reales.
- Nombres de archivo y carpetas sin `test`/`tests`. Ninguna carpeta se llama `node_modules`, `vendor` ni otra excluida según P11.
- El código Python es sintácticamente válido. Los archivos JS/TS son válidos para su lenguaje y no hace falta compilarlos.

**Prueba:** recorre `eval/code_sample` excluyendo `holdout/` y cuenta con la regex. Verifica los mínimos, que cada etiqueta está en una línea con `(` y que hay al menos 6 canarios. También comprueba que ningún archivo `.py` del ejemplo falla en `compile()`.

**Pasos:** la prueba va primero. Luego el contenido. Cierra con `python -m pytest tests/eval/test_code_sample_dev.py` y `ruff check .` (el ejemplo está excluido).

**Criterios de aceptación:** se cumplen los mínimos, las etiquetas siguen la gramática y no se leyeron reglas.

### Tarea T10 · Reserva `holdout` (Codex, encargo distinto de T9)

**Lecturas del encargo:** spec §7.4 (solo la tabla de sumideros), §7.5 y §7.10, y la gramática de etiquetas de T9 (copiada en el encargo).

**Prohibido leer:** `src/rastro/code/rules/`, `tests/semgrep/rule_targets/` y `eval/code_sample/` fuera de `holdout/`.

**Files:**
- Create: `eval/code_sample/holdout/**` (subcarpetas `vet/` y `shop/`) y `eval/code_sample/holdout/MANIFEST.sha256` (sha256 de cada archivo, con CRLF normalizado a LF, en orden).
- Create (test): `tests/eval/test_code_sample_holdout.py`.

**Contenido:**
- ≥ 13 positivos, con ≥ 5 por categoría y ≥ 3 sensibles;
- ≥ 8 trampas;
- casos distintos de los de `dev`, con las mismas reglas de datos, nombres y canarios (≥ 2 canarios).

**Prueba:**
- verifica los mínimos;
- verifica que cada archivo de `holdout/` coincide con `MANIFEST.sha256` y que no hay archivos fuera del manifiesto *(decisión de Claude/Opus: congela la reserva)*.

**Criterios de aceptación:** se cumplen los mínimos y el manifiesto queda congelado. **Ningún encargo posterior puede tocar `eval/code_sample/holdout/**`.**

---

## Lote 3 · Comando, evaluador y reporte de código

### Tarea T11 · Comando `rastro scan-code` (Codex)

**Lecturas del encargo:**
- spec §7.1–§7.3, §7.6, §7.7 y §7.9;
- `src/rastro/cli.py` (patrón `scan`, `_ScanCommand` y `_exit_with_error`);
- `src/rastro/report/command.py` (`_load_scan`);
- `src/rastro/scanner.py` (cómo fija `rastro_version` y las fechas);
- `src/rastro/code/{models,runner,extract,classify}.py` y `recommendations.yml`.

**Files:**
- Create: `src/rastro/code/build.py` y `src/rastro/code/command.py`.
- Modify: `src/rastro/cli.py`, solo para registrar el comando `scan-code` con su clase de errores de uso.
- Create (test): `tests/unit/code/test_build.py` y `tests/unit/code/test_command.py` (con runner simulado).

**Interfaces (Produces):**
- `build.load_recommendations() -> list[Recommendation]`, que lee `recommendations.yml` del paquete con `importlib.resources`.
- `build.build_code_scan(...) -> CodeScan`:
  - Firma: `(*, root_name: str, output: SemgrepOutput, read: Callable[[RawMatch], str | None], inventory: Inventory | None, excluded: list[str], semgrep_version: str, rules_sha256: str, started_at: datetime, finished_at: datetime) -> CodeScan`.
  - **Agrupa** *(decisión de Claude/Opus)*: los `RawMatch` con el mismo `(path, call_start, kind)` forman una sola llamada y dan un hallazgo con la unión de veredictos de sus `$ARG`. Si dos reglas coinciden en la misma llamada, se queda el primer `rule_id` en orden alfabético.
  - Recomendaciones: `pii_in_logs` → `redact_logs` y `log_allowlist`, más `sensitive_out_of_logs` si es sensible; `pii_to_third_party` → `review_third_party`.
  - El nivel superior lleva solo las recomendaciones usadas, en el orden del catálogo.
  - `nosemgrep_ignored` cuenta las llamadas ignoradas que, clasificadas, habrían sido hallazgo.
  - `languages` es siempre `[python, javascript, typescript]`.
  - Los hallazgos se ordenan por `(path, line_start, rule_id)`.
- `command.scan_code(...) -> None`:
  - Firma: `(root: Path, output: Path | None, inventory: Path | None, exclude: list[str]) -> None`. Las opciones de Typer son `RUTA`, `-o ARCHIVO`, `--inventory ESCANEO.json` y `--exclude PATRÓN` (repetible).
  - Si `RUTA` es un archivo, `root_name` es su nombre y las rutas se relativizan contra su carpeta *(decisión de Claude/Opus)*.
  - `--inventory` usa `report.command._load_scan`, para que los mensajes sean idénticos *(decisión de Claude/Opus)*.
  - Sin `-o`, el JSON va a stdout. El resumen de consola va siempre a stderr.

**Mensajes y códigos (exactos):**

| Caso | Código | Mensaje (stderr) |
| --- | --- | --- |
| `RUTA` no existe | 2 | «La ruta a escanear no existe.» |
| Error de uso de Typer | 2 | «Argumentos inválidos. Consulta rastro scan-code --help.» |
| Carpeta de `-o` inexistente / `-o` es carpeta | 2 | los mismos textos que `rastro scan` |
| `--inventory` inválido o de versión anterior | 2 | los de `rastro report` (vía `_load_scan`) |
| Semgrep ausente | 2 | «Para escanear código instala rastro[code]: pip install "rastro[code]".» |
| Semgrep menor que la mínima | 2 | «La versión de Semgrep instalada es anterior a la mínima (1.188.0); reinstala rastro[code].» |
| `SemgrepFailed(N)` | 1 | «Semgrep no pudo completar el análisis (código N).» |
| `SemgrepTimeout` | 1 | «Semgrep superó el tiempo máximo de 300 s.» |
| No se puede escribir `-o` | 1 | «No se pudo escribir el archivo de salida.» |
| Otra excepción | 1 | «Ocurrió un error inesperado durante el escaneo de código.» |
| Éxito, con o sin hallazgos | 0 | «Escaneados N archivos; M con errores de análisis; K hallazgos.» |

`M` es la suma de `files_with_errors`. Las redacciones nuevas de esta tabla son *decisión de Claude/Opus*. Las de §7.2 son las del spec.

**Pruebas con valores concretos:**
- `build`, con un `SemgrepOutput` simulado y un `read` que devuelve textos fijos:
  - `app/clientes.py`, línea 10, `rastro.python.logging`, con `$ARG` `cliente.email` → 1 hallazgo `pii_in_logs`/`logging`, `[contact]`, `name`, `names=["email"]`, recomendaciones `redact_logs` y `log_allowlist`;
  - la misma llamada con dos `$ARG` (`cliente.rut` y `cliente.email`) → 1 hallazgo con `[identifier, contact]` y `names=["rut","email"]`;
  - `web/checkout.ts`, `rastro.js.segment`, con `$ARG` `{ email: u.email }` → `review_third_party`;
  - `paciente.diagnostico` en un log → `sensitive_out_of_logs` y `summary.sensitive_findings == 1`;
  - un match `ignored` con `cliente.rut` → `nosemgrep_ignored == 1` y no hay hallazgo;
  - `cliente_id` o un literal → ningún hallazgo;
  - `read` devuelve `None` → ningún hallazgo y ninguna excepción;
  - el `CodeScan` resultante valida y su JSON no contiene `CANARIO-7f3a`, aunque `read` devuelva textos que lo incluyen junto a nombres personales.
- `command`, con `runner` y `find_semgrep` simulados con `monkeypatch`:
  - cada fila de la tabla de mensajes, con el código y el texto exactos;
  - stdout con el JSON válido sin `-o`;
  - `--exclude vendor/** --exclude dist/**` llega al runner;
  - `--inventory` válido registra `sha256` y `names`;
  - con `find_semgrep → None`, `rastro scan --help` y `rastro report` sobre un `Scan` v4 siguen saliendo con código 0 (CA6);
  - stderr nunca contiene rutas absolutas del `tmp_path` ni el canario.

**Pasos:** las pruebas van primero. Cierra con `python -m pytest tests/unit` y `ruff check .`.

**Criterios de aceptación:**
- la tabla de mensajes queda cubierta;
- el JSON valida contra el modelo;
- `cli.py` solo agrega el registro del comando y no cambia `scan` ni `report`.

### Tarea T12 · Evaluador `eval.evaluate_code` (Codex)

**Lecturas del encargo:**
- spec §7.10;
- `eval/evaluate.py` (patrón de argparse, `--results-dir` y nombre de archivo);
- `src/rastro/code/models.py`;
- la gramática de etiquetas de T9 (copiada en el encargo).

**Files:**
- Create: `eval/evaluate_code.py`.
- Create (test): `tests/eval/test_evaluate_code.py`, con un ejemplo mínimo en `tmp_path`. No usa `eval/code_sample`.

**Interfaces (Produces):**
- `read_labels(sample_root: Path) -> list[Label]`, donde `Label(path, line, kind, sensitive, split)`. `split` es `holdout` si la ruta empieza con `holdout/` y `dev` en otro caso. `kind` puede ser `none` u `out_of_scope`.
- `evaluate(code_scan: CodeScan, labels) -> dict`. La unidad de comparación es `(path, line_start, kind)`.
  - Verdadero positivo: una etiqueta positiva con el mismo `kind`.
  - Falso positivo: un hallazgo en una línea `none`, sin etiqueta o con otro `kind`.
  - Los hallazgos en líneas `out_of_scope` se ignoran.
  - Falso negativo: una etiqueta positiva sin hallazgo.
  - Por split y por categoría calcula precisión, recall y F1 (0 si no hay denominador). También calcula el recall de sensibles: etiquetas `sensitive` cuyo hallazgo tiene `sensitive: true`.
- `main(argv) -> int`:
  - `python -m eval.evaluate_code CODE.json SAMPLE_DIR [--results-dir eval/results]`;
  - imprime una tabla por split y categoría y, solo para `dev`, la lista `archivo:línea:kind` de FP y FN;
  - guarda `code-metrics-<timestamp>.json`;
  - sale con código 0. El código 2 queda para un JSON inválido o una carpeta inexistente.

**Pruebas:**
- Un ejemplo de 2 archivos:
  - `dev`: 3 positivos y 2 trampas;
  - `holdout`: 1 positivo;
  - un `CodeScan` con 2 aciertos de `dev`, 1 hallazgo en una trampa y 1 en una línea `out_of_scope`.
- Resultados esperados en `dev`: precisión 2/3, recall 2/3 y F1 2/3, y FN y FP listados.
- En `holdout`: recall 0.
- El archivo de métricas se escribe en `--results-dir`.
- La salida no contiene texto de código (el canario plantado en el ejemplo no aparece).

**Criterios de aceptación:** las cifras son exactas, la salida queda sin código y se sigue el patrón de `eval/evaluate.py`.

### Tarea T13 · Reporte de código (HTML, MD y CSV) (Codex)

**Lecturas del encargo:**
- spec §7.7 y §7.8;
- `src/rastro/report/{html,markdown,csv_report,view}.py`;
- `templates/report.html.j2`, para tokens, CSS, insignias y estructura;
- `src/rastro/code/models.py`.

**Files:**
- Create:
  - `src/rastro/report/code_view.py`, `code_html.py`, `code_markdown.py` y `code_csv.py`;
  - `src/rastro/report/templates/_styles.html.j2`: copia **literal** del bloque `<style>…</style>` de `report.html.j2`, sin cambiar un byte;
  - `src/rastro/report/templates/_code_section.html.j2` (sección «Código», con macros propias prefijadas `code_`) y `src/rastro/report/templates/code_report.html.j2` (documento completo que incluye `_styles` y `_code_section`).
- Create (test): `tests/unit/report/code_scans.py` (`make_code_scan` y `make_code_finding`), `tests/unit/report/test_code_report.py` y `tests/unit/report/test_code_templates_data.py` (fuentes del wheel).

**Interfaces (Produces):**
- `build_code_view(scan: CodeScan) -> CodeReportView`, una dataclass congelada con:
  - encabezado: `root_name`, versiones y fechas;
  - resumen: hallazgos por tipo, sensibles, archivos con errores e ignorados;
  - filas: ruta, línea, tipo, sumidero o proveedor, categorías, confianza, cómo se detectó y recomendaciones;
  - recomendaciones;
  - límites: el texto fijo de §11, resumido;
  - `empty: bool`.
- Etiquetas en español *(decisión de Claude/Opus)*:
  - tipos: «Datos personales en logs» y «Envío a terceros»;
  - sumideros: Logging, Consola, print, Segment, Mixpanel, PostHog, Sentry, Amplitude, Google Analytics (gtag), Meta Pixel y Google Tag Manager (dataLayer);
  - `matched_as`: «por nombre», «por inventario» y «objeto completo».
- `code_html.render_code_html(view) -> str` usa su propio `Environment`, igual al de `html.py` (`autoescape=True` y `StrictUndefined`).
- `code_markdown.render_code_markdown(view) -> str` y `render_code_section_markdown(view) -> str`, este último para T14. Reutilizan `_escape` y `_table` de `markdown.py`.
- `code_csv.render_code_csv(scan) -> bytes`:
  - UTF-8 con BOM y CRLF, con `_safe_cell` de `csv_report.py`;
  - columnas `path, line_start, line_end, kind, sink, language, data_categories, sensitive, confidence, matched_as, names, recommendations`;
  - las listas se unen con `;`.
- Estado vacío: «No se encontraron datos personales en logs ni en SDKs de terceros con las reglas de rastro».
- `sensitive` usa la insignia «sensible».

**Pruebas:**
- `make_code_scan` con 3 hallazgos (uno sensible) da un HTML con la sección `id="codigo"`, 3 filas e insignia «sensible», y un Markdown con la tabla.
- El CSV tiene 3 filas más el encabezado.
- Con 0 hallazgos sale el texto exacto del estado vacío en HTML y MD.
- Las rutas maliciosas `<script>.py`, `=cmd.js` y `a|b.py`, y una ruta con un carácter bidi:
  - en HTML salen escapadas, sin una etiqueta `<script>` real;
  - en MD salen escapadas;
  - en CSV salen con el prefijo `'` en `=cmd.js`.
  - Las rutas se construyen con `model_construct` o se ajusta el validador según corresponda. Las tres son válidas para el modelo.
- `_styles.html.j2` es igual byte a byte al bloque de estilos de `report.html.j2` (la prueba lo extrae y compara).
- Las plantillas nuevas están en las fuentes del wheel.

**Criterios de aceptación:**
- no se modifica ningún archivo existente de `report/`;
- no hay `|safe` sobre datos;
- se reutilizan los mismos tokens de F3.

---

## Medición M1 · Primera medición y ajuste (Claude)

Después del lote 3:

1. Claude corre `rastro scan-code eval/code_sample -o eval/results/code.json` y `python -m eval.evaluate_code …` en Windows, y la CI corre el mismo escaneo en Linux.
2. Si el recall de `dev` es menor que 100 %, Claude redacta **encargos de corrección** que solo pueden tocar `rules/*.yml`, `tests/semgrep/rule_targets/*`, `extract.py`, `classify.py` y sus pruebas.
3. Solo se mira la lista de FP y FN de `dev`. El holdout se informa y no se usa para ajustar. Una etiqueta de `dev` mal puesta se corrige solo con el visto bueno de Claude, anotado en la bitácora.
4. Las cifras finales de `dev` y `holdout` por categoría, con la fecha, pasan al encargo de T16.

## Lote 4 · Integración con `report`, punta a punta y README

### Tarea T14 · `rastro report` con `CodeScan` y `--code` (Codex)

**Lecturas del encargo:**
- spec §7.8;
- `src/rastro/report/command.py`, `html.py`, `markdown.py` y `templates/report.html.j2`;
- `src/rastro/report/code_*.py` y las plantillas de T13;
- `tests/unit/report/test_base_report_golden.py` (T3).

**Files:**
- Modify:
  - `src/rastro/report/command.py`;
  - `src/rastro/report/html.py`: `render_html(view, code=None)`;
  - `src/rastro/report/markdown.py`: `render_markdown(view, code=None)`;
  - `src/rastro/report/templates/report.html.j2`:
    - el bloque de estilos se reemplaza por `{% include "_styles.html.j2" %}`;
    - después de `<section id="inventario">` se agrega `{% if code %}{% include "_code_section.html.j2" %}{% endif %}`;
    - si hay `code`, se agrega la entrada «Código» al índice.
- Create (test): `tests/unit/report/test_report_code_command.py`.

**Comportamiento:**
- `report` lee el JSON. Si `data.get("kind") == "code"`:
  - con `schema_version == "1"` valida un `CodeScan` y genera el reporte de código en el formato pedido;
  - en otro caso sale con código 2 y «El JSON del escaneo de código no es válido.».
  - Esta comprobación va **antes** de la de versiones de `Scan`, porque un `CodeScan` con `schema_version "1"` caería hoy en el mensaje de versión anterior.
  - Si no es `kind == "code"`, se sigue igual que hoy.
- Opción `--code CODIGO.json` (metavar `CODIGO.json`, ayuda «Agrega la sección de código al reporte.»):
  - si el documento principal es de código, sale con código 2 y «--code solo se usa con un escaneo de base.»;
  - con `-f csv`, sale con código 2 y «El CSV es por documento; genera uno por archivo»;
  - si el archivo de código no es un `CodeScan` válido, sale con código 2 y «El JSON del escaneo de código no es válido.»;
  - si no se puede leer, sale con código 1 y «No se pudo leer el archivo de escaneo de código.».
- Las redacciones nuevas son *decisión de Claude/Opus*, salvo el mensaje del CSV, que viene del spec.

**Pruebas:**
- `rastro report code.json` en `html`, `md` y `csv` sale con código 0 y el contenido esperado.
- `rastro report scan.json --code code.json` en HTML trae la sección «Código» después del inventario y la entrada en el índice. En MD trae la sección.
- Cada mensaje de error de arriba sale con su código.
- **El golden de T3 sigue pasando sin cambios**: es la prueba de que el reporte de base no cambió.
- Las pruebas existentes de `tests/unit/report/` pasan sin modificarse.

**Criterios de aceptación:**
- la suite completa queda verde;
- el golden queda intacto;
- `report.html.j2` solo cambia en el `include` de estilos, el bloque condicional y la entrada condicional del índice.

### Tarea T15 · Pruebas de punta a punta y de privacidad con Semgrep (Codex)

**Lecturas del encargo:**
- spec §7.3 y §9;
- `tests/conftest.py` (fixture `semgrep_bin`);
- `src/rastro/code/*` y `src/rastro/report/code_*.py`;
- `eval/code_sample/README.md`.

**Files:**
- Create (test): `tests/semgrep/test_scan_code_e2e.py` y `tests/semgrep/test_privacy.py`. Ambos llevan `pytestmark = pytest.mark.semgrep` y usan `semgrep_bin`.

**Pruebas:**
- **CA1:** `rastro scan-code eval/code_sample -o <tmp>/code.json`:
  - sale con código 0;
  - `CodeScan.from_json` valida;
  - el schema exportado coincide;
  - `summary.findings > 0`;
  - todas las rutas son relativas con «/»;
  - stderr coincide con la regex del resumen.
- **CA5, sin red:** el mismo escaneo con `HTTP(S)_PROXY` a un puerto cerrado da el mismo `findings`, ignorando las fechas. Con el proxy local que cuenta conexiones, el conteo es 0. Ambos casos llevan además `SEMGREP_APP_TOKEN=rastro-falso` en el entorno.
- **CA4, privacidad con canarios:** un repo en `tmp_path` con:
  - `app.py`, con `logger.info("CANARIO-7f3a %s", cliente.email)  # CANARIO-7f3a`;
  - `web.ts`, con `` analytics.track(`CANARIO-7f3a`, { email: user.email }) ``;
  - `=cmd.js`;
  - `<script>.py`, solo fuera de Windows;
  - `roto.py`, que no parsea y contiene `CANARIO-7f3a`.

  El canario no aparece en stdout, stderr, el JSON ni en los reportes HTML, MD y CSV generados con `render_code_*`. Los nombres de archivo maliciosos salen escapados. Además, `files_with_errors.parse == 1`.
- **CA4 sobre el ejemplo:** en el JSON y los tres reportes de `eval/code_sample`:
  - no aparece ninguna línea del ejemplo de 12 o más caracteres, sin espacios en los extremos;
  - no aparece ningún literal de cadena de 4 o más caracteres. Se exceptúan los que son un nombre de `names`, un segmento de ruta o un texto que ya aparece en el reporte de un `CodeScan` vacío *(decisión de Claude/Opus: evita falsos fallos por coincidencias con el texto fijo)*.
- **nosemgrep:** un archivo con dos llamadas idénticas, una con `# nosemgrep: rastro.python.logging`, da 1 hallazgo y `nosemgrep_ignored == 1`.
- **`--inventory`:** el inventario de un `Scan` simulado con `ref_cliente` hace aparecer `logger.info(ref_cliente)` con `matched_as == "inventory"`.

**Criterios de aceptación:**
- las pruebas pasan en la CI de Linux y Claude las confirma en Windows;
- en Codex pueden saltarse si Semgrep no corre en su sandbox, y el encargo lo informa.

### Tarea T16 · README (Codex)

**Lecturas del encargo:** el `README.md` actual, spec §7.2, §7.3, §11 y CA9, y las cifras de M1 que van en el encargo.

**Files:**
- Modify: `README.md`. Solo se agrega una sección «Escaneo de código (rastro[code])» antes de «Límites conocidos de esta versión», una línea en «Qué hace hoy» y las cifras de M1 en «Medir la calidad».

**Contenido:**
- `pip install -e ".[code]"` (o `"rastro[code]"`);
- uso, con `--inventory` y `--exclude`, y los códigos de salida;
- qué detecta (la tabla de sumideros) y qué no (§11);
- **aviso de que rastro ejecuta un binario de terceros (Semgrep CE) sobre el código**, con las salvaguardas: sin red, sin telemetría y sin código en la salida;
- licencias: Semgrep es LGPL-2.1-or-later y las reglas son propias, bajo la licencia del repo, sin reglas del registro;
- en Windows, el resultado de CA8 y, si falló, la vía WSL/Docker;
- `nosemgrep`;
- comportamiento con `tests/` según P11.

**Criterios de aceptación:**
- CA9 queda cubierto en la revisión de Claude;
- el README no incluye ningún comando que use `--config auto` ni el registro de Semgrep.

### Tarea T17 · Documento del módulo (Claude, no Codex)

- Create: `docs/arquitectura/escaneo-codigo.md`, con:
  - el flujo y los límites de confianza;
  - qué se lee y qué se descarta;
  - las decisiones del plan;
  - el enlace desde `docs/arquitectura/README.md`.
- Claude lo escribe en paralelo al lote 4. No cuenta en el máximo de 3 encargos.

## Demo y cierre

- **Claude:** suite completa, `-m semgrep` y `ruff` en Windows; M1 repetida sobre `main` de la rama; revisión de CA1–CA9.
- **Propietario:**
  - CA8: `pip install -e ".[dev,code]"` y `rastro scan-code eval/code_sample -o code.json` en su Windows;
  - CA3: abrir `rastro report code.json -o code.html` y `rastro report scan.json --code code.json -o base.html`.
- **Revisión final:** la hace el subagente Opus, con el § Review Focus.

## Cobertura de criterios de aceptación

| CA | Tareas | Verificación |
| --- | --- | --- |
| CA1 | T2 (modelo y schema), T11 (comando), T15 (punta a punta) | `pytest -m semgrep` en la CI de Linux y Claude en Windows |
| CA2 | T9, T10 (ejemplo y reserva), T12 (evaluador), M1 | `python -m eval.evaluate_code`: recall `dev` = 100 % y cifras de `dev`/`holdout` por categoría |
| CA3 | T13 (reporte de código), T14 (`report` y `--code`), T15 | Pruebas, revisión de Claude y el propietario abre el HTML |
| CA4 | T6 (parser y stderr), T7 (extractor), T11 (build), T13 (escape), T15 (canarios y ejemplo) | Pruebas de privacidad P-1 a P-6 (abajo) |
| CA5 | T1 (P3 y P13), T6 (argumentos y entorno), T15 (proxy cerrado y proxy que cuenta) | Unitarias y `-m semgrep` |
| CA6 | T6 (`find_semgrep`), T11 (código 2, mensaje y `scan`/`report` sin el extra) | Unitarias |
| CA7 | T2 (v4 intacto), T3 (golden), T14 (golden sin cambios); suite y `ruff` en cada lote | Suite completa y `ruff check .` |
| CA8 | T1 (Claude en Windows), T16 (vía alternativa documentada), Demo | Demo del propietario |
| CA9 | T16 | Revisión de Claude |

### Pruebas de privacidad

| Id | Qué prueba | Dónde |
| --- | --- | --- |
| P-1 | `parse_output` descarta `lines`, `message`, `abstract_content`, `fix` y el texto de `errors[]` (canario en todos) | T6 `test_runner.py` |
| P-2 | `SemgrepFailed` y los mensajes de consola no llevan stderr ni rutas absolutas | T6 y T11 |
| P-3 | El extractor nunca devuelve el contenido de un literal salvo claves con forma de identificador | T7 |
| P-4 | `CodeScan` solo admite `names` con `^[a-z0-9_]{1,64}$`; el schema no tiene `evidence`, `lines`, `snippet`, `code` ni `message` | T2 y T11 |
| P-5 | El canario no aparece en stdout, stderr, el JSON ni los tres reportes; los nombres de archivo maliciosos salen escapados | T13 y T15 |
| P-6 | Ninguna línea ni literal del ejemplo aparece en la salida | T15 |

## Decisiones del plan

Todas son *decisión de Claude/Opus* (margen) y no reabren D1–D15.

| Id | Decisión |
| --- | --- |
| DP1 | `CodeScan` vive en `src/rastro/code/models.py`, con su `__main__`. `rastro/models.py` y el schema v4 no se tocan. Reutiliza `Category` y `Recommendation` |
| DP2 | La validez contra el schema se comprueba como en F1–F4: `model_validate` más la igualdad del schema exportado con el versionado. No se agrega `jsonschema` |
| DP3 | El spike responde P1–P14 con pruebas permanentes y un proxy que cuenta conexiones además del puerto cerrado |
| DP4 | Golden del reporte de base en el lote 0, antes de tocar `report/` |
| DP5 | Ids de reglas `rastro.python.*` y `rastro.js.*`, sin solapes. `--disable-nosem` más `is_ignored` para contar `nosemgrep` (si P9 lo confirma) |
| DP6 | Rango de `$ARG` truncado a 4 KB en lugar de descartado. El hash de reglas va en orden por nombre, con `nombre\0contenido` |
| DP7 | Un hallazgo por llamada: los `$ARG` de la misma llamada se unen; los empates de reglas se resuelven por id |
| DP8 | Gramática del extractor y de las etiquetas `expect:` (con ` sensitive` opcional); se descartan los nombres con último token `id` |
| DP9 | `--inventory` reutiliza `_load_scan` de `report`. La coincidencia de tabla usa `normalize_name` o `singular_candidates` |
| DP10 | `report` detecta `kind == "code"` antes de la versión. Mensajes nuevos de §T11 y §T14. Reporte de código con estilos compartidos vía `_styles.html.j2` |
| DP11 | Holdout congelado con `MANIFEST.sha256` y escrito en un encargo distinto del de `dev`, sin leer las reglas |
| DP12 | Las pruebas que requieren Semgrep van en `tests/semgrep/`; las unitarias en `tests/unit/code/` |

## Lotes

| Lote | Tareas | Archivos que tocan | Pruebas existentes que cambia | Depende de |
| --- | --- | --- | --- | --- |
| 0 | T1 spike | `tests/semgrep/test_spike.py` | Ninguna | Semgrep 1.188.0 instalado por Claude (sí del propietario a la descarga) |
| 0 | T2 contrato | `src/rastro/code/__init__.py`, `src/rastro/code/models.py`, `schemas/code-scan-v1.schema.json`, `tests/unit/code/test_models.py` | Ninguna | — |
| 0 | T3 compartidos | `pyproject.toml`, `.github/workflows/ci.yml`, `tests/conftest.py` (solo agrega un fixture), `src/rastro/code/recommendations.yml`, `tests/unit/report/golden/*`, `tests/unit/report/test_base_report_golden.py`, `tests/unit/code/test_recommendations_data.py` | Ninguna | — |
| 1 | T5 reglas | `src/rastro/code/rules/{python,javascript}.yml`, `tests/semgrep/rule_targets/*`, `tests/semgrep/test_rules.py`, `tests/unit/code/test_rules_data.py` | Ninguna | Lote 0 y spike sin alto |
| 1 | T6 runner | `src/rastro/code/runner.py`, `tests/unit/code/test_runner.py` | Ninguna | Lote 0 y spike sin alto (y DN-1) |
| 1 | T7 extractor | `src/rastro/code/extract.py`, `tests/unit/code/test_extract.py` | Ninguna | Lote 0 y spike sin alto |
| 2 | T8 clasificación | `src/rastro/code/classify.py`, `tests/unit/code/test_classify.py` | Ninguna | T7 (y DN-2 si P6 lo requiere) |
| 2 | T9 ejemplo `dev` | `eval/code_sample/README.md`, `eval/code_sample/{vet,shop}/**`, `tests/eval/test_code_sample_dev.py` | Ninguna | Lote 0 (ruff excluye el ejemplo) |
| 2 | T10 `holdout` | `eval/code_sample/holdout/**`, `tests/eval/test_code_sample_holdout.py` | Ninguna | Lote 0 |
| 3 | T11 comando | `src/rastro/code/build.py`, `src/rastro/code/command.py`, `src/rastro/cli.py`, `tests/unit/code/test_build.py`, `tests/unit/code/test_command.py` | Ninguna | T6, T8 |
| 3 | T12 evaluador | `eval/evaluate_code.py`, `tests/eval/test_evaluate_code.py` | Ninguna | T2 (gramática de T9) |
| 3 | T13 reporte de código | `src/rastro/report/code_{view,html,markdown,csv}.py`, `src/rastro/report/templates/{_styles,_code_section,code_report}.html.j2`, `tests/unit/report/code_scans.py`, `tests/unit/report/test_code_report.py`, `tests/unit/report/test_code_templates_data.py` | Ninguna | T2 |
| M1 | Medición y ajuste (Claude, más correcciones de Codex si hacen falta) | Solo `rules/*`, `rule_targets/*`, `extract.py`, `classify.py` y sus pruebas | Ninguna | Lote 3, T5, T9 y T10 |
| 4 | T14 `report` y `--code` | `src/rastro/report/command.py`, `src/rastro/report/html.py`, `src/rastro/report/markdown.py`, `src/rastro/report/templates/report.html.j2`, `tests/unit/report/test_report_code_command.py` | Ninguna (el golden de T3 debe seguir igual) | T13 y T3 |
| 4 | T15 punta a punta y privacidad | `tests/semgrep/test_scan_code_e2e.py`, `tests/semgrep/test_privacy.py` | Ninguna | T11, T13, T9 y M1 |
| 4 | T16 README | `README.md` | Ninguna | M1 (cifras) y T11 |
| 4 (Claude) | T17 documento del módulo | `docs/arquitectura/escaneo-codigo.md`, `docs/arquitectura/README.md` | Ninguna | T11 |

## Dependencias nuevas

- **`semgrep>=1.188.0,<2`**, como extra opcional `rastro[code]` (D2 aprobada):
  - es LGPL-2.1-or-later;
  - la rueda `win_amd64` pesa unos 61 MB;
  - la versión mínima es la que pase el spike. Si el spike la cambia, Claude ajusta el extra y `MIN_SEMGREP_VERSION`, y se lo informa al propietario.
  - Instalarla en la máquina del propietario requiere su sí a la descarga.
  - La CI la instala con `.[dev,code]`.
- Ninguna otra. No se agrega `jsonschema` (DP2). El proxy de las pruebas usa `socket`/`socketserver` de la biblioteca estándar.

## Decisiones nuevas para el propietario

| Id | Etiqueta | Decisión | Recomendación |
| --- | --- | --- | --- |
| DN-1 | `[SEGURIDAD]` | **Aislar el estado de Semgrep** en el subproceso: apuntar `SEMGREP_SETTINGS_FILE` y `SEMGREP_LOG_FILE` al temporal privado y eliminar **toda** variable `SEMGREP_*` que rastro no fije. El spec solo elimina `SEMGREP_APP_TOKEN`, `SEMGREP_RULES` y `SEMGREP_REPO_*`. Si el usuario hizo `semgrep login`, su token queda en `~/.semgrep/settings.yml` y Semgrep escribe un log en su home. | **Sí.** El token guardado deja de estar al alcance del subproceso y Semgrep no escribe en el home. Depende de P13: si Semgrep no respeta esas variables, la alternativa es redirigir `HOME`/`USERPROFILE`/`XDG_CONFIG_HOME` solo para el subproceso. Coste: si un usuario configuró Semgrep con variables propias (por ejemplo, un proxy de Semgrep), rastro las ignora; ninguna es necesaria con reglas locales |
| DN-2 | `[SEGURIDAD]` | **Solo si P6 muestra que `$ARG` no incluye la clave** en `rut=r`: leer también el rango de la metavariable `$K` (el nombre del argumento). Se acepta solo si es un identificador válido de 64 bytes o menos, con las mismas reglas de ruta y tope. §7.3 dice «solo los rangos de bytes de `$ARG`», pero §7.5 exige clasificar `rut=x` por la clave. | **Sí.** Es un identificador, no un valor, y sin él se pierden los kwargs (structlog), que el spec pide. Alternativa: no detectar kwargs y documentarlo en §11, con menos recall en logs estructurados |
| DN-3 | `[ALCANCE]` | **Solo si P11 confirma** que Semgrep, sin `.semgrepignore` del usuario, excluye por defecto `tests/`, `test/`, `node_modules/` y otros: aceptar esas exclusiones (rastro no escanea las carpetas de pruebas del usuario) o anularlas con un `.semgrepignore` propio en el temporal. | **Aceptar el comportamiento por defecto** y documentarlo en el README: las pruebas suelen tener datos ficticios y escanearlas sumaría ruido. Coste: una fuga real dentro de una carpeta `tests/` no se ve |
