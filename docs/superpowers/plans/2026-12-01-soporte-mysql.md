# Plan F4 · Soporte MySQL

**Estado:** **Aprobado** el 2026-12-01 por el propietario, con las seis decisiones del dictamen de Opus tal como se recomendaron: `cli.py` mantiene `PostgresConnector` como punto de sustitución y lo pasa a `open_connector`; CA8 se entiende como «sin cambiar su comportamiento» (el literal `"3"` pasa a `"4"` en las pruebas de T1 y `test_cli.py` usa `sqlite:///x.db` como URL inválida); N9 cuenta como obsoleta la marca de tabla sobre una tabla sin columnas; N10 detecta con error las claves duplicadas; N11 usa U+FFFD como marcador de bidi en Markdown; el job de MySQL en `ci.yml` queda para después de F4. Lo redactó el subagente arquitecto.

**Objetivo:** `rastro scan mysql://…` escanea MySQL ≥ 8.0 con las mismas opciones que PostgreSQL y produce el contrato v4 (`source.engine = "mysql"`), con resultados equivalentes a los de Postgres sobre el dataset sintético (§7.8 del spec). Además, cerrar N9–N13 de F3 en un lote de mantenimiento aparte.

**Arquitectura:** un módulo común de muestreo (`connectors/sampling.py`) que usan los dos conectores; una fábrica `open_connector` que elige el conector por el esquema de la URL e importa PyMySQL de forma perezosa; un `MySQLConnector` con el mismo protocolo `Connector`; el escáner, la detección, el enmascarado, el riesgo, las marcas y la capa IA no cambian. Contrato v4 = v3 + `engine ∈ {"postgresql","mysql"}`.

**Stack:** el actual (Python ≥ 3.11, Typer, SQLAlchemy 2, psycopg 3, Pydantic 2, PyYAML, jinja2, pytest, ruff) + `PyMySQL[rsa]` como extra `rastro[mysql]`. MySQL 8.4 en Docker (perfil `mysql`, puerto 33069).

**Spec:** [2026-12-01-soporte-mysql-design.md](../specs/2026-12-01-soporte-mysql-design.md) — **Aprobado** 2026-12-01 (P1–P6 resueltas: contrato v4; extra `rastro[mysql]`; sin `--schema` se escanea la base de la URL; MySQL ≥ 8.0, MariaDB fuera; N9–N13 en lote propio; equivalencia según §7.8).

## Global Constraints

- El plan parte del código real a 2026-12-01 (`main` en `e5252b7`). Rutas y líneas citadas son de ese commit.
- **Pruebas nuevas en archivos nuevos.** Una prueba existente solo se edita si la tarea la lista en **Modify (test)** y en la columna «Pruebas existentes que cambia» de `## Lotes`. Cualquier otra prueba existente que falle es un bloqueo que se reporta, no se edita.
- Valores crudos solo en memoria. Ningún mensaje, log, excepción re-lanzada ni salida incluye la URL, la contraseña, el texto del servidor MySQL (trae usuario y host) ni valores de la base. Errores del driver se mapean por **código**, nunca por texto.
- `pymysql` no se importa en el nivel superior de ningún módulo de `src/rastro/`: `rastro scan postgresql://…` debe funcionar sin el extra instalado.
- Los esquemas `schemas/scan-v1.schema.json`, `scan-v2.schema.json` y `scan-v3.schema.json` quedan congelados (byte a byte).
- Mensajes al usuario en español, sin la URL.
- Sin secretos versionados. `.env.example` solo lleva valores de desarrollo por defecto, idénticos a los de `docker-compose.yml`.
- `ruff check .` limpio al cerrar cada tarea.

## Comandos

```powershell
pip install -e ".[dev,mysql]"
docker compose up -d                       # solo Postgres (54329)
docker compose --profile mysql up -d       # además MySQL 8.4 (33069)
$env:RASTRO_TEST_DB_URL    = "postgresql://rastro:<pass>@localhost:54329/rastro"
$env:RASTRO_TEST_MYSQL_URL = "mysql://rastro:rastro_dev@localhost:33069/rastro"
python -m pytest -q                        # unitarias + integración disponibles
python -m pytest -q -m "not integration and not mysql"
python -m pytest -q -m mysql
ruff check .
python -m eval.dataset.load --url mysql://rastro:rastro_dev@localhost:33069/rastro
python -m eval.compare pg.json mysql.json
```

## Review Focus

- Privacidad: texto de errores de PyMySQL descartado; registradores de SQLAlchemy apagados; contraseña ausente de `source()` y de toda salida.
- CA6: `connect_args` pisan lo que traiga la URL (`local_infile`, `init_command`, `charset`).
- CA8: la suite de Postgres no cambia salvo las pruebas listadas (fijan la versión `"3"` o usan `mysql://` como URL inválida).
- La semilla de parche `cli.PostgresConnector` se mantiene (ver Decisiones del plan, DP1).
- Integridad del dataset MySQL: `utf8mb4`, `sql_mode` estricto, conteo por tabla.

---

### Task 1: Contrato v4 y lectores de versiones (lote 0)

**Lecturas del encargo:** spec §6.1, §7.1 (contrato), CA2, CA7; `src/rastro/models.py`; `src/rastro/report/command.py` (`_load_scan`, líneas 33–44); `eval/evaluate.py` (`load_scan`, líneas 84–122).

**Files**
- Modify: `src/rastro/models.py`
- Create: `schemas/scan-v4.schema.json` (generado con `python -m rastro.models`)
- Modify: `src/rastro/report/command.py`
- Modify: `eval/evaluate.py`
- Modify (test): `tests/unit/test_models.py` (`test_schema_version_is_3` → versión 4; `test_json_schema_file_up_to_date` → contra `scan-v4`), `tests/unit/test_scanner.py:62`, `tests/integration/test_llm_scan.py:26`, `tests/integration/test_reports_e2e.py:112`, `tests/eval/test_evaluate.py:375` y `:396–397`, `tests/eval/test_evaluate_v3.py:43,73,84`
- Create (test): `tests/unit/test_contract_v4.py`, `tests/unit/report/test_command_v4.py`, `tests/eval/test_evaluate_v4.py`

**Interfaces**
- Consumes: —
- Produces: `Source.engine: Literal["postgresql", "mysql"]`; `Scan.schema_version: Literal["4"] = "4"`; `report` acepta `"3"` y `"4"`; `eval.evaluate.load_scan` acepta `"1"`–`"4"` y devuelve siempre un `Scan` v4.

