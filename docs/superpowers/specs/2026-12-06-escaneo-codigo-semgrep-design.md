# F5 · Escaneo de código con Semgrep

[Volver a specs](README.md) · [Hoja de ruta](../../hoja-de-ruta.md)

Estado: **Aprobado** el 2026-12-06 por el propietario («Sí, aprobar todo»): decisiones D1–D9 (`[SEGURIDAD]`, `[CONTRATO]`, `[ALCANCE]`) como las recomienda §12. Las `[MARGEN]` (D10–D15) quedan resueltas por Claude con la recomendación de este documento. Redactado como Propuesto el 2026-12-06 por el subagente Opus.

**Enmienda 1 (spike): Aprobada** por el propietario el 2026-12-07 (redactada como Propuesta por el subagente Opus el 2026-12-06), al final del documento (§15). Traduce la Opción A, que el propietario aprobó el 2026-12-06, a cambios en §7.3, §7.4, §7.5, §7.9, §9 y §11. Aprobada: la enmienda rige sobre el texto anterior.

**Enmienda 2 (revisión del lote 1): Aprobada** el 2026-12-08 por Claude, con la instrucción del propietario para F5 (§16). Rige sobre el texto anterior.

**Enmienda 3 (archivos omitidos por tamaño): Aprobada** el 2026-12-11 (§17). El propietario decidió reportar los omitidos y mantener el límite de 1 MB; el contrato sigue en v1 (no se publicó). Rige sobre el texto anterior.

## 1. Intención

Rastro sabe hoy **qué datos personales guarda una base**. F5 responde la pregunta siguiente de la idea original: **dónde se filtran desde el código**. Busca dos fugas concretas y frecuentes:

1. **Datos personales en logs:** `logger.info(req.body)`, `console.log(user)`, `print(f"cliente {cliente.rut}")`.
2. **Datos personales enviados a SDKs de terceros:** analítica y monitoreo (`analytics.identify(user.email)`, `posthog.capture(..., {"rut": ...})`, `Sentry.setUser({email})`).

Condición de «terminada» (hoja de ruta): `rastro scan-code <repo>` sobre un repo de ejemplo encuentra los casos sembrados y aparece en el reporte.

La promesa de privacidad se mantiene y se extiende al código: **nada sale de la máquina** (sin red, sin telemetría, sin registro de Semgrep) y **ningún texto del código fuente** —que puede traer secretos o datos reales de prueba— aparece en el JSON ni en los reportes.

## 2. Objetivos

1. `rastro scan-code RUTA` ejecuta Semgrep con **reglas propias empaquetadas** sobre un directorio local y produce un JSON de hallazgos de código.
2. Dos categorías de hallazgo: `pii_in_logs` y `pii_to_third_party`.
3. Lenguajes: Python y JavaScript/TypeScript (incluye JSX/TSX) *(por aprobar, D3)*.
4. Los nombres que llegan al sumidero se clasifican con **las mismas reglas de nombre de F1** (`names.yml`, `context.yml`), y opcionalmente con el inventario de un escaneo de base (`--inventory`), para no tener un segundo vocabulario de datos personales.
5. `rastro report` muestra los hallazgos de código (HTML, Markdown, CSV).
6. Repo de ejemplo sembrado con casos positivos y negativos etiquetados, y evaluación con precisión y recall, como F1.

## 3. No objetivos

