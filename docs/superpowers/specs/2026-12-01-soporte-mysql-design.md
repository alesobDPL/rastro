# F4 · Soporte MySQL

[Volver a specs](README.md) · [Hoja de ruta](../../hoja-de-ruta.md)

Estado: **Aprobado** el 2026-12-01 por el propietario, con las seis decisiones P1–P6 de §11 tal como las recomendó Opus (contrato v4; `rastro[mysql]` como extra opcional; sin `--schema` se escanea la base de la URL; MySQL ≥ 8.0 y MariaDB fuera; N9–N13 como lote de mantenimiento aparte; equivalencia de §7.8). Diseñado el 2026-12-01 por el subagente Opus. Las marcas *(por aprobar)* del texto quedan resueltas; las *(decisión de Claude)* quedan dadas por buenas. Falta el plan, que no está autorizado todavía.

## 1. Intención

Rastro escanea hoy solo PostgreSQL. F4 agrega un segundo motor, MySQL, sin tocar la detección, el enmascarado, el riesgo ni los reportes: el conector es la única pieza que conoce el motor. La prueba de valor es la de la hoja de ruta: **el mismo dataset sintético cargado en MySQL da un inventario equivalente al de Postgres**, con una definición de «equivalente» medible (§7.8) y un comando que la comprueba.

La promesa de privacidad no cambia: **ningún valor real leído de la base sale del proceso**, ni en el JSON, ni en los logs, ni en los mensajes de error, tampoco la contraseña de la URL.

## 2. Metas

1. `rastro scan mysql://…` escanea MySQL 8 con las mismas opciones que Postgres (`--schema`, `--exclude-table`, `--sample-size`, `--llm`, `--config`) y produce el mismo contrato JSON con `source.engine = "mysql"`.
2. Sesión de solo lectura y con tiempo máximo por consulta, como en Postgres.
3. `python -m eval.dataset.load` carga el dataset sintético (con la misma semilla) en MySQL.
4. Un servicio MySQL en Docker Compose en el puerto `33069`, sin cambiar el arranque actual de Postgres.
5. Un comando de comparación que dice si dos escaneos (Postgres y MySQL) son equivalentes y, si no, en qué columnas difieren.
6. `rastro report` y `eval/evaluate.py` aceptan los escaneos de MySQL.

## 3. No metas

- MariaDB, Percona, Aurora u otros derivados (`max_statement_time`, catálogos y autenticación distintos). Se documenta como no probado.
- MySQL 5.7 (fin de soporte): se apunta a MySQL 8.0 o superior y se prueba con 8.4 LTS.
- Muestreo aleatorio, vistas, rutinas, disparadores y columnas generadas tratadas aparte (siguen fuera del MVP, como en Postgres).
- Cambiar reglas de detección para ganar en MySQL. Si algo difiere, se corrige el conector o el cargador, no las reglas.
- Medir la capa IA en MySQL (`--llm` funciona, pero la equivalencia se mide sin IA; ver §7.8).

## 4. Antimetas (fracaso aunque funcione)

- Que la URL o la contraseña aparezcan en el JSON, en un reporte, en la salida de error o en un traceback.
- Que el escaneo pueda escribir en la base o leer archivos del cliente (`LOAD DATA LOCAL INFILE`).
- Que cambien las cifras de Postgres de F1–F3 (la suite actual debe seguir verde sin tocar sus pruebas).
- Que la equivalencia «pase» porque el comparador ignora demasiado.

## 5. Restricciones

- Python ≥ 3.11, SQLAlchemy 2 (ya presente). Sin ORM nuevo.
- Repo público: la contraseña de desarrollo de Compose va por variable de entorno con valor por defecto de desarrollo, igual que `RASTRO_PG_PASSWORD`.
- Windows es la máquina del propietario: el driver no debe exigir compilar C.
- La interfaz `Connector` (`src/rastro/connectors/types.py`) ya es independiente del motor; se conserva.

## 6. Enfoques considerados

### 6.1 Driver

