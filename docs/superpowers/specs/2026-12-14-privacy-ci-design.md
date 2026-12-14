# F6 · Privacy CI

[Volver a specs](README.md) · [Hoja de ruta](../../hoja-de-ruta.md)

Estado: **Propuesto** el 2026-12-14 (redactado por el subagente Opus). Las cuatro decisiones D1–D4 de §12 están **Aprobadas** por el propietario el 2026-12-14 («Sí, todas»). El resto del documento, incluidas las decisiones D5–D18, sigue **Propuesto** hasta que el propietario apruebe el spec. Revisión de Claude (2026-12-14), también **Propuesta**: Python aislado con `-I` en la action (D13), comentario cuando el propio PR clasifica columnas y base vacía si la rama base no tiene `rastro.yml` (§7.7, mitigación de R1).

## 1. Intención

Rastro inventaría los datos personales que una base **ya** guarda (F1–F4) y dónde se filtran desde el código (F5). F6 actúa **antes**: cuando un pull request agrega una columna con datos personales en una migración `.sql` y nadie la ha clasificado, un bot lo dice en el PR, y la verificación advierte o falla según lo que decida el repositorio.

Condición de «terminada» (hoja de ruta): en un repo de demostración, un PR con `diagnostico_mascota TEXT` recibe el comentario del bot, y la verificación falla o advierte según la configuración.

La promesa de privacidad se mantiene: en CI no se conecta a ninguna base ni se lee ningún dato. Rastro solo lee el **texto DDL** de las migraciones, y el comentario muestra **solo identificadores y tipos**, nunca valores (por ejemplo, los de un `INSERT` de semilla).

## 2. Objetivos

1. `rastro check-migrations` lee archivos `.sql` y extrae las columnas que se crean (`CREATE TABLE`), se agregan (`ALTER TABLE … ADD`) o se renombran. Las clasifica con la **capa de nombre de F1** (`detect_column` sin muestras y `classify_column`) y decide para cada una si está **sin clasificar**.
2. Produce un JSON versionado (`schemas/migration-check-v1.schema.json`), el Markdown del comentario y anotaciones de GitHub, y termina con un código de salida que aplica la política `--fail-on`.
3. Una *composite action* `action.yml` en la raíz del repo de rastro: instala rastro desde su propio commit, calcula los `.sql` del PR, escribe el resumen del job, crea o actualiza **un solo** comentario en el PR y deja el check en verde o en rojo.
4. `rastro.yml` admite una sección opcional `personal:` para declarar que una columna personal ya está clasificada (D2).
5. Repo de demostración público `rastro-demo`, creado por el propietario, más una prueba local de punta a punta con un evento simulado (D4).

## 3. No objetivos

- Migraciones de Django, Alembic u otros ORM (hoja de ruta, «Fuera del MVP»). Solo `.sql`.
- Capa IA o capa de patrones en CI: no hay muestras, y la capa IA mandaría identificadores a un tercero desde el CI de otro repositorio.
- Comentar en PRs desde forks (D1), `pull_request_target`, `workflow_run`, GitHub App o identidad propia del bot.
- Conectarse a la base del repo, aplicar migraciones o simular el esquema resultante (no se sigue `DROP COLUMN` ni se reconstruye el esquema completo).
- Revisar columnas que ya existían antes del PR y que el PR no toca.
- Publicar en GitHub Marketplace, etiquetar versiones de la action o publicar en PyPI (eso es F7).
- Runners Windows: la action se documenta para Linux (`ubuntu-latest`).
- Cambiar el JSON de `rastro scan` (v4), el de `scan-code` (v1) o los reportes F3.

## 4. Antiobjetivos (fracaso aunque funcione)

- Un valor literal del SQL (cadenas, números, contenido de `INSERT`, `DEFAULT`, `COMMENT ON`, `CHECK`) aparece en el JSON, el Markdown, las anotaciones, el resumen del job o un mensaje de error.
- El token de GitHub aparece en un log, un archivo o un mensaje de error, o la action pide más permisos que `contents: read` y `pull-requests: write`.
- Un valor del PR (nombre de rama, título, nombre de archivo, identificador SQL) se interpola en un script de shell, o inyecta un comando de flujo (`::…::`), una mención (`@`) o HTML activo en el comentario.
- `check-migrations` hace una petición de red. Solo el paso de la action que publica el comentario habla con la API de GitHub (§7.7).
- La action ejecuta, importa o instala código del PR. Rastro se instala desde el commit de la action, no desde el repo analizado.
- Un PR que solo toca archivos que no son `.sql` hace fallar el check.

