# Plan · F6 Privacy CI

[Volver a planes](README.md) · [Spec](../specs/2026-12-14-privacy-ci-design.md)

Estado: **Aprobado** el 2026-12-14 por el propietario (borrador del arquitecto del mismo día), con DP1–DP18. DN1 y DN2 siguen **Pendientes**. El spec está **Aprobado** el 2026-12-14 con D1–D18; este plan no cambia ninguna de esas decisiones. Lo que el spec deja abierto se resuelve en § Decisiones del plan (DP), como margen del arquitecto.

- **Objetivo:** `rastro check-migrations` lee migraciones `.sql`, clasifica por nombre las columnas que se crean, agregan o renombran, y una composite action comenta en el PR y deja el check en verde o en rojo según `fail-on`.
- **Arquitectura:** paquete `rastro.migrations` sin red ni git (lector SQL, recolección de archivos, clasificación, contrato v1, Markdown, anotaciones, subcomando), y `rastro.ci.github` como única pieza que llama a git (subproceso sin shell) y a la API de GitHub (`urllib`). `action.yml` es delgada: instala rastro desde su propio commit y llama a `python -I -m rastro.ci.github`.
- **Stack:** Python ≥ 3.11 (la action usa 3.12), Typer, Pydantic 2, PyYAML. Solo biblioteca estándar para lo nuevo (`urllib`, `http.server` en pruebas, `subprocess`, `html.parser` en pruebas).
- **Spec:** [2026-12-14-privacy-ci-design.md](../specs/2026-12-14-privacy-ci-design.md). Los números de sección (§) remiten a él.

## Restricciones globales

Valen para todos los encargos.

1. Pruebas primero. Solo se tocan los archivos de la tarea; lo que falte va a `dudas`. Sin commit. Ningún encargo edita `docs/`.
2. **Ningún literal SQL** (cadenas, números, `DEFAULT`, `CHECK`, `COMMENT`, contenido de `INSERT`) llega al JSON, al Markdown, a las anotaciones, a stderr ni a un mensaje de error (D8). Los mensajes de error **no incluyen rutas ni identificadores del PR**, salvo el de conflicto de `rastro.yml` de §7.8, que pasa por el saneado de DP12.
3. `check-migrations` no hace peticiones de red ni llama a git. Solo `rastro.ci.github` lo hace.
4. No se toca la detección: `src/rastro/detection/**` no cambia, y ninguna regla se ajusta mirando el holdout. Ningún encargo toca `eval/code_sample/holdout/` ni lee el conjunto `sealed`.
5. No cambian el JSON v4 de `scan`, el v1 de `scan-code` ni los reportes F3 (CA6). Sus golden y schemas existentes quedan intactos.
6. Sin dependencias nuevas (D6). `pyproject.toml` no cambia.
7. Identificadores en inglés y mensajes en español. ruff con `line-length` 100.
8. La máquina del propietario es Windows y la CI corre en Linux: todo debe pasar en los dos. Las pruebas de enlaces simbólicos se omiten donde el sistema no permite crearlos.
9. Repo público: los fixtures solo llevan datos sintéticos. Las identidades git de prueba son `rastro-test` / `rastro-test@example.invalid`. Nada de rutas locales.

## Comandos

| Para | Comando (Windows; en Linux, `python` del venv) |
| --- | --- |
| Pruebas | `.venv\Scripts\python.exe -m pytest` |
| Solo F6 | `.venv\Scripts\python.exe -m pytest tests/migrations tests/ci` |
| Lint | `.venv\Scripts\python.exe -m ruff check .` |
| Regenerar schema v1 | `.venv\Scripts\python.exe -m rastro.migrations.models` |
| Medición §7.9 | `.venv\Scripts\python.exe -m eval.evaluate_migrations eval/dataset/labels.csv` |

El `pytest` global no tiene `psycopg`. Hay que usar siempre el del `.venv`.

## Review Focus

Al revisar cada lote, Claude mira primero:

- **Literales:** que ningún literal de una cadena, *dollar-quote* o `enum(...)` cruce del tokenizador a un registro (DP4).
- **Escape:** `<code>` con entidades en el Markdown y escapes de comandos de flujo en las anotaciones (D12, DP11). Además, que stderr no contenga rutas ni identificadores sin sanear.
- **Action:** `-I` en toda invocación de Python, ningún `${{ }}` en `run:` y los `uses:` fijados por SHA (D13).
- **Token:** solo en la cabecera `Authorization`, sin redirecciones (DP8). Nunca en stdout, stderr ni archivos.
- **Git:** lista de argumentos, SHAs validados y sin `textconv` ni diff externo (DP7).
- **Rutas:** absolutas, `..`, enlaces simbólicos en cualquier componente y topes (DP3).

---

## Lote 0 · Contrato, configuración y action

### Tarea T1 · Contrato `migration-check-v1` y registros internos (Codex)

**Lecturas del encargo:** spec §7.3, §7.5 y §8. `src/rastro/models.py` (`_ContractModel`, `Category`, `Status`, `SensitiveSubcategory`, `export_json_schema`) y `src/rastro/code/models.py` como patrón.

**Files**
- Create: `src/rastro/migrations/__init__.py` (vacío salvo docstring)
- Create: `src/rastro/migrations/models.py`
- Create: `src/rastro/migrations/records.py`
- Create: `schemas/migration-check-v1.schema.json` (generado)
- Create (test): `tests/migrations/test_contract_v1.py`

**Interfaces (Produces)**
- `models.py`:
  - Enums (`StrEnum`):
    - `Dialect` (`postgres`, `mysql`), `FailOn` (`none`, `sensitive`, `personal`), `Outcome` (`pass`, `warn`, `fail`);
    - `FileStatus` (los seis de §7.5), `UnrecognizedKind` (los cinco), `ColumnOperation` (`create_table`, `add_column`, `rename_column`);
    - `Classification` (`unclassified`, `declared_personal`, `marked_not_personal`).
  - Modelos estrictos (`extra="forbid"`, `hide_input_in_errors=True`): `ConfigRef`, `MigrationSettings`, `Unrecognized`, `MigrationFile`, `MigrationColumn` (campo `schema_name` con alias `schema`), `MigrationSummary` y `MigrationCheck` (con `schema_version: Literal["1"]` y `to_json()` igual que `Scan`).
  - `export_json_schema(path)`; `python -m rastro.migrations.models` escribe `schemas/migration-check-v1.schema.json`.
- `records.py`: dataclasses congeladas, sin lógica, que comparten las tareas del lote 1.
  - `ExtractedColumn(line, schema, table, column, data_type: str | None, is_text: bool, operation: ColumnOperation)`.
  - `UnrecognizedStatement(line, kind: UnrecognizedKind)`.
  - `ReadResult(statements: int, columns: tuple[ExtractedColumn, ...], unrecognized: tuple[UnrecognizedStatement, ...])`.
  - `CollectedFile(path: str, status: FileStatus, text: str | None)`. `path` es relativa con `/`; `text` solo si `status == analyzed`.
  - `CheckOptions(dialect: Dialect, default_schema: str, fail_on: FailOn, include: tuple[str, ...])`.

