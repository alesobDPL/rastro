# Reportes · rediseño del HTML (adenda)

**Estado:** **Aprobado** el 2026-11-30 por el propietario, con las tres respuestas del §13 como se recomendaban (1 sí, 2 sí, 3 no). Borrador original del subagente de diseño; la aprobación es del propietario.
**Adenda de:** [2026-11-30-reportes-design.md](2026-11-30-reportes-design.md) (Aprobado), §7.7 y §7.8.
**Origen:** revisión visual de la demo D1 de F3. El propietario: «hay información pero está toda desestructurada, no hay orden visual de nada… un mazacote de información».
**Incluye:** C7 y C8 de `docs/privado/fases-y-pruebas/f3-correcciones-pendientes.md` (ambas Pendiente).
**Maqueta desechable:** `eval/results/f3-rediseno-maqueta.html` (ignorada por git), generada desde `eval/results/f3-con-marcas.json`.

## 1. Diagnóstico

Medido sobre el escaneo de prueba con marcas (5 esquemas, 66 tablas, 466 columnas, 146 personales, 64 ambiguas):

| Medida | Antes (`f3.html`) | Maqueta |
| --- | --- | --- |
| Alto inicial a 1280 px | ≈ 60.000 px (18 tablas abiertas) | 9.913 px |
| Alto con todo plegado a 1280 px | 48.402 px | 8.954 px |
| Alto con todo abierto a 1280 px | 119.814 px | 81.337 px |
| Alto inicial / plegado a 375 px | — | 16.595 / 13.323 px |
| `scrollWidth` a 375 px | — | 375 (sin desborde) |
| Elementos `<details>` / `<table>` | 275 / 180 | 191 / 128 |

Causas: (1) no hay veredicto ni prioridad en la primera pantalla; (2) las recomendaciones se repiten íntegras en cada tabla (el mismo trío aparece 26 veces); (3) el Inventario abre por defecto todas las tablas altas o críticas y lista 255 columnas no personales; (4) 210 fragmentos YAML en una sección aparte, lejos de su tabla; (5) todo pesa lo mismo: sin agrupación por esquema ni por nivel.

## 2. Qué cambia y qué se mantiene

**Se mantiene (del spec aprobado):** archivo único autocontenido; CSP `default-src 'none'; style-src 'unsafe-inline'`; sin JavaScript, sin fuentes, imágenes ni recursos externos; Jinja2 con autoescape (todo texto de la BD es hostil); sin muestras ni evidencias; sin puntaje global (§7.2: precisión falsa); los siete tokens de color y los cuatro de superficie de §7.8; fuente del sistema; nombres de columna en monoespaciada; aviso legal; secciones Revisar, Marcadas, Marcas obsoletas, Cómo se calcula y Límites con su significado actual; CSV y JSON sin cambios.

**Cambia en §7.7:** orden y jerarquía de la página, índice con anclas, agrupación por nivel y por esquema, tarjetas plegadas con resumen visible, recomendaciones deduplicadas en una sección nueva, fragmentos YAML dentro de cada tarjeta, nueva redacción de cortes (C7) y fecha (C8).

**Cambia en §7.8:** tokens añadidos (§6), escala tipográfica y de espacio ampliada, componentes nuevos, puntos de corte 1024/640 en lugar de 480.

## 3. Jerarquía de la página

Lo primero que se ve (primera pantalla a 1280 y a 375):