## 5. Restricciones

- Las de F1–F5: identificadores en inglés, mensajes en español, repo público, Python ≥ 3.11, Windows como máquina del propietario (la CLI y las pruebas deben pasar ahí; la action corre en Linux).
- `rastro.yml` hoy es estricto (`extra="forbid"`): una clave nueva es un cambio de contrato y las versiones anteriores de rastro rechazarán un archivo con `personal:`. Aceptado en D2; `version` sigue en `1` porque no se publicó en PyPI.
- Comprobado el 2026-12-14 en docs.github.com (sin enviar datos del proyecto):
  - en un PR desde un fork, `GITHUB_TOKEN` tiene permisos de solo lectura y no se pasan secretos al runner;
  - `pull_request_target` y `workflow_run` tienen token de escritura, y GitHub advierte contra ejecutar código del PR con ellos;
  - crear (`POST /repos/{owner}/{repo}/issues/{n}/comments`) y editar (`PATCH …/issues/comments/{id}`) un comentario exige *write* en Issues **o** en Pull requests; crear contenido rápido puede activar límites secundarios;
  - el resumen del job admite 1 MiB por step y muestra hasta 20 resúmenes por job; si falla su carga, no cambia el estado del job;
  - GitHub recomienda fijar las actions por SHA completo, pasar los valores no confiables por variables de entorno y dar a `GITHUB_TOKEN` el mínimo de permisos;
  - `GITHUB_TOKEN` tiene un límite de 1000 peticiones por hora por repositorio.
- **No verificado** en la documentación oficial: el largo máximo del cuerpo de un comentario (se cita 65 536 caracteres), el tope de anotaciones por step y que `gh` y `jq` vengan preinstalados. El diseño no depende de ninguno: trunca el comentario por su cuenta (§7.6), limita las anotaciones (§7.5) y no usa `gh` ni `jq` (§7.7).

## 6. Enfoques considerados

| Enfoque | A favor | En contra |
| --- | --- | --- |
| **A. Subcomando `check-migrations` + composite action propia** (recomendado, D5) | Lo que pide la hoja de ruta; reutiliza la capa de nombre y las marcas de F3; el CLI se prueba sin GitHub; la action es delgada y se fija por SHA; sin código de terceros con token de escritura | Hay que escribir un lector SQL acotado y el cliente mínimo de la API de comentarios |
| B. Solo el CLI más un workflow de ejemplo con una action de comentarios de terceros | Unas 1–2 tareas menos | Código ajeno con token de escritura; no es «una action» de rastro; la política queda repartida en YAML del usuario |
| C. Action JavaScript o Docker, o GitHub App | Comentarios en forks (con App); interfaz pulida | Alojamiento, secretos e identidad propia; otro lenguaje y otra cadena de compilación; desproporcionado para el MVP |

Recomendado: **A**.

## 7. Diseño

### 7.1 Flujo

```
PR (evento pull_request)
  └─ action.yml (composite, Linux)
       1. setup-python fijado por SHA → venv en RUNNER_TEMP → pip install "$GITHUB_ACTION_PATH"
       2. python -I -m rastro.ci.github  (el del venv; lee GITHUB_EVENT_PATH y variables INPUT_*)
            a. git diff -z --name-only --diff-filter=AMR <base.sha>...<head.sha>  → lista NUL
            b. git show <base.sha>:<config> → rastro.yml de la base (si existe)
            c. check-migrations (en proceso): JSON + Markdown + anotaciones
            d. escribe el Markdown en GITHUB_STEP_SUMMARY
            e. si el PR es del mismo repo y comment=true: crear o editar el comentario
            f. sale con el código de la política (0 o 3)
```

`check-migrations` no sabe nada de git ni de GitHub. `rastro.ci.github` es la única pieza que llama a git (subproceso con lista de argumentos, sin shell) y a la API.

### 7.2 CLI