| Opción | A favor | En contra |
| --- | --- | --- |
| **PyMySQL** (recomendado) | Python puro, sin compilar en Windows; dialecto `mysql+pymysql` de SQLAlchemy maduro; licencia MIT; `local_infile` apagado por defecto | Algo más lento (irrelevante: muestras de 50 filas); la autenticación `caching_sha2_password` de MySQL 8 sin TLS necesita `cryptography` (extra `pymysql[rsa]`) |
| mysqlclient | El más rápido; dialecto por defecto de SQLAlchemy | Extensión en C, depende de `libmysqlclient`; instalación frágil en Windows |
| mysql-connector-python | Oficial de Oracle | GPL con excepción FOSS; paquete pesado; dialecto menos usado en SQLAlchemy; comportamiento de tipos propio |

Decisión: **PyMySQL** con el extra `rsa` *(decisión de Claude)*. Cómo se instala (extra opcional o dependencia base) es la pregunta P2 *(por aprobar)*.

### 6.2 Abstracción del conector

| Opción | A favor | En contra |
| --- | --- | --- |
| A. Clase `MySQLConnector` aparte, copiando el muestreo | Cero riesgo para Postgres | ~40 líneas duplicadas (muestreo y normalización de valores) |
| **B. Clase aparte + módulo común pequeño** (recomendado) | Cada conector conserva su catálogo, tipos y errores; el muestreo y la normalización de valores (JSON a texto, tope de 1000 caracteres, `None`) viven una sola vez | Toca `postgres.py` en un refactor menor, cubierto por sus pruebas actuales |
| C. `sqlalchemy.inspect()` genérico para ambos | Un solo código de catálogo | Una consulta por tabla; pierde `reltuples` y `typcategory`; cambia el comportamiento de Postgres y arriesga las cifras de F1 |

Decisión: **B** *(decisión de Claude)*. Además, una fábrica `open_connector(url) -> Connector` elige el conector por el esquema de la URL; `cli.py` deja de importar `PostgresConnector` directamente.

### 6.3 Contrato: ¿v3 basta?

`Source.engine` es `Literal["postgresql"]` y `scan-v3.schema.json` lo fija con `const`. Un JSON con `"mysql"` no valida como v3.

| Opción | A favor | En contra |
| --- | --- | --- |
| **v4** (recomendado) | Sigue la regla de F1–F3 (cada cambio de forma sube `schema_version`); un lector v3 no recibe algo que su esquema rechaza; v3 ya está publicado en `origin` | Un archivo de esquema más; `report` y `evaluate` deben aceptar v3 y v4 |
| Ampliar v3 en su lugar | Menos archivos | Rompe la promesa de v3 ya publicada: un JSON «v3» de MySQL falla en una versión anterior de rastro |

Propuesta: **v4 = v3 + `engine ∈ {"postgresql", "mysql"}`**, nada más *(por aprobar, P1)*. Se exporta `schemas/scan-v4.schema.json`; v1–v3 quedan intactos. `rastro report` acepta v3 y v4 (un v3 se lee como v4: es un subconjunto) y sigue rechazando v1 y v2. `eval/evaluate.py` acepta v1–v4.

## 7. Diseño

### 7.1 Flujo

```
rastro scan URL ─▶ open_connector(URL) ─▶ PostgresConnector | MySQLConnector
                                       ─▶ run_scan (sin cambios) ─▶ JSON v4
```

El escáner, la detección, el enmascarado (`scanner.py` aplica `mask` a muestras y evidencias), el riesgo, las marcas y la capa IA no cambian. **El enmascarado sigue en el escáner**: el conector entrega valores crudos en memoria y nunca los registra.

### 7.2 CLI

- `URL` (o `RASTRO_DB_URL`) acepta `postgresql://`, `postgres://` y `mysql://`. `mysql+pymysql://` también se acepta; cualquier otro driver (`mysql+mysqldb://`, `mariadb://`) responde exit 2 con «Motor no soportado» *(decisión de Claude)*.
- Mensajes neutrales al motor: «No se pudo conectar a MySQL.» / «…a PostgreSQL.»; la ayuda dice «PostgreSQL o MySQL». `ConnectionFailed` deja de nombrar PostgreSQL en su texto.
- Si falla la lectura del catálogo: «No se pudo leer el catálogo de MySQL: <motivo>.» / «…de PostgreSQL: <motivo>.» (exit 1). *(Enmienda aprobada el 2026-12-06, por E41 y E42.)*
- Si falta el driver: exit 2 con «Para MySQL instala rastro[mysql]» (si P2 se aprueba como extra). La importación de `pymysql` es perezosa: `rastro scan postgresql://…` no la necesita.