**Criterios de aceptación**
- Campos y tipos exactamente como §7.5:
  - `line ≥ 1`;
  - `statements` y todos los conteos de `summary` ≥ 0;
  - `data_type` de hasta 64 caracteres o `null`;
  - `status` de `MigrationColumn` solo admite `personal` o `ambiguous` (otro valor → `ValidationError`);
  - `categories`, `subcategories` y `rule_ids` son listas;
  - `declared_category` es `Category | None`;
  - `config` y `base_config_sha256` aceptan `null`.
- Ningún campo guarda evidencia ni muestras: `MigrationColumn` no tiene `raw_evidence` ni nada parecido.
- El schema versionado es idéntico al regenerado.

**Verificación:** `.venv\Scripts\python.exe -m pytest tests/migrations/test_contract_v1.py`, en verde. Casos:
- un `MigrationCheck` completo (una columna `personal`, una `ambiguous`, un archivo `skipped_symlink` y un `unrecognized` `create_as`) se serializa y valida contra el schema con `jsonschema`, si está disponible, o con `MigrationCheck.model_validate_json`;
- `status="not_personal"` es rechazado;
- un campo extra es rechazado;
- la salida de `export_json_schema` a `tmp_path` es igual byte a byte al archivo de `schemas/`.

### Tarea T2 · `rastro.yml`: sección `personal:` (Codex)

**Lecturas del encargo:** spec §7.8 y §7.4 punto 2. `src/rastro/config.py` completo. `tests/unit/test_config.py` y `tests/unit/test_cli_config.py` como patrón. `tests/unit/report/scans.py`.

**Files**
- Modify: `src/rastro/config.py`
- Modify: `rastro.example.yml`
- Create (test): `tests/unit/test_config_personal.py`

**Interfaces (Produces)**
- `PersonalEntry(_ContractModel)`, estricto:
  - `schema_name` (alias `schema`), `table` y `column: str`, todos obligatorios;
  - `category: Category`;
  - `reason: _MarkReason`;
  - `marked_by: str | None` (máx. 100) y `marked_at: date | None`, igual que `MarkEntry`.
- `RastroConfig.personal: list[PersonalEntry] = []`.
- `LoadedConfig.personal_duplicates: list[int]`: un campo nuevo **con valor por defecto**, al final, para no romper a quien construye `LoadedConfig`. Guarda las posiciones repetidas, contadas desde 1.
- Función pura `config_keys(loaded) -> ConfigKeys` con:
  - `personal: dict[(schema, table, column), PersonalEntry]`;
  - `column_marks: set[(schema, table, column)]`;
  - `table_marks: set[(schema, table)]`.

  La usan `check.py` y la comparación con la base.

**Criterios de aceptación**
- `_validate_config` da mensajes por posición para `personal`, como hace para `not_personal`:
  - «rastro.yml: la entrada N de personal no es válida.»;
  - «rastro.yml: la entrada N de personal tiene un motivo vacío o de más de 200 caracteres.»
- Conflicto:
  - si una `(schema, table, column)` está en `personal` y en una marca `not_personal` **de columna**, `load_config` lanza `ConfigError("rastro.yml: la columna X.Y.Z está en personal y en not_personal.")`;
  - antes de formatear, X, Y y Z pasan por el saneado de DP12;
  - una marca `not_personal` de **tabla** no es conflicto (DP10).
- `rastro scan` con `personal:` sale con código 2 ante el conflicto, sin cambios en `cli.py` (ya mapea `ConfigError`).
- `apply_marks` y `settings.config.marks` no cambian: solo cuentan `not_personal` (D14).
- `rastro.example.yml` agrega un ejemplo de `personal:` con `category` y el comentario de categorías válidas. Debe seguir cargando sin error.

**Verificación:** `.venv\Scripts\python.exe -m pytest tests/unit/test_config_personal.py tests/unit/test_config.py tests/unit/test_cli_config.py`, en verde. Casos:
- carga válida con dos entradas;
- falta de `column` → entrada no válida;
- `category: medical` → entrada no válida;
- `reason: "  "` → mensaje de motivo;
- entrada repetida → `personal_duplicates == [2]`;
- conflicto → mensaje exacto;
- conflicto con un identificador que contiene `\n::error::` → el mensaje no contiene `\n`;
- `personal` + `not_personal` de tabla → carga sin error;
- `rastro.example.yml` carga;
- **CA6:** `scan` con un `rastro.yml` con y sin `personal:` (resto igual) produce JSON v4 idéntico, salvo `settings.config.sha256` (DP14) y los sellos de tiempo. Se usa el mismo patrón sin base que `test_cli_config.py`.

### Tarea T3 · `action.yml` y su prueba estática (Codex)

**Lecturas del encargo:** spec §7.1, §7.7 y §9 (última viñeta), DP5 y DP6.

**Files**
- Create: `action.yml`
- Create (test): `tests/ci/test_action_yml.py`

**Contenido (Produces)**
- `name`, `description` y `branding` opcional.
- Inputs de §7.7 con sus valores por defecto. `github-token` toma por defecto `${{ github.token }}`.
- Outputs `outcome`, `unclassified` y `json-path`, tomados de `steps.rastro.outputs.*`.
- `runs: using: composite`:
  1. `actions/setup-python@<SHA de 40>  # vX.Y.Z` con `id: setup`, `python-version: "3.12"` y `update-environment: false` (DP5).
  2. Un `run` con `shell: bash` y `set -euo pipefail` que crea el venv y lo instala:

     ```
     "$RASTRO_PYTHON" -I -m venv "$RUNNER_TEMP/rastro-venv"
     "$RUNNER_TEMP/rastro-venv/bin/python" -I -m pip install --disable-pip-version-check --no-input "$GITHUB_ACTION_PATH"
     ```

     En `env:`, `RASTRO_PYTHON: ${{ steps.setup.outputs.python-path }}`.
  3. `id: rastro`, `shell: bash`, `run: "$RUNNER_TEMP/rastro-venv/bin/python" -I -m rastro.ci.github`. En `env:` van todos los inputs mapeados como `INPUT_FAIL_ON`, `INPUT_DIALECT`, `INPUT_DEFAULT_SCHEMA`, `INPUT_INCLUDE`, `INPUT_CONFIG`, `INPUT_COMMENT` e `INPUT_GITHUB_TOKEN` (DP6).
- El SHA de `setup-python` lo pone el encargo: Sonnet lo resuelve antes con `git ls-remote` sobre la última etiqueta v5 y lo escribe con el comentario de versión. Codex no lo inventa.
  - Cambio **Aprobado** el 2026-12-14 (propuesto por Sonnet): usar `v7.1.0` (`6d4fd22b20465ccc0f7354476588e8df7c9ca0e0`), la última publicada, en lugar de v5, porque v5 corre sobre Node 20, obsoleto en GitHub Actions. v7.1.0 usa Node 24 y conserva `update-environment` y `python-path`.

