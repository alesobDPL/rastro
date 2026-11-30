# F3 · Reportes, puntaje de riesgo, recomendaciones y `rastro.yml`

[Volver a specs](README.md) · [Hoja de ruta](../../hoja-de-ruta.md)

Estado: **Aprobado** por el propietario el 2026-11-30 (propuesto por el arquitecto el mismo día). Las cinco preguntas de §12 fueron **respondidas por el propietario (2026-11-30)**, todas con la recomendación. La aprobación cubre el spec completo, incluidas las decisiones de §10 marcadas «Propuesto» (por ejemplo, Jinja2 en `dependencies`).

## 1. Intención

F1 y F2 entregan un JSON que solo lee una máquina. F3 lo convierte en algo que lee una persona: un reporte que dice **qué datos personales hay, dónde, cuánto riesgo tienen y qué hacer**, y permite al usuario corregir a Rastro («esta columna no es dato personal») de forma que la corrección se recuerde en el siguiente escaneo.

Condición de «terminada» (hoja de ruta): el propietario abre el reporte HTML del dataset y ve el inventario por tabla y columna, el riesgo y qué hacer; una columna marcada «no es dato personal» en `rastro.yml` no reaparece en el siguiente escaneo.

## 2. Objetivos

1. `rastro report` genera HTML, Markdown o CSV a partir de un JSON de escaneo, sin volver a conectarse a la base.
2. Puntaje de riesgo por columna y por tabla, **explicable**: cada punto viene de un factor con nombre que el reporte muestra.
3. Recomendaciones de un catálogo fijo, en español, sin asesoría legal.
4. `rastro.yml`: marcas «no es dato personal» por columna o por tabla, con motivo, aplicadas por `rastro scan`.
5. Contrato JSON versión `3` con riesgo, recomendaciones y marcas.

## 3. No objetivos

- Escaneo de código y su sección en el reporte (F5). El reporte no reserva un lugar vacío para eso.
- Privacy CI y su lectura de `rastro.yml` (F6). F3 solo fija el formato del archivo.
- MySQL (F4), PyPI e imagen Docker (F7).
- Un comando para escribir marcas (`rastro mark`): las marcas se escriben a mano. El HTML ofrece el fragmento listo para copiar (§7.7).
- Otros tipos de marca («sí es personal», «la categoría correcta es X»), marcas con comodines o por esquema.
- Recomendaciones generadas por IA, citas de artículos de la Ley 21.719, evaluación de impacto.
- Interactividad en el HTML (filtros, ordenamiento): no hay JavaScript (§7.6).

## 4. Antiobjetivos (fracaso aunque funcione)

- Un valor muestreado de la base aparece en el HTML, el Markdown o el CSV, ni siquiera enmascarado.
- El HTML carga algo de afuera (fuente, CSS, script, imagen, analítica) o ejecuta código inyectado mediante un nombre de tabla o columna.
- Un CSV abierto en una planilla ejecuta una fórmula que venía en un nombre de columna.
- Una marca de `rastro.yml` cambia las cifras de `eval/evaluate.py` sin aviso, o hace que una columna marcada se envíe a la IA.
- Una recomendación afirma que algo es legal o ilegal, o cita un artículo no verificado.
- Un puntaje que el reporte no puede explicar factor por factor.

## 5. Restricciones

- Las de F1 §5 y F2: identificadores y claves en inglés, mensajes al usuario en español, repo público.
- Dependencia nueva: **Jinja2** solo para el HTML, con autoescape *(**Respondido por el propietario (2026-11-30)**, P3)*. Va en `dependencies`, no como extra *(decisión de Claude: `rastro report` es parte del flujo principal, y Jinja2 es Python puro y liviano)*. Markdown y CSV se generan con código y la biblioteca estándar (`csv`).
- El reporte es una **vista pura del JSON v3**: no recalcula riesgo ni recomendaciones. Así lo que dice el reporte es exactamente lo que dice el JSON.

## 6. Enfoques considerados