### 7.3 Conector MySQL · conexión

- `make_url(url).set(drivername="mysql+pymysql")`, `hide_parameters=True`, registradores del motor y del pool desactivados (igual que Postgres).
- `connect_args` que **sobrescriben** lo que traiga la URL:
  - `local_infile=False` (bloquea que un servidor hostil pida archivos del cliente).
  - `charset="utf8mb4"`.
  - `connect_timeout=10` si la URL no lo trae.
  - `init_command="SET SESSION transaction_read_only = ON, SESSION max_execution_time = <ms>, SESSION information_schema_stats_expiry = 0"`. Equivale a `default_transaction_read_only` y `statement_timeout` de Postgres; `max_execution_time` solo afecta a `SELECT`, que es todo lo que hace rastro. `information_schema_stats_expiry = 0` evita estimaciones de filas viejas.
- `source()`: `engine="mysql"`, host, puerto (`None` si la URL no lo trae, como en Postgres), base de la URL (`""` si no hay) y usuario. Nunca la contraseña ni los parámetros de consulta.
- TLS: se pasa tal cual con los parámetros `ssl_*` de la URL que acepta el dialecto; se documenta en el README, no se fuerza *(decisión de Claude)*.

### 7.4 Conector MySQL · catálogo

En MySQL «esquema» y «base de datos» son lo mismo: `Table.schema_name` es `TABLE_SCHEMA`.

- Esquemas existentes: `SELECT SCHEMA_NAME FROM information_schema.SCHEMATA` (solo muestra lo que el usuario puede ver). `--schema` inexistente → `SchemaNotFound`, igual que hoy.
- Sin `--schema`: ver P3 *(por aprobar)*. Propuesta: si la URL nombra una base, solo esa; si no, todas las visibles salvo `mysql`, `information_schema`, `performance_schema` y `sys`.
- Una consulta, con alias en minúsculas (MySQL 8 devuelve los nombres del catálogo en mayúsculas):

```sql
SELECT t.TABLE_SCHEMA AS schema_name, t.TABLE_NAME AS table_name, t.TABLE_ROWS AS table_rows,
       c.COLUMN_NAME AS column_name, c.COLUMN_TYPE AS column_type, c.DATA_TYPE AS data_type,
       c.IS_NULLABLE = 'YES' AS nullable
FROM information_schema.TABLES AS t
LEFT JOIN information_schema.COLUMNS AS c
  ON c.TABLE_SCHEMA = t.TABLE_SCHEMA AND c.TABLE_NAME = t.TABLE_NAME
WHERE t.TABLE_TYPE = 'BASE TABLE' AND t.TABLE_SCHEMA IN :schemas
ORDER BY t.TABLE_SCHEMA, t.TABLE_NAME, c.ORDINAL_POSITION
```

- `ColumnInfo.data_type` = `COLUMN_TYPE` (por ejemplo `varchar(255)`, `tinyint(1)`), análogo a `format_type` de Postgres.
- `estimated_rows` = `TABLE_ROWS` (estimación de InnoDB; `None` si es nulo). Las tablas particionadas son una sola `BASE TABLE`: no hay que excluir particiones.
- Exclusiones con `fnmatchcase` sobre `schema.tabla`, igual que Postgres.

Clasificación de tipos, elegida para reproducir la de Postgres (`typcategory` S → texto; S, N y JSON → se muestrean):

| `DATA_TYPE` | `is_text` | `sampled` | Equivalente Postgres |
| --- | --- | --- | --- |
| `char`, `varchar`, `tinytext`, `text`, `mediumtext`, `longtext`, `enum`, `set` | sí | sí | categoría S |
| `smallint`, `mediumint`, `int`, `bigint`, `decimal`, `float`, `double`, `tinyint` salvo `tinyint(1)` | no | sí | categoría N |
| `json` | no | sí | `json`/`jsonb` |
| `tinyint(1)` (`BOOLEAN`), `bit` | no | no | `boolean` (B) |
| fechas y horas, `year`, binarios, `blob`, espaciales y el resto | no | no | resto |