**Criterios de aceptación** (la prueba carga el YAML con `yaml.safe_load`):
- Ningún `run:` contiene `${{`. Esto es más estricto que §9, que solo prohíbe `${{ github.event` y `${{ inputs`. Las expresiones solo aparecen en `env:` y `with:`.
- En cada `run:`, toda palabra que invoca Python (`python`, `python3`, `…/bin/python`, `"$RASTRO_PYTHON"`) va seguida de `-I`. No aparece `pip` invocado directamente.
- Todo `uses:` tiene la forma `owner/repo@[0-9a-f]{40}`.
- `using: composite` y todos los pasos `run` llevan `shell: bash`.
- Los siete inputs de §7.7 existen con sus valores por defecto exactos. Los tres outputs existen.
- El step `rastro` invoca exactamente `-I -m rastro.ci.github`.
- La prueba incluye casos negativos con YAML construidos en la propia prueba:
  - un `run:` con `${{ github.event.pull_request.title }}`;
  - `python -m pip` sin `-I`;
  - `actions/checkout@v4`.

  Las tres variantes deben fallar la comprobación. Para eso, la comprobación es una función de la prueba que se aplica al archivo real y a esas variantes.

**Verificación:** `.venv\Scripts\python.exe -m pytest tests/ci/test_action_yml.py`, en verde.

---

## Lote 1 · Lector SQL, archivos y clasificación (depende del lote 0)

### Tarea T4 · Lector SQL acotado (Codex)

**Lecturas del encargo:** spec §7.3, §9 (lector y literales), DP1–DP4.

**Files**
- Create: `src/rastro/migrations/sql_reader.py`
- Create (test): `tests/migrations/test_sql_reader.py`

**Interfaces (Produces):** `read_sql(text: str, *, dialect: Dialect, default_schema: str) -> ReadResult`. Es pura: sin E/S y sin excepciones ante ninguna entrada (todo error de parseo es un `UnrecognizedStatement` `unparsed`).

**Criterios de aceptación**
- Tokenizador:
  - comentarios `--`, `/* */` (anidados en postgres) y `#` (solo en mysql);
  - cadenas `'…'` con `''`;
  - `E'…'` con escapes de barra invertida en postgres; en mysql, barra invertida dentro de `'…'` y `"…"`;
  - `"…"` como identificador, con `""` como escape;
  - `` `…` `` como identificador en mysql;
  - *dollar-quoting* `$$…$$` y `$tag$…$tag$` solo en postgres (no confundir con `$1`);
  - separación por `;` fuera de todo lo anterior.
- El contenido de cadenas y *dollar-quotes* **nunca** se guarda: el token conserva solo su tipo y su línea. Una cadena, *dollar-quote* o comentario sin cerrar termina la entrada. Si la sentencia en curso es `CREATE TABLE` o `ALTER TABLE`, cuenta como `unparsed`.
- Sentencias, columnas, identificadores, tipos e `is_text` como en §7.3, con las precisiones de DP1–DP4.
- `statements` cuenta las sentencias no vacías.
- `line` de una columna es la línea de su identificador. La de un `unrecognized` es la del primer token de la sentencia.

**Verificación:** `.venv\Scripts\python.exe -m pytest tests/migrations/test_sql_reader.py`, en verde. Tabla parametrizada por dialecto con, al menos, estos casos y resultados:

| Entrada (resumen) | Dialecto | Resultado esperado |
| --- | --- | --- |
| `CREATE TABLE clinica.mascotas (id uuid PRIMARY KEY, diagnostico_mascota TEXT NOT NULL);` | postgres | 2 columnas; `diagnostico_mascota`, `text`, `is_text`, línea correcta, `create_table` |
| `CREATE TABLE IF NOT EXISTS "Pacientes" ("Nombre" varchar(80), CONSTRAINT pk PRIMARY KEY (id), UNIQUE (x), CHECK (a > 0));` | postgres | tabla `Pacientes` y columna `Nombre` conservan mayúsculas; restricciones ignoradas; tipo `varchar(80)` |
| `create temp table t (email citext);` | postgres | esquema `public`, `is_text` |
| `ALTER TABLE ONLY s.t ADD COLUMN IF NOT EXISTS telefono text, ADD CONSTRAINT c UNIQUE (x), RENAME COLUMN a TO correo;` | postgres | `telefono` (`add_column`) y `correo` (`rename_column`, `data_type` null, `is_text` falso) |
| `ALTER TABLE t RENAME TO t2;` | postgres | sin columnas, sin `unrecognized` |
| `ALTER TABLE t CHANGE COLUMN a dni varchar(9);` | mysql | `dni` como `rename_column` con tipo `varchar(9)` (DP2) |
| `` CREATE TABLE `cli`.`p` (`email` varchar(100) CHARACTER SET utf8mb4, estado enum('a','b') DEFAULT 'a'); `` | mysql | `email` tipo `varchar(100)`; `estado` tipo `enum(…)`, `is_text` |
| `CREATE TABLE a AS SELECT 1;` / `CREATE TABLE b (LIKE a);` / `CREATE TABLE c PARTITION OF a FOR VALUES IN (1);` | postgres | `create_as`, `create_like`, `partition_of` con su línea; sin columnas |
| `DELIMITER //` … `DELIMITER ;` y después un `CREATE TABLE` | mysql | un `delimiter`; el `CREATE TABLE` posterior sí se extrae (DP1) |
| `CREATE TABLE a.b.c (x int);` / identificador de 129 caracteres / `"a\u0007b"` | ambos | `unparsed`; sin columnas |
| `INSERT INTO t VALUES ('x; CREATE TABLE z (secreto text)');` | postgres | 0 columnas y 0 `unrecognized` |
| `DO $$ BEGIN CREATE TABLE z (secreto text); END $$;` | postgres | 0 columnas |
| `/* CREATE TABLE z (x text); */ -- ;` | ambos | 0 sentencias |
| `INSERT INTO t VALUES ('it\'s; CREATE TABLE z (secreto text)');` | mysql | 0 columnas |
| tipo de 80 caracteres | postgres | `data_type` de 64 caracteres terminado en `…` |

Además, una prueba de **literales centinela**:
- un SQL con `CENTINELA_1`…`CENTINELA_6` en `INSERT`, `DEFAULT`, `CHECK`, `COMMENT ON`, `enum(...)` y un *dollar-quote*;
- `repr(read_sql(...))` no contiene `CENTINELA` en ningún dialecto.

### Tarea T5 · Recolección de archivos (Codex)

**Lecturas del encargo:** spec §7.2 (Rutas) y DP3.

**Files**
- Create: `src/rastro/migrations/files.py`
- Create (test): `tests/migrations/test_files.py`

**Interfaces (Produces)**
- `class PathError(ValueError)`: mensaje fijo «Ruta no válida: usa rutas relativas dentro del directorio actual.» (sin la ruta).
- `parse_files_from(data: bytes) -> list[str]`: separa por NUL, ignora vacíos y decodifica UTF-8 (con `surrogateescape`; una ruta no decodificable queda `unreadable`).
- `matches_include(path: str, patterns: Sequence[str]) -> bool`: semántica de DP3.
- `collect_files(paths: Sequence[str], *, root: Path, include: Sequence[str], max_files: int = 500, max_bytes: int = 1_048_576) -> list[CollectedFile]`.

**Criterios de aceptación**
- Rutas absolutas (`/x`, `C:\x`, `C:x`, `\\srv\x`) o con un componente `..` → `PathError`. Las rutas posicionales se normalizan a `/`.
- Filtro por `include`, sin duplicados y en orden por ruta. Las primeras 500 se analizan; las demás quedan como `skipped_limit`.
- Si **cualquier** componente es enlace simbólico → `skipped_symlink`, y no se abre.
- Inexistente, no regular o error de lectura → `unreadable`.
- Más de `max_bytes` → `skipped_too_large`. Se leen `max_bytes + 1` bytes como máximo.
- No UTF-8 → `skipped_encoding`. Un BOM UTF-8 se acepta.

