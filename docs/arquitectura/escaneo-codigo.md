# Arquitectura del escaneo de código (F5)

[Volver a arquitectura](README.md) · [Volver al inicio](../00-inicio.md)

Estado: describe lo construido en la rama `feat/escaneo-codigo`. Las decisiones vienen del [diseño](../superpowers/specs/2026-12-06-escaneo-codigo-semgrep-design.md) (aprobado el 2026-12-06) y de sus tres enmiendas (2026-12-07, 2026-12-08 y 2026-12-11). Si algo de aquí contradice al diseño, manda el diseño.

## Qué hace

`rastro scan-code RUTA` busca en el código de una aplicación los lugares donde un dato personal sale hacia un **log** (`pii_in_logs`) o hacia un **SDK de terceros** (`pii_to_third_party`: analítica, seguimiento de errores, publicidad). Produce un documento `CodeScan` v1 (`kind: "code"`) que `rastro report` convierte en HTML, Markdown o CSV, o que se agrega como sección «Código» al reporte de una base de datos (`--code`).

Complementa al escaneo de base: la base dice *dónde se guarda* el dato; el código dice *adónde se filtra*.

## Flujo

```
RUTA ──▶ runner (Semgrep, 2 corridas) ──▶ extract (nombres) ──▶ classify (F1) ──▶ build ──▶ CodeScan v1
          reglas propias, sin red          en memoria            detect_column       sin texto de código
                                                                 (+ inventario)
```

| Módulo (`src/rastro/code/`) | Responsabilidad |
| --- | --- |
| `runner.py` | Localiza Semgrep, arma argumentos y entorno saneados, lo ejecuta y lee su JSON. Es la única frontera con el binario de terceros. |
| `extract.py` | Saca **nombres** (identificadores, últimos atributos, claves) del texto del argumento del sumidero. No ejecuta nada. |
| `classify.py` | Decide si algún nombre es dato personal con `detect_column` de F1; aplica el inventario opcional y la regla de objetos completos. |
| `build.py` | Ensambla el `CodeScan`: resumen, hallazgos ordenados, recomendaciones usadas. |
| `models.py` | Modelos Pydantic (`extra="forbid"`) del contrato; su schema se exporta a `schemas/code-scan-v1.schema.json`. |
| `command.py` | El comando `scan-code`: opciones, códigos de salida y mensajes. |
| `rules/python.yml`, `rules/javascript.yml` | Reglas propias de Semgrep. Solo **localizan el sumidero** y ligan el argumento; no deciden qué es personal. |
| `recommendations.yml` | Catálogo fijo de recomendaciones técnicas (sin citas legales). |

El reporte vive aparte, en `src/rastro/report/` (`code_view.py`, `code_html.py`, `code_markdown.py`, `code_csv.py` y las plantillas `*_code_*.html.j2`). El reporte de base sin `--code` no cambia.

## Fronteras de confianza

Hay tres cosas de terceros o sensibles: el **binario Semgrep**, el **texto del código** del usuario y el **entorno** del usuario.

1. **Semgrep es un binario de terceros.** Se ejecuta con lista de argumentos (sin shell), con `cwd` en un directorio temporal propio y con tiempo máximo global (300 s para las dos corridas; 30 s por archivo). Se busca primero en el mismo entorno de Python y solo después en el `PATH`. Se exige una versión mínima y el extra fija `<2`. Semgrep **no ejecuta** el código analizado: lo parsea.
2. **Sin red ni telemetría, por tres vías a la vez:** argumentos (`--metrics=off`, `--disable-version-check`, reglas locales por ruta absoluta; nunca `auto` ni el registro), entorno saneado (`SEMGREP_SEND_METRICS=off`, `SEMGREP_ENABLE_VERSION_CHECK=0`; se eliminan `SEMGREP_APP_TOKEN`, `SEMGREP_RULES`, `SEMGREP_REPO_*` y cualquier otra `SEMGREP_*`; el archivo de ajustes y el log van a un temporal propio que se borra al terminar) y una prueba de integración con proxy a un puerto cerrado.
3. **El texto del código se trata como secreto.** No se imprime, no se guarda, no se registra, no va en excepciones ni en el `CodeScan`.

## Qué se lee y qué se descarta

Semgrep Community no entrega las posiciones del argumento (`$ARG`), pero sí interpola el argumento en `extra.message`. Por eso el diseño usa el mensaje como canal (enmienda 1):