### 7.5 Conector MySQL · muestreo y errores

- Igual que Postgres: `SELECT <columnas muestreadas> FROM <esquema>.<tabla> LIMIT n`, identificadores citados por el dialecto (acentos graves), sin `ORDER BY`. Valores: `str(value)[:1000]`, `None` se conserva, JSON llega como texto desde el servidor. Esta parte vive en el módulo común (§6.2).
- Errores del driver por código, sin el texto del servidor (que trae usuario y host): 1142/1143/1044 → «permiso denegado al leer la tabla»; 3024 → «la consulta superó el tiempo máximo»; otro → «error al leer la tabla (código N)». Los errores de conexión (incluido 1045) → `ConnectionFailed` con el mensaje genérico.
- Los errores de archivo de TLS (`OSError` al preparar `ssl_ca`, `ssl_cert` o `ssl_key`) → `ConnectionFailed`. Un error al consultar el catálogo, con la sesión ya abierta, → `CatalogReadError`: 1142/1143/1044 → «permiso denegado»; 3024 → «la consulta superó el tiempo máximo»; otro código N → «error del servidor (código N)»; sin código → «error desconocido». Los códigos de cliente 2000–2999 (conexión perdida) siguen siendo `ConnectionFailed`. *(Enmienda aprobada el 2026-12-06, por E41.)*

### 7.6 Dataset en MySQL

- `eval/dataset/load.py` gana `--engine postgresql|mysql` (por defecto `postgresql`, sin cambios para quien lo usa hoy) o se elige por el esquema de la URL *(decisión de Claude: por la URL, como `rastro scan`)*. La rama MySQL usa PyMySQL directo.
- Por cada `SchemaSpec`: `DROP DATABASE IF EXISTS` y `CREATE DATABASE … CHARACTER SET utf8mb4 COLLATE utf8mb4_0900_ai_ci` (solo los nombres del dataset, como hoy `DROP SCHEMA … CASCADE`). Sesión con `sql_mode` estricto, para que un valor que no cabe falle en vez de truncarse.
- Tipos: `text → TEXT`, `integer → INT`, `bigint → BIGINT`, `boolean → BOOLEAN`, `date → DATE`, `jsonb → JSON`, `uuid → BINARY(16)` *(decisión de Claude: en Postgres `uuid` no se muestrea; `BINARY(16)` tampoco, así la muestra coincide. Un `CHAR(36)` se muestrearía como texto y rompería la equivalencia por el cargador, no por rastro)*.
- Inserción por lotes con parámetros (nunca valores interpolados), `ANALYZE TABLE` al final y **verificación de integridad**: `COUNT(*)` por tabla igual al número de filas generadas; si no, error y exit 1.
- Mensajes de error genéricos, sin URL ni valores (como el cargador de Postgres).

### 7.7 Docker

- Servicio `mysql` en `docker-compose.yml`: imagen `mysql:8.4`, puerto `33069:3306`, `MYSQL_DATABASE=rastro`, `MYSQL_USER=rastro`, `MYSQL_PASSWORD=${RASTRO_MYSQL_PASSWORD:-rastro_dev}`, `MYSQL_ROOT_PASSWORD=${RASTRO_MYSQL_ROOT_PASSWORD:-rastro_root_dev}`, healthcheck con `mysqladmin ping`.
- Perfil `mysql` (`profiles: ["mysql"]`): `docker compose up -d` sigue levantando solo Postgres; MySQL con `docker compose --profile mysql up -d` *(decisión de Claude)*.
- Un script de inicio montado en solo lectura (`docker/mysql/init/01-grants.sql`) concede a `rastro` permisos sobre las bases del dataset (`veterinaria`, `ecommerce`, `colegio`, `rrhh`, `municipio`). Sin contraseñas en el archivo.
- El README recomienda, para bases reales, un usuario con solo `SELECT` en las bases a escanear.

### 7.8 Equivalencia medible