**Verificación:** `.venv\Scripts\python.exe -m pytest tests/migrations/test_files.py`, en verde. Casos con `tmp_path`:
- `matches_include("a.sql", ["**/*.sql"])` → True;
- `"db/m/001.sql"` → True;
- `"db/m/001.SQL"` → False;
- `"x.sqlx"` → False;
- `"db/a.sql"` contra `["db/*.sql"]` → True;
- `"db/m/a.sql"` contra `["db/*.sql"]` → False;
- 501 archivos → 500 `analyzed` y 1 `skipped_limit`;
- archivo de 1 MiB + 1 byte → `skipped_too_large`;
- bytes `b"\xff\xfe"` → `skipped_encoding`;
- directorio enlazado y archivo enlazado → `skipped_symlink` (con `pytest.skip` si `os.symlink` falla);
- `../x.sql` y ruta absoluta → `PathError` cuyo mensaje no contiene `x.sql`;
- `parse_files_from(b"a.sql\0b c.sql\0")` → `["a.sql", "b c.sql"]`.

### Tarea T6 · Clasificación y política (Codex)

**Lecturas del encargo:** spec §7.4 y §7.5 (`summary`), DP9, DP10 y DP13. `src/rastro/detection/detect.py` y `classify.py` (solo lectura). `config_keys` de T2, cuya firma está en este plan.

**Files**
- Create: `src/rastro/migrations/check.py`
- Create (test): `tests/migrations/test_check.py`

**Interfaces (Produces)**
- `classify_extracted(column: ExtractedColumn, path: str, *, keys: ConfigKeys | None, base_keys: ConfigKeys | None, compare_with_base: bool) -> MigrationColumn | None`. Devuelve `None` si el estado es `not_personal`.
- `build_check(files: Sequence[CollectedFile], *, read: Callable[[str], ReadResult], options: CheckOptions, config: LoadedConfig | None, base_config: LoadedConfig | None, compare_with_base: bool, started_at: datetime) -> MigrationCheck`.
  - Aplica `read` al `text` de cada archivo `analyzed`. Quien llama pasa `functools.partial(read_sql, dialect=…, default_schema=…)`.
  - Así T6 no importa `sql_reader` y su prueba usa un `read` falso que devuelve `ReadResult` construidos a mano.
- `exit_code(outcome: Outcome) -> int`: 3 si `fail`, 0 si no.
- `summary_line(check: MigrationCheck) -> str`: «N columnas nuevas: X sin clasificar, Y por revisar.», donde N = `columns_seen`, X = `personal` sin clasificar e Y = `ambiguous` sin clasificar.

**Criterios de aceptación**
- Se llama a `detect_column(table=, column=, samples=[])` y `classify_column(detections, column=, is_text=, samples=[])` sin tocar umbrales. `rule_ids` sale de las detecciones con confianza ≥ `CONFIDENCE_THRESHOLD`, sin evidencia.
- La clasificación sigue §7.4 con la precedencia de DP10.
- `classified_in_this_pr` sigue DP9.
- `summary` y `outcome` siguen DP13. Las `ambiguous` nunca producen `fail`.
- `settings.config` sale de `LoadedConfig` (`personal_entries` = número de entradas `personal`; `not_personal_marks` = número de `not_personal`). `base_config_sha256` es `null` si no hay base.

**Verificación:** `.venv\Scripts\python.exe -m pytest tests/migrations/test_check.py`, en verde. Casos con `ExtractedColumn` construidas a mano:
- `diagnostico_mascota` (`text`) → `personal`, `sensitive`, categoría `sensitive`, subcategoría `health`, `unclassified`. Con `fail_on` `none` → `warn` y código 0; con `sensitive` → `fail` y 3; con `personal` → `fail` y 3.
- Con entrada `personal:` → `declared_personal`, `declared_category` informada y `pass`.
- Con marca `not_personal` de tabla → `marked_not_personal`. Con marca de columna, también.
- Base sin la entrada → `classified_in_this_pr` True. Base con la entrada → False. `compare_with_base=True` con `base_config=None` → True.
- Una columna ambigua (`notas` `text`, si el clasificador la deja `ambiguous`; si no, cualquier nombre que lo haga, elegido con el clasificador real y anotado en la prueba) con `fail_on=personal` → `warn`, nunca `fail`.
- `id uuid` → no aparece en `columns[]` y sí cuenta en `columns_seen`.
- Un archivo `skipped_encoding` aparece en `files[]` y no cambia el código.
- Lista vacía → `files: []`, `pass` y 0.
- `summary_line` exacto para el caso de `diagnostico_mascota`.

---

## Lote 2 · Salidas y medición (depende del lote 1)

### Tarea T7 · Markdown y anotaciones (Codex)

**Lecturas del encargo:** spec §7.5 (Anotaciones), §7.6 y §9 (Escape), DP11 y DP12. Solo depende del contrato T1: la prueba construye `MigrationCheck` a mano.

**Files**
- Create: `src/rastro/migrations/markdown.py`
- Create: `src/rastro/migrations/annotations.py`
- Create (test): `tests/migrations/test_markdown.py`
- Create (test): `tests/migrations/test_annotations.py`

**Interfaces (Produces)**
- `MARKER = "<!-- rastro-privacy-ci -->"`.
- `render_markdown(check: MigrationCheck, *, max_chars: int = 60_000) -> str`.
- `render_annotations(check: MigrationCheck, *, limit: int = 10) -> list[str]`.
- `sanitize_text(value: str) -> str`: saneado de DP12, que reutilizan `config.py` (T2 lo copia; ver DP12) y `rastro.ci.github`.

**Criterios de aceptación**
- **Markdown:**
  - la primera línea es exactamente `MARKER`;
  - lleva título, resultado («Advertencia», «Falla por política `fail-on: sensitive`», «Falla por política `fail-on: personal`» o «Sin pendientes») y conteos;
  - secciones en el orden de §7.6. Una sección vacía no se muestra, salvo el resultado;
  - el fragmento YAML incluye solo las columnas `personal` + `unclassified`, con `category` según DP11 y `reason: "COMPLETAR"`;
  - pie con versión y «Solo se leyeron nombres y tipos; ningún valor».
- **Escape:** según D12, más DP11. Ningún valor del modelo (identificador, tipo o ruta) aparece fuera de `<code>`. En YAML van con comillas dobles escapadas, dentro de una valla de longitud `max(3, racha máxima de comillas invertidas + 1)`.
- **Tope:** el resultado tiene ≤ `max_chars` siempre. El recorte sigue DP11: el mismo número de filas por lista y «… y N más (ver el JSON del job)».
- **Anotaciones:**
  - una línea por columna `unclassified` (primero las `personal` sensibles, luego las `personal` y después las `ambiguous`), hasta `limit`;
  - todas `::error` si `outcome == fail`; si no, `::warning`;
  - formato `::warning file={ruta},line={n}::Columna personal sin clasificar: {schema}.{table}.{column} ({categoría}{, sensible}).`;
  - para las ambiguas, «Columna por revisar: …»;
  - escapes de §7.5 en el mensaje y en las propiedades.