| De la salida de Semgrep | Qué se hace |
| --- | --- |
| `check_id`, `path`, `start`/`end`, `extra.metadata` | Se usan. |
| `extra.message` (contiene el texto del argumento) | Se lee **solo en memoria** en el extractor, truncado a 2048 caracteres. Nunca sale de esa función. |
| `extra.lines`, `extra.fingerprint`, `extra.fix`, `extra.metavars` | Se descartan sin leerlos. |
| `errors[]` | Solo se usan la ruta y el **tipo** (`parse`, `timeout`, `other`) para contar. Su mensaje cita código y nunca se lee. |
| `paths.skipped` (modo `--verbose`) | Solo se cuentan los omitidos por `exceeded_size_limit` (enmienda 3). |
| stderr de Semgrep | Se captura y **no se lee ni se reenvía**. |

Reglas adicionales de contención:

- Un `path` que, resuelto, sale de la raíz o pasa por un enlace simbólico se descarta.
- rastro **no abre los archivos del usuario**: todo el texto que analiza viene del mensaje de Semgrep.
- Las excepciones del runner se lanzan con argumentos fijos y `from None`; el catch-all de `scan-code` imprime un texto fijo y los rastreos de Typer están desactivados.
- Cualquier código de salida de Semgrep distinto de 0 es fallo (exit 1): un JSON parcial daría un «sin hallazgos» falso (enmienda 2).

## Qué sale en el `CodeScan` v1

Ruta relativa (con `/`), líneas, id de regla, categoría, sumidero, lenguaje, categorías de dato (enumeración de F1), si es sensible, confianza, cómo se detectó (`name`, `inventory`, `whole_object`), hasta 5 `names` normalizados (`^[a-z0-9_]{1,64}$`) y los ids de recomendación. El resumen cuenta archivos escaneados, archivos con error de análisis (`parse`/`timeout`/`other`), omitidos por superar 1 MB (`files_skipped.too_large`), hallazgos por categoría, sensibles y `nosemgrep` ignorados. `source` lleva solo el nombre de la carpeta. **Nunca hay código, literales ni fragmentos.**

El documento es nuevo y separado: el JSON de base v4 y su schema no cambian. Los reportes escapan las rutas (Jinja2, Markdown y CSV contra inyección de fórmulas).

## Decisiones de diseño que condicionan el código

- **Reglas y clasificación separadas (D10).** Las reglas solo localizan; decidir si algo es personal es `detect_column` de F1 en Python, con sus tokens, plurales y contextos. Así hay un solo criterio de «personal» en todo rastro.
- **Reglas propias (D2).** Ninguna regla del registro de Semgrep (su licencia prohíbe redistribuirlas). Semgrep (LGPL-2.1-or-later) es un extra opcional: `pip install "rastro[code]"`. Sin el extra, `scan-code` sale con 2 y `scan`/`report` funcionan igual.
- **Lenguajes (D3):** Python y JavaScript/TypeScript. Sumideros: logs (`logging`, `print`, `console`, pino/winston…) y SDKs (Segment, Mixpanel, PostHog, Sentry, Amplitude, gtag, Meta Pixel, `dataLayer`). Sin sumideros genéricos de red: sin saber el destino serían ruido.
- **Inventario opcional (D8).** `--inventory scan.json` solo **amplía** el vocabulario con columnas `personal` de la base; nunca quita hallazgos. El documento registra su `sha256` y el número de nombres, no los nombres.
- **Códigos de salida (D7):** 0 escaneo completo (con o sin hallazgos), 1 fallo de Semgrep o de E/S, 2 uso inválido, extra ausente o versión vieja. Fallar por hallazgos se decide en F6.
- **Dos corridas (enmienda 1):** la normal respeta `nosemgrep`; la segunda lo ignora. La diferencia da `nosemgrep_ignored`. Las dos comparten el tiempo máximo.
- **Falsos positivos (D14):** `nosemgrep` nativo; `rastro.yml` no cambia en F5.
- **Evaluación (D13):** `eval/code_sample/` con etiquetas `expect:` en el propio código, separado en `dev` y `holdout`. El `holdout` no se usa para ajustar reglas; de él solo se informan cifras.

## Límites conocidos

Resumidos aquí; la lista completa está en el [diseño § 11](../superpowers/specs/2026-12-06-escaneo-codigo-semgrep-design.md) y en el README.

- Solo se analiza dentro de la misma expresión: `data = req.body; logger.info(data)` no se detecta.
- No hay envío genérico por red, ni SDKs fuera de la lista, ni wrappers propios de logging, ni destinos de logs configurados fuera del código.
- Los nombres opacos (`x`, `payload`) solo se detectan con `--inventory` o como objeto completo.
- Los archivos de más de 1 MB (1 000 000 bytes) no se analizan; se cuentan y se avisan.
- El reporte dice «posible fuga»: no prueba que el dato llegue al log en producción.
- La salida de Semgrep Community depende de un comportamiento no documentado (interpolación del mensaje). Una prueba permanente del spike falla si una versión nueva lo cambia; por eso el extra fija `<2`.
- En Windows, un `TMP` de más de 76 caracteres hace fallar a Semgrep; rastro lo detecta y da un mensaje fijo con la solución.