Se comparan dos escaneos del mismo dataset y la misma semilla, **sin `--llm` y sin `rastro.yml`**, con `--sample-size 200` (mayor que las 120 filas por tabla: se lee la tabla entera y el orden de filas, que difiere entre motores sin `ORDER BY`, deja de importar).

Nuevo comando `python -m eval.compare pg.json mysql.json`. **Equivalente** si y solo si:

1. El conjunto de `(esquema, tabla, columna)` es idéntico.
2. Por columna son iguales: `status`, `sensitive`, `categories` (como conjunto), el conjunto de `(detector, rule_id)` de `findings` y de `suppressed`, y `nullable`.
3. Por tabla: `sampled_rows` igual y `error` nulo en ambos.
4. `summary`: `tables`, `columns`, `personal`, `sensitive`, `ambiguous`, `failed_tables` iguales; `summary.risk` y la lista de `recommendations` (por id y columna) iguales.
5. `eval/evaluate.py` da precisión y recall idénticos por split (dev, holdout, sellado) con ambos JSON.

Se ignoran a propósito, y el comando lo imprime: `source`, fechas, `data_type`, `estimated_rows`, `masked_samples` y `evidence` (texto enmascarado; su regla ya se compara en 2). Salida: exit 0 y «equivalentes»; si no, exit 1 y la lista de diferencias por columna (nombres de columna y campos, nunca valores).

### 7.9 Pruebas

- Unitarias: clasificación de tipos (§7.4, tabla completa), mapeo de errores por código, `connect_args` que pisan `local_infile` e `init_command` de la URL, `source()` sin contraseña, fábrica por esquema de URL, mensaje de driver ausente, comparador (casos equivalentes y cada tipo de diferencia).
- Integración con marca nueva `mysql` y fixture `mysql_url` desde `RASTRO_TEST_MYSQL_URL` (se salta si no está o no responde, como `pg_url`): carga del dataset con verificación de conteos; escaneo de punta a punta; sesión de solo lectura (`@@transaction_read_only = 1`) e `INSERT` rechazado; privacidad (ningún valor de `Dataset.iter_values()` ni la contraseña en el JSON, en stderr ni en los tres reportes); `--schema` inexistente; tabla sin permiso → `error` en la tabla y el resto sigue.
- Equivalencia: prueba de integración que requiere ambas bases y corre §7.8 completo.
- La suite actual de Postgres no cambia.

## 8. Correcciones N9–N13 (heredadas de F3)

El propietario las dejó «para F4». Ninguna toca archivos del conector: `config.py` (N9, N10), `report/markdown.py` (N11), `report/templates/report.html.j2` (N12), `report/view.py` (N13). Propuesta *(por aprobar, P5)*: un **lote de mantenimiento propio dentro del plan de F4**, en paralelo con el primer lote de MySQL, con sus criterios tal como los describe la revisión final de F3 (`docs/privado/fases-y-pruebas/revision-final-reportes.md`). No forman parte de los criterios de aceptación de MySQL, para que un retraso en uno no bloquee al otro. Ojo de coordinación: si v4 obliga a tocar `report/command.py` o `view.py`, ese cambio y N13 no pueden ir en encargos paralelos.

## 9. Criterios de aceptación

| Id | Criterio | Cómo se verifica |
| --- | --- | --- |
| CA1 | Con `docker compose --profile mysql up -d` y `python -m eval.dataset.load --url mysql://…`, el dataset queda cargado y cada tabla tiene exactamente sus filas | Prueba de integración y salida del cargador |
| CA2 | `rastro scan mysql://…` produce un JSON v4 válido contra `schemas/scan-v4.schema.json` con `source.engine = "mysql"` | Prueba de integración |
| CA3 | `python -m eval.compare pg.json mysql.json` responde «equivalentes» (exit 0) con los escaneos de §7.8 | Prueba de integración con ambas bases; el propietario lo repite en la demo |
| CA4 | Precisión y recall de `eval/evaluate.py` idénticos entre Postgres y MySQL en los tres splits | Parte de CA3 |
| CA5 | Ningún valor del dataset ni la contraseña aparece en el JSON, en stderr ni en HTML/Markdown/CSV | Prueba de privacidad sobre MySQL |
| CA6 | La sesión es de solo lectura, con `max_execution_time` y sin `local_infile`, aunque la URL pida otra cosa | Pruebas unitarias y de integración |
| CA7 | `rastro report` acepta v3 y v4 y rechaza v1 y v2 como hoy; `evaluate` acepta v1–v4 | Pruebas unitarias |
| CA8 | La suite completa con Postgres sigue verde sin cambiar sus pruebas, y `ruff` limpio | Suite del conjunto |
| CA9 | README: cómo levantar MySQL, URL, permisos mínimos, TLS, extra de instalación, limitaciones (§3) | Revisión de Claude |