```
rastro check-migrations [ARCHIVO.sql ...]
    [--files-from LISTA]                  # rutas separadas por NUL (salida de git diff -z)
    [--include GLOB ...]                  # por defecto **/*.sql (incluye la raíz); se compara con la ruta relativa
    [--dialect postgres|mysql]            # por defecto postgres
    [--default-schema NOMBRE]             # por defecto public
    [--config RUTA | --no-config]         # por defecto ./rastro.yml si existe
    [--base-config RUTA]                  # rastro.yml de la rama base, para «clasificada en este PR»
    [--fail-on none|sensitive|personal]   # por defecto none
    [-o SALIDA.json] [--markdown SALIDA.md] [--github-annotations]
```

- Sin archivos tras el filtro: JSON con `files: []`, resultado `pass` y código 0.
- **Rutas:** relativas al directorio actual. Se rechazan (código 2) las rutas absolutas y las que salen del directorio con `..`. Los enlaces simbólicos no se siguen: el archivo se reporta como `skipped_symlink`. Se omiten, con estado propio, los archivos de más de 1 MiB (`skipped_too_large`), los que no son UTF-8 (`skipped_encoding`) y los que no se pueden leer (`unreadable`). Tope de 500 archivos: los demás cuentan como `skipped_limit`.
- **Códigos de salida (D10):** `0` resultado `pass` o `warn`; `3` resultado `fail` por la política; `1` error de E/S al escribir las salidas; `2` uso inválido o `rastro.yml` inválido (mismos mensajes que `rastro scan`). Un archivo omitido no cambia el código; se informa.
- Consola: una línea por stderr con los conteos («N columnas nuevas: X sin clasificar, Y por revisar»). Nada más, salvo `--github-annotations`, que escribe en stdout.

### 7.3 Lector SQL (D6)

Lector propio y acotado, sin dependencias nuevas, en `rastro.migrations.sql_reader`.

- **Tokenizador:** comentarios `--` y `/* */` (en MySQL también `#`), cadenas `'…'` con `''`, identificadores `"…"` (en MySQL también `` `…` ``), *dollar-quoting* de PostgreSQL (`$$…$$`, `$tag$…$tag$`). Separa sentencias por `;` fuera de todo lo anterior. Las cadenas se descartan como tokens opacos: su contenido nunca se guarda.
- **Sentencias reconocidas** (sin distinguir mayúsculas):
  - `CREATE [TEMP|TEMPORARY|UNLOGGED] TABLE [IF NOT EXISTS] nombre ( definiciones )`: cada definición que empieza con un identificador y no es una restricción (`CONSTRAINT`, `PRIMARY KEY`, `FOREIGN KEY`, `UNIQUE`, `CHECK`, `EXCLUDE`, `INDEX`, `KEY`, `FULLTEXT`, `SPATIAL`, `LIKE`) es una columna. El tipo va hasta el primer token que no es parte del tipo (`NOT`, `NULL`, `DEFAULT`, `CONSTRAINT`, `PRIMARY`, `REFERENCES`, `CHECK`, `UNIQUE`, `GENERATED`, `COLLATE`, `COMMENT`…). Las tablas temporales se analizan igual.
  - `ALTER TABLE [IF EXISTS] [ONLY] nombre` con una o varias acciones separadas por comas: `ADD [COLUMN] [IF NOT EXISTS] col tipo …`, `RENAME COLUMN a TO b` (se analiza `b`, tipo desconocido) y, en MySQL, `CHANGE [COLUMN] a b tipo …` (se analiza `b`).
  - Todo lo demás (`INSERT`, `CREATE INDEX`, `DROP`, `ALTER … TYPE`, `DO $$ … $$`, funciones) se ignora en silencio.
- **No reconocidas con aviso:** `CREATE TABLE … AS`, `CREATE TABLE … (LIKE …)`, `CREATE TABLE … PARTITION OF`, `DELIMITER` de MySQL y cualquier `CREATE TABLE`/`ALTER TABLE` que el lector no logre parsear. Cuentan en `files[].unrecognized` con su línea, **sin texto**.
- **Identificadores:** `esquema.tabla` o `tabla` (sin esquema → `--default-schema`); con más de dos partes, la sentencia es no reconocida. Los identificadores sin comillas se pasan a minúsculas en los dos dialectos (en MySQL es una simplificación, §11); los entre comillas se conservan tal cual. Un identificador de más de 128 caracteres o con caracteres de control hace que la sentencia sea no reconocida.
- **Tipo:** se normaliza a minúsculas, con espacios simples y sin el contenido de cadenas (`enum('a','b')` → `enum(…)`), con un máximo de 64 caracteres. Es texto (`is_text`) si empieza por `text`, `varchar`, `character varying`, `char`, `character`, `citext`, `tinytext`, `mediumtext`, `longtext`, `json`, `jsonb` o `enum`. En un renombrado sin tipo, `is_text` es falso.
- Cada columna guarda el archivo y la línea de inicio de su definición.