| Enfoque | Qué se gana | Qué cuesta |
| --- | --- | --- |
| **A. Riesgo y recomendaciones en el escaneo (JSON v3); `rastro report` como vista** (recomendado) | El JSON es el producto completo y F6 lo consume sin rehacer cálculos; el reporte no puede divergir del JSON; el contrato ya anunciaba `Recommendation` en v3 (F2 §7.9) | Cambiar pesos exige volver a escanear; contrato más grande |
| B. Riesgo calculado solo al generar el reporte | Pesos ajustables sin re-escanear; contrato sin cambios de riesgo | Dos verdades (JSON sin riesgo, reporte con riesgo); F6 tendría que importar el cálculo |
| C. `rastro scan --report html` en un solo paso | Un comando menos | Mezcla conexión a la base con presentación; no sirve para regenerar el reporte de un JSON guardado ni de las corridas de M3 |

Recomendado: **A**, con `rastro report` como comando separado *(**Respondido por el propietario (2026-11-30)**, P2)*.

Para las marcas se consideraron tres lugares de aplicación: en el escaneo (elegido), en el reporte, o en ambos. Aplicarlas en el escaneo es lo único que cumple «no reaparece en el siguiente escaneo», lo único que evita mandar a la IA una columna que el usuario ya descartó, y lo que F6 necesita.

## 7. Diseño

### 7.1 Flujo

```
rastro scan ──▶ conector ─▶ capas 1 y 2 ─▶ clasificación por reglas
                                                │
                     rastro.yml (§7.4) ──▶ aplicar marcas: Column.dismissal
                                                │
                            capa IA (F2), sin las columnas marcadas
                                                │
                     riesgo (§7.2) + recomendaciones (§7.3) ─▶ JSON v3

rastro report scan.json ──▶ validar v3 ─▶ HTML | Markdown | CSV
```

### 7.2 Puntaje de riesgo

Se calcula solo para columnas con `status: personal` y sin marca. Las `ambiguous` no tienen puntaje: van a «Revisar» con su recomendación. Es aditivo, de 0 a 100, y cada sumando es un **factor** con código y puntos, guardado en el JSON:

| Factor (código) | Puntos | Condición |
| --- | --- | --- |
| `sensitivity_low` / `_medium` / `_high` | 20 / 40 / 70 | Sensibilidad máxima de los hallazgos ≥ 0,6 (tabla de F1 §7.6, `categories.yml`) |
| `minors` | +10 | Algún hallazgo ≥ 0,6 de categoría `minors` |
| `identifiable` | +15 | La columna es `sensitive`, `minors` o `financial`, y la misma tabla tiene otra columna `personal` sin marca de categoría `identifier` o `contact` (el dato queda ligado a una persona identificable) |
| `volume_1k` / `volume_100k` | +5 / +10 | `estimated_rows` ≥ 1.000 / ≥ 100.000 (sin estimación: 0) |

Tope 100. Niveles: **bajo** < 35, **medio** 35–59, **alto** 60–79, **crítico** ≥ 80. Ejemplos: correo en tabla chica → 20, bajo; RUT en tabla de 50.000 filas → 45, medio; diagnóstico en una tabla con RUT → 85, crítico; dato de menores → 80, crítico.

- **Tabla:** puntaje = máximo de sus columnas; nivel según ese máximo. Una tabla sin columnas puntuadas no tiene puntaje.
- **Global:** no hay un número único por base *(decisión de Claude: sería precisión falsa)*. El resumen muestra cuántas columnas y tablas hay por nivel y las tablas ordenadas por puntaje.
- La confianza no modifica el puntaje *(decisión de Claude)*: se muestra junto a él. Una regla dudosa ya no llega a `personal` (umbral 0,6).
- Pesos, cortes y versión del modelo (`risk_model_version: "1"`) viven en un YAML del paquete, junto a `categories.yml`. Los valores de la tabla: **Respondido por el propietario (2026-11-30)**, P4: se aceptan tal cual y se ajustan después de ver el reporte del dataset.

### 7.3 Recomendaciones