## 10. Riesgos

- **Privacidad.** PyMySQL incluye usuario y host en el texto de sus errores; se descarta ese texto y solo se usa el código (§7.5). Los registradores de SQLAlchemy se apagan como en Postgres. La prueba CA5 cubre también la contraseña.
- **Cadena de conexión.** Pasada como argumento queda visible en la lista de procesos; el README recomienda `RASTRO_DB_URL`. `local_infile` e `init_command` de la URL se pisan (CA6). La URL nunca se repite en mensajes.
- **Integridad del dataset.** `utf8` (utf8mb3) o un `sql_mode` laxo truncarían texto en silencio y la equivalencia fallaría por el cargador: se fuerza `utf8mb4`, modo estricto y conteo de filas (§7.6).
- **Estimaciones de filas.** `TABLE_ROWS` es aproximado y puede quedar en caché; se fija `information_schema_stats_expiry = 0` y se corre `ANALYZE TABLE`. No entra en la equivalencia.
- **Orden de filas.** Sin `ORDER BY`, los primeros N difieren entre motores; la equivalencia usa tabla completa (§7.8). Con muestras parciales pueden diferir `masked_samples` y, en columnas límite, el veredicto: limitación documentada, igual que en Postgres.
- **Mayúsculas en nombres.** `lower_case_table_names` depende del sistema del servidor; el dataset usa minúsculas y Docker corre en Linux. Se documenta.
- **Autenticación MySQL 8.** `caching_sha2_password` sin TLS exige `cryptography`; por eso `pymysql[rsa]`.
- **Capa IA.** El `data_type` de MySQL (`varchar(255)`) llega al prompt en vez de `text`; puede mover el veredicto de la IA. Fuera de la equivalencia; se anota.
- **Privilegios y visibilidad** *(Propuesto, 2026-12-01; descubierto al auditar E34)*. En MySQL, `information_schema.COLUMNS` y `TABLES` solo muestran lo que la cuenta puede ver: una columna sin `SELECT` **no aparece** (no da error de lectura) y una tabla sin ningún privilegio tampoco. Un escaneo con una cuenta restringida produce un inventario parcial sin avisar; `failed_tables` no lo refleja. Con la cuenta del dataset, `permisos.restringida` aparece solo con la columna `id`. Se documenta en el README (recomendar una cuenta con `SELECT` sobre toda la base escaneada). El conector sí lanza `TableReadError` si se pide leer una columna sin permiso (CA5).

## 11. Decisiones por aprobar

| Id | Decisión | Recomendación |
| --- | --- | --- |
| P1 | Contrato v4 (solo amplía `engine`) o ampliar v3 en su lugar | v4 |
| P2 | PyMySQL como extra `rastro[mysql]` o como dependencia base | Extra, como `rastro[llm]` |
| P3 | Alcance sin `--schema`: base de la URL si existe; si no, todas las visibles no de sistema | Sí |
| P4 | Motores soportados: MySQL 8.0+ (probado con 8.4); MariaDB fuera | Sí |
| P5 | N9–N13 como lote de mantenimiento en paralelo dentro del plan de F4 | Sí |
| P6 | Definición de equivalencia de §7.8 (con `uuid → BINARY(16)` y tabla completa) | Sí |

## 12. Lo que queda a quien construye

Nombres internos del módulo común y de la fábrica, la forma exacta de la salida de `eval.compare`, el tamaño de lote de inserción y la estructura de las pruebas, dentro de lo que fija este spec.