1. **Encabezado:** h1 «Reporte de *base*», metadatos en línea (Motor · Fecha de inicio · Versión · Capas · Modelo de IA y Costo si aplica), aviso legal.
2. **Veredicto:** tarjeta con el nivel más alto encontrado (insignia grande con texto) y la frase «N tablas y M columnas en nivel *X*». Debajo: «P columnas personales en T de U tablas, en E esquemas. Rastro no calcula un puntaje único para toda la base: informa el nivel por tabla y por columna.»
3. **Cifras:** cuatro tarjetas (Personales, Sensibles, Ambiguas, Marcadas).
4. **Distribución:** dos barras apiladas (Tablas / Columnas por nivel), decorativas (`aria-hidden`), seguidas de la tabla accesible Nivel / Tablas / Columnas (fuente de verdad).
5. **Qué hacer primero** (h3, lista numerada, máximo tres puntos): (1) atender las N tablas críticas o altas, con hasta seis enlaces a sus tarjetas y «y K más»; (2) revisar las A columnas ambiguas → `#revisar`; (3) las tres medidas que más se repiten → `#recomendaciones`. Si un punto no aplica, se omite.

Después, en este orden de h2: Resumen (contiene 2–5) · Tablas por riesgo · **Recomendaciones** (nueva) · Inventario · Revisar · Marcadas como no personales · Marcas obsoletas / Configuración de marcas · Cómo se calcula · Límites. Se **elimina** el h2 «Fragmentos YAML para rastro.yml».

## 4. Navegación (sin JS)

- `nav.toc` con anclas fijas: `#resumen #riesgo #recomendaciones #inventario #revisar #marcadas #calculo #limites`, cada una con su conteo.
- ≥ 1024 px: columna lateral de 200 px, `position: sticky`. < 1024 px: fila de fichas que envuelve (alto mínimo 44 px, objetivo táctil). Impresión: oculta.
- Enlaces a tarjetas `#t-N` desde Qué hacer primero y desde el ranking; enlaces a `#rec-<id>` desde cada tarjeta.
- Los ids son del template o del catálogo, nunca de la BD: `t-\d+`, `rec-<id de catálogo>`, `nivel-(critical|high|medium|low)` y las ocho secciones.

## 5. Agrupación y plegado

**Tablas por riesgo:** un `<details class="fold" id="nivel-…">` por nivel, abiertos crítico y alto, plegados medio y bajo; el `<summary>` lleva la insignia del nivel y el conteo. Dentro, una tabla ranking: Esquema (`td`) · Tabla (`th scope=row`, enlace a `#t-N`) · Riesgo (insignia + puntaje + medidor) · Personales · Sensibles · Medidas (conteo). Las tablas que solo tienen ambiguas van en un grupo «Sin puntaje» como fichas. Ya no se repiten columnas ni recomendaciones aquí.

**Recomendaciones (nueva):** una tarjeta por id de catálogo (`id="rec-<id>"`): título (h3), texto, «Aplica a N tablas · M columnas», insignias por nivel con conteo. Orden: nivel más alto alcanzado, luego número de tablas. **Cada texto aparece una sola vez en la página.**

**Inventario:** un h3 «Esquema *X*» por esquema con sus conteos e insignias por nivel. Dentro, una tarjeta `<details class="card {nivel}" id="t-N">` por tabla con columnas personales o ambiguas, **todas plegadas por defecto**. El `<summary>` muestra: `<h4 class="literal">esquema · tabla</h4>`, insignia + puntaje, y la línea de hechos «N personales · A ambiguas · S sensibles · K no personales». El cuerpo: fichas «Medidas para esta tabla» (enlaces a `#rec-…`, una vez por tabla); tabla de columnas Columna (+ tipo) · Estado · Categorías · Confianza · Riesgo (+ factores en texto); plegado anidado «Hallazgos (n)»; plegado anidado «Fragmentos para rastro.yml (n)» con un `pre` por columna.

**No personales:** no se listan columna a columna; quedan como conteo en cada tarjeta y como «Columnas no personales: N» en la cabecera del Inventario (texto que las pruebas ya buscan). El detalle completo está en CSV/JSON.

**Revisar y Marcadas:** `<details class="fold">` cuyo `<summary>` contiene el `<h2>` con el texto exacto y el conteo fuera del h2. Revisar abierto si tiene ≤ 10 filas; Marcadas siempre plegado.

## 6. Tokens

