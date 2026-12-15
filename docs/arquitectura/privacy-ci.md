# Arquitectura de Privacy CI (F6)

[Volver a arquitectura](README.md) · [Volver al inicio](../00-inicio.md)

Estado: describe lo construido en la rama `feat/privacy-ci`. Las decisiones vienen del [diseño](../superpowers/specs/2026-12-14-privacy-ci-design.md) (aprobado el 2026-12-14, con las decisiones D19–D22 del 2026-12-15). Si algo de aquí contradice al diseño, manda el diseño.

## Qué hace

`rastro check-migrations` lee migraciones `.sql` y avisa cuando un pull request agrega una columna con datos personales que nadie ha clasificado. La *composite action* `action.yml` lo ejecuta en cada PR: escribe el resumen del job, crea o actualiza **un solo** comentario y deja el check en verde o en rojo según `fail-on`.

Complementa a F1–F5: la base dice *dónde se guarda* el dato y el código *adónde se filtra*; Privacy CI actúa **antes**, cuando la columna todavía es una propuesta en un PR.

La promesa de privacidad se mantiene: en CI no se conecta a ninguna base ni se lee ningún dato. Solo se lee el **texto DDL** de las migraciones, y las salidas muestran identificadores y tipos, nunca valores.

## Flujo

```
PR (evento pull_request)
  └─ action.yml (composite, Linux)
       setup-python (fijado por SHA) → venv en RUNNER_TEMP → pip install "$GITHUB_ACTION_PATH"
       python -I -m rastro.ci.github
           git diff -z → .sql del PR          ┐
           git show base:rastro.yml           ├─ check-migrations (en proceso)
           lector SQL → clasificación (F1) → política ┘
           → GITHUB_STEP_SUMMARY, comentario (POST/PATCH), código de salida 0 o 3
```

`check-migrations` no sabe nada de git ni de GitHub: se prueba solo con archivos. `rastro.ci.github` es la única pieza que llama a git (lista de argumentos, sin shell) y a la API.

| Módulo | Responsabilidad |
| --- | --- |
| `src/rastro/migrations/sql_reader.py` | Tokenizador y extractor de columnas de `CREATE TABLE` y `ALTER TABLE`. Lector propio y acotado, sin dependencias nuevas. |
| `src/rastro/migrations/files.py` | Recoge los archivos: rutas relativas, filtro `--include`, tope de tamaño y de cantidad, sin seguir enlaces simbólicos. |
| `src/rastro/migrations/check.py` | Clasifica con `detect_column` y `classify_column` de F1 (solo nombre, sin muestras) y aplica `rastro.yml`; decide el resultado según `--fail-on`. |
| `src/rastro/migrations/models.py` | Modelos Pydantic del contrato `migration-check-v1`; su schema va en `schemas/migration-check-v1.schema.json`. |
| `src/rastro/migrations/markdown.py` | El texto del comentario y del resumen, con el escape de todo lo que viene del PR. |
| `src/rastro/migrations/annotations.py` | Comandos de flujo `::warning`/`::error` escapados (máximo 10). |
| `src/rastro/migrations/command.py` | El comando `check-migrations`: opciones, mensajes y códigos de salida. |
| `src/rastro/ci/github.py` | Evento, git y cliente mínimo de la API de comentarios (`urllib`). |
| `src/rastro/config.py` | Sección opcional `personal:` de `rastro.yml` (`PersonalEntry`). |
| `eval/evaluate_migrations.py` | Medición: el DDL del dataset sintético de F1 frente a sus etiquetas. |

## Fronteras de confianza

El PR es una entrada no confiable: su autor controla las migraciones, los nombres de archivo y rama, e incluso el workflow y `rastro.yml`.