Catálogo fijo en un YAML del paquete *(decisión de Claude: sin IA, por privacidad, costo y determinismo)*. Cada entrada: `id`, `title`, `text` (español, imperativo, 1–2 frases), y una condición sobre categoría, subcategoría, nivel o factor. Catálogo mínimo:

| id | Se aplica a | Idea |
| --- | --- | --- |
| `restrict_access` | personal, nivel ≥ medio | Restringir el acceso a quien lo necesita y revisar los permisos de la base |
| `encrypt_at_rest` | `sensitive`, `minors`, `financial`; o nivel ≥ alto | Cifrar la columna o el almacenamiento |
| `mask_non_prod` | `identifier`, `contact`, `financial` | Enmascarar en copias de desarrollo, pruebas, exportaciones y logs |
| `define_retention` | toda columna personal | Definir cuánto tiempo se guarda y cómo se elimina |
| `minimize` | `sensitive`, `minors` | Evaluar si es necesario guardarlo, o guardarlo de forma agregada |
| `pseudonymize` | factor `identifiable` | Separar el dato del identificador directo (seudonimizar) |
| `minors_review` | `minors` | Identificar quién autoriza el tratamiento y revisarlo con asesoría especializada |
| `manual_review` | `ambiguous` | Revisar el contenido a mano o con `--llm`; si no es dato personal, marcarlo en `rastro.yml` |

- Por columna se guardan los `id`; el JSON lleva el catálogo usado (`Scan.recommendations`) para ser autosuficiente. En el reporte, las recomendaciones se agrupan por tabla sin repetirse.
- Redacción: técnica, sin «debe por ley», sin artículos. El reporte lleva el aviso fijo «Herramienta técnica de apoyo; no es asesoría legal». Citar artículos de la Ley 21.719 queda **Pendiente** hasta verificarlos en bcn.cl, fuera de F3.

### 7.4 `rastro.yml`

```yaml
version: 1
not_personal:
  - schema: ecommerce
    table: productos
    column: nombre
    reason: "Nombre del producto, no de una persona"
    marked_by: ale          # opcional
    marked_at: 2026-11-30   # opcional
  - schema: ecommerce
    table: plantillas_correo    # sin `column`: toda la tabla
    reason: "Plantillas, no contiene datos de clientes"
```

- **Ubicación:** `rastro scan --config RUTA`; sin la opción, se lee `./rastro.yml` del directorio actual si existe; `--no-config` no lee ninguno *(**Respondido por el propietario (2026-11-30)**, P5)*. Si `--config` apunta a un archivo que no existe: exit 2.
- **Validación** con Pydantic, estricta: `version` obligatorio y igual a `1`; claves desconocidas, `reason` vacío o de más de 200 caracteres, o YAML inválido → exit 2 con mensaje en español que indica la entrada, sin volcar el archivo. Se carga con `yaml.safe_load`.
- **Coincidencia exacta** de esquema, tabla y columna, como campos separados (los nombres de Postgres pueden tener puntos). Sin comodines *(decisión de Claude: un comodín escondería columnas nuevas, justo lo que F6 debe ver)*. Una entrada duplicada es un aviso, no un error.
- **Marcas obsoletas:** una entrada que no coincide con nada del escaneo se informa como aviso en la consola, en `settings.config.stale` y en el reporte. No es error.
- Se pueden marcar columnas `sensitive` o `minors`: la decisión humana manda, pero el reporte la muestra con una advertencia («las reglas la consideraban sensible»).
- `reason` es texto del usuario y aparece en el JSON y en el reporte: el README advierte que no se escriban datos personales en él.

### 7.5 Interacción con las capas y con el contrato