**Verificación:** `.venv\Scripts\python.exe -m pytest tests/migrations/test_markdown.py tests/migrations/test_annotations.py`, en verde. Casos:
- **Identificador hostil:** ``a`b|c<script>x</script>@usuario::error::%0A`` con un `\n` real.
  - En el Markdown, analizado con `html.parser`, no hay ninguna etiqueta salvo `code`, `br`, `table`/`tr`/`td`/`th`, `details`/`summary` y `sub`, si las usa.
  - El texto fuera de `<code>` no contiene `@usuario`, `<script` ni `|` sin escapar.
  - En las anotaciones, ninguna línea contiene `\n` crudo y la ruta no deja `:` ni `,` sin escapar.
- 2000 columnas → `len(md) ≤ 60_000`, con la línea «… y N más».
- Más de 10 columnas sin clasificar → exactamente 10 anotaciones.
- Resultado `pass` sin columnas → contiene «Sin pendientes».
- Valla: un identificador con cuatro comillas invertidas seguidas produce una valla de 5.

### Tarea T8 · Medición §7.9 (Codex)

**Lecturas del encargo:** spec §7.9 y DP15. `eval/dataset/build.py`, `eval/evaluate.py` (`_Confusion`, `load_labels` y la convención `private`) y `eval/evaluate_code.py` como patrón de CLI.

**Files**
- Create: `eval/evaluate_migrations.py`
- Create (test): `tests/eval/test_evaluate_migrations.py`

**Interfaces (Produces):** `python -m eval.evaluate_migrations LABELS.csv [--seed N] [-o SALIDA.json]`. Genera en un directorio temporal un `.sql` por esquema `dev` u `holdout` (`CREATE TABLE esquema.tabla (col tipo, …);` con los tipos del dataset) y llama a `collect_files` y `build_check` en proceso, con `compare_with_base=False` y sin config. Compara con las etiquetas.

**Criterios de aceptación**
- Solo esquemas `split in {"dev","holdout"}`. Los `sealed` no se generan ni se leen. Los archivos temporales se borran al terminar.
- Predicho personal = `status == personal`. Las ambiguas se cuentan aparte, como en `evaluate.py`.
- Métricas por split: `tp`, `fp`, `fn`, `tn`, precisión, recall, recall de sensibles, ambiguas y ambiguas personales.
- Nombres de falsos positivos y falsos negativos solo para `dev`. En `holdout`, solo agregados.
- No modifica nada en `eval/dataset/`, `labels.csv` ni la detección.

**Verificación:**
- `.venv\Scripts\python.exe -m pytest tests/eval/test_evaluate_migrations.py`, en verde, con estos casos:
  - el generador sobre un `SchemaSpec` mínimo produce el DDL esperado;
  - un split `sealed` en la entrada no genera archivo;
  - la salida de `holdout` no contiene nombres de columnas;
  - las métricas de un caso de juguete son exactas.
- Corrida real del comando de § Comandos. La salida queda pegada en el informe del encargo (`dudas`/notas) para que Claude la anote (CA7).

---

## Lote 3 · Subcomando y action en Python (depende del lote 2)

### Tarea T9 · Subcomando `check-migrations` (Codex)

**Lecturas del encargo:** spec §7.2 y §10 (CA1–CA3), DP16. `src/rastro/cli.py` y `src/rastro/code/command.py` como patrón (salida `-o`, mensajes de E/S y `_ScanCodeCommand`).

**Files**
- Create: `src/rastro/migrations/command.py`
- Modify: `src/rastro/cli.py` (solo registrar `check-migrations` con su clase `_CheckMigrationsCommand` y el mensaje «Argumentos inválidos. Consulta rastro check-migrations --help.»)
- Create (test): `tests/migrations/test_command.py`
- Create (fixtures): `tests/migrations/fixtures/demo/migrations/001_clinica.sql`, `tests/migrations/fixtures/demo/rastro.yml`, `tests/migrations/fixtures/privacy/centinelas.sql`

**Criterios de aceptación**
- Opciones de §7.2 con sus valores por defecto.
- `--config` y `--no-config`, igual que `scan`, con el mismo mensaje si se usan juntos.
- `--base-config` inválido → código 2 con el mensaje de `ConfigError`.
- `--github-annotations` sin `-o` → código 2 con «Usa -o con --github-annotations.» (DP16).
- `PathError` → 2.
- JSON en stdout o en `-o`, con los mensajes de E/S de `scan-code` (código 1).
- `--markdown` escribe el Markdown. `--github-annotations` imprime las líneas en stdout.
- En stderr, `summary_line` y, si hay, «Aviso. Entrada personal repetida: entrada N». Nada más.
- Código final: `exit_code(outcome)` después de escribir todas las salidas.

**Verificación:** `.venv\Scripts\python.exe -m pytest tests/migrations/test_command.py`, en verde, con `CliRunner` y `monkeypatch.chdir` al fixture.
- **CA1:**
  - `check-migrations migrations/001_clinica.sql --no-config` → código 0, `outcome == "warn"` y `diagnostico_mascota` como `personal`, sensible y `unclassified`;
  - con `--fail-on sensitive` → código 3.
- **CA2:**
  - con `--config rastro.yml` (que declara la columna en `personal:`) → `pass`;
  - con `--base-config` a un `rastro.yml` sin la entrada → «Clasificadas en este PR» en el Markdown y `classified_in_this_pr` true.
- **CA3:** sobre `centinelas.sql` (centinelas en `INSERT`, `DEFAULT`, `CHECK`, `COMMENT ON`, `enum` y *dollar-quote*) con `-o`, `--markdown` y `--github-annotations`, ninguna de las salidas contiene `CENTINELA`: JSON, Markdown, stdout ni stderr.
- **Contrato:** el JSON de CA1 valida contra `schemas/migration-check-v1.schema.json`.
- **Errores:**
  - `/abs.sql` y `../x.sql` → 2;
  - `--config` y `--no-config` juntos → 2;
  - `-o` a una carpeta inexistente → 1;
  - `--github-annotations` sin `-o` → 2;
  - sin archivos tras el filtro → `files: []` y 0.
- `--files-from` con un archivo NUL que lista `migrations/001_clinica.sql` y `README.md` → solo se analiza el `.sql`.

### Tarea T10 · `rastro.ci.github` y prueba de punta a punta (Codex)

**Lecturas del encargo:** spec §7.1, §7.7 y §9 (punta a punta), DP5–DP9, DP12 y DP17. Las interfaces de `files`, `check`, `markdown` y `annotations` de este plan.

**Files**
- Create: `src/rastro/ci/__init__.py`
- Create: `src/rastro/ci/github.py`
- Create (test): `tests/ci/test_github.py` (unitarias, con `opener` y `run_git` inyectados)
- Create (test): `tests/ci/test_e2e_local.py`

**Interfaces (Produces)**
- `main(environ: Mapping[str, str] | None = None, *, opener=None, run_git=None) -> int`, y `if __name__ == "__main__": raise SystemExit(main())`.
- Escribe:
  - el JSON en `$RUNNER_TEMP/rastro-migration-check.json`;
  - el Markdown, añadido a `GITHUB_STEP_SUMMARY`, más la línea de fork si aplica;
  - las anotaciones en stdout;
  - `outcome=`, `unclassified=` y `json-path=` en `GITHUB_OUTPUT`, si existe.

**Criterios de aceptación**
- Evento:
  - `GITHUB_EVENT_NAME != "pull_request"` → 2, «Privacy CI solo corre en pull_request.»;
  - SHAs que no casan con `^[0-9a-f]{40}([0-9a-f]{24})?$`, o número de PR que no es un entero positivo → 2, «El evento del PR no es válido.»;
  - inputs fuera de sus valores (`fail-on`, `dialect`, `comment`) → 2, «Input no válido: fail-on.», nombrando el input y no su valor.
- Git según DP7. `base.sha` ausente → 2, «Haz checkout con fetch-depth: 0.».
- Config del PR y de la base según DP9 y DP17.
- Comentario:
  - según §7.7 y DP8. Fork → sin llamadas HTTP y la línea de §7.7 en el resumen;
  - error HTTP → `::warning::No se pudo comentar en el PR (HTTP 403).`, solo con el código; sin respuesta → `::warning::No se pudo comentar en el PR (sin respuesta).`. Ninguno de los dos cambia el código.
- Código de salida: `exit_code(outcome)`. Las excepciones de E/S propias → 1 con mensaje fijo.
- Todo texto de stderr pasa por `sanitize_text`. El token no se imprime nunca.

**Verificación**
- `.venv\Scripts\python.exe -m pytest tests/ci/test_github.py`, en verde, con casos de:
  - evento no PR;
  - SHA con `--output=x`;
  - base ausente;
  - fork, y `head.repo` null → 0 peticiones;
  - tabla de decisión del comentario (existe → `PATCH` aunque sea `pass`; no existe y `warn` → `POST`; no existe, `pass` y sin clasificadas → nada; no existe, `pass` y con clasificadas → `POST`);
  - paginación que se detiene en la página 10 aunque haya más;
  - un comentario con el marcador de **otro** autor que no se edita;
  - token propio → `GET /user` y filtro por su `login`; `/user` con 401 → filtro `github-actions[bot]` (DP8);
  - HTTP 403 en `POST` → aviso exacto y código intacto;
  - respuesta 302 → no se sigue y cuenta como error HTTP;
  - `GITHUB_API_URL` `http://ejemplo` → 2, y `http://127.0.0.1:N` → aceptada;
  - base sin `rastro.yml` → base vacía;
  - base con `rastro.yml` inválido → base vacía y aviso.