### 7.4 Clasificación y política

Para cada columna extraída:

1. `detect_column(table=tabla, column=col, samples=[])` y `classify_column(..., is_text=…, samples=[])`: estado `personal`, `ambiguous` o `not_personal`, `sensitive` y categorías. Igual que en F1, la confianza mínima es `CONFIDENCE_THRESHOLD` y las anulaciones de contexto (`mascota`, organización) aplican. Ejemplo: `diagnostico_mascota` → `name.health`, `sensitive`/`health`, confianza 0,9 → `personal`, sensible.
2. **Clasificación por `rastro.yml`**, con la clave exacta `(schema, table, column)`:
   - entrada en `personal:` → `declared_personal`;
   - marca `not_personal` de columna o de tabla (la misma precedencia que `apply_marks`) → `marked_not_personal`;
   - ninguna → `unclassified`.
   Si hay `--base-config` y la entrada que clasifica no está en la base, se agrega `classified_in_this_pr: true`.
3. **Resultado:**
   - `fail` si `--fail-on sensitive` y hay alguna columna `personal` + `sensitive` + `unclassified`, o si `--fail-on personal` y hay alguna `personal` + `unclassified`;
   - si no, `warn` si hay alguna `personal` sin clasificar o alguna `ambiguous` sin clasificar;
   - si no, `pass`.
   Las `ambiguous` nunca hacen fallar (D9). Las `not_personal` no se listan.

Si la misma columna aparece varias veces (creada y luego renombrada en otro archivo), cada aparición se informa por separado. No se reconstruye el esquema final.

### 7.5 Contrato `migration-check-v1` (D11)

Modelo Pydantic en `rastro.migrations.models`; el JSON Schema se regenera como los otros. Campos:

- `schema_version: "1"`, `rastro_version`, `started_at`, `finished_at`.
- `settings`: `dialect`, `default_schema`, `fail_on`, `include` (lista de globs) y `config` (`file_name`, `sha256`, `personal_entries`, `not_personal_marks`) o `null`; `base_config_sha256` o `null`.
- `files[]`: `path` (relativa, con `/`), `status` (`analyzed`, `skipped_symlink`, `skipped_too_large`, `skipped_encoding`, `unreadable`, `skipped_limit`), `statements` (≥ 0) y `unrecognized[]` (`line`, `kind`: `create_as`, `create_like`, `partition_of`, `delimiter`, `unparsed`).
- `columns[]`, solo `personal` y `ambiguous`:
  - ubicación: `path`, `line`, `schema`, `table`, `column`;
  - `data_type` o `null`; `operation` (`create_table`, `add_column`, `rename_column`);
  - `status`, `sensitive`, `categories`, `subcategories`, `rule_ids` (sin evidencia);
  - `classification` (`unclassified`, `declared_personal`, `marked_not_personal`), `declared_category` o `null`, `classified_in_this_pr`.
- `summary`: `files`, `analyzed_files`, `columns_seen` (todas, incluidas las no personales), `personal`, `sensitive`, `ambiguous`, `unclassified`, `unclassified_sensitive` y `outcome` (`pass`, `warn`, `fail`).

**Anotaciones** (`--github-annotations`): una línea `::warning file=…,line=…::…` (o `::error` si el resultado es `fail`) por columna sin clasificar, con un máximo de 10. El resto queda en el resumen. Se escapa según el formato de comandos de flujo: en el mensaje `%`→`%25`, `\r`→`%0D`, `\n`→`%0A`; en las propiedades, además, `:`→`%3A` y `,`→`%2C`.

### 7.6 Comentario y resumen (Markdown)

Un solo texto sirve para el comentario y para `GITHUB_STEP_SUMMARY`.