- [ ] **Paso 1 · pruebas que fallan** (archivos nuevos):
  - `test_contract_v4.py`: un `Scan` serializado lleva `"schema_version": "4"`; `engine="mysql"` valida; `engine="mariadb"` y `engine="sqlite"` fallan con `ValidationError`; `schemas/scan-v4.schema.json` es idéntico a `Scan.model_json_schema(by_alias=True)` serializado como en `export_json_schema`; `schemas/scan-v4.schema.json` tiene `properties.schema_version.const == "4"` y el enum de `engine` es `["postgresql", "mysql"]`; `scan-v3.schema.json` sigue con `const == "3"` y `engine` solo `"postgresql"`.
  - `test_command_v4.py`: `rastro report` con un JSON v3 válido (Postgres) genera los tres formatos igual que hoy; con un JSON v4 `engine="mysql"` genera los tres formatos y la cabecera muestra `mysql`; `"1"` y `"2"` siguen saliendo con exit 2 y el mensaje «El escaneo es de una versión anterior; vuelve a escanear con esta versión de Rastro.»; `"5"` → exit 2 con el mensaje de JSON inválido.
  - `test_evaluate_v4.py`: `load_scan` con v1, v2, v3 y v4 devuelve `schema_version == "4"`; v3 con un campo desconocido sigue fallando; métricas de un v3 y del mismo documento como v4 son idénticas; `"5"` falla con el mismo error que hoy da una versión desconocida.
- [ ] **Paso 2 · implementación:**
  - `models.py`: `Source.engine: Literal["postgresql", "mysql"]` (conservar `json_schema_extra={"type": "string"}`); `Scan.schema_version: Literal["4"] = Field(default="4", …)`; `__main__` exporta `schemas/scan-v4.schema.json`. No tocar los v1–v3.
  - `report/command.py::_load_scan`: `"1"`/`"2"` → mensaje de versión anterior (sin cambio); `"3"` → copiar el dict con `schema_version="4"` y validar; `"4"` → validar; cualquier otro → `_INVALID_JSON`, exit 2. No tocar `report/view.py` ni las plantillas (ver DP3).
  - `eval/evaluate.py::load_scan`: v1/v2 se elevan a `"4"` (no a `"3"`) con las mismas restricciones de hoy (v1 sin campos IA; v1/v2 sin campos v3); v3 se eleva a `"4"`; v4 se valida directo; desconocida → mismo error de hoy.
- [ ] **Paso 3 · pruebas existentes listadas:** cambiar solo el literal de versión actual `"3"` → `"4"` (y la versión «desconocida» `"4"` → `"5"` en `test_evaluate.py:396–397`). `test_models.py`: renombrar `test_schema_version_is_3` → `test_schema_version_is_4`, aceptar `"4"` y rechazar `"3"` y `"5"`; `test_json_schema_file_up_to_date` apunta a `scan-v4.schema.json`. Las líneas `test_reports_e2e.py:116` (`"2"`) y `test_command.py:49–52` **no** cambian.
- [ ] **Paso 4 · verificación:**
  - `python -m rastro.models` → crea `schemas/scan-v4.schema.json`; `git diff --exit-code schemas/scan-v1.schema.json schemas/scan-v2.schema.json schemas/scan-v3.schema.json` → exit 0.
  - `python -m pytest -q tests/unit tests/eval` → todo verde.
  - `python -m pytest -q -m integration` con Postgres → verde (incluye `test_reports_e2e.py` y `test_llm_scan.py` si hay clave; si no, se saltan como hoy).
  - `ruff check .` → sin hallazgos.
- [ ] **Paso 5 · dejar los cambios** sin commit en la rama del encargo.

**Criterios de aceptación**
- CA7 cubierto: `report` acepta v3 y v4 y rechaza v1/v2 con el mensaje de hoy; `evaluate` acepta v1–v4.
- `tests/unit/report/test_command.py` pasa **sin editar** (la fila `{"schema_version":"4"}` sigue en INVALID porque le faltan campos).
- v1–v3 congelados; v4 regenerable y probado.

---

### Task 2: Fábrica de conectores, muestreo común y CLI (lote 0)

**Lecturas del encargo:** spec §6.2, §7.2, §7.5 (primer punto), CA8; `src/rastro/connectors/postgres.py` (`sample`, `table_read_error`, `CONNECT_TIMEOUT_SECONDS`); `src/rastro/connectors/types.py`; `src/rastro/cli.py` (líneas 88–164); `tests/conftest.py` (`pg_url`); `tests/unit/test_cli.py`.

**Files**
- Create: `src/rastro/connectors/sampling.py`
- Create: `src/rastro/connectors/factory.py`
- Create: `src/rastro/connectors/mysql.py` (esqueleto; la Task 3 lo completa)
- Modify: `src/rastro/connectors/postgres.py`
- Modify: `src/rastro/connectors/types.py`
- Modify: `src/rastro/cli.py`
- Modify: `pyproject.toml`
- Modify: `tests/conftest.py`
- Modify (test): `tests/unit/test_cli.py` (solo el parámetro `"mysql://u:p@h/db"` de la prueba parametrizada de la línea ~32)
- Create (test): `tests/unit/test_sampling.py`, `tests/unit/test_connector_factory.py`, `tests/unit/test_cli_engines.py`