- `.venv\Scripts\python.exe -m pytest tests/ci/test_e2e_local.py`, en verde en Windows (CA4). El escenario:
  - repo git temporal con dos commits: la base y el PR con `migrations/001_clinica.sql` (mismo contenido que el fixture de T9, escrito por la propia prueba; ver las notas de Lotes);
  - evento simulado y servidor `ThreadingHTTPServer` en `127.0.0.1:0` que registra las peticiones;
  - `GITHUB_API_URL` apuntando a ese servidor;
  - en el repo del PR, `rastro/__init__.py` y `yaml.py` plantados que crean un archivo `PLANTED` al importarse;
  - proceso lanzado según DP18.

  Comprueba:
  1. Primera corrida: `POST` con cuerpo que empieza por el marcador, y código 0 con `fail-on none`.
  2. Segunda corrida con el comentario existente en el servidor: `PATCH` al mismo id.
  3. `fail-on sensitive` → 3.
  4. PR que declara la columna en `personal:`, con base sin `rastro.yml` → `pass` y `POST` con «Clasificadas en este PR».
  5. PR solo con `README.md` → `pass`, sin `POST` y código 0.
  6. Fork → 0 peticiones.
  7. `PLANTED` no existe tras ninguna corrida.
  8. El token (`ghs_prueba_` + uuid) no aparece en stdout, stderr, el resumen, `GITHUB_OUTPUT`, el JSON ni ningún archivo del repo temporal.
- Tras integrar en `main`: el mismo archivo en verde en la CI de Linux (CA4).

---

## Lote 4 · Documentación de usuario (depende del lote 3)

### Tarea T11 · README (Codex)

**Lecturas del encargo:** spec §7.2, §7.7 (workflow de ejemplo y recomendaciones), §7.8 y §11, y la salida de la medición de T8 (Sonnet la pega en el encargo).

**Files**
- Modify: `README.md`

**Criterios de aceptación**
- Nueva sección «Privacy CI» con:
  - qué hace y qué no lee (solo nombres y tipos);
  - `rastro check-migrations` con sus opciones y códigos 0, 1, 2 y 3;
  - el workflow de ejemplo de §7.7, con `<owner>`/`<sha>` como marcadores y `permissions` mínimos;
  - la recomendación de check obligatorio y CODEOWNERS sobre `.github/` y `rastro.yml` (R1);
  - `fail-on`;
  - sin comentario en forks;
  - límites de §11;
  - la sección `personal:` de `rastro.yml`;
  - los números de la medición: dev con detalle y holdout solo agregado, frente a `rastro scan`.
- Sin rutas locales ni datos personales.

**Verificación:** `.venv\Scripts\python.exe -m pytest` (suite completa) y `.venv\Scripts\python.exe -m ruff check .`, en verde (CA8). Revisión de Claude del texto.

### Fuera de Codex, tras el lote 4

- **Claude:** `docs/arquitectura/privacy-ci.md`, su enlace en `docs/arquitectura/README.md` y la anotación de la medición en la bitácora (CA7).

## Demo y cierre (propietario, no es un encargo)

1. El propietario autoriza el merge a `main` y el **push** de rastro a GitHub, con `action.yml` en un commit público.
2. El propietario crea el repo público `rastro-demo` con:
   - `migrations/000_base.sql`;
   - el workflow de §7.7 con `uses: <owner>/rastro@<sha-completo del commit anterior>` y `actions/checkout` fijado por SHA;
   - protección de rama con el check obligatorio.

   Claude le da los archivos ya redactados (fuera del repo público de rastro si llevan su usuario).
3. El propietario abre un PR con `diagnostico_mascota TEXT` y comprueba:
   - con `fail-on: sensitive`: comentario del bot y check en rojo;
   - cambiando a `none` en el PR: check en verde, comentario editado (no duplicado) con «Advertencia».
4. El propietario revisa y acepta (CA5). Claude anota el resultado en la bitácora y en el estado.

## Cobertura de criterios de aceptación

| CA | Tareas | Verificación |
| --- | --- | --- |
| CA1 | T4, T6, T9 | `test_command.py` (código 0/`warn` y 3) |
| CA2 | T2, T6, T7, T9 | `test_command.py` (`pass` con `personal:`; «Clasificadas en este PR») |
| CA3 | T4, T7, T9 | centinelas en `test_sql_reader.py` y `test_command.py`; escape en `test_markdown.py` y `test_annotations.py` |
| CA4 | T10 | `test_e2e_local.py` en Windows y en la CI de Linux tras integrar |
| CA5 | Demo | Propietario |
| CA6 | T2 (+ suite) | prueba v4 con y sin `personal:`; golden existentes sin cambios |
| CA7 | T8 + Claude | salida de `eval.evaluate_migrations` anotada |
| CA8 | Todas | suite completa y `ruff` en cada lote y al final |

### Pruebas de privacidad