1. **El código del PR no se ejecuta.** Rastro se instala desde el commit de la action, no desde el repo analizado. Toda invocación de Python de la action lleva `-I` (el directorio de trabajo es el checkout del PR, y un `rastro/` o `yaml.py` plantado se importaría sin él). Una prueba lo comprueba plantando esos archivos.
2. **Ningún valor del PR se interpola en un script.** Los `run:` de `action.yml` no usan `${{ github.event … }}` ni `${{ inputs … }}`; todo llega por variables de entorno `INPUT_*`. Una prueba de `action.yml` lo exige, y que toda acción `uses:` esté fijada por SHA de 40 caracteres.
3. **El token tiene el mínimo.** El workflow pide `contents: read` y `pull-requests: write`. El token viaja solo en la cabecera `Authorization` y no se imprime. Un fallo al comentar se informa como `::warning::` con el código HTTP y **no cambia** el resultado del check.
4. **Solo `pull_request`, y sin comentar en forks (D1).** En un fork GitHub da un token de solo lectura. No se usa `pull_request_target` ni `workflow_run`. En un fork queda el resultado del check y el resumen del job.
5. **Sin red salvo la API de comentarios.** `check-migrations` no hace ninguna petición. Solo `rastro.ci.github` habla con `GITHUB_API_URL`, y solo para listar y crear o editar el comentario.
6. **Lo que el PR controla, no puede inyectar.** Identificadores, tipos y rutas van dentro de `<code>` con `&`, `<`, `>`, `"`, `|` y `@` escapados y sin caracteres de control; los caracteres Unicode de formato (bidi, invisibles) se muestran como `\uXXXX`. Las anotaciones escapan `%`, saltos de línea y, en propiedades, `:` y `,`. El fragmento YAML sugerido va entre comillas con escape YAML en un bloque con valla más larga que cualquier racha de comillas invertidas.

## Qué se lee y qué se descarta

El tokenizador entiende comentarios (`--`, `/* */`, y `#` en MySQL), cadenas, identificadores entre comillas y *dollar-quoting* de PostgreSQL. **Las cadenas se descartan como tokens opacos: su contenido nunca se guarda.** Por eso un `INSERT` de semilla, un `DEFAULT`, un `COMMENT ON` o un `CHECK` no pueden llegar a ninguna salida. Una prueba con cadenas centinela exige que no aparezcan en el JSON, el Markdown, las anotaciones ni stderr.

| Del SQL | Qué se hace |
| --- | --- |
| `CREATE TABLE`, `ALTER TABLE … ADD`, `RENAME COLUMN`, `CHANGE` (MySQL) | Se extrae `esquema.tabla.columna`, tipo normalizado (sin el contenido de cadenas, 64 caracteres máximo) y línea. |
| Todo lo demás (`INSERT`, `CREATE INDEX`, `DROP`, funciones) | Se ignora en silencio. |
| `CREATE TABLE … AS`, `LIKE`, `PARTITION OF`, `DELIMITER` y todo lo que no se pueda parsear | Se cuenta como **no reconocida**, con su línea y sin texto. |
| Metacomandos de psql, cadenas o comentarios sin cerrar, modificadores de `CREATE` desconocidos | Se registran como `unparsed` en vez de ignorarse (silencios cerrados en el lote 5). |

El lector no reconstruye el esquema: no sigue `DROP COLUMN` y, si una columna se crea y se renombra, informa cada aparición por separado.

## Clasificación y política

Cada columna extraída se clasifica **solo por nombre** (la capa de reglas de F1; sin muestras, sin capa de patrones y sin IA). Después se cruza con `rastro.yml` por la clave exacta `(schema, table, column)`:

- entrada en `personal:` → `declared_personal`;
- marca `not_personal` de columna o de tabla → `marked_not_personal`;
- ninguna → `unclassified`.

Con `--base-config` (en la action, el `rastro.yml` de la rama base), lo que el propio PR clasifica se marca `classified_in_this_pr`: es la mitigación del riesgo de que el autor del PR se autoclasifique la columna, porque el comentario lo muestra aparte.

Resultado: `fail` si `--fail-on sensitive` y hay una columna personal sensible sin clasificar, o `--fail-on personal` y hay una personal sin clasificar; `warn` si hay una personal o una ambigua sin clasificar; si no, `pass`. **Las ambiguas nunca hacen fallar.** La política por defecto es `none`: advertir o fallar lo decide el repositorio en su workflow.

Códigos de salida: `0` (`pass` o `warn`), `3` (`fail`), `1` error de E/S, `2` uso inválido o `rastro.yml` inválido. Un archivo omitido no cambia el código.

## Qué sale