**Interfaces**
- Consumes: —
- Produces:
  - `sampling.sample_table(connection, table: TableInfo, n: int, *, map_error: Callable[[BaseException], TableReadError], driver_errors: tuple[type[BaseException], ...]) -> TableSample` — construye `SELECT <columnas sampled> FROM <schema>.<tabla> LIMIT n` con `sqlalchemy.table/column` y `quoted_name(..., True)`, sin `ORDER BY`; `dict`/`list` → `json.dumps(..., ensure_ascii=False)`; `None` se conserva; resto `str(value)[:1000]`; sin columnas muestreadas → `TableSample(rows=0, values={})`; captura `(SQLAlchemyError, *driver_errors, TypeError, ValueError, RecursionError)` y lanza `map_error(error_del_driver)` `from None` (el error del driver es `exc.orig` si existe, si no `exc`).
  - `factory.engine_for_url(url: str) -> Literal["postgresql", "mysql"]`: `postgresql://`, `postgres://` → `"postgresql"`; `mysql://`, `mysql+pymysql://` → `"mysql"`; otro `mysql+<driver>://` o `mariadb://` (con o sin driver) → `UnsupportedEngine`; cualquier otro esquema → `InvalidUrl`. Comparación sensible a mayúsculas (como hoy: `PostgreSQL://` es inválida).
  - `factory.open_connector(url: str, *, postgres: Callable[[str], Connector] = PostgresConnector, mysql: Callable[[str], Connector] | None = None) -> Connector`: llama `postgres(url)` con **un solo argumento posicional**; para MySQL, si `mysql` es `None`, intenta `import pymysql` (si falla → `MissingDriver`) y luego importa `rastro.connectors.mysql.MySQLConnector`.
  - `types.py`: excepciones `UnsupportedEngine`, `InvalidUrl`, `MissingDriver` (subclases de `Exception`); `ConnectionFailed` con mensaje por defecto neutral «no se pudo abrir la sesión con la base de datos».
  - `mysql.py` (esqueleto): `class MySQLConnector` con `__init__(self, url: str, *, statement_timeout_ms: int = 30000)` que lanza `NotImplementedError("MySQLConnector pendiente")`. Sin importar `pymysql`.
  - Fixture `mysql_url` (sesión) y marca `mysql`.

- [ ] **Paso 1 · pruebas que fallan** (archivos nuevos):
  - `test_sampling.py` con un doble de conexión (objeto con `execute` que devuelve filas fijas; no hace falta base real): columnas no muestreadas se omiten; sin columnas → `rows=0`; `dict`/`list` → JSON con acentos sin escapar; `None` se conserva; valores > 1000 caracteres se cortan; un `TypeError` en la iteración se convierte en lo que devuelve `map_error`; el SQL compilado para el dialecto `postgresql` cita `"schema"."tabla"` y para `mysql` cita con acentos graves; no hay `ORDER BY`.
  - `test_connector_factory.py`: tabla completa de esquemas de §7.2 (incluye `mysql+mysqldb://`, `mariadb://`, `mariadb+pymysql://` → `UnsupportedEngine`; `sqlite:///x.db`, `PostgreSQL://…`, `postgresql:db` → `InvalidUrl`); `open_connector` con un `postgres` falso recibe exactamente `(url,)`; con `sys.modules["pymysql"] = None` (monkeypatch) y URL MySQL → `MissingDriver`; importar `rastro.connectors.factory` y `rastro.cli` no importa `pymysql` (comprobar `"pymysql" not in sys.modules` en un subproceso limpio).
  - `test_cli_engines.py` (`CliRunner`): `scan mariadb://u:p@h/db` → exit 2 y stderr contiene «Motor no soportado»; `scan sqlite:///x.db` → exit 2 y «La URL debe comenzar con postgresql://, postgres:// o mysql://»; MySQL sin driver → exit 2 y «Para MySQL instala rastro[mysql]»; MySQL con conector falso que lanza `ConnectionFailed` → exit 1 y «No se pudo conectar a MySQL.»; Postgres igual → «No se pudo conectar a PostgreSQL.»; ninguna salida contiene la contraseña `p4ss-SENTINEL` usada en la URL; la ayuda de `scan` dice «PostgreSQL o MySQL».
- [ ] **Paso 2 · implementación:**
  - `postgres.py::sample` delega en `sampling.sample_table(..., map_error=table_read_error, driver_errors=(psycopg.Error,))`. `table_read_error` y `CONNECT_TIMEOUT_SECONDS` se quedan en `postgres.py` (las importan `test_postgres_errors.py` y `test_postgres_connect.py`).
  - `cli.py`: sigue importando `PostgresConnector` en el nivel del módulo (semilla de parche de las pruebas, DP1). Orden de validación: URL vacía → «Falta la URL de PostgreSQL o MySQL. Usa el argumento URL o RASTRO_DB_URL.» (exit 2); `engine_for_url` → `InvalidUrl`: «La URL debe comenzar con postgresql://, postgres:// o mysql://.» (exit 2); `UnsupportedEngine`: «Motor no soportado. Usa postgresql://, postgres://, mysql:// o mysql+pymysql://.» (exit 2). Ambas antes de crear el conector, como hoy. Sustituir `PostgresConnector(url)` por `open_connector(url, postgres=PostgresConnector)`; `MissingDriver` → «Para MySQL instala rastro[mysql]: pip install "rastro[mysql]".» (exit 2); `ConnectionFailed` → «No se pudo conectar a MySQL.» o «…a PostgreSQL.» según `engine_for_url` (exit 1). Docstrings: «… bases de datos PostgreSQL o MySQL.».
  - `pyproject.toml`: `mysql = ["PyMySQL[rsa]>=1.1"]` en `[project.optional-dependencies]`; marca `"mysql: pruebas que requieren MySQL"` junto a `integration`.
  - `tests/conftest.py`: fixture de sesión `mysql_url` análoga a `pg_url`: lee `RASTRO_TEST_MYSQL_URL`; `pytest.skip` si no está, si `pymysql` no se puede importar o si `pymysql.connect(..., connect_timeout=3)` falla. Mensajes de salto sin la URL. `pg_url` no cambia.
- [ ] **Paso 3 · prueba existente listada:** en `tests/unit/test_cli.py`, en la prueba parametrizada con `["mysql://u:p@h/db", "PostgreSQL://u:p@h/db", "postgresql:db"]`, sustituir solo `"mysql://u:p@h/db"` por `"sqlite:///x.db"`. Nada más en ese archivo.
- [ ] **Paso 4 · verificación:**
  - `python -m pytest -q tests/unit` → verde, incluidos `test_cli.py`, `test_cli_config.py`, `test_cli_no_llm_subprocess.py`, `test_postgres_errors.py` y `test_postgres_connect.py` sin otros cambios.
  - `python -m pytest -q -m integration` con Postgres → verde (`test_scan_e2e.py` sin cambios).
  - En un entorno sin el extra: `python -c "import rastro.cli, sys; assert 'pymysql' not in sys.modules"` → exit 0.
  - `ruff check .` → sin hallazgos.
- [ ] **Paso 5 · dejar los cambios** sin commit en la rama del encargo.

**Criterios de aceptación**
- `rastro scan postgresql://…` se comporta igual que hoy (CA8) y no necesita PyMySQL.
- Mensajes de §7.2 exactos y sin URL ni contraseña.
- `test_cli.py:79` (`factory.assert_called_once_with(url)`) pasa sin cambios.