| Riesgo | Prueba |
| --- | --- |
| Literal SQL en salidas | centinelas (T4, T9) |
| HTML, mención o tabla rota en el comentario | identificador hostil con `html.parser` (T7) |
| Inyección de comandos de flujo | anotaciones escapadas (T7); stderr saneado (T2, T10) |
| Código del PR ejecutado | `rastro/` y `yaml.py` plantados (T10); `-I` en `action.yml` (T3) |
| Token filtrado | búsqueda del token en todas las salidas (T10); sin redirecciones (T10) |
| Inyección de argumentos en git | SHAs validados y `--` (T10) |
| `${{ }}` en `run:` | prueba estática (T3) |
| Rutas fuera del repo o enlaces | `test_files.py` (T5) |

## Decisiones del plan

Todas son margen del arquitecto (Opus), **Aprobadas** con el plan el 2026-12-14. Ninguna cambia D1–D18.

- **DP1 · `DELIMITER` (mysql):** la línea `DELIMITER x` registra un `delimiter` con su línea. Se ignora el texto hasta una línea `DELIMITER ;` (sin distinguir mayúsculas), y después el análisis sigue normal. Si no hay cierre, se ignora el resto del archivo.
- **DP2 · Alcance del lector:**
  - `RENAME [COLUMN] a TO b` cuenta como renombrado. `RENAME TO`, `RENAME CONSTRAINT` y `MODIFY` se ignoran.
  - `CHANGE [COLUMN] a b tipo` produce `rename_column` con tipo.
  - `ADD CONSTRAINT|PRIMARY|FOREIGN|UNIQUE|CHECK|INDEX|KEY|FULLTEXT|SPATIAL` no es columna.
  - Una definición `LIKE` dentro de `CREATE TABLE ( … )` registra `create_like`, y las demás definiciones se siguen extrayendo. `CREATE TABLE t LIKE u` (mysql, sin paréntesis) también es `create_like`.
  - Una columna sin tipo en `CREATE TABLE` se extrae con `data_type` null.
  - Una sentencia `ALTER TABLE` sin acciones reconocidas (`OWNER TO`…) se ignora en silencio. Solo los fallos estructurales son `unparsed`: nombre inválido, paréntesis desbalanceados o `ADD COLUMN` sin identificador.
- **DP3 · Rutas e `include`:**
  - En `include`, `**/` equivale a cero o más directorios, `*` y `?` no cruzan `/` y se distingue entre mayúsculas y minúsculas.
  - `include` se aplica a rutas posicionales y a `--files-from`.
  - Los enlaces simbólicos se comprueban en cada componente.
  - Los mensajes de error no muestran la ruta: en CI, stderr va al log, y una ruta con `::` sería un comando de flujo.
- **DP4 · Tipo normalizado:**
  - conserva palabras sin comillas, números y `( ) , [ ]`;
  - todo grupo entre paréntesis con una cadena o un identificador entre comillas se reduce a `(…)`;
  - los tokens del tipo se cierran con la lista de §7.3, más `AUTO_INCREMENT`, `ON`, `AS`, `STORED`, `VIRTUAL`, `CHARSET`, `CHARACTER SET`, `KEY`, `VISIBLE`, `INVISIBLE`, `FIRST`, `AFTER` y `USING`;
  - más de 64 caracteres → 63 + `…`;
  - `is_text` se calcula antes de recortar.
- **DP5 · `setup-python`:** con `update-environment: false` y la ruta tomada de `outputs.python-path`, para no cambiar el Python de los pasos siguientes del usuario.
- **DP6 · Inputs de la composite:** GitHub no expone `INPUT_*` a los `run:` de una composite. Se mapean en `env:` del step (fuera de `run:`, como pide D13). `INPUT_INCLUDE` va con un glob por línea; las líneas vacías se ignoran.
- **DP7 · Git:**
  - `git -c core.quotepath=off diff -z --name-only --no-ext-diff --no-textconv --diff-filter=AMR <base>...<head> --`;
  - existencia con `git cat-file -e <base>^{commit}`;
  - configuración de la base con `git cat-file blob <base>:<ruta>`, sin filtros ni `textconv`.
  - El input `config` debe ser relativo, sin `..` ni `-` inicial. Si no, código 2 con «Input no válido: config.».
  - Si la config del PR es un enlace simbólico → código 2 con «rastro.yml no puede ser un enlace simbólico.».
- **DP8 · Comentario:**
  - **Deduplicación con `github-token` propio** (abierto en §7.7). El autor esperado es el `login` que devuelve `GET /user` con ese token. Si esa llamada falla (el `GITHUB_TOKEN` por defecto da 401/403), es `github-actions[bot]`.
  - Solo se edita un comentario de ese autor que empiece por el marcador. Si hay varios, el más antiguo. Nunca se edita el de otra persona, aunque el token pudiera.
  - Con un token de GitHub App, `/user` falla y puede quedar un comentario por corrida. Es un límite documentado.
  - **HTTP:**
    - `urllib` con un *opener* **sin** manejador de redirecciones; un 3xx cuenta como error, para no reenviar `Authorization` a otro host;
    - timeout de 10 s;
    - cabeceras `Accept: application/vnd.github+json`, `X-GitHub-Api-Version: 2022-11-28` y `User-Agent: rastro-privacy-ci`;
    - `GITHUB_API_URL` debe ser `https://`, o `http://` solo hacia `127.0.0.1` o `localhost` (necesario para la prueba local); otra cosa → código 2 con «GITHUB_API_URL no es válida.».
    - La comparación de fork es `head.repo.full_name` contra `GITHUB_REPOSITORY`, sin distinguir mayúsculas. `head.repo` null cuenta como fork.
- **DP9 · «Clasificada en este PR»:**
  - se compara la clave de la entrada que clasifica: `(s, t, c)` para `personal` y para la marca de columna, `(s, t)` para la de tabla;
  - en la CLI solo con `--base-config`; en la action, siempre;
  - base ausente, inválida o de más de 1 MiB → base vacía, `base_config_sha256` null y, en la action, `::warning::El rastro.yml de la rama base no es válido; se usa una base vacía.` cuando es inválida. Es más visible, no menos.
- **DP10 · Precedencia:** `personal:` de la columna > marca `not_personal` de columna > marca de tabla. El conflicto `personal` contra columna es un error (§7.8). `personal` contra tabla no lo es, y gana `personal`.
- **DP11 · Markdown:**
  - Además del escape de D12, dentro de `<code>` toda la puntuación ASCII salvo `. _ - ,` y el espacio va como entidad numérica. Así no hay autoenlaces, `#123`, énfasis ni enlaces. Es más estricto que D12 y no cambia el contrato.
  - La categoría del fragmento es `sensitive` si la columna es sensible; si no, la primera de `categories` en el orden del enum `Category`.
  - El recorte usa el mismo máximo de filas N para todas las listas (búsqueda binaria de N).
- **DP12 · Saneado de stderr y mensajes:** `sanitize_text` cambia los caracteres de control (C0, DEL y C1) por `?` y antepone un espacio si el texto empieza por `::`.
  - Se aplica al mensaje de conflicto de `rastro.yml` y a todo lo que `rastro.ci.github` escribe en stderr.
  - Para no crear una dependencia de `config.py` hacia `rastro.migrations`, T2 escribe un `_sanitize` propio y equivalente en `config.py`. T7 escribe `sanitize_text`. Una prueba de T7 compara las dos con la misma tabla de casos, importando la privada de `config`.