- **JSON `migration-check-v1`:** opciones usadas, huella de la configuración, archivos con su estado (`analyzed`, `skipped_symlink`, `skipped_too_large`, `skipped_encoding`, `unreadable`, `skipped_limit`) y sentencias no reconocidas, las columnas `personal` y `ambiguous` con su clasificación, y un resumen con el resultado. El JSON v4 de `rastro scan`, el de `scan-code` y los reportes F3 no cambian.
- **Comentario y resumen del job (un solo texto):** marcador oculto `<!-- rastro-privacy-ci -->`; resultado; secciones «Sin clasificar», «Por revisar», «Clasificadas en este PR» y «Cubiertas por marca de tabla»; fragmento YAML listo para pegar en `rastro.yml`; archivos omitidos y sentencias no reconocidas; pie «Solo se leyeron nombres y tipos; ningún valor». Tope de 60 000 caracteres, recortando tablas por filas.
- **Cobertura honesta (D19):** un `pass` con archivos omitidos o sentencias no reconocidas no dice «Sin pendientes» a secas, sino «Sin pendientes en lo analizado · …» con los conteos, y la action crea el comentario aunque no haya columnas pendientes.
- **Un solo comentario:** la action busca (hasta 10 páginas de 100) el primero del autor del token que empiece con el marcador y lo edita; si no existe, lo crea solo cuando hay algo que decir (resultado distinto de `pass`, columnas clasificadas en el PR, cobertura incompleta o filas en «Cubiertas por marca de tabla»). El autor se toma de `GET /user`, con `github-actions[bot]` de respaldo.

## Decisiones de diseño que condicionan el código

- **Subcomando y action propia (D5):** sin actions de terceros con token de escritura. El CLI se prueba sin GitHub; la action es delgada.
- **Lector SQL propio (D6):** acotado y sin dependencias; lo que no entiende se cuenta, no se adivina.
- **Sin IA ni patrones en CI (D7):** no hay muestras, y la capa IA mandaría identificadores a un tercero desde el CI de otro repositorio.
- **`personal:` en `rastro.yml` (D2, D14):** `rastro scan`, `scan-code` y `report` la aceptan y validan sin usarla. Una columna en `personal:` y `not_personal` a la vez es un error de configuración. Es un cambio de contrato: las versiones anteriores de rastro rechazan un archivo con esa sección.
- **Medición informativa, sin umbral (D15):** `eval/evaluate_migrations.py` mide solo-nombre frente a las etiquetas de F1. Cifras del README: en `dev`, precisión 0,9747 y recall 0,6875; en `holdout`, 0,9167 y 0,5366, con recall de sensibles 0,3214. Son datos sintéticos y no equivalen a una base real.

## Límites conocidos

La lista completa está en el [diseño § 11](../superpowers/specs/2026-12-14-privacy-ci-design.md) y en el README.

- Solo nombres: una columna de nombre opaco (`campo_7 TEXT`) no se detecta. Un check en verde no prueba que no haya datos personales.
- El lector no es un parser SQL completo; solo `.sql`, sin Django, Alembic ni otros ORM. Los identificadores sin comillas pasan a minúsculas también en MySQL.
- Si el PR modifica una migración antigua, se reanaliza entera y pueden reaparecer columnas viejas sin clasificar.
- Se lee el *merge commit* que GitHub prepara, no la punta de la rama.
- **R1:** con `pull_request`, el autor controla el workflow y `rastro.yml` de su rama y puede desactivar el check o autoclasificarse. Se mitiga con check obligatorio en la protección de rama, CODEOWNERS sobre `.github/` y `rastro.yml`, y la sección «Clasificadas en este PR».
- Sin comentario en forks.
- **Dependencias sin fijar (D22):** la action instala rastro con `pip install "$GITHUB_ACTION_PATH"`, sin versiones ni hashes fijados para las dependencias ni para el backend de build. Es un riesgo de cadena de suministro que queda para F7.
- Solo Linux (`ubuntu-latest`): la action usa `bin/python` del venv. El README pide `persist-credentials: false` en el checkout.
- El JSON no distingue una marca de columna de una de tabla; esa distinción solo se ve en el Markdown.
- **Verificado en la demo (2026-12-15):** la action corrió en un runner `ubuntu-latest` del repo público de prueba `alesobDPL/rastro-demo`, fijada en `e5babc4`: instalación en un venv, lectura del `git diff`, clasificación, anotaciones, código de salida 3 por política, comentario único del bot `github-actions[bot]` y su actualización en su sitio al clasificar las columnas (pasa con «Sin pendientes»).
- **No verificado aún:** el resumen del job (`GITHUB_STEP_SUMMARY`), las salidas de la action, el comportamiento en un PR desde un fork y un fallo forzado de `GET /user` (solo consta que el comentario quedó a nombre de `github-actions[bot]` y se reencontró).