---

### Task 3: `MySQLConnector` (lote 1)

**Lecturas del encargo:** spec §7.3, §7.4, §7.5, CA6; `src/rastro/connectors/postgres.py` (modelo a seguir: motor, registradores, `source()`, `list_tables`, `close()`); `src/rastro/connectors/sampling.py`, `types.py` (de la Task 2).

**Files**
- Modify: `src/rastro/connectors/mysql.py` (sustituye el esqueleto)
- Create (test): `tests/unit/test_mysql_types.py`, `tests/unit/test_mysql_errors.py`, `tests/unit/test_mysql_connect.py`

**Interfaces**
- Consumes: `sampling.sample_table`, `ColumnInfo`, `TableInfo`, `TableSample`, `ConnectionFailed`, `SchemaNotFound`, `TableReadError`.
- Produces: `MySQLConnector(url, *, statement_timeout_ms=30000)` que cumple `Connector`; funciones puras `classify(data_type: str, column_type: str) -> tuple[bool, bool]` (`is_text`, `sampled`), `table_read_error(exc) -> TableReadError`, `connect_args(url_query: Mapping[str, str], statement_timeout_ms: int) -> dict`; constante `CONNECT_TIMEOUT_SECONDS = 10`; `SYSTEM_SCHEMAS = frozenset({"mysql", "information_schema", "performance_schema", "sys"})`.

- [ ] **Paso 1 · pruebas que fallan** (sin base real; `pytest.importorskip("pymysql")` en los tres archivos):
  - `test_mysql_types.py`: la tabla completa de §7.4, una fila por `DATA_TYPE`: `char varchar tinytext text mediumtext longtext enum set` → `(True, True)`; `smallint mediumint int bigint decimal float double` y `tinyint` con `COLUMN_TYPE` `tinyint`, `tinyint(4)`, `tinyint unsigned` → `(False, True)`; `json` → `(False, True)`; `tinyint` con `COLUMN_TYPE` `tinyint(1)` y `tinyint(1) unsigned`, y `bit` → `(False, False)`; `date datetime timestamp time year binary varbinary blob longblob geometry point` → `(False, False)`. Comparación en minúsculas.
  - `test_mysql_errors.py`: `pymysql.err.OperationalError`/`ProgrammingError` con códigos 1142, 1143, 1044 → «permiso denegado al leer la tabla»; 3024 → «la consulta superó el tiempo máximo»; 1146 → «error al leer la tabla (código 1146)»; un error con texto `'u'@'h' SENTINEL` nunca deja ese texto en el mensaje; error sin código → «error al leer la tabla».
  - `test_mysql_connect.py`: `connect_args` con URL que trae `local_infile=1`, `init_command=SET x=1`, `charset=latin1` devuelve `local_infile=False`, `charset="utf8mb4"` y el `init_command` de rastro (`SET SESSION transaction_read_only = ON, SESSION max_execution_time = 30000, SESSION information_schema_stats_expiry = 0`); sin `connect_timeout` en la URL → `10`; con `connect_timeout=5` → se respeta `5`; `source()` de `mysql://u:secret@h:3307/db?ssl_ca=x` → `engine="mysql", host="h", port=3307, database="db", user="u"` y ningún campo contiene `secret` ni `ssl_ca`; sin puerto → `port=None`; sin base → `database=""`; el motor se crea con `hide_parameters=True` y los registradores `sqlalchemy.engine`/`sqlalchemy.pool` quedan desactivados (mismo mecanismo que `postgres.py`); un `pymysql.err.OperationalError(1045, …)` al conectar → `ConnectionFailed` con el mensaje neutral, sin texto del servidor.
- [ ] **Paso 2 · implementación** (siguiendo `postgres.py` línea a línea donde aplique):
  - Motor: `make_url(url).set(drivername="mysql+pymysql")`; quitar de la query de la URL `local_infile`, `init_command`, `charset` (y `read_timeout`/`write_timeout` no se tocan); `connect_args=connect_args(...)` que pisa; `hide_parameters=True`; `pymysql` importado dentro del módulo (este módulo solo lo importa la fábrica tras comprobar el driver).
  - `list_tables(schemas, exclude)`: esquemas visibles con `SELECT SCHEMA_NAME FROM information_schema.SCHEMATA`; si `schemas` viene vacío → `[base de la URL]` si existe; si no, todas las visibles menos `SYSTEM_SCHEMAS`; si se pide uno que no está → `SchemaNotFound`. Catálogo con la consulta de §7.4 (alias en minúsculas, `IN` con parámetro expandido `bindparam(..., expanding=True)`). `ColumnInfo.data_type = column_type`; `estimated_rows = table_rows` (o `None`); exclusiones con `fnmatchcase` sobre `schema.tabla`; tabla sin columnas se conserva con `columns=[]` (igual que Postgres).
  - `sample()` → `sampling.sample_table(..., map_error=table_read_error, driver_errors=(pymysql.err.Error,))`.
  - Errores de conexión (`OperationalError` al abrir, incluido 1045, y `InterfaceError`) → `ConnectionFailed()` `from None`.
  - `source()` y `close()` como en Postgres.
- [ ] **Paso 3 · pruebas existentes:** ninguna.
- [ ] **Paso 4 · verificación:** `python -m pytest -q tests/unit/test_mysql_types.py tests/unit/test_mysql_errors.py tests/unit/test_mysql_connect.py` → verde con el extra instalado; sin el extra → «skipped», no error. `python -m pytest -q tests/unit` → verde. `ruff check .` → limpio.
- [ ] **Paso 5 · dejar los cambios** sin commit.

**Criterios de aceptación**
- Clasificación de §7.4 completa y probada; CA6 en su parte unitaria.
- Ningún texto de error del servidor llega a `TableReadError`, `ConnectionFailed` ni a la salida.

---

### Task 4: Dataset en MySQL y Docker (lote 1)

**Lecturas del encargo:** spec §7.6, §7.7, CA1; `eval/dataset/load.py`; `eval/dataset/build.py` (`Dataset`, tipos SQL usados: `text`, `uuid`, `date`, `boolean`, `integer`, `bigint`, `jsonb`); `docker-compose.yml`; `.env.example`; `tests/integration/test_dataset_load.py`.

**Files**
- Modify: `eval/dataset/load.py`
- Modify: `docker-compose.yml`
- Create: `docker/mysql/init/01-grants.sql`
- Modify: `.env.example`
- Create (test): `tests/unit/test_dataset_load_mysql.py`, `tests/integration/test_dataset_load_mysql.py`