Se mantienen: `--text #1f2328`, `--background #ffffff`, `--surface #f6f8fa`, `--border #d0d7de`, `--critical #b42318`, `--high #c4320a`, `--medium #9a6700`, `--low #1a7f37`, `--ambiguous #6e7781`.

Se añaden (justificación: fondos tenues para insignias legibles sin depender del color, tintas oscuras donde el tono original no llega a AA sobre su tinte, y un acento para enlaces y foco que no se confunda con un nivel):

| Token | Valor | Uso | Contraste |
| --- | --- | --- | --- |
| `--text-muted` | `#57606a` | texto secundario | 6,39 sobre blanco; 6,0 sobre `--surface` |
| `--accent` | `#0b4f8a` | enlaces, foco | 8,4 sobre blanco |
| `--critical-tint` | `#fef3f2` | fondo insignia crítico | texto `--critical` 6,05 |
| `--high-tint` | `#fff4ed` | fondo insignia alto | texto `--high` 5,1 |
| `--medium-tint` / `--medium-ink` | `#fff8c5` / `#8a5a00` | insignia medio | 5,5 (el `#9a6700` daba 4,52, al límite) |
| `--low-tint` / `--low-ink` | `#dafbe1` / `#116329` | insignia bajo | 6,64 |
| `--ambiguous-ink` | `#57606a` | insignia ambiguo sobre `--surface` | 6,0 |

Los tonos originales siguen en bordes, barras y marcador de nivel. Sin modo oscuro (fuera de alcance, como en §7.8).

**Tipografía:** pila del sistema (`system-ui, -apple-system, "Segoe UI", Roboto, sans-serif`); mono `ui-monospace, "Cascadia Mono", Consolas, "Liberation Mono", monospace`. Escala 13 (insignias y pies, mínimo) · 14 (tablas) · 16 (cuerpo, interlineado 1,5) · 20 (h3) · 24 (h2) · 28 (h1 y cifra del veredicto). Texto corrido ≤ 75ch.

**Espacio:** múltiplos de 4: 4 · 8 · 12 · 16 · 24 · 32 · 48. Radio 8 px.

## 7. Componentes

| Componente | Especificación |
| --- | --- |
| Tarjeta veredicto | borde izquierdo 4 px del nivel, fondo `--background`, insignia grande + frase en 24/28 |
| Tarjeta cifra | `--surface`, número 28, rótulo 13 `--text-muted` |
| Insignia de nivel | tinte + borde del tono + cuadrado marcador + **texto siempre** (crítico, alto, medio, bajo, ambiguo); `white-space: nowrap` |
| Ficha | enlace con borde, 13–14 px, alto ≥ 32 (≥ 44 en el índice móvil) |
| Barra de distribución | `display:flex`, segmentos con `style="flex:N"` (solo enteros), `aria-hidden="true"`; la tabla siguiente da los datos |
| Medidor de puntaje | pista `--border`, relleno del nivel, `style="width:N%"` (solo enteros 0–100) |
| Tabla ranking / columnas | cabecera `--surface`, filas 14 px, nombres en mono con `overflow-wrap:anywhere`, columna de nombre con `min-width:14ch` |
| Tarjeta de tabla | `details.card`, borde izquierdo del nivel, `summary` en rejilla (título · insignia · hechos) |
| Grupo plegable | `details.fold` con `summary` en negrita y conteo |
| Subplegado | `details.sub-fold` (Hallazgos, Fragmentos) |
| Aviso | `--surface`, borde izquierdo `--border`, texto 14 |
| Estado vacío | párrafo en `--text-muted` |

Foco visible: `outline: 2px solid var(--accent); outline-offset: 2px` en enlaces y `summary`.

## 8. Estados