- **DP13 · `summary`:**
  - `personal`, `ambiguous` y `sensitive` cuentan columnas de `columns[]` (`sensitive` = `sensitive is True`, con cualquier estado);
  - `unclassified` = `personal` o `ambiguous` con `unclassified`;
  - `unclassified_sensitive` = `personal` + `sensitive` + `unclassified`;
  - `files` = longitud de `files[]` y `analyzed_files` = las `analyzed`;
  - `columns_seen` = todas las extraídas.
- **DP14 · CA6:** el `sha256` de `rastro.yml` cambia necesariamente al agregar `personal:`, así que la prueba de identidad del JSON v4 lo excluye junto con los sellos de tiempo. El resto debe ser igual byte a byte.
- **DP15 · Medición:** script único `eval/evaluate_migrations.py`, en proceso, sin CLI externa. No hay umbral (D15).
- **DP16 · Salidas de la CLI:** `--github-annotations` exige `-o`, porque las dos irían a stdout.
- **DP17 · Archivo de la action:** el JSON va en `$RUNNER_TEMP/rastro-migration-check.json`. Esa ruta es el output `json-path`.
- **DP18 · Arranque en la prueba de punta a punta:** el proceso hijo es `[sys.executable, "-I", "-c", <bootstrap>]`. El bootstrap inserta en `sys.path` la carpeta `src` del código bajo prueba y ejecuta `runpy.run_module("rastro.ci.github", run_name="__main__")`. Con eso, la prueba pasa igual en un worktree (cuyo `.venv` apunta a otro checkout), en local y en CI, y sigue comprobando que el directorio de trabajo no entra en `sys.path`. La forma exacta `-I -m rastro.ci.github` la fija la prueba de T3.

## Lotes

| Lote | Tareas | Archivos que tocan | Pruebas existentes que cambia | Depende de |
| --- | --- | --- | --- | --- |
| 0 | T1, T2, T3 | T1: `src/rastro/migrations/__init__.py`, `src/rastro/migrations/models.py`, `src/rastro/migrations/records.py`, `schemas/migration-check-v1.schema.json`, `tests/migrations/test_contract_v1.py` · T2: `src/rastro/config.py`, `rastro.example.yml`, `tests/unit/test_config_personal.py` · T3: `action.yml`, `tests/ci/test_action_yml.py` | — | — |
| 1 | T4, T5, T6 | T4: `src/rastro/migrations/sql_reader.py`, `tests/migrations/test_sql_reader.py` · T5: `src/rastro/migrations/files.py`, `tests/migrations/test_files.py` · T6: `src/rastro/migrations/check.py`, `tests/migrations/test_check.py` | — | 0 |
| 2 | T7, T8 | T7: `src/rastro/migrations/markdown.py`, `src/rastro/migrations/annotations.py`, `tests/migrations/test_markdown.py`, `tests/migrations/test_annotations.py` · T8: `eval/evaluate_migrations.py`, `tests/eval/test_evaluate_migrations.py` | — | 1 |
| 3 | T9, T10 | T9: `src/rastro/migrations/command.py`, `src/rastro/cli.py`, `tests/migrations/test_command.py`, `tests/migrations/fixtures/**` · T10: `src/rastro/ci/__init__.py`, `src/rastro/ci/github.py`, `tests/ci/test_github.py`, `tests/ci/test_e2e_local.py` | — | 2 |
| 4 | T11 | `README.md` | — | 3 |
| 5 | T12 (E76), T13 (E77), T14 (E78) | T12: `src/rastro/ci/github.py`, `src/rastro/migrations/markdown.py`, `src/rastro/migrations/annotations.py`, `src/rastro/config.py`, `src/rastro/migrations/command.py`, `tests/ci/test_github.py`, `tests/ci/test_e2e_local.py`, `tests/migrations/test_markdown.py`, `tests/migrations/test_annotations.py`, `tests/migrations/test_command.py` · T13: `src/rastro/migrations/sql_reader.py`, `tests/migrations/test_sql_reader.py` · T14: `README.md`, `src/rastro/migrations/command.py`, `src/rastro/migrations/files.py`, `tests/migrations/test_command.py`, `tests/migrations/test_files.py` | T12: `test_markdown.py` (cabecera de cobertura y nuevos parámetros), `test_github.py` (condición de creación del comentario), `test_annotations.py` (casos de `sanitize_text`) · T13: `test_sql_reader.py` (casos que hoy no registran nada) · T14: `test_files.py` (mayúsculas en `include`) | 4; T12 y T13 en paralelo; T14 después de T12 y T13 |

Notas:
- **Lote 5** (**Aprobado** 2026-12-15 por el propietario: contenido en la revisión final de F6, «Sí, todo y subir»; reglas de T13 y precisiones de DP3 y DP12 con «Sí, todo y lanzar»): correcciones de la revisión final (`docs/privado/fases-y-pruebas/revision-final-privacy-ci.md`). T12 implementa D19 y D20 y endurece el comentario; T13 cierra silencios del lector (§7.3 «Silencios cerrados», Aprobado); T14 documenta y corrige la CLI. T12 y T13 no comparten archivos. T14 comparte `command.py` y `test_command.py` con T12, por eso va después. Ninguna toca `src/rastro/detection/**`, `eval/` ni el contrato JSON.
- **DP3 precisada** (**Aprobado** 2026-12-15, T14): `include` deja de distinguir mayúsculas; patrón y ruta se comparan tras `str.lower()`. Un `.SQL` en mayúsculas ya no se descarta en silencio. Solo amplía lo que se analiza.
- **DP12 precisada** (**Aprobado** 2026-12-15, T12): el espacio inicial no protege, porque el runner recorta los blancos antes de buscar `::`. `sanitize_text` y `config._sanitize` anteponen `> ` cuando el texto, sin blancos iniciales, empieza por `::`, y cambian también por `?` los caracteres de categoría `Cf`.
- La prueba de punta a punta de T10 usa el mismo SQL que el fixture `tests/migrations/fixtures/demo/migrations/001_clinica.sql` de T9. Como T9 y T10 están en el mismo lote, T10 no lee ese archivo: escribe el SQL dentro de la propia prueba (mismo contenido, fijado en los dos encargos).
- T6 no depende de T4: recibe el lector como parámetro (`read`) y solo usa los registros de T1.
- T7 solo depende de T1. Va en el lote 2 porque el lote 1 ya tiene tres tareas.

## Dependencias nuevas

—

## Decisiones nuevas para el propietario

Ninguna de este plan cambia el contrato, el alcance ni la seguridad aprobados. Las DP son margen. Quedan dos puntos para el propietario, que no bloquean el plan:

- **DN1 `[SEGURIDAD]`** · `.github/workflows/ci.yml` de rastro usa `actions/checkout@v4` y `actions/setup-python@v5` sin fijar por SHA, cuando F6 recomienda lo contrario a sus usuarios. **Recomendación:** fijarlos en un cambio aparte, tras F6, para no mezclar alcance. **Pendiente**.
- **DN2 `[ALCANCE]`** · La demo (CA5) exige merge y push de rastro a GitHub con `action.yml` en un commit público, y crear `rastro-demo`. **Recomendación:** hacerlo tras el lote 4 y la revisión final, con un sí explícito para el push. **Pendiente**.