**Interfaces**
- Consumes: fixture `mysql_url` y marca `mysql` (Task 2); `build_dataset`, `DEFAULT_SEED`.
- Produces: `load_dataset(url, seed=DEFAULT_SEED)` elige el motor por el esquema de la URL (`mysql://`/`mysql+pymysql://` → MySQL; `postgresql://`/`postgres://` → rama actual, sin cambios de comportamiento); `MYSQL_TYPES: dict[str, str]`; base `permisos` con la tabla `restringida` para la prueba de permisos de la Task 6.

- [ ] **Paso 1 · pruebas que fallan:**
  - `test_dataset_load_mysql.py` (unitaria, sin base): `MYSQL_TYPES` mapea exactamente `text→TEXT, integer→INT, bigint→BIGINT, boolean→BOOLEAN, date→DATE, jsonb→JSON, uuid→BINARY(16)`; todo tipo SQL que aparece en `build_dataset(DEFAULT_SEED)` tiene mapeo; el DDL generado cita identificadores con acentos graves; el `INSERT` usa marcadores `%s` (nunca valores interpolados); `uuid` se convierte a 16 bytes y `jsonb` a texto JSON; un esquema de URL desconocido → error con mensaje genérico, exit 1 en `_main`.
  - `test_dataset_load_mysql.py` (integración, `pytestmark = [pytest.mark.integration, pytest.mark.mysql]`): tras `load_dataset(mysql_url, DEFAULT_SEED)`, cada base del dataset (`veterinaria`, `ecommerce`, `colegio`, `rrhh`, `municipio`) existe con `utf8mb4` / `utf8mb4_0900_ai_ci`, tiene las tablas de `build_dataset` y `COUNT(*)` igual a las filas generadas; cargar dos veces da el mismo resultado.
- [ ] **Paso 2 · implementación:**
  - Rama MySQL con `pymysql.connect` directo (import perezoso; sin el extra → «Para cargar en MySQL instala rastro[mysql].», exit 1): sesión con `sql_mode='STRICT_ALL_TABLES,NO_ZERO_DATE,NO_ZERO_IN_DATE,ERROR_FOR_DIVISION_BY_ZERO'`, `charset='utf8mb4'`, `local_infile=False`; por `SchemaSpec`: `DROP DATABASE IF EXISTS` + `CREATE DATABASE … CHARACTER SET utf8mb4 COLLATE utf8mb4_0900_ai_ci` (solo nombres del dataset); tablas con `MYSQL_TYPES` y la nulabilidad del spec del dataset; `executemany` por lotes; `ANALYZE TABLE` por tabla; verificación `COUNT(*)` = filas generadas; si no coincide → «No se pudo verificar la carga del dataset en MySQL.», exit 1. Errores con mensaje genérico «No se pudo cargar el dataset en MySQL.» sin URL ni valores.
  - `_main`: `--url` (por defecto `RASTRO_DB_URL`) y `--seed` sin cambios; el motor se deduce de la URL. Al terminar imprime solo el número de tablas y filas por base.
  - `docker-compose.yml`: servicio `mysql` (`image: mysql:8.4`, `ports: ["33069:3306"]`, `profiles: ["mysql"]`, `MYSQL_DATABASE=rastro`, `MYSQL_USER=rastro`, `MYSQL_PASSWORD=${RASTRO_MYSQL_PASSWORD:-rastro_dev}`, `MYSQL_ROOT_PASSWORD=${RASTRO_MYSQL_ROOT_PASSWORD:-rastro_root_dev}`, `healthcheck` con `mysqladmin ping -h 127.0.0.1`, volumen `./docker/mysql/init:/docker-entrypoint-initdb.d:ro`). El servicio `db` no cambia.
  - `01-grants.sql` (sin contraseñas): `GRANT ALL PRIVILEGES ON veterinaria.* / ecommerce.* / colegio.* / rrhh.* / municipio.* TO 'rastro'@'%'`; `CREATE DATABASE permisos`; `CREATE TABLE permisos.restringida (id INT PRIMARY KEY, correo VARCHAR(100))` con dos filas sintéticas fijas (no del dataset); `GRANT SELECT (id) ON permisos.restringida TO 'rastro'@'%'` (la tabla es visible pero leer `correo` falla con 1143); `FLUSH PRIVILEGES`.
  - `.env.example`: `RASTRO_MYSQL_PASSWORD=rastro_dev`, `RASTRO_MYSQL_ROOT_PASSWORD=rastro_root_dev`, `RASTRO_TEST_MYSQL_URL=mysql://rastro:rastro_dev@localhost:33069/rastro` con un comentario «solo desarrollo local».
- [ ] **Paso 3 · pruebas existentes:** ninguna; `tests/integration/test_dataset_load.py` (Postgres) pasa sin cambios.
- [ ] **Paso 4 · verificación:**
  - `docker compose up -d` → solo `db`; `docker compose --profile mysql up -d` → `mysql` «healthy».
  - `python -m eval.dataset.load --url mysql://rastro:rastro_dev@localhost:33069/rastro` → exit 0, cinco bases.
  - `python -m pytest -q tests/unit/test_dataset_load_mysql.py` → verde; `python -m pytest -q -m mysql` → verde con MySQL arriba, «skipped» sin él.
  - `python -m pytest -q -m integration` con Postgres → verde. `ruff check .` → limpio.
- [ ] **Paso 5 · dejar los cambios** sin commit.

**Criterios de aceptación**
- CA1. Cargador de Postgres sin cambios de comportamiento. Ningún secreto real versionado.

---

### Task 5: Comparador `eval.compare` (lote 1)

**Lecturas del encargo:** spec §7.8 completo, CA3, CA4; `eval/evaluate.py` (`load_scan`, `load_labels`, `evaluate`, `Metrics`, `SplitMetrics`, `_ArgumentParser`); `src/rastro/models.py`.

**Files**
- Create: `eval/compare.py`
- Create (test): `tests/eval/test_compare.py`

**Interfaces**
- Consumes: `eval.evaluate.load_scan`, `load_labels`, `evaluate` (v4 de la Task 1).
- Produces: `compare(a: Scan, b: Scan, labels: Sequence[LabelRow] | None) -> list[Difference]` con `Difference(where: str, field: str)` (solo nombres, nunca valores); `main(argv) -> int`; uso `python -m eval.compare A.json B.json [--labels RUTA]` (por defecto `eval/dataset/labels.csv`; `--no-labels` omite el punto 5).