- Las marcas se aplican **después** de la clasificación por reglas y **antes** de la capa IA. Una columna marcada **no es candidata** de la IA (no se envía); el payload de contexto de la tabla no cambia (sigue el prompt congelado `f2-1`).
- `status`, `findings` y `categories` **conservan lo que detectaron las capas** *(decisión de Claude)*: la marca se registra aparte en `Column.dismissal`. Así el JSON explica qué se descartó y por qué, y la evaluación sigue midiendo la detección.
- «No reaparece» significa: una columna con `dismissal` no cuenta en `summary.personal`, `sensitive` ni `ambiguous`; no tiene riesgo ni recomendaciones; y en el reporte no aparece en el inventario, el resumen ni «Revisar», sino solo en la sección plegada «Marcadas como no personales» *(**Respondido por el propietario (2026-11-30)**, P1)*.
- `eval/evaluate.py` acepta v1, v2 y v3, mide sobre `status` sin considerar las marcas y, si el escaneo trae marcas aplicadas, imprime un aviso: «este escaneo aplicó N marcas de rastro.yml; no es una medición limpia».

### 7.6 Contrato JSON (versión `3`)

```
Scan
  schema_version: "3"
  settings.config: null | {file_name, sha256, marks, applied, stale: [{schema, table, column|null}]}
  settings.risk_model_version: "1"
  summary.dismissed: int
  summary.risk: {columns: {critical, high, medium, low}, tables: {critical, high, medium, low}}
  recommendations: [{id, title, text}]          # solo las usadas

Table
  risk: null | {score, level}

Column
  dismissal: null | {scope: column | table, reason, marked_by, marked_at}
  risk: null | {score, level, factors: [{code, points}]}
  recommendations: [id]
```

- `file_name` es solo el nombre del archivo, nunca la ruta absoluta (revela el usuario del sistema).
- `level`: `low | medium | high | critical`; el reporte lo traduce (bajo, medio, alto, crítico).
- Se exporta `schemas/scan-v3.schema.json`. `rastro report` acepta solo v3; ante v1 o v2 responde exit 2 con «vuelve a escanear con esta versión» *(decisión de Claude)*.

### 7.7 `rastro report`

```
rastro report ESCANEO.json [-f html|md|csv] [-o ARCHIVO]
```

- Formato por defecto `html`. Sin `-o`, a la salida estándar. Códigos de salida: `0` bien; `1` no se pudo leer o escribir; `2` uso inválido, JSON inválido o versión distinta de 3. Mensajes sin contenido del JSON.
- **Ningún reporte lleva muestras ni `evidence`** *(decisión de Claude: minimización; el JSON enmascarado las conserva para quien las necesite)*. De cada hallazgo se muestra categoría, subcategoría, confianza, detector y `rule_id`.
- **Fuente:** se muestran el motor y el nombre de la base; **no** el host ni el usuario *(decisión de Claude: el reporte se comparte más que el JSON)*.

**HTML.** Un solo archivo, sin recursos externos ni JavaScript:

- CSS en línea; `<meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'">`; fuentes del sistema; sin imágenes (si hace falta un ícono, SVG en línea).
- Jinja2 con autoescape para todo texto que viene del JSON (nombres, `reason`, `rule_id`).
- Secciones, en orden: encabezado (base, fecha, versión de Rastro, capas, costo IA si hubo) y aviso legal; **resumen** (columnas personales, sensibles, ambiguas, marcadas; conteo por nivel; tablas con error); **tablas por riesgo** (de mayor a menor, con nivel, puntaje, columnas personales y recomendaciones agrupadas); **inventario** (un `<details>` por tabla, abiertas las de nivel alto o crítico, con una fila por columna: nombre, tipo, estado, categorías, confianza máxima, detectores, puntaje con sus factores, recomendaciones); **revisar** (ambiguas); **marcadas como no personales** (plegada) y marcas obsoletas; **cómo se calcula** (factores presentes con sus puntos y niveles); **límites** (texto fijo: muestra de primeras filas, la IA solo sube, cifras medidas en el README).
- Cada columna personal o ambigua trae, plegado, el fragmento YAML listo para copiar a `rastro.yml` (generado con `yaml.safe_dump`, escapado en el HTML).