- **Sin datos personales:** el veredicto es el párrafo «No se encontraron datos personales en la muestra» (texto que ya prueba `test_no_personal_columns`); sin barras ni Qué hacer primero; Tablas por riesgo y Recomendaciones con estado vacío; Inventario con «Columnas no personales: N».
- **Sin marcas:** Marcadas muestra «No hay marcas aplicadas.»; sin `rastro.yml` no aparece la sección de configuración.
- **Con marcas obsoletas:** h2 «Marcas obsoletas» con tabla Esquema · Tabla · Columna; si hay config pero no obsoletas, h2 «Configuración de marcas» (resuelve también C5 en el HTML).
- **Tablas fallidas:** aviso en el Resumen con «esquema · tabla» de cada una, sin el error; si fallaron todas, «Todas las tablas fallaron.».
- **Con y sin IA:** Modelo de IA y Costo en USD solo con la capa `llm`.
- **Muchas tablas:** niveles medio y bajo plegados, tarjetas plegadas, grupos por esquema abiertos; Qué hacer primero corta en seis enlaces.

## 9. Comportamiento por ancho

| Ancho | Comportamiento |
| --- | --- |
| ≥ 1024 (referencia 1280) | índice lateral fijo + contenido máx. 1240 px; cifras en 4 columnas; recomendaciones en rejilla de 2–3 |
| 641–1023 | índice como fichas arriba; una columna de contenido |
| ≤ 640 (referencia 375) | tablas apiladas (`thead` oculto visualmente, cada `td` con `data-label` como rótulo vía `::before`); cifras 2×2; sin desplazamiento horizontal |
| Impresión | sin índice, barras ni fragmentos YAML; todos los `details` expandidos (`details::details-content{content-visibility:visible}` y regla de respaldo); sin fondos; insignias conservan texto y borde; `break-inside: avoid` en filas y tarjetas; enlaces sin color |

## 10. Datos nuevos del view model (para Codex)

Todo se calcula en `build_view`; el template no hace agregaciones.

- `header.started_at_text`: `YYYY-MM-DD HH:MM UTC` (**C8**).
- `calculation.thresholds`: «bajo < 35 · medio 35–59 · alto 60–79 · crítico ≥ 80» (**C7**).
- `verdict`: nivel más alto, tablas y columnas en ese nivel, tablas con datos personales, número de esquemas; `None` si no hay personales.
- `priorities`: tablas crítico/alto (máx. 6 con id y nombre, más el resto como número), conteo de ambiguas, tres ids de recomendación más frecuentes.
- `risk_groups`: por nivel (`level`, `open`, filas con `anchor`, esquema, tabla, riesgo, personales, sensibles, nº de medidas) + `unscored_tables`.
- `recommendations`: agregadas por id (`id`, `title`, `text`, `table_count`, `column_count`, conteo de tablas por nivel, nivel más alto), ordenadas.
- `schemas`: por esquema (`name`, tablas, conteos por nivel, no personales) con sus `cards`.
- `card`: `anchor`, esquema, tabla, riesgo (también en Inventario), conteos personales/ambiguas/sensibles/no personales, ids de recomendación de la tabla, columnas, hallazgos, fragmentos YAML de la tabla.
- `review_count`, `marked_count`, `not_personal_total`.
- **Decisión de implementación (2026-11-30):** no se retira nada de `ReportView` (Markdown usa `yaml_fragments`): los campos nuevos se **añaden** y la plantilla deja de usar `open` por tabla y la lista global de fragmentos. Markdown y CSV no cambian.

## 11. Encabezados y pruebas que cambian

Se conservan los textos de h2 que usan las pruebas: Resumen, Tablas por riesgo, Inventario, Revisar, Marcadas como no personales, Marcas obsoletas, Cómo se calcula, Límites. El encabezado de tabla sigue siendo el texto literal «esquema · tabla», pero pasa a **`h4.literal` dentro del `summary`** de la tarjeta (ya no `summary.literal` ni h3 en Tablas por riesgo).