- [ ] **Paso 1 · pruebas que fallan** (`test_compare.py`, escaneos construidos en memoria):
  - Dos escaneos idénticos salvo `source`, `started_at`/`finished_at`, `data_type`, `estimated_rows`, `masked_samples` y `evidence` → lista vacía, exit 0, stdout contiene «equivalentes» y la línea de campos ignorados.
  - Un caso por cada diferencia de §7.8, cada uno con exit 1 y la diferencia nombrada `esquema.tabla.columna` + campo: columna que falta o sobra; `status`; `sensitive`; `categories` (y mismo conjunto en otro orden → **no** es diferencia); `(detector, rule_id)` de `findings`; de `suppressed`; `nullable`; `sampled_rows`; `error` no nulo en uno; cada campo de `summary` (`tables`, `columns`, `personal`, `sensitive`, `ambiguous`, `failed_tables`); `summary.risk`; recomendaciones de columna (ids) y catálogo (ids); precisión o recall distintos en un split.
  - Ningún valor de `masked_samples` ni de `evidence` aparece en stdout/stderr aunque difieran (usar `SENTINEL`).
  - Archivo ilegible o JSON inválido → exit 2 con mensaje genérico. No escribe en `eval/results/`.
- [ ] **Paso 2 · implementación:** reglas exactas de §7.8; orden de salida estable (por `esquema.tabla.columna` y campo); `--labels` usa `load_labels` y `evaluate` sobre ambos `Scan` y compara `precision` y `recall` de cada split presente en cualquiera de los dos (dev, holdout y el sellado si sus etiquetas están en el CSV). Mensajes en español.
- [ ] **Paso 3 · pruebas existentes:** ninguna.
- [ ] **Paso 4 · verificación:** `python -m pytest -q tests/eval/test_compare.py` → verde; `python -m eval.compare --help` → exit 0; `ruff check .` → limpio.
- [ ] **Paso 5 · dejar los cambios** sin commit.

**Criterios de aceptación**
- Semántica de §7.8 completa, probada caso a caso; la salida nunca contiene valores.

---

### Task 6: Integración MySQL de punta a punta (lote 2)

**Lecturas del encargo:** spec §7.9, CA2, CA5, CA6; `tests/integration/test_scan_e2e.py` (modelo, incluida la prueba de privacidad); `tests/integration/test_reports_e2e.py` (cómo se generan los tres reportes).

**Files**
- Create (test): `tests/integration/test_mysql_connector.py`, `tests/integration/test_mysql_scan_e2e.py`

**Interfaces**
- Consumes: `mysql_url`, `MySQLConnector`, `load_dataset` (MySQL), base `permisos` del `01-grants.sql`, `schemas/scan-v4.schema.json`.
- Produces: —

- [ ] **Paso 1 · pruebas** (`pytestmark = [pytest.mark.integration, pytest.mark.mysql]`; se saltan sin MySQL):
  - `test_mysql_connector.py`: `SELECT @@transaction_read_only` → 1 y `SELECT @@max_execution_time` → el valor configurado, aun con `?local_infile=1&init_command=SET%20SESSION%20transaction_read_only%3DOFF` en la URL; `@@local_infile` del cliente desactivado (la opción no se envía); un `INSERT` dentro de la sesión del conector falla; `list_tables(["no_existe"], [])` → `SchemaNotFound`; exclusión `veterinaria.*` deja fuera esas tablas; `sample` sobre `permisos.restringida` → `TableReadError` «permiso denegado al leer la tabla»; sin `--schema`, con la URL apuntando a `veterinaria`, solo se listan tablas de `veterinaria`.
  - `test_mysql_scan_e2e.py`: carga el dataset; `rastro scan <mysql_url> -o scan.json --schema <cada base>` → exit 0, stdout vacío; el JSON valida con `Scan.from_json` (el modelo es la fuente de `schemas/scan-v4.schema.json`, cuya igualdad prueba la Task 1; no se añade `jsonschema`), tiene `schema_version == "4"`, `source.engine == "mysql"`, `failed_tables == 0`; escaneo con `--schema veterinaria --schema permisos` → exit 0; `permisos.restringida` aparece solo con la columna `id`, sin `correo`; ninguna tabla tiene `error` y `summary.failed_tables == 0`, porque MySQL oculta en `information_schema` las columnas sin `SELECT` (spec § 10); el error de lectura lo cubre `test_mysql_connector.py` (texto corregido el 2026-12-03; la expectativa anterior era errónea); `--schema no_existe` → exit 1 «No existe uno de los esquemas solicitados.»; **privacidad (CA5)**: replicar la prueba de `test_scan_e2e.py` (mismos ayudantes, copiados al archivo nuevo, no importados de él) sobre el JSON, stderr y los tres reportes de `rastro report` (HTML, Markdown, CSV); la contraseña de `mysql_url` no aparece en ninguna salida.
- [ ] **Paso 2 · implementación:** solo pruebas. Si una falla por el producto, se reporta como bloqueo con la prueba y el síntoma; no se cambia código de `src/`.
- [ ] **Paso 3 · pruebas existentes:** ninguna.
- [ ] **Paso 4 · verificación:** con `docker compose --profile mysql up -d` y `RASTRO_TEST_MYSQL_URL`: `python -m pytest -q -m mysql` → verde, tiempo del escaneo < 120 s; sin MySQL → todo «skipped». `ruff check .` → limpio.
- [ ] **Paso 5 · dejar los cambios** sin commit.

**Criterios de aceptación**
- CA2, CA5 y CA6 (parte de integración) cubiertos por pruebas que pasan con MySQL y se saltan sin él.

---

### Task 7: Prueba de equivalencia Postgres ↔ MySQL (lote 2)

**Lecturas del encargo:** spec §7.8, CA3, CA4; `eval/compare.py` (Task 5); `tests/integration/test_scan_e2e.py`.

**Files**
- Create (test): `tests/integration/test_equivalence.py`

**Interfaces**
- Consumes: `pg_url`, `mysql_url`, `load_dataset`, `eval.compare.main`.
- Produces: —