- Primera línea: el marcador oculto `<!-- rastro-privacy-ci -->`. Después, el título «Privacy CI · rastro», el resultado («Advertencia», «Falla por política `fail-on: sensitive`» o «Sin pendientes») y los conteos.
- **Sin clasificar:** tabla con archivo:línea, tabla, columna, tipo, categoría y «sensible».
- **Por revisar** (ambiguas): la misma tabla.
- **Clasificadas en este PR:** las columnas cuyo `personal:` o `not_personal` agrega el propio PR, para que quien revisa lo vea (mitigación del riesgo R1).
- **Fragmento listo para pegar** en `rastro.yml`, con una entrada `personal:` por columna sin clasificar, la categoría detectada y `reason: "COMPLETAR"`.
- Archivos omitidos y sentencias no reconocidas: conteo y ruta:línea, sin texto.
- Pie: versión de rastro y «Solo se leyeron nombres y tipos; ningún valor».
- **Escape (D12):** todo identificador, tipo y ruta va dentro de `<code>…</code>`, con `&`, `<`, `>` y `"` escapados como entidades HTML, `|` como `&#124;`, `@` como `&#64;` y sin caracteres de control. Ningún valor del PR va fuera de `<code>`. En el fragmento YAML, los identificadores van entre comillas dobles con escape YAML, dentro de un bloque de código delimitado por una valla más larga que cualquier racha de comillas invertidas del contenido.
- **Tope:** 60 000 caracteres. Si se excede, las tablas se recortan por filas y se agrega «… y N más (ver el JSON del job)».

### 7.7 Action (`action.yml`, D13)

Composite, en la raíz del repo de rastro. Se usa como `uses: <owner>/rastro@<sha-completo>`.

- **Inputs:**
  - `fail-on` (`none`, por defecto; D3), `dialect` (`postgres`), `default-schema` (`public`);
  - `include` (`**/*.sql`, varias líneas), `config` (`rastro.yml`);
  - `comment` (`true`), `github-token` (`${{ github.token }}`).
- **Outputs:** `outcome`, `unclassified`, `json-path`.
- **Pasos:**
  1. `actions/setup-python` fijado por SHA, Python 3.12.
  2. Crea un venv en `RUNNER_TEMP` e instala `pip install "$GITHUB_ACTION_PATH"`: solo las dependencias base, sin extras.
  3. `python -I -m rastro.ci.github` con el Python del venv, que recibe todo por variables de entorno (`INPUT_*` y las de GitHub). El `run:` no interpola ninguna expresión `${{ }}` con datos del evento.
- **Python aislado:** el directorio de trabajo es el checkout del PR, y `python -m` lo pone primero en `sys.path`: un `rastro/`, `yaml.py` o `venv.py` del PR se ejecutaría. Toda invocación de Python de la action (crear el venv, `pip` y `rastro.ci.github`) usa `-I`.
- **`rastro.ci.github`:**
  - Si el evento no es `pull_request`, sale con código 2 y el mensaje «Privacy CI solo corre en pull_request.».
  - Toma `base.sha`, `head.sha`, el repositorio de origen y el número del PR de `GITHUB_EVENT_PATH`.
  - Si falta `base.sha` en el clon, sale con código 2 y el mensaje «Haz checkout con fetch-depth: 0.».
  - Ejecuta git con lista de argumentos, sin shell.
  - Si la rama base no tiene el archivo de configuración, usa como base una vacía (`version: 1`): todo lo que el PR clasifique cuenta como «clasificada en este PR».
  - Llama a `check-migrations` en proceso y escribe el JSON en `RUNNER_TEMP` y el Markdown en `GITHUB_STEP_SUMMARY`.
- **Comentario:**
  - Solo si `comment` es verdadero y `pull_request.head.repo.full_name == GITHUB_REPOSITORY` (D1).
  - Busca entre los comentarios del PR (paginando, máximo 10 páginas de 100) uno del usuario `github-actions[bot]` que empiece con el marcador. Si existe, lo edita (`PATCH`); si no existe, lo crea (`POST`) cuando el resultado no es `pass` o cuando hay columnas «Clasificadas en este PR». Con resultado `pass`, sin esas columnas y sin comentario previo, no comenta.
  - Usa `urllib` de la biblioteca estándar contra `GITHUB_API_URL`. El token solo viaja en la cabecera `Authorization` y nunca se imprime.
  - Un error HTTP se informa como `::warning::No se pudo comentar en el PR (HTTP 403).`, solo con el código, y **no cambia** el resultado del check.