- `tests/integration/test_marks_e2e.py` (`ReportRows`, líneas 39–57): capturar `h4` como encabezado de tabla (además o en lugar de `summary.literal`/h3). Tablas por riesgo deja de tener encabezados por tabla: sus filas traen celdas (esquema, tabla, …), así que la comprobación `cells[:2] != marked_table` sigue siendo significativa. Inventario: filas bajo su h4; la primera celda es la columna (con el tipo en un elemento aparte; la celda debe empezar por el nombre exacto o el tipo debe ir fuera del `td` capturado — Codex decide, la prueba exige `cells[:1] == (columna,)`). Revisar y Marcadas: sin cambio en celdas (h2 dentro de `summary`, ya funciona así para Marcadas).
- `tests/integration/test_report_injection.py`: sin cambios esperados (Marcadas conserva las cinco primeras celdas).
- `tests/unit/report/test_html.py`:
  - `test_structure`: lista de h1/h2 con «Recomendaciones» tras «Tablas por riesgo» y sin «Fragmentos YAML para rastro.yml».
  - `test_typical_inventory_and_risk`: ningún `t-N` abierto; abiertos `nivel-critical` y `nivel-high`; fragmentos contados por los `summary` «Fragmentos para rastro.yml (n)»; nombres de tabla en `h4`, no `h3`; el texto de la recomendación aparece una vez.
  - `test_scan_text_is_inert…`: `href`/`id` aceptan el conjunto fijo del §4; atributos `style` solo `flex:\d+` o `width:\d+%`.
  - `test_design_tokens_and_badges`: además de los nueve colores, comprobar los nuevos tokens; `@media (max-width: 640px)` en lugar de 480.
- Sin cambios: `test_reports_e2e.py` (`assert_safe`, privacidad, < 2 s).

## 12. Criterios de aceptación

1. `assert_safe` y la prueba de inyección pasan sin cambios; no hay `<script>` ni recurso externo.
2. Con `f3-con-marcas.json`: alto inicial a 1280 px ≤ 12.000 px; a 375 px `scrollWidth == 375` y ningún elemento más ancho que la ventana.
3. La primera pantalla a 1280 px muestra veredicto y las cuatro cifras sin desplazar.
4. El texto de cada recomendación aparece exactamente una vez en el HTML.
5. Toda insignia tiene texto no vacío; las cinco etiquetas de nivel están presentes.
6. Pares de token texto/fondo ≥ 4,5:1 (tabla del §6).
7. Vista de impresión: todas las tarjetas expandidas, sin índice, barras ni YAML.
8. Aparecen literalmente «bajo < 35 · medio 35–59 · alto 60–79 · crítico ≥ 80» y una fecha `\d{4}-\d{2}-\d{2} \d{2}:\d{2} UTC`.
9. Nombres hostiles de esquema/tabla/columna se muestran como texto inerte.
10. `rastro report -f html` sigue por debajo de 2 s en el dataset de integración.

## 13. Preguntas abiertas (respondidas por el propietario el 2026-11-30)

1. ¿Quitar las recomendaciones por columna del HTML y dejarlas por tabla + sección Recomendaciones? *Recomendación: sí; CSV y JSON siguen por columna.*
2. ¿Mover los fragmentos YAML a cada tarjeta (plegados, ocultos al imprimir) y eliminar el h2 «Fragmentos YAML para rastro.yml»? *Recomendación: sí.*
3. ¿Plegar los grupos por esquema cuando haya más de 40 tablas? *Recomendación: no; mantenerlos abiertos con tarjetas plegadas.*

## 14. Riesgos

- Un enlace `#t-N` a una tarjeta plegada depende de que el navegador abra el `details` ancestro (Chromium sí; otros pueden solo desplazar). Mitigación: la fila del ranking ya muestra lo esencial.
- `style` en línea para barras: permitido por `'unsafe-inline'`; los valores deben salir solo de números del view model.
- Impresión con todo expandido sigue siendo larga (≈ 466 columnas); aceptable para un documento de auditoría.
- `::details-content` tiene soporte desigual en impresión; hace falta regla de respaldo.
- Reescritura de pruebas unitarias y del analizador de integración: el encargo debe incluirla explícitamente.