**Markdown.** Las mismas secciones en texto plano, con tablas de Markdown; se escapan `|`, `` ` ``, `*`, `_`, `<` y `>` en los nombres. Sin `<details>`.

**CSV.** Una fila por columna escaneada, marcadas incluidas: `schema, table, column, data_type, status, sensitive, categories, max_confidence, detectors, risk_score, risk_level, recommendations, dismissed, dismissal_reason, llm_outcome` (listas separadas por `|`). UTF-8 con BOM (para Excel) y coma. Toda celda que empiece con `=`, `+`, `-`, `@`, tabulador o retorno se antepone con `'`.

### 7.8 Dirección visual del HTML

Sobrio, de documento técnico, legible impreso.

- **Tokens:** texto `#1f2328`, fondo `#ffffff`, superficie `#f6f8fa`, borde `#d0d7de`; niveles crítico `#b42318`, alto `#c4320a`, medio `#9a6700`, bajo `#1a7f37`, ambigua `#6e7781`. Fuente `system-ui, -apple-system, "Segoe UI", Roboto, sans-serif`; monoespaciada para nombres de columna. Escala 14/16/20/28 px; espaciado de 4 en 4. Contraste AA.
- **Componentes:** insignia de nivel (color **y** texto, nunca solo color), tarjeta de cifra del resumen, tabla con encabezado fijo dentro de un contenedor con desplazamiento horizontal, `<details>` de tabla, bloque de código copiable, aviso.
- **Pantallas clave y estados** (guían las pruebas de captura y la revisión visual): reporte con datos (dataset completo); sin columnas personales (mensaje «No se encontraron datos personales en la muestra»); con tablas fallidas (aviso con la lista, sin valores); con marcas aplicadas y obsoletas; escaneo con y sin capa IA.
- **Viewports:** escritorio 1280 px, móvil 375 px (sin desplazamiento horizontal de la página; solo las tablas se desplazan), impresión (`@media print`: todo desplegado, sin colores de fondo).
- `prefers-color-scheme: dark` queda fuera *(decisión de Claude)*.

### 7.9 Cómo se mide

F3 no cambia la detección, así que no hay cifra nueva de precisión o recall. Se mide que no la empeora y que cumple su promesa:

1. **Sin regresión:** sobre el dataset, `evaluate.py` da cifras idénticas para un escaneo v3 sin `rastro.yml` y para el mismo escaneo leído como v2 (prueba de integración, solo reglas).
2. **Privacidad de los reportes** (integración): se escanea el dataset, se generan los tres formatos y ningún valor muestreado de 4 o más caracteres aparece, ni tampoco las muestras enmascaradas del JSON.
3. **Marcas** (integración, con `FakeClient`): se marca una columna personal y una tabla; en el siguiente escaneo no cuentan en el resumen, no están en el inventario ni en «Revisar», no se envían a la IA (`llm_review` nulo) y aparecen en «Marcadas»; con `--no-config` vuelven.
4. **HTML seguro:** un escaneo de prueba con nombres como `<script>alert(1)</script>` y `"><img src=x>` sale escapado; el HTML no contiene `http://`, `https://` ni `//` en atributos `src`, `href` o `url()`; lleva la CSP.
5. **CSV seguro:** nombres que empiezan con `=`, `+`, `-`, `@` salen neutralizados.
6. **Riesgo:** pruebas unitarias de cada factor, los cortes de nivel, el tope y los ejemplos de §7.2; recomendaciones por condición.
7. **`rastro.yml`:** pruebas unitarias de validación (versión, claves desconocidas, `reason`, duplicados, obsoletas).
8. `rastro report` sobre el JSON del dataset completo termina en menos de 2 s.
9. **Aceptación del propietario:** abre el HTML del dataset en el navegador, en escritorio y móvil, y recorre la lista de §1.

## 8. Estructura propuesta

```
src/rastro/
  models.py                  # contrato v3
  config.py                  # rastro.yml: modelo, carga y aplicación de marcas
  risk/
    score.py, recommend.py
    risk.yml, recommendations.yml
  report/
    html.py, markdown.py, csv.py
    templates/report.html.j2
  cli.py                     # rastro report, --config, --no-config
schemas/scan-v3.schema.json
rastro.example.yml           # ejemplo en la raíz, sin datos reales
```