- [ ] **Paso 1 · prueba** (`pytestmark = [pytest.mark.integration, pytest.mark.mysql]`; se salta si falta cualquiera de las dos bases): carga el dataset en ambas con `DEFAULT_SEED`; en un directorio temporal **sin `rastro.yml`** ejecuta `scan <url> --no-config --sample-size 200 -o {pg,mysql}.json` con `--schema` para las cinco bases, sin `--llm`; ejecuta `eval.compare.main([pg.json, mysql.json])` (con `labels.csv` por defecto) → `0` y stdout contiene «equivalentes». Si falla, el mensaje de la prueba es la salida del comparador (que no trae valores).
- [ ] **Paso 2 · implementación:** solo la prueba. Si no es equivalente, se reporta la lista de diferencias como bloqueo; no se ajusta el comparador ni el conector en este encargo.
- [ ] **Paso 3 · pruebas existentes:** ninguna.
- [ ] **Paso 4 · verificación:** con las dos bases arriba: `python -m pytest -q tests/integration/test_equivalence.py` → 1 passed. A mano: los dos `scan` anteriores y `python -m eval.compare pg.json mysql.json` → exit 0, «equivalentes». `ruff check .` → limpio.
- [ ] **Paso 5 · dejar los cambios** sin commit.

**Criterios de aceptación**
- CA3 y CA4 verificados por prueba automática.

---

### Task 8: README de MySQL (lote 2)

**Lecturas del encargo:** spec §3 (límites), §7.2, §7.3 (TLS), §7.7, §10, CA9; `README.md` actual.

**Files**
- Modify: `README.md`

**Interfaces**
- Consumes: mensajes y comandos de las Tasks 2–5.
- Produces: —

- [ ] **Paso 1 · contenido** (sección «MySQL», en español): instalación `pip install "rastro[mysql]"`; `docker compose --profile mysql up -d` y puerto 33069; formatos de URL aceptados (`mysql://`, `mysql+pymysql://`) y rechazados (`mariadb://`, otros drivers); recomendar `RASTRO_DB_URL` en vez de la URL en la línea de comandos; permisos mínimos (usuario con solo `SELECT` en las bases a escanear; ejemplo `GRANT SELECT ON base.* TO …` sin contraseñas); TLS con parámetros `ssl_ca`/`ssl_cert`/`ssl_key` de la URL, no forzado; sin `--schema` se escanea la base de la URL; limitaciones: MySQL ≥ 8.0, MariaDB fuera, `TABLE_ROWS` aproximado, `lower_case_table_names`, `data_type` distinto puede mover la capa IA, muestras parciales sin `ORDER BY`; cómo correr `python -m eval.compare`.
- [ ] **Paso 2 · verificación:** cada comando del README corre tal cual en el entorno de desarrollo; ningún secreto real; `ruff check .` sin cambios.
- [ ] **Paso 3 · dejar los cambios** sin commit.

**Criterios de aceptación**
- CA9 cubierto punto por punto (revisión de Claude).

---

### Task M1: N9 y N10 · `config.py` (lote M)

**Lecturas del encargo:** `docs/privado/fases-y-pruebas/f3-correcciones-pendientes.md` (N9, N10); `src/rastro/config.py` (`MarkEntry`, `_parse_yaml`, `apply_marks`).

**Files**
- Modify: `src/rastro/config.py`
- Create (test): `tests/unit/test_config_n9_n10.py`

- [ ] **Paso 1 · pruebas que fallan:**
  - N9: una marca de tabla sobre una tabla con `columns=[]` **no** cuenta en `applied` y aparece en `stale`; una marca de tabla sobre una tabla con columnas sigue contando como hoy.
  - N10: `schema: ""` y `column: ""` → `ConfigError` «rastro.yml: la entrada N de not_personal no es válida.»; un YAML con una clave repetida en la misma entrada (por ejemplo dos `reason:`) o en la raíz → `ConfigError` «rastro.yml: el YAML tiene claves duplicadas.» (ver pregunta 4 del dictamen).
- [ ] **Paso 2 · implementación:** `apply_marks` añade `table_key` a `applied` solo si `table.columns` no está vacía; `MarkEntry.schema_name` y `column` con `min_length=1`; `_parse_yaml` usa un `SafeLoader` derivado que rechaza claves duplicadas en cualquier mapeo, manteniendo la comprobación de alias y la captura de errores actual.
- [ ] **Paso 3 · pruebas existentes:** ninguna; las de `config` actuales pasan sin cambios.
- [ ] **Paso 4 · verificación:** `python -m pytest -q tests/unit` → verde; `ruff check .` → limpio.

**Criterios de aceptación:** N9 y N10 cerrados según la revisión final de F3; sin cambios de contrato (`MarkEntry` no forma parte del JSON Schema).

### Task M2: N11 · controles bidi en Markdown (lote M)

**Lecturas del encargo:** N11; `src/rastro/report/markdown.py` (`_ESCAPES`, `_escape`).

**Files**
- Modify: `src/rastro/report/markdown.py`
- Create (test): `tests/unit/report/test_markdown_bidi.py`

- [ ] **Paso 1 · pruebas que fallan:** cada carácter de U+200E–U+200F, U+202A–U+202E y U+2066–U+2069 en un nombre de esquema, tabla o columna se sustituye por el marcador visible `�` (U+FFFD); ningún carácter de esos rangos queda en el Markdown generado; los escapes actuales (`|`, `*`, saltos de línea…) no cambian.
- [ ] **Paso 2 · implementación:** añadir esos códigos a `_ESCAPES` con valor `"�"`.
- [ ] **Paso 3 · pruebas existentes:** ninguna.
- [ ] **Paso 4 · verificación:** `python -m pytest -q tests/unit/report` → verde; `ruff check .` → limpio.

**Criterios de aceptación:** N11 cerrado en Markdown; el HTML queda como está (impacto solo visual, anotado en F3).

### Task M3: N12 y N13 · plantilla HTML (lote M)

**Lecturas del encargo:** N12, N13; `src/rastro/report/templates/report.html.j2` (líneas 152–153, 225–228, 466, 486); `src/rastro/report/view.py` (`ReportSummary`, líneas 58–65 y 476–479).

**Files**
- Modify: `src/rastro/report/templates/report.html.j2`
- Create (test): `tests/unit/report/test_html_n12_n13.py`