- Otros problemas de código: secretos en el repo, SQL inyectable, cifrado débil, datos personales en literales o fixtures, retención, cookies. Eso es otro producto (y lo hace bien Semgrep con su propio registro).
- Análisis entre archivos o entre funciones (Semgrep Community Edition solo analiza dentro de una función; el interarchivo es de la versión Pro). Tampoco flujo de datos (`mode: taint`) en el MVP (§11).
- Otros lenguajes (Java, Go, PHP, Ruby, C#…), plantillas HTML y archivos de configuración.
- Reglas del registro de Semgrep (`--config auto`, `p/…`, `r/…`) y `semgrep login`/`semgrep ci`.
- Puntaje de riesgo para hallazgos de código (el modelo de F3 es por columna) y combinación «columna X se loguea en archivo Y» como cruce explícito.
- Marcar falsos positivos de código en `rastro.yml` (§7.9 usa el `nosemgrep` nativo).
- Privacy CI (F6): F5 deja el JSON que F6 podrá leer, pero no fija la política de fallar o advertir.

## 4. Antiobjetivos (fracaso aunque funcione)

- Una línea, fragmento o literal del código del usuario aparece en el JSON, en un reporte, en la consola o en un mensaje de error (incluidos los mensajes de error de Semgrep, que citan código).
- Semgrep hace una petición de red durante `scan-code`: métricas, verificación de versión, descarga de reglas o registro.
- `scan-code` modifica, ejecuta o importa código del repo escaneado (Semgrep solo lo parsea; rastro solo lee los rangos que Semgrep señala).
- Se distribuyen reglas del registro de Semgrep (licencia Semgrep Rules License v1.0, que prohíbe redistribuirlas).
- El JSON de base (v4) o sus reportes cambian por F5.
- Una cifra de precisión o recall que «pasa» porque las etiquetas se escribieron mirando la salida.

## 5. Restricciones

- Las de F1–F4: identificadores en inglés, mensajes en español, repo público, Windows como máquina del propietario.
- Python ≥ 3.11. Semgrep (motor Community Edition) tiene licencia **LGPL-2.1-or-later** y en PyPI exige Python ≥ 3.10. Al 2026-12-06 la versión publicada es 1.188.0 y hay rueda `win_amd64` (~61 MB) además de Linux y macOS (comprobado contra la API de PyPI, sin descargar la rueda).
- Semgrep en Windows nativo: anunciado como beta pública en julio de 2025 y presentado después como disponible sin WSL. **No se probó en esta máquina** (no está instalado; §13).
- Las reglas de Semgrep para lenguajes en Community Edition figuran como «community supported», sin garantía GA. Las reglas de rastro se prueban contra una versión mínima fijada.

## 6. Enfoques considerados

| Enfoque | A favor | En contra |
| --- | --- | --- |
| **A. Semgrep CLI como subproceso, reglas propias YAML empaquetadas, clasificación de nombres en Python** (recomendado) | Lo que pide la hoja de ruta; reglas legibles y versionables; Semgrep parsea bien Python y JS/TS; la decisión «¿es dato personal?» queda en `names.yml` (un solo vocabulario, F1 medido); reemplazable por Opengrep sin cambiar reglas | Binario externo grande (~60 MB) con su propia superficie; Windows nativo recién estable; hay que neutralizar la red y descartar el texto que Semgrep devuelve |
| B. Igual que A, pero con las reglas generadas en tiempo de ejecución con `metavariable-regex` a partir de `names.yml` | Semgrep entrega solo coincidencias ya clasificadas; menos posproceso | Las expresiones regulares no reproducen la normalización, los plurales ni las anulaciones de contexto de F1 (`mascota.nombre`); dos implementaciones del mismo criterio que se desalinean; más difícil de medir |
| C. Analizador propio sin Semgrep (`ast` de Python + un parser JS) | Sin dependencia externa ni binario; control total de la privacidad | Contradice la hoja de ruta; un parser de JS/TS en Python es una dependencia igual o peor; reinventa lo que Semgrep ya hace; más código que mantener |

Variante a considerar dentro de A: **Opengrep** (bifurcación LGPL de Semgrep, mismo formato de reglas, sin telemetría de fábrica). Hoy se distribuye como binario de GitHub, no por PyPI; obligaría a descargar un ejecutable fuera de `pip`. Se deja como alternativa documentada: las reglas de §7.4 deben usar solo sintaxis común a ambos.

Recomendado: **A**.

## 7. Diseño

### 7.1 Flujo

```
rastro scan-code RUTA [--inventory scan.json]
   │
   ├─ localizar semgrep (mismo entorno de Python) y verificar versión mínima
   ├─ semgrep scan --config <reglas empaquetadas> --json --metrics=off
   │        --disable-version-check ... RUTA      (sin red, §7.3)
   │
   ├─ por cada resultado: leer en memoria el rango de $ARG del archivo
   │        └─ extraer nombres (§7.5) ─▶ detect_column de F1 (+ inventario)
   │               └─ si ninguno es personal: se descarta el resultado
   │
   └─ JSON de código v1 (§7.7), sin texto del código ─▶ rastro report
```

### 7.2 CLI

```
rastro scan-code RUTA [-o ARCHIVO] [--inventory ESCANEO.json] [--exclude PATRÓN]...
```

- `RUTA`: directorio local (o un archivo). Debe existir; si no, exit 2. Nunca una URL de Git: rastro no clona *(decisión de Claude)*.
- `-o`: igual que `rastro scan` (sin `-o`, a la salida estándar; carpeta inexistente o ruta que es carpeta → exit 2).
- `--inventory`: JSON de `rastro scan` (v3 o v4) cuyas columnas `personal` sin marca amplían el vocabulario (§7.6). Inválido → exit 2 con el mismo mensaje que `rastro report`.
- `--exclude`: patrones que se pasan a Semgrep como `--exclude`. Por defecto Semgrep ya respeta `.gitignore` y `.semgrepignore`.
- Códigos de salida *(por aprobar, D7)*: `0` escaneo completo, **con o sin hallazgos** (igual que `rastro scan`); `1` Semgrep falló o no se pudo leer/escribir; `2` uso inválido, Semgrep ausente («Para escanear código instala rastro[code]: pip install "rastro[code]".») o versión de Semgrep menor que la mínima. Que un hallazgo haga fallar la ejecución queda para F6.
- Mensajes de consola en español, sin rutas absolutas ni texto de código: «Escaneados N archivos; M con errores de análisis; K hallazgos.»

### 7.3 Ejecución de Semgrep (seguridad)

Es la parte sensible: rastro ejecuta un binario de terceros sobre el código del usuario *(por aprobar, D1 y D2)*.

- **Localización:** primero el Semgrep del mismo entorno (`<sys.prefix>/Scripts/semgrep.exe` o `bin/semgrep`); si no, `shutil.which("semgrep")` *(decisión de Claude: evita que un `semgrep` ajeno en el PATH gane al instalado con el extra)*. Se registra la versión (`semgrep --version`) y se exige la mínima fijada en el extra.
- **Invocación:** `subprocess.run` con lista de argumentos, sin shell, con `cwd` en un directorio temporal propio y tiempo máximo global (por defecto 300 s; `--timeout` por archivo de 30 s y `--max-target-bytes` de 1 MB).
- **Sin red ni telemetría, por tres vías a la vez:**
  - Argumentos: `--metrics=off`, `--disable-version-check`, `--config <ruta absoluta al directorio de reglas empaquetadas>` (nunca `auto` ni identificadores del registro), `--json`, `--quiet`, `--no-rewrite-rule-ids`.
  - Entorno del subproceso (copiado y saneado): `SEMGREP_SEND_METRICS=off`, `SEMGREP_ENABLE_VERSION_CHECK=0`; se **eliminan** `SEMGREP_APP_TOKEN`, `SEMGREP_RULES` y `SEMGREP_REPO_*` para que una sesión iniciada del usuario no active la nube.
  - Prueba: la de integración corre con `HTTP_PROXY`/`HTTPS_PROXY` apuntando a un puerto local cerrado y comprueba que el escaneo termina igual (§9).
- **Salida de Semgrep:** se lee el JSON desde stdout en memoria. De cada resultado se usan solo `check_id`, `path`, `start`/`end` (línea, columna, desplazamiento) y la ubicación de la metavariable `$ARG`. **Se descartan** `extra.lines`, `extra.message`, `extra.metavars.*.abstract_content`, `extra.fix` y el texto de `errors[]` (cita código). De `errors[]` solo se cuentan los archivos con error y el tipo (`parse`, `timeout`, `other`).
- **Stderr de Semgrep** nunca se reenvía a la consola. Si Semgrep termina con código ≥ 2 sin JSON válido: exit 1 con «Semgrep no pudo completar el análisis (código N).».
- **Lectura de archivos por rastro:** solo los rangos de bytes de `$ARG` que Semgrep reporta, dentro de `RUTA` (ruta resuelta; se rechaza cualquier `path` que salga de la raíz o sea enlace simbólico), con tope de 4 KB por rango. El texto vive solo en memoria durante la clasificación.
- Semgrep **no ejecuta** el código analizado: lo parsea. Se documenta igual en el README que el usuario está corriendo un binario de terceros sobre su código.

### 7.4 Reglas empaquetadas

Viven en `src/rastro/code/rules/` (`python.yml`, `javascript.yml`), escritas para rastro, bajo la licencia del repo, sin copiar reglas del registro. Ids con prefijo `rastro.`, metadatos `rastro_category: pii_in_logs | pii_to_third_party` y `sink` (familia). Cada regla **solo localiza el sumidero** y liga el argumento como `$ARG`; decidir si es dato personal lo hace §7.5.

Sumideros mínimos *(la lista exacta es [MARGEN]; los lenguajes son D3)*:

| Categoría | Python | JavaScript / TypeScript |
| --- | --- | --- |
| `pii_in_logs` | `logging.<nivel>(...)`, `$L.debug/info/warning/warn/error/exception/critical/log(...)` (incluye `self.logger`, `structlog` con kwargs), `print(...)` | `console.log/info/warn/error/debug/trace(...)`, `$L.debug/info/warn/error/fatal/trace(...)` (pino, winston) |
| `pii_to_third_party` | Segment `analytics.track/identify`, Mixpanel `$M.track/people_set`, PostHog `posthog.capture/identify`, Sentry `sentry_sdk.set_user/set_context/set_extra/capture_message` | `analytics.track/identify/page`, `mixpanel.track/identify/people.set`, `posthog.capture/identify`, `Sentry.setUser/setContext/setExtra/captureMessage`, `amplitude.track/setUserId`, `gtag(...)`, `fbq(...)`, `dataLayer.push(...)` |

Cada argumento posicional o con nombre del sumidero es un `$ARG` candidato. No se usan sumideros genéricos de red (`requests.post`, `fetch`): sin saber el destino serían ruido (§11).

### 7.5 Clasificación de lo que llega al sumidero

Para cada `$ARG`, rastro extrae **nombres** del rango leído con un tokenizador liviano (sin ejecutar nada):

| Forma | Nombre que se clasifica | Contexto (como «tabla» en F1) |
| --- | --- | --- |
| `rut`, `email_cliente` | el identificador | — |
| `cliente.rut`, `self.user.email`, `user?.email` | último atributo | el objeto anterior (`cliente`, `user`) |
| `data["rut"]`, `req.body.email` | la clave o el atributo | el objeto |
| `{"rut": x}`, `{ email }`, `rut=x` (kwargs) | la clave | — |
| f-strings, plantillas JS `` `${user.email}` ``, `%`/`.format` | los nombres interpolados | según su forma |

Cada nombre pasa por `detect_column(table=<contexto>, column=<nombre>, samples=[])` de F1: así se reusan tokens, plurales, `unless` y anulaciones de contexto (`mascota.nombre` no es personal; `producto.nombre` tampoco si `context.yml` lo cubre). Un hallazgo existe si algún nombre del `$ARG` resulta `personal` con confianza ≥ 0,6 (umbral de F1). Se guarda la categoría y la sensibilidad máximas.

**Objetos completos** *(decisión de Claude, regla aparte)*: el `$ARG` es exactamente un objeto de solicitud o de persona sin acceso a atributo — `req.body`, `request.json`, `request.data`, `request.POST`, `request.form`, o un identificador cuyo nombre normalizado es persona (`user`, `usuario`, `customer`, `cliente`, `paciente`, `alumno`, `apoderado`, `empleado`, `patient`). Categoría `identifier`, confianza 0,6, `matched_as: whole_object`.

No cuentan: literales de texto («enviando correo a %s» no es un nombre), identificadores `*_id` (una clave foránea no es dato personal, criterio de F1), y nombres sin regla.

### 7.6 Conexión con el inventario de la base (`--inventory`)

Para reducir falsos negativos con nombres opacos sin inventar reglas: si se da `--inventory scan.json`, cada columna `personal` y sin `dismissal` del escaneo aporta su nombre exacto (normalizado) con su categoría. Un nombre de `$ARG` que coincide **exactamente** con uno del inventario es hallazgo con `matched_as: inventory`, confianza 0,7, aunque `names.yml` no lo reconozca (por ejemplo `ref_cliente` detectada por patrón en la base).

- Solo amplía: el inventario nunca **quita** hallazgos (una columna marcada «no personal» en `productos.nombre` no debe silenciar `cliente.nombre`).
- Se exige coincidencia de nombre completo; si además el objeto coincide con la tabla (`mascota.chip` y tabla `mascotas`), confianza 0,8.
- El JSON de código registra el `sha256` del inventario usado y el número de nombres aportados, no los nombres.
- Sin `--inventory`, el escaneo es autosuficiente (solo reglas de nombre).

### 7.7 Contrato de salida *(por aprobar, D4)*

Un **documento nuevo**, no una versión nueva del escaneo de base: el JSON v4 y `scan-v4.schema.json` no cambian. Se exporta `schemas/code-scan-v1.schema.json`.

```
CodeScan
  kind: "code"                       # distingue del escaneo de base
  schema_version: "1"
  rastro_version, started_at, finished_at
  source: {root_name}                # solo el nombre de la carpeta, nunca la ruta absoluta
  settings: {semgrep_version, rules_sha256, languages: [python, javascript, typescript],
             excluded: [patrones], inventory: null | {sha256, names}}
  summary: {files_scanned, files_with_errors: {parse, timeout, other},
            findings, by_category: {pii_in_logs, pii_to_third_party},
            sensitive_findings, nosemgrep_ignored}
  findings: [CodeFinding]
  recommendations: [{id, title, text}]   # solo las usadas

CodeFinding
  rule_id: "rastro.python.logging"   # id de la regla de rastro
  kind: pii_in_logs | pii_to_third_party
  sink: logging | console | print | segment | mixpanel | posthog | sentry | amplitude | gtag | meta_pixel | data_layer
  path: "app/servicios/clientes.py"  # relativo a RUTA, con «/»
  line_start, line_end: int
  language: python | javascript | typescript
  data_categories: [Category]        # enumeración de F1
  sensitive: bool
  confidence: float
  matched_as: name | inventory | whole_object
  names: ["rut", "email"]            # nombres normalizados que dispararon el hallazgo (ver abajo)
  recommendations: [id]
```

- **Sin código:** no hay `evidence`, `lines` ni `snippet`. `names` lleva solo identificadores normalizados por F1 (minúsculas, tokens unidos con `_`, que validan `^[a-z0-9_]{1,64}$`, máximo 5), nunca literales *(por aprobar, D5: se puede quitar `names` y dejar solo categorías)*.
- Recomendaciones de un catálogo fijo nuevo (`src/rastro/code/recommendations.yml`): `redact_logs` («no registrar el objeto completo; registrar un identificador interno o enmascarar»), `log_allowlist` («usar una lista de campos permitidos en el formateador de logs»), `review_third_party` («enviar al proveedor un identificador seudónimo en vez del dato; revisar el contrato de encargo de tratamiento»), `sensitive_out_of_logs` (sensibles). Misma redacción técnica que F3, sin citas legales.
- Orden estable: por `path`, `line_start`, `rule_id`.

### 7.8 Integración con los reportes F3 *(por aprobar, D6)*

- `rastro report` detecta el documento por `kind`/`schema_version`: un JSON de código genera un **reporte de código** en HTML, Markdown o CSV.
- `rastro report scan.json --code code.json` agrega al reporte de base una sección **«Código»** después del inventario (HTML y Markdown). Con `-f csv` y `--code`: exit 2 («El CSV es por documento; genera uno por archivo») *(decisión de Claude: mezclar filas de columnas y de hallazgos rompe el CSV de F3)*.
- Contenido de la sección: resumen (hallazgos por tipo, sensibles, archivos con errores de análisis), tabla por archivo con línea, tipo, proveedor/sumidero, categorías, confianza, cómo se detectó y recomendaciones; texto fijo de «Límites» (§11). **Sin código fuente.** Las rutas se escapan con el autoescape de Jinja2 y las mismas reglas de Markdown y CSV (inyección de fórmulas) de F3.
- Mismos tokens y componentes visuales de F3 (§7.8 de su spec); `sensitive` usa la insignia «sensible». Estado vacío: «No se encontraron datos personales en logs ni en SDKs de terceros con las reglas de rastro».
- El reporte de base sin `--code` queda **idéntico** al de hoy (las pruebas de F3 no cambian).

### 7.9 Falsos positivos

- Se respeta el comentario nativo `# nosemgrep: rastro.python.logging` (o `// nosemgrep: …`) en la línea; Semgrep lo aplica y rastro cuenta los ignorados en `summary.nosemgrep_ignored` *(decisión de Claude)*. `nosemgrep` sin id se respeta también (comportamiento de Semgrep).
- `rastro.yml` **no cambia** en F5 (su `version: 1` es estricto; un cambio sería contrato). Marcas de código en `rastro.yml` quedan para después si hacen falta.

### 7.10 Repo de ejemplo sembrado y evaluación

- `eval/code_sample/` con dos aplicaciones ficticias coherentes con el dataset (la veterinaria en Python/Flask-Django, el e-commerce en TypeScript/Express + front con analítica). Datos inventados y correos `@example.com`; nada copiado de proyectos reales.
- **Etiquetas en el propio código** como comentarios en la línea del sumidero: `# expect: pii_in_logs` / `// expect: pii_to_third_party`; las trampas llevan `# expect: none`. Las etiquetas se escriben al sembrar el caso, antes de correr rastro (criterio de F1). El evaluador las lee con un lector de líneas, no con Semgrep.
- Contenido mínimo: **≥ 40 positivos** (≥ 15 por categoría, ≥ 8 con dato sensible: salud de mascotas y de dueños, menores en el colegio) y **≥ 25 trampas negativas**: logs de métricas (`logger.info("total %d", n)`), nombres de producto, `mascota.nombre`, `cliente_id`, `email_template_id`, `rut_empresa_emisora`, `analytics.track("page_view")` sin propiedades personales, `console.log("email enviado")` (literal), código comentado, y casos fuera de alcance documentados (flujo entre funciones) etiquetados `expect: out_of_scope`, que no cuentan.
- **Reserva sin sesgo:** `eval/code_sample/holdout/` (≈ 30 % de los casos), escrito de una vez y no usado para ajustar reglas; de él solo se informan cifras, como el `holdout` de F1.
- `python -m eval.evaluate_code code.json eval/code_sample` entrega, por split y por categoría: precisión, recall y F1 (unidad: `(archivo, línea, kind)`), recall de sensibles, y en `dev` la lista de falsos positivos y negativos (`archivo:línea:kind`, sin código). Guarda las métricas en `eval/results/` como hoy. Sin meta numérica en F5: se deja la línea base; la condición de «terminada» exige **recall = 100 % en `dev`** (todos los sembrados) y la cifra de `holdout` informada.

## 8. Estructura propuesta

```
src/rastro/
  code/
    runner.py          # localizar y ejecutar Semgrep, entorno saneado, leer su JSON
    extract.py         # nombres desde el rango de $ARG (Python y JS/TS)
    classify.py        # detect_column de F1 + inventario + objetos completos
    models.py          # CodeScan v1 (o en rastro/models.py; decide quien construye)
    command.py         # rastro scan-code
    rules/python.yml, rules/javascript.yml
    recommendations.yml
  report/              # sección «Código» y reporte de código
  cli.py               # registra scan-code y --code en report
schemas/code-scan-v1.schema.json
eval/code_sample/ (dev + holdout), eval/evaluate_code.py
pyproject.toml         # extra code = ["semgrep>=<mínima>,<2"]
```

## 9. Pruebas

- **Unitarias (sin Semgrep):** extracción de nombres por cada forma de §7.5 en ambos lenguajes; clasificación (personal, trampas, `*_id`, contexto, objeto completo); inventario (amplía, no quita, sha256); saneo del entorno (borra `SEMGREP_APP_TOKEN`, fija `SEMGREP_SEND_METRICS=off`); argumentos (`--metrics=off`, `--disable-version-check`, `--config` local, nunca `auto`); lectura de rangos (rechaza rutas fuera de la raíz y enlaces); parser del JSON de Semgrep con un JSON de prueba que trae `lines`, `abstract_content` y errores con código, y comprobación de que **nada** de ese texto llega al `CodeScan`; códigos de salida; modelo y schema v1.
- **Pruebas de reglas** con el formato nativo de Semgrep (`semgrep --test` con anotaciones `ruleid:`/`ok:` en archivos junto a las reglas).
- **Integración con Semgrep** (marca nueva `semgrep`, se salta si no está instalado, como `pg_url`): escaneo de `eval/code_sample` de punta a punta; **sin red** (proxy a un puerto cerrado y el escaneo termina con exit 0 y los mismos hallazgos); **privacidad**: ningún literal ni línea del repo de ejemplo de 4 o más caracteres que no sea un nombre de `names` aparece en el JSON, stderr ni los tres reportes (se siembran cadenas canario, p. ej. `CANARIO-7f3a`, en literales, comentarios y argumentos de log); `nosemgrep`; archivo que no parsea → contado en `files_with_errors.parse` sin texto.
- **Reportes:** HTML/MD/CSV del documento de código; `--code` en HTML/MD; nombres de archivo maliciosos (`<script>.py`, `=cmd.js`) escapados; el reporte de base sin `--code` sale byte a byte igual que antes.
- **CI:** el workflow instala `.[dev,code]` en Linux y corre la marca `semgrep`. En Windows lo prueba el propietario a mano (CA8).
- La suite actual sigue verde sin tocar sus pruebas.

## 10. Criterios de aceptación

| Id | Criterio | Cómo se verifica |
| --- | --- | --- |
| CA1 | `rastro scan-code eval/code_sample -o code.json` produce un `CodeScan` v1 válido contra `schemas/code-scan-v1.schema.json` | Integración |
| CA2 | Recall 100 % sobre los casos sembrados de `dev`; precisión, recall y F1 de `dev` y `holdout` impresos por categoría | `eval.evaluate_code` |
| CA3 | `rastro report code.json` y `rastro report scan.json --code code.json` muestran los hallazgos en HTML y Markdown; `code.json` también en CSV | Integración y revisión de Claude; el propietario abre el HTML |
| CA4 | Ningún texto del código (canarios, literales, líneas) en JSON, stderr ni reportes | Prueba de privacidad |
| CA5 | Sin red: el escaneo termina igual con proxy a un puerto cerrado; argumentos y entorno de §7.3 presentes | Integración y unitarias |
| CA6 | Sin Semgrep: exit 2 con el mensaje de instalación; `rastro scan` y `rastro report` siguen funcionando sin el extra | Unitarias |
| CA7 | JSON v4, sus schemas y los reportes de base sin cambios; suite actual verde; `ruff` limpio | Suite del conjunto |
| CA8 | En la máquina Windows del propietario, `pip install -e ".[dev,code]"` y CA1 funcionan; si no, se documenta WSL/Docker como vía | Demo del propietario |
| CA9 | README: instalación del extra, qué detecta y qué no (§11), aviso de que corre un binario de terceros, licencias (Semgrep LGPL; reglas propias) | Revisión de Claude |

## 11. Límites conocidos

- Solo análisis dentro de la misma expresión: `data = req.body; logger.info(data)` no se detecta (`data` no es un nombre personal). `mode: taint` intraprocedimiento de Semgrep CE lo cubriría en parte: se deja para una versión siguiente, medida contra los casos `out_of_scope`.
- Sin envío genérico por red (`fetch`, `requests.post`), sin SDKs no listados, sin destinos de logs configurados fuera del código.
- Nombres opacos (`x`, `payload`) no se detectan salvo con `--inventory` o como objeto completo.
- Wrappers propios de logging (`mi_log(...)`) no se reconocen.
- Semgrep CE en Windows es reciente; las reglas se prueban en CI en Linux.
- El reporte dice «posible fuga» con confianza: no prueba que el dato llegue al log en producción (niveles de log, filtros).

## 12. Decisiones

| Id | Etiqueta | Decisión | Recomendación | Alternativa realista y su coste |
| --- | --- | --- | --- | --- |
| D1 | `[SEGURIDAD]` | Ejecutar un binario externo (Semgrep CE) sobre el código del usuario, con las salvaguardas de §7.3 (sin shell, sin red por argumentos + entorno + prueba con proxy cerrado, sin texto de Semgrep en la salida, lectura acotada a la raíz) | Sí, con todas las salvaguardas de §7.3 como criterios de aceptación | Analizador propio con `ast` (enfoque C): sin binario externo, pero solo Python, ~2–3× más código y contradice la hoja de ruta |
| D2 | `[SEGURIDAD]` `[CONTRATO]` | Dependencia nueva **Semgrep** (LGPL-2.1-or-later, ~60 MB) como extra opcional `rastro[code]` con versión mínima y `<2` | Extra opcional, como `rastro[llm]` y `rastro[mysql]`; reglas 100 % propias (ninguna del registro, cuya licencia Semgrep Rules License v1.0 prohíbe redistribuir) | Semgrep externo sin extra (el usuario lo instala aparte): no fija versión, más errores de soporte. O dependencia base: obliga a todos a 60 MB. Opengrep: sin telemetría de fábrica, pero binario descargado de GitHub fuera de `pip` |
| D3 | `[ALCANCE]` | Lenguajes del MVP: Python y JavaScript/TypeScript (JSX/TSX) | Sí: son los ejemplos de la idea original (`logger.info`, `console.log`) y cubren backend y analítica de front | Solo Python: mitad de reglas y de repo de ejemplo, pero pierde `console.log` y casi todos los SDK de analítica (viven en el front). Agregar Java/Go/PHP: duplica reglas y casos sin evidencia de demanda |
| D4 | `[CONTRATO]` | Documento nuevo `CodeScan` v1 (`kind: "code"`, `schemas/code-scan-v1.schema.json`); el JSON de base v4 no cambia | Sí | Escaneo v5 con una sección `code` opcional: un solo archivo, pero `source.engine` deja de ser obligatorio, mezcla dos orígenes y obliga a `report`, `evaluate` y `compare` a aceptar v5 |
| D5 | `[SEGURIDAD]` `[CONTRATO]` | Qué sale de cada hallazgo: ruta relativa, líneas, regla, tipo, sumidero, categorías, confianza y `names` (identificadores normalizados, máx. 5); **nunca** código | Sí, con `names` (hace accionable el hallazgo sin mostrar código) | Sin `names`: más mínimo, pero el usuario tiene que abrir el archivo para saber qué campo se filtra. Con fragmento enmascarado: más útil, pero el código puede traer secretos y datos reales; no recomendado |
| D6 | `[ALCANCE]` `[CONTRATO]` | Reporte: `rastro report` acepta el JSON de código solo, y `--code` agrega la sección «Código» al reporte de base (HTML/MD; CSV por documento) | Sí | Solo reporte de código separado: menos trabajo, pero el reporte de base no «muestra» el código como pide la hoja de ruta. Solo `--code`: quien no tiene base no obtiene reporte |
| D7 | `[CONTRATO]` | Códigos de salida: 0 con o sin hallazgos; 1 fallo de Semgrep o E/S; 2 uso, extra ausente o versión vieja | Sí; fallar por hallazgos se decide en F6 | `--fail-on-findings` ya en F5 (exit 3): adelanta F6 sin su política de configuración |
| D8 | `[ALCANCE]` | `--inventory` para cruzar con el inventario de base (solo amplía) | Sí: es la conexión que da sentido a escanear base y código con la misma herramienta, y cuesta poco | Sin `--inventory`: más simple, pero los nombres opacos detectados por patrón en la base no se ven en el código |
| D9 | `[ALCANCE]` | Fuera del MVP: taint/flujo de datos, envío genérico por red, secretos, wrappers propios, marcas de código en `rastro.yml` | Sí (§3, §11) | Incluir taint de Semgrep CE para `req.body`: +recall en casos de una función, pero reglas más difíciles de medir y mantener |
| D10 | `[MARGEN]` | Enfoque A: reglas solo localizan sumideros; la clasificación es `detect_column` de F1 en Python | Sí | Enfoque B (`metavariable-regex` generado): duplica el criterio de F1 |
| D11 | `[MARGEN]` | Lista exacta de sumideros y SDKs de §7.4 | La de §7.4 | — |
| D12 | `[MARGEN]` | Objetos completos (`req.body`, `user`…) como hallazgo con confianza 0,6 | Sí | Excluirlos: pierde los ejemplos de la idea original |
| D13 | `[MARGEN]` | Etiquetas en comentarios `expect:`, split `dev`/`holdout`, unidad `(archivo, línea, kind)`; recall 100 % en `dev` como condición de terminada | Sí | `labels.csv` por línea: se desalinea al editar el ejemplo |
| D14 | `[MARGEN]` | `nosemgrep` nativo para falsos positivos; `rastro.yml` sin cambios | Sí | — |
| D15 | `[MARGEN]` | Localizar primero el Semgrep del mismo entorno; `RUTA` local, sin clonar URLs | Sí | — |

## 13. Qué se comprobó al diseñar

- **Comprobado (2026-12-06):** Semgrep no está instalado en esta máquina (Python 3.11.0, pip 22.3). La API de PyPI informa `semgrep` 1.188.0, licencia `LGPL-2.1-or-later`, `requires_python >=3.10` y rueda `win_amd64`. No se descargó ni instaló nada.
- **Documentación consultada:** métricas de Semgrep (con reglas locales no se envían métricas en modo `auto`; `--metrics=off` y `SEMGREP_SEND_METRICS=off` las apagan siempre); verificación de versión desactivable con `--disable-version-check` / `SEMGREP_ENABLE_VERSION_CHECK=0` (confirmado en notas de versión antiguas, no en la referencia actual: verificar en el lote 0); licencia de reglas del registro (Semgrep Rules License v1.0, uso interno, sin redistribución); Community Edition limitado a análisis dentro de una función; Windows nativo anunciado en 2025.
- **No comprobado:** que Semgrep corra en Windows en esta máquina; que `extra.metavars` traiga desplazamientos de `$ARG` en la versión fijada; que no haya otra llamada de red con reglas locales. Lo primero es CA8; lo segundo y lo tercero son la primera tarea del plan (un spike en el lote 0 con la prueba del proxy cerrado), antes de escribir reglas.

## 14. Lo que queda a quien construye

Nombres internos de módulos, la gramática exacta del extractor de nombres dentro de §7.5, la redacción de mensajes y recomendaciones dentro de §7.7, el HTML concreto de la sección dentro de los tokens de F3, la versión mínima de Semgrep (la probada en el lote 0) y la estructura de las pruebas.

## 15. Enmienda 1 (spike, Aprobada 2026-12-07)

Estado: **Propuesta** el 2026-12-06 por el subagente Opus. La decisión de fondo (Opción A) está **Aprobada** por el propietario el 2026-12-06; esta sección solo fija cómo se aplica. Las ediciones del plan van marcadas «(enmienda 1, Propuesta)».

### 15.1 Qué midió el spike

Con Semgrep CE 1.188.0 (plan § Resultados del spike):

- CE **no emite** `extra.metavars` ni `extra.is_ignored`. Cada resultado trae `start`/`end` de **toda la llamada**, no de `$ARG` (P4, P6, P9). El §7.3 («leer los rangos de bytes de `$ARG`») no es posible.
- Las metavariables **sí se interpolan** en `extra.message`. Con `message: '$ARG'` el mensaje trae el texto del argumento. Con `'$K|$ARG'` en un argumento con nombre trae `rut|cliente.rut`. Se probó sin truncar con más de 600 caracteres, en varias líneas y con `ñ`/`é`.
- Con un mensaje fijo, varios argumentos de una llamada dan **un** resultado (deduplicación por rango). Si el mensaje lleva la metavariable, sale uno por argumento distinto (P5).
- Los `errors[].message` de Semgrep citan código fuente (P7).
- En Windows, con `TMP` de unos 86 caracteres o más (76 funciona), Semgrep sale con código 2, stdout `<ERROR: missing output>` (no es JSON) y stderr vacío con `--quiet`. *(Ronda 1 del spike, 2026-12-07: **no** aparece «socketpair» en stderr; la nota anterior era incorrecta.)*
- *(Ronda 1 del spike)* CE trunca el `message` interpolado en ≈ 2080 caracteres: lo que pasa de ahí se pierde. Un argumento de 674 caracteres llega completo. Los valores (p. ej. un RUT) sí llegan al mensaje, así que el mensaje se trata como código fuente.

### 15.2 Cambios a §7.3 (ejecución)

- **Salida de Semgrep** (sustituye la viñeta del mismo nombre). De cada resultado se usan `check_id`, `path`, `start`/`end` de la llamada, `extra.metadata` y **`extra.message`**.
  - El mensaje es el texto del argumento y solo lo lee el extractor en memoria (§15.3). Recibe el mismo trato que el código fuente: **nunca** se imprime, se guarda, se registra, se pone en una excepción ni se copia en el `CodeScan`.
  - Se descartan `extra.lines`, `extra.fingerprint`, `extra.fix` y cualquier `extra.metavars` que traiga una versión futura.
  - De `errors[]` solo se usan la ruta y el **tipo** (primer elemento de `type`) para contarlos como `parse`, `timeout` u `other`. Su `message` y sus `spans` nunca se leen ni se reenvían.
- **Lectura de archivos por rastro** (sustituye la viñeta del mismo nombre). rastro **ya no lee el código fuente**: todo el texto que analiza viene del mensaje de Semgrep. Se mantiene la comprobación de rutas. Un `path` que, una vez resuelto, sale de la raíz o pasa por un enlace simbólico se descarta.
- **Tope:** el texto de cada mensaje se trunca a **2048 caracteres** antes de extraer (CE ya trunca en ≈ 2080; ronda 1 del spike). Sustituye al tope de 4 KB por rango y sigue la misma lógica de DP6: truncar en lugar de descartar.
- **Temporales en Windows:** el runner **no redirige** `TMP`, `TEMP` ni `TMPDIR`: los hereda. Si, en Windows, Semgrep sale con código 2 sin JSON válido y la longitud del `TMP` efectivo es mayor que 76 caracteres, rastro sale con código 1 y este mensaje:
  > «Semgrep no pudo arrancar: la ruta de la carpeta temporal (TMP/TEMP) es demasiado larga. Define TMP y TEMP con una ruta corta (por ejemplo C:\Temp) y vuelve a intentarlo.»

  La decisión usa solo el código de salida, la validez del JSON y la longitud de `TMP`; no lee el stderr, que sigue sin reenviarse. Con otro código ≥ 1 sin JSON, el error es el genérico de `SemgrepFailed`.
- **Aislamiento (DN-1, aprobada):** sin cambios. `SEMGREP_SETTINGS_FILE` y `SEMGREP_LOG_FILE` apuntan a un temporal propio que se borra al terminar, también si hay error. Se elimina toda otra variable `SEMGREP_*`.

### 15.3 Cambios a §7.4 y §7.5 (reglas y extractor)

- **Forma de las reglas.** Cada regla liga el argumento como `$ARG` y su `message` lleva **siempre** la metavariable, para evitar la deduplicación por rango. No hay reglas con mensaje fijo.
  - **JavaScript/TypeScript:** `message: '$ARG'`. JS no tiene argumentos con nombre: `{ email }` es un `$ARG` posicional.
  - **Python:** una sola regla por sumidero con `pattern-either` de la forma posicional `(..., $ARG, ...)` y de la forma con nombre `(..., $K=$ARG, ...)`, con `message: '$K|$ARG'`. En la forma posicional `$K` queda sin ligar. Si Semgrep lo deja literal, el mensaje es `$K|<texto>`; si lo vacía, es `|<texto>`. El spike (P15, ronda 1) fija cuál de las dos pasa. **Alternativa** si P15 muestra que CE rechaza la regla o mezcla formas: reglas aparte `<id>_kw`, con el coste de que `# nosemgrep: <id>` no cubre `<id>_kw`. Ver §15.6.
  - Cada regla declara `metadata.rastro_message: arg | key_arg`, que indica cómo leer el mensaje. No se deduce del lenguaje.
- **Lectura del mensaje** (extractor, en memoria):
  - `arg`: todo el mensaje es el texto del argumento.
  - `key_arg`: se parte en la **primera** `|`.
    - Si la parte izquierda es `$K` o está vacía, el argumento es posicional y el texto es la parte derecha.
    - Si es un identificador válido (`str.isidentifier()`, 64 caracteres o menos), se trata como `K=texto` con la gramática `k=v` de §7.5. Esto es DN-2 reinterpretada: la clave viene del mensaje y no de un rango.
    - En cualquier otro caso el resultado se descarta.
    - Una `|` dentro del argumento (`a | b`, `"x|y"`) queda en el texto y el tokenizador la trata como separador.
- **Nombres:** se aceptan identificadores Unicode (`teléfono`, `año_nacimiento`) de 64 caracteres o menos. La normalización de F1 (`normalize_name`, que quita tildes) produce el nombre que sale en `names` y valida `^[a-z0-9_]{1,64}$`. Los literales nunca aportan nombres, aunque contengan un RUT o un correo.
- **Varios argumentos en una llamada:** un resultado por argumento distinto. Dos argumentos con el mismo texto en la misma llamada dan **un** resultado. Es inofensivo, porque el hallazgo es la unión de nombres de la llamada (DP7).
- **Sin caché:** el extractor no memoriza mensajes (nada de `lru_cache` ni estructuras globales). El texto vive solo durante la llamada que lo procesa.

### 15.4 Cambios a §7.9 (`nosemgrep`)

`summary.nosemgrep_ignored` se calcula con **dos corridas** de Semgrep sobre el mismo objetivo:

- **Corrida A:** la normal, que respeta `nosemgrep`.
- **Corrida B:** con `--disable-nosem`.
- Una coincidencia de B es «ignorada» si su clave `(check_id, path, start.offset, end.offset)` no está en A. La clave no usa el mensaje.
- Los hallazgos, `files_scanned` y `files_with_errors` salen de B. Se cuentan como ignoradas las llamadas que, clasificadas, habrían sido hallazgo, igual que en el plan aprobado.
- El tiempo máximo global (300 s) cubre las **dos** corridas: la segunda recibe el tiempo que queda.
- **Coste:** el tiempo de escaneo se duplica (unos 4,8 s por corrida trivial en Windows).

### 15.5 Cambios a §9 (pruebas)

- El spike queda como **prueba permanente** del comportamiento de CE. Falla si una versión nueva empieza a emitir `metavars` o `is_ignored`, deja de interpolar el mensaje, lo trunca o cambia el tipo de error de parseo. Cualquiera de esos cambios obliga a revisar esta enmienda.
- **Privacidad con valor tipo RUT:** se siembra `12.345.678-5` (y `123456785`) como argumento literal, como argumento con nombre y dentro de un argumento de varias líneas. No aparece en stdout, stderr, el JSON ni los reportes HTML, MD y CSV.
- **Windows:** con `TMP` largo, rastro sale con código 1 y el mensaje de §15.2, sin reenviar el stderr.

### 15.6 Riesgos nuevos

| Riesgo | Efecto | Tratamiento |
| --- | --- | --- |
| El diseño depende de un comportamiento no documentado de CE (interpolación del mensaje) | Una versión futura podría truncarlo, abreviarlo o quitarlo | Pruebas permanentes del spike. El extra fija `<2` y la CI avisa |
| Interpolación recursiva: un argumento cuyo texto contiene `$K` o `$ARG` (identificadores válidos en JS) | Se extraen nombres erróneos. **No** expone nada nuevo: el texto sigue en memoria | P15 lo registra. Se documenta en §11 |
| Argumentos de más de 2048 caracteres | Los nombres que pasan del tope no se ven | Se documenta en §11. Es la misma lógica de DP6 |
| Dos corridas | El escaneo tarda el doble | Se acepta (decisión del propietario) |
| Si la forma única con `$K` sin ligar falla (P15) | Hay que usar reglas `_kw` y `# nosemgrep: <id>` no cubre la variante con nombre | Se documenta que hay que usar `nosemgrep` sin id o listar ambos ids. Si se llega a esto, Claude informa al propietario |
| El stdout de Semgrep, en memoria, contiene texto de todos los argumentos | Una excepción con el stdout encadenado o un `repr` del proceso podrían exponerlo | Todas las excepciones del runner se lanzan `from None`, con argumentos fijos. El catch-all de `scan-code` imprime un texto fijo y `pretty_exceptions_enable=False` sigue vigente. Las pruebas P-1, P-2 y P-7 lo cubren |
| El log de Semgrep en el temporal privado podría citar mensajes | Quedaría texto en disco si el proceso muere antes de limpiar | El temporal se borra en `finally`. Si el proceso se mata, queda en `TMP` del usuario igual que hoy cualquier temporal. Se documenta |

## 16. Enmienda 2 (revisión del lote 1)

Estado: **Aprobada** el 2026-12-08 por Claude según la instrucción del propietario para F5 (redactada como Propuesta por el subagente Opus el mismo día). No cambia el contrato `CodeScan` v1 ni D1-D7: cierra un hueco de §7.3 para que cumpla D7 y corrige formas sintácticas de sumideros ya aprobados.

Medido en Windows con Semgrep CE 1.188.0, `--json --quiet`, sin `--error` ni `--strict`:

- Sintaxis rota → 0 (`PartialParsing`). Archivo binario `.py` → 0 (`Lexical error`, con espacio; `type` es cadena, no lista). Sin archivos analizables → 0.
- Regla YAML inválida → 7 con JSON válido y 0 resultados. Una regla rota entre las buenas → 2 con JSON válido y resultados parciales.

### 16.1 Cambios a §7.3 (códigos de Semgrep)

Sustituye la viñeta «Stderr de Semgrep»:

- Con nuestros argumentos, el único código legítimo es **0**: el 1 solo aparece con `--error`, y los errores por archivo (parseo, léxico, tiempo) salen con 0 y se cuentan en `files_with_errors`.
- **Cualquier código distinto de 0 es fallo** (exit 1, `SemgrepFailed`), haya o no JSON válido. Un JSON con código ≠ 0 nunca se usa: puede ser parcial y daría un «sin hallazgos» falso.
- Orden de la comprobación, sin cambios en el caso Windows: si el código es 2, no hay JSON válido, es Windows y el `TMP` efectivo pasa de 76 caracteres → `SemgrepTempPathTooLong`. En cualquier otro caso con código ≠ 0 → `SemgrepFailed(código)`.
- Se aplica a las dos corridas (§15.4). El stderr sigue sin leerse ni reenviarse.

### 16.2 Cambios a §15.2 (tipos de error)

Cuentan como `parse` los tipos `PartialParsing`, `Syntax error`, `Lexical error` y `Other syntax error` (forma real de CE 1.188.0, con espacio), además de los que el runner ya reconoce. `Timeout` sigue en `timeout` y el resto en `other`. `type` puede ser cadena o lista; si es lista se usa el primer elemento.

### 16.3 Cambios a §7.4 (formas de los sumideros JS/TS)

La lista de sumideros es [MARGEN] y no cambia. Cada sumidero de la columna JavaScript/TypeScript se detecta también:

- con prefijo `window.` o `globalThis.` (`window.dataLayer.push`, la forma del fragmento de Google Tag Manager; `window.gtag(...)`, `globalThis.analytics.track(...)`, `window.console.log(...)`);
- con encadenamiento opcional en el objeto o en la llamada (`dataLayer?.push(...)`, `analytics?.track(...)`, `window.dataLayer?.push(...)`, `gtag?.(...)`).

`window.console.*` y `globalThis.console.*` son `console`, no `logging`. Quedan fuera y se documentan en §11: el acceso por corchetes (`window['dataLayer']`), los alias (`const dl = window.dataLayer`) y el `!` de TypeScript.

### 16.4 Dónde se corrige

- E48 y E49 se aceptan tal como están: cumplen el plan, y nada usa el runner hasta T11.
- §16.1 y §16.2 se añaden a **T11** (lote 3), que suma `src/rastro/code/runner.py`, `tests/unit/code/test_runner.py` y `tests/semgrep/test_spike.py` a sus archivos. Ninguna otra tarea del lote 3 los toca.
- §16.3 entra en **M1**, que ya tiene `rules/*` y `rule_targets/*` en su alcance, como corrección obligatoria antes de medir.
- El spike permanente (§15.5) suma dos comprobaciones: una regla rota sale con código ≠ 0, y un `.py` binario da un tipo que el runner cuenta como `parse`.

## 17. Enmienda 3 (archivos omitidos por tamaño)

Estado: **Aprobada** el 2026-12-11. Decisión del propietario («La primera»): reportar los archivos que Semgrep omite por tamaño y mantener `--max-target-bytes 1MB`. Redactada como Propuesta por el subagente Opus el mismo día.

Medido en Windows con Semgrep CE 1.188.0: `1MB` son 1 000 000 bytes (uno de 1 000 000 se analiza, uno de 1 000 001 se omite). Con `--quiet`, `paths` solo trae `scanned`; con `--verbose`, `paths.skipped` trae `{path, reason}` (`exceeded_size_limit`, `semgrepignore_patterns_match`, `cli_exclude_flags_match`). Código de salida, `errors` y `results` son idénticos entre ambos.

- **§7.3 (argumentos):** `--verbose` sustituye a `--quiet` en las dos corridas. El stderr de Semgrep se sigue capturando sin leerse ni reenviarse (D7).
- **§7.7 (contrato):** `summary.files_skipped.too_large`, entero ≥ 0, obligatorio y sin valor por defecto. Es aditivo dentro de `code-scan-v1` (`schema_version` sigue `"1"`), que no se ha publicado. Cuenta, en la corrida B, rutas relativas distintas con `reason == "exceeded_size_limit"`, extensión de un lenguaje soportado y ruta válida según §15.2. Las rutas omitidas no se listan.
- **§7.2 (consola):** la primera línea de stderr no cambia. Si el conteo es mayor que 0, se agrega una segunda: `Omitidos N archivos por superar 1 MB: no se analizaron.` El código de salida no cambia.
- **§7.8 (reportes):** el resumen gana la fila «Omitidos por superar 1 MB», siempre visible.
- Se encarga en E62 (lote 5). README y `docs/arquitectura/escaneo-codigo.md` lo documentan después.