## 9. Condición para el plan

- **Lote 0:** contrato v3, JSON Schema, lectura de v1/v2/v3 en `evaluate.py` y modelo Pydantic de `rastro.yml`.
- Después, en paralelo y sin archivos en común: marcas en el escaneo y la CLI de `scan`; riesgo y recomendaciones; renderizadores y `rastro report` (contra JSON de prueba v3).
- Un encargo final integra el riesgo en el escaneo y corre las pruebas de integración de §7.9.
- La demo de la condición de «terminada» usa un `rastro.yml` fuera de la raíz del repo (`--config`), para que ningún escaneo de evaluación lo lea por accidente.

## 10. Decisiones tomadas

| Decisión | Quién | Estado |
| --- | --- | --- |
| Riesgo y recomendaciones en el JSON v3; reporte como vista pura (§6, §7.6) | Propietario | **Respondido por el propietario (2026-11-30)** (P2) |
| `rastro report` separado de `scan` (§7.7) | Propietario | **Respondido por el propietario (2026-11-30)** (P2) |
| Puntaje aditivo por factores, 0–100, cuatro niveles, sin número global (§7.2) | Claude | **Propuesto**; pesos **Respondido por el propietario (2026-11-30)** (P4) |
| Recomendaciones de catálogo fijo, sin IA ni artículos (§7.3) | Claude | **Propuesto** |
| Marcas solo «no es personal», por columna o tabla, exactas, con motivo (§7.4) | Claude | **Propuesto** |
| Marcas aplicadas en el escaneo, antes de la IA; detección intacta en `status` (§7.5) | Claude | **Propuesto** |
| Columnas marcadas en sección plegada aparte (§7.5) | Propietario | **Respondido por el propietario (2026-11-30)** (P1) |
| Lectura automática de `./rastro.yml`, con `--config` y `--no-config` (§7.4) | Propietario | **Respondido por el propietario (2026-11-30)** (P5) |
| Jinja2 como dependencia (§5) | Propietario | **Respondido por el propietario (2026-11-30)** (P3) |
| Jinja2 en `dependencies`, no como extra (§5) | Claude | **Propuesto** |
| Reportes sin muestras ni evidencia; sin host ni usuario (§7.7) | Claude | **Propuesto** |
| HTML sin JavaScript ni recursos externos, con CSP; CSV contra inyección de fórmulas (§7.7) | Claude | **Propuesto** |
| `rastro report` acepta solo v3 (§7.6) | Claude | **Propuesto** |

## 11. Lo que queda a quien construye

- La redacción exacta de títulos y textos de las recomendaciones, dentro de §7.3 y §4.
- El HTML y el CSS concretos, dentro de los tokens y componentes de §7.8.
- La estructura interna de los módulos, respetando el contrato v3.
- Los mensajes de consola, en español y sin valores.

## 12. Preguntas abiertas para el propietario

1. **Columnas marcadas:** ¿se muestran en una sección plegada «Marcadas como no personales» (recomendado: auditable, y siguen fuera del inventario y las cifras) o desaparecen del reporte por completo?
2. **Dónde vive el riesgo:** ¿en el JSON v3, con `rastro report` como vista pura y comando aparte (recomendado), o calculado solo al generar el reporte?
3. **Jinja2:** ¿se agrega como dependencia para el HTML (recomendado: autoescape probado contra nombres maliciosos) o se escribe con la biblioteca estándar?
4. **Pesos del puntaje:** ¿sirven los de §7.2 (sensibilidad 20/40/70, menores +10, identificable +15, volumen +5/+10; cortes 35/60/80)? Recomendado: sí, y ajustarlos después de ver el reporte del dataset.
5. **Lectura de `rastro.yml`:** ¿se lee automáticamente `./rastro.yml` si existe, con `--config` y `--no-config` (recomendado: es lo que hace que la marca «se recuerde» y lo que F6 espera), o solo con `--config` explícito?