- **Fork:** no se intenta comentar. El resumen dice «PR desde un fork: sin comentario (GitHub da token de solo lectura).».
- **Código de salida del step:** el de la política (0 o 3); el 1 y el 2 se propagan.

Workflow de ejemplo que la documentación propone a los usuarios:

```yaml
on: pull_request
permissions:
  contents: read
  pull-requests: write
jobs:
  privacy-ci:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@<sha>
        with: { fetch-depth: 0 }
      - uses: <owner>/rastro@<sha>
        with: { fail-on: sensitive }
```

La documentación recomienda declarar el job como **check obligatorio** y proteger `.github/` y `rastro.yml` con CODEOWNERS (R1).

### 7.8 `rastro.yml`: sección `personal:` (D2)

```yaml
version: 1
not_personal: [...]
personal:
  - schema: clinica
    table: mascotas
    column: diagnostico_mascota
    category: sensitive        # identifier | contact | location | financial | sensitive | minors
    reason: "Diagnóstico veterinario; retención 5 años"
    marked_by: equipo-datos    # opcional
    marked_at: 2026-12-14      # opcional
```

- `PersonalEntry`, estricto: `schema`, `table` y `column` obligatorios (no hay entradas de tabla completa), `category` (enum `Category`) y `reason` (mismas reglas que `_MarkReason`) obligatorios; `marked_by` y `marked_at` opcionales.
- Una entrada repetida es un aviso, como en `not_personal`. Si la misma `(schema, table, column)` está en `personal:` y en `not_personal` (de columna), es `ConfigError` con el mensaje «rastro.yml: la columna X.Y.Z está en personal y en not_personal.» y código 2, en `scan` y en `check-migrations`.
- `rastro scan`, `scan-code` y `report` **aceptan y validan** la sección, pero no la usan: el JSON v4 y los reportes no cambian (D14). `settings.config.marks` sigue contando solo `not_personal`.
- `rastro.example.yml` y el README documentan la sección.

### 7.9 Medición (D15)

Siguiendo «medir primero», sin umbral de aceptación: un script de evaluación genera migraciones `.sql` con el DDL del dataset sintético de F1 (los conjuntos `dev` y `holdout`) y compara el veredicto de `check-migrations` (solo nombre) con las etiquetas existentes. Informa precisión, recall y recall de sensibles. Sirve para que el README diga honestamente cuánto ve la CI sin datos, frente a `rastro scan`.

## 8. Estructura propuesta

```
action.yml                                  # composite (§7.7)
src/rastro/migrations/__init__.py
src/rastro/migrations/sql_reader.py         # tokenizador y extracción (§7.3)
src/rastro/migrations/check.py              # clasificación, política (§7.4)
src/rastro/migrations/models.py             # contrato v1 (§7.5)
src/rastro/migrations/markdown.py           # comentario/resumen (§7.6)
src/rastro/migrations/annotations.py        # comandos de flujo escapados
src/rastro/migrations/command.py            # subcomando Typer
src/rastro/ci/__init__.py
src/rastro/ci/github.py                     # evento, git, API de comentarios (§7.7)
src/rastro/config.py                        # + PersonalEntry, conflicto (§7.8)
schemas/migration-check-v1.schema.json
eval/migrations/                            # generador y evaluación (§7.9)
tests/migrations/  tests/ci/
```

## 9. Pruebas