- [ ] **Paso 1 · pruebas que fallan:** el HTML contiene una regla CSS para `.table-wrap` (`overflow-x: auto`); no hay `@media` anidado (una sola `@media (max-width: 1024px)`); las cuatro métricas de la cabecera salen de `view.summary` (`personal`, `sensitive`, `ambiguous`, `dismissed`): con un `Scan` cuyo `summary.ambiguous` difiere del número de filas de «Revisar», la métrica «Ambiguas» muestra `summary.ambiguous`.
- [ ] **Paso 2 · implementación:** definir `.table-wrap { overflow-x: auto; }`; dejar una sola media query; líneas 227–228 → `{{ view.summary.ambiguous }}` y `{{ view.summary.dismissed }}`. Los contadores de las secciones «Revisar» y «Marcadas» (líneas 414, 434) siguen con `review_count`/`marked_count`. `view.py` no se toca.
- [ ] **Paso 3 · pruebas existentes:** ninguna; si alguna prueba de reportes fija «Ambiguas» con `review_count`, se reporta como bloqueo.
- [ ] **Paso 4 · verificación:** `python -m pytest -q tests/unit/report` → verde; `python -m pytest -q -m integration` (reportes) → verde; `ruff check .` → limpio.

**Criterios de aceptación:** N12 y N13 cerrados; métricas de cabecera de una sola fuente (`Summary` del contrato).

---

### D1: Demo (Claude y el propietario)

Con las dos bases arriba y el dataset cargado (`python -m eval.dataset.load --url …` para cada una): `rastro scan <pg> --no-config --sample-size 200 -o pg.json --schema …×5`, lo mismo con `<mysql>`; `python -m eval.compare pg.json mysql.json` → «equivalentes», exit 0; `rastro report mysql.json` genera los tres formatos y la cabecera dice `mysql`; `rastro scan mariadb://…` → «Motor no soportado».

## Decisiones del plan

- **DP1 · semilla `cli.PostgresConnector`.** El spec (§6.2) dice que `cli.py` deja de importar `PostgresConnector`. Doce pruebas existentes lo parchean (`test_cli.py`, `test_cli_config.py`, `test_cli_no_llm_subprocess.py`) y `test_cli.py:79` exige `factory.assert_called_once_with(url)`. Para cumplir CA8 el plan lo mantiene como nombre de módulo y lo pasa a `open_connector(url, postgres=PostgresConnector)`. Desviación menor del spec; **Aprobado** el 2026-12-01 (pregunta 1).
- **DP2 · pruebas que fijan la versión.** P1 (contrato v4) obliga a cambiar el literal `"3"` en las pruebas listadas en Task 1; y `test_cli.py` usaba `mysql://` como URL inválida. Se interpreta CA8 como «sin cambiar su comportamiento»; las ediciones se limitan a esos literales. **Aprobado** el 2026-12-01 (pregunta 2).
- **DP3 · N13 frente a v4.** v4 solo toca `report/command.py`. `view.py` ya guarda `Header.engine` como `str` y la plantilla muestra `{{ header.engine }}` (línea 196), así que no hace falta tocarlos para `mysql`. N13 se resuelve solo en la plantilla. **No hay colisión** entre el lote M y el lote 0 en `report/`.
- **DP4 · N12 y N13 en una sola tarea**, porque comparten `report.html.j2`.
- **DP5 · base `permisos`** creada por `01-grants.sql` con permiso por columna: es la única forma de tener en MySQL una tabla visible en `information_schema` cuya lectura falla (sin `SELECT` alguno, la tabla no aparece).
- **DP6 · `mysql.py` esqueleto en lote 0**, para que la fábrica y sus pruebas existan antes del conector; la Task 3 lo reemplaza entero.
- **DP7 · precisiones del lote M** (**Aprobado** 2026-12-02; donde difieran de las tareas M2 y M3, mandan estas). N11: en texto y tablas del Markdown el control bidi se sustituye por U+FFFD; en los fragmentos YAML se escribe como escape `\uXXXX`, para que la marca de `rastro.yml` siga identificando la columna exacta. N12: «una sola media query» significa sin anidamiento; quedan dos hermanas, `(width < 1024px)` y `(max-width: 1024px)`, y el diseño no cambia a ningún ancho. N11 no se amplía al HTML en este lote (posible mejora posterior).

## Lotes

| Lote | Tareas | Archivos que tocan | Pruebas existentes que cambia | Depende de |
| --- | --- | --- | --- | --- |
| 0 | T1, T2 (en paralelo) | T1: `models.py`, `schemas/scan-v4.schema.json`, `report/command.py`, `eval/evaluate.py` · T2: `connectors/{sampling,factory,mysql,postgres,types}.py`, `cli.py`, `pyproject.toml`, `tests/conftest.py` | T1: `test_models.py`, `test_scanner.py:62`, `integration/test_llm_scan.py:26`, `integration/test_reports_e2e.py:112`, `eval/test_evaluate.py:375,396–397`, `eval/test_evaluate_v3.py:43,73,84` · T2: `test_cli.py` (un parámetro) | — |
| 1 | T3, T4, T5 (en paralelo) | T3: `connectors/mysql.py` · T4: `eval/dataset/load.py`, `docker-compose.yml`, `docker/mysql/init/01-grants.sql`, `.env.example` · T5: `eval/compare.py` | — | 0 (T3 ← T2; T4 ← T2; T5 ← T1) |
| 2 | T6, T7, T8 (en paralelo) | T6: pruebas nuevas · T7: prueba nueva · T8: `README.md` | — | 1 |
| M | TM1, TM2, TM3 (en paralelo) | TM1: `config.py` · TM2: `report/markdown.py` · TM3: `report/templates/report.html.j2` | — | — (no comparte archivos con 0, 1 ni 2; N13 no choca con v4: DP3) |

- El lote M puede correr junto a cualquier otro lote. Si rige el máximo de 3 encargos simultáneos, se recomienda lanzarlo **justo después del lote 0** y antes del 1, o entre el 1 y el 2.
- **Ambigüedad:** ningún lote queda marcado como ambiguo. Las únicas dependencias de una decisión del propietario son DP1 (lote 0, T2), DP2 (lote 0, T1) y la detección de claves duplicadas en TM1 (pregunta 4): si el propietario decide distinto, Sonnet ajusta el encargo antes de lanzarlo; si cambia el enfoque de DP1, el lote 0 vuelve a Opus.

## Dependencias nuevas

- `PyMySQL` con el extra `rsa` (`PyMySQL[rsa]>=1.1`, trae `cryptography` para `caching_sha2_password`), como extra opcional `rastro[mysql]`.
- Imagen Docker `mysql:8.4` (solo desarrollo, perfil `mysql`).