- **Lector SQL:** tabla de casos por dialecto, con comentarios, cadenas con `;`, *dollar-quoting*, identificadores entre comillas, `IF NOT EXISTS`, `ONLY`, varias acciones en un `ALTER`, restricciones dentro de `CREATE TABLE`, `CHANGE` de MySQL, sentencias no reconocidas y líneas correctas.
- **Ningún literal filtrado:** un fixture con cadenas centinela en `INSERT`, `DEFAULT`, `COMMENT`, `CHECK` y en un `enum(...)`. Se exige que ningún centinela aparezca en el JSON, el Markdown, las anotaciones ni stderr.
- **Clasificación y política:** las tres clasificaciones, la precedencia de marcas de columna y de tabla, `classified_in_this_pr`, los tres valores de `--fail-on` y que las ambiguas nunca fallen.
- **Escape:** identificadores con `` ` ``, `|`, `<script>`, `@usuario`, `::error::`, saltos de línea y `%`. Comprobado en el Markdown (con `html.parser`) y en las anotaciones.
- **Rutas:** absolutas, con `..`, enlaces simbólicos (omitida donde el sistema no los permita), tamaño, codificación y tope de archivos.
- **`rastro.yml`:** `personal:` válida e inválida, conflicto, y que el JSON v4 de `scan` sea idéntico con y sin `personal:`.
- **Contrato:** el JSON valida contra el schema regenerado.
- **Punta a punta local (D4):** sin Docker ni red externa. Se crea un repo git temporal con dos commits (la base y un PR con `diagnostico_mascota TEXT`) y un `GITHUB_EVENT_PATH` simulado, y se apunta `GITHUB_API_URL` a un servidor HTTP falso en `127.0.0.1`. Se comprueba:
  - el `POST` y, en una segunda corrida, el `PATCH`, ambos con el marcador;
  - que el resultado `pass` sin columnas clasificadas por el PR no crea comentario, y que con ellas sí lo crea, también si la base no tiene `rastro.yml`;
  - que un paquete `rastro/` y un `yaml.py` plantados en el repo del PR no se ejecutan;
  - el modo fork sin llamadas;
  - el código 3 con `fail-on: sensitive`;
  - el código 0 con `none`;
  - que el token no aparece en stdout, stderr ni en los archivos.
- `action.yml`: una prueba que lo carga como YAML y verifica que los `run:` no contienen `${{ github.event` ni `${{ inputs`, que toda invocación de Python lleva `-I` y que toda acción `uses:` está fijada por SHA de 40 caracteres.

## 10. Criterios de aceptación

1. **CA1:** `rastro check-migrations` sobre el fixture de demo con `diagnostico_mascota TEXT` informa la columna como `personal`, sensible y sin clasificar. Con `--fail-on sensitive` sale con código 3; con `none`, con código 0 y resultado `warn`.
2. **CA2:** con la entrada en `personal:` el resultado es `pass`. Con `--base-config` sin esa entrada, la columna aparece en «Clasificadas en este PR».
3. **CA3:** la prueba de privacidad de literales (§9) pasa y ningún valor del SQL aparece en ninguna salida.
4. **CA4:** la prueba de punta a punta local (§9) pasa en Windows y en la CI de Linux.
5. **CA5 (demo, D4):** en `rastro-demo`, un PR con `diagnostico_mascota TEXT` recibe el comentario del bot; con `fail-on: sensitive` el check queda en rojo y con `none` en verde con advertencia. El propietario lo revisa y lo acepta.
6. **CA6:** el JSON v4 de `rastro scan` y los reportes F3 no cambian (golden existentes).
7. **CA7:** la medición §7.9 está hecha y anotada.
8. **CA8:** suite completa y `ruff` en verde.

## 11. Límites conocidos

- Solo nombres: una columna de nombre opaco (`campo_7 TEXT`) no se detecta. La medición §7.9 cuantifica cuánto se pierde.
- El lector no es un parser SQL completo. Lo que no entiende se cuenta como no reconocido, sin texto; no se interpreta la sintaxis específica de cada versión.
- MySQL distingue mayúsculas en nombres de tabla según el sistema; rastro pasa a minúsculas los identificadores sin comillas en ambos dialectos. Las marcas de `rastro.yml` deben escribirse en minúsculas para MySQL.
- Si el PR modifica una migración antigua, se reanaliza el archivo completo y pueden reaparecer columnas viejas sin clasificar (las migraciones suelen ser inmutables).
- Se lee el contenido del *merge commit* que GitHub prepara para el PR, no la punta de la rama.
- El autor del PR controla el workflow y `rastro.yml` de su rama (R1).
- Sin comentario en forks (D1).

## 12. Decisiones

| #   | Tipo          | Decisión                                                                                                                                 | Estado                                 |
| --- | ------------- | ---------------------------------------------------------------------------------------------------------------------------------------- | -------------------------------------- |
| D1  | `[SEGURIDAD]` | Solo el evento `pull_request`. En PRs desde forks no hay comentario: queda el resultado del check y el resumen del job. Comentar en forks queda fuera del MVP | **Aprobado** 2026-12-14 (propietario)  |
| D2  | `[CONTRATO]`  | `rastro.yml` gana la sección opcional `personal:` para declarar columnas personales clasificadas                                         | **Aprobado** 2026-12-14 (propietario)  |
| D3  | `[CONTRATO]`  | Advertir o fallar se decide en el workflow: input `fail-on`, por defecto `none`                                                          | **Aprobado** 2026-12-14 (propietario)  |
| D4  | `[ALCANCE]`   | Repo público aparte `rastro-demo`, creado por el propietario, más una prueba local de punta a punta con evento simulado                   | **Aprobado** 2026-12-14 (propietario)  |
| D5  | `[MARGEN]`    | Enfoque A: subcomando y composite action propia, sin actions de terceros con token de escritura                                          | Propuesto                              |
| D6  | `[MARGEN]`    | Lector SQL propio y acotado (§7.3), sin dependencia nueva                                                                                | Propuesto                              |
| D7  | `[SEGURIDAD]` | Sin capa IA ni de patrones en CI                                                                                                          | Propuesto                              |
| D8  | `[SEGURIDAD]` | Las salidas muestran solo identificadores, tipos normalizados y ruta:línea; nunca literales                                              | Propuesto                              |
| D9  | `[MARGEN]`    | Las ambiguas se listan «por revisar» y nunca hacen fallar                                                                                | Propuesto                              |
| D10 | `[CONTRATO]`  | Códigos de salida 0, 1, 2 y 3 (§7.2)                                                                                                     | Propuesto                              |
| D11 | `[CONTRATO]`  | JSON `migration-check-v1` (§7.5)                                                                                                         | Propuesto                              |
| D12 | `[SEGURIDAD]` | Escape del comentario y de las anotaciones (§7.5, §7.6)                                                                                  | Propuesto                              |
| D13 | `[SEGURIDAD]` | Lógica de la action en Python (`rastro.ci.github`) ejecutado con `-I`, sin `gh`, `jq` ni interpolación `${{ }}` en `run:`; actions fijadas por SHA; permisos `contents: read` y `pull-requests: write`; un fallo al comentar no cambia el check | Propuesto                              |
| D14 | `[CONTRATO]`  | `scan`, `scan-code` y `report` aceptan `personal:` sin usarla; el conflicto con `not_personal` es error                                   | Propuesto                              |
| D15 | `[MARGEN]`    | Medición §7.9 informativa, sin umbral                                                                                                    | Propuesto                              |
| D16 | `[MARGEN]`    | `--default-schema public` y `--dialect postgres` por defecto; identificadores sin comillas en minúsculas                                  | Propuesto                              |
| D17 | `[MARGEN]`    | Clasificación por clave exacta `(schema, table, column)` y `--base-config` para «clasificada en este PR»                                  | Propuesto                              |
| D18 | `[MARGEN]`    | Topes: 1 MiB por archivo, 500 archivos, 10 anotaciones, 60 000 caracteres de comentario, 10 páginas de comentarios                        | Propuesto                              |

## 13. Riesgos

- **R1 (seguridad):** con `pull_request`, el workflow y `rastro.yml` que se usan son los del PR, así que su autor puede desactivar el check o autoclasificar sus columnas. Mitigación: check obligatorio en la protección de rama, CODEOWNERS sobre `.github/` y `rastro.yml`, y la sección «Clasificadas en este PR».
- **R2:** los falsos negativos por nombre opaco dan una falsa sensación de cobertura. Mitigación: la medición §7.9 y el README.
- **R3:** el lector propio cubre menos SQL que un parser completo. Mitigación: «no reconocida» visible en el comentario y casos de prueba por dialecto.
- **R4:** cambios de la API o del formato de comandos de GitHub. Mitigación: superficie mínima (dos endpoints REST y comandos `::warning`/`::error`) y un fallo al comentar que no rompe el check.
- **R5:** los límites secundarios de la API al crear comentarios. Mitigación: un solo comentario que se edita.

## 14. Lo que queda para el plan

- Lote 0: contrato v1, `PersonalEntry` en `config.py` y `action.yml` esqueleto.
- Después: lector SQL; clasificación y Markdown; `rastro.ci.github` y la prueba de punta a punta; medición; README y arquitectura (`docs/arquitectura/privacy-ci.md`).
- La demo en `rastro-demo` necesita del propietario el push de `main` con `action.yml` y la creación del repo.
