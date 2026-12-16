# rastro

Copiloto local de cumplimiento de la Ley 21.719: inventaria los datos personales de una base de datos y un repositorio, los clasifica por sensibilidad y recomienda acciones, sin que los datos salgan del servidor.

## Estado actual · actualizado 2026-12-16

- **Fase:** F1 a F5 terminadas, en `main` y publicadas en origin; la CI en Linux pasó ([ejecución](https://github.com/alesobDPL/rastro/actions/runs/49343396713): 1436 OK, 27 omitidas). F6 terminada, **fusionada en `main` y publicada en origin** (2026-12-15, merge `c90375a`, punta `0970b1d`); la CI en Linux pasó ([ejecución](https://github.com/alesobDPL/rastro/actions/runs/49640857092): 1778 OK, 29 omitidas; sin MySQL).
- **Funcionalidad activa:** F7 Publicación; [spec](superpowers/specs/2026-12-16-publicacion-design.md) y [plan](superpowers/plans/2026-12-16-publicacion.md) (15 tareas en 8 lotes) **Aprobados** el 2026-12-16; rama `feat/publicacion`. Anterior, ya en `main`: F6 Privacy CI (una GitHub Action que comenta en los PR cuando una migración `.sql` añade una columna con datos personales sin clasificar). [Spec](superpowers/specs/2026-12-14-privacy-ci-design.md) y [plan](superpowers/plans/2026-12-14-privacy-ci.md) **Aprobados** el 2026-12-14. Merge local y push de `main` **Aprobados** por el propietario el 2026-12-15 («Sí, merge local», «Sí, push»): sin conflictos; sobre `main` fusionado, 1878 OK y 49 omitidas (15 min 39 s), `ruff` limpio. La rama `feat/privacy-ci` y sus worktrees siguen sin borrar.
- **Lote en curso:** ninguno; **lote 3 de F7 cerrado** (ver Siguiente paso). **Lote 2 de F7 cerrado.** E84 (T5: job `package` de la CI y pruebas de humo), lanzado a Codex el 2026-12-16 con el sí del propietario («Sí, lanzar lote 2»). La auditoría de la ronda 0 (`23b7155`) halló un problema medio (en Windows, un fallo del humo perdía el mensaje de error); devuelto con su sí («Sí, devolver y lanzar») y corregido en la ronda 1 (`0c4c6d4`). **Aceptado por el propietario** el 2026-12-16 («Sí, aceptar e integrar») e integrado en `feat/publicacion` (punta `4d16960`): suite del conjunto 1935 OK / 48 omitidas (9 min). Sin verificar: el job `package` en GitHub, Linux, Python 3.13 y la instalación desde PyPI con el lock y el extra `[code]` (lo cubrió después la CI del push). Worktree retirado, rama conservada. **Push de `feat/publicacion` hecho** el 2026-12-16 con el sí del propietario («Sí, push», `4d16960`; `main` no se publicó). [CI](https://github.com/alesobDPL/rastro/actions/runs/49840892941): el job `package` **pasó en las cuatro combinaciones** (Ubuntu y Windows, Python 3.11 y 3.13; CA7) y el job `tests` **falló** (4 fallos, 1828 OK, 31 omitidas). **Lote 1 de F7 cerrado.** E81 (T2), E82 (T3) y E83 (T4), lanzados a Codex el 2026-12-16 con el sí del propietario («Sí, lanzar lote 1»), aceptados por el propietario el 2026-12-16 («Sí, aceptar e integrar») e integrados en `feat/publicacion` (punta `41691f2`): suite del conjunto 1922 OK / 48 omitidas y `ruff` limpio; sin Linux ni PostgreSQL/MySQL reales. Worktrees retirados, ramas conservadas. Sin push. Antes, preparación **Aprobada** el 2026-12-16 («Sí, instalar y preparar»): `uv` 0.13.16 en un entorno temporal fuera del repo, `requirements/build.lock` generado y commiteado en `feat/publicacion` (`ac73a19`) y `.venv` reinstalado como `rastro-cl`; sobre esa rama, suite completa 1886 OK y 48 omitidas (8 min, sin bases reales ni Linux), `ruff` limpio. **Lote 0 de F7 cerrado.** **E80** (metadatos, versión única y licencias; 1 ronda de corrección) **aceptado por el propietario e integrado** en `feat/publicacion` (2026-12-16, punta `8412104`): suite completa 1884 OK y 50 omitidas (8 min, sin bases reales ni Linux), pruebas del wheel con hatchling 1.33.0 aparte 9 OK, `ruff` limpio. Último lote de F6: lote 5 (correcciones de la revisión final), **Aprobado** 2026-12-15 junto con las decisiones D19–D22 y las precisiones de DP3, DP12 y `persist-credentials`. **E77** (sentencias que el lector SQL ignora sin aviso) y **E76** (señales de cobertura y comentario en el PR; 1 ronda de corrección) **aceptados por el propietario e integrados** en `feat/privacy-ci` (2026-12-15, punta `b7a6e9bcc7`; conjunto 1873 OK y 49 omitidas, `ruff` limpio). **E78** (README y CLI; 0 rondas, auditado sin hallazgos sobre `bd82226742`) **aceptado por el propietario e integrado** en `feat/privacy-ci` (2026-12-15, punta `e5babc4a24`): con eso el **lote 5 queda cerrado**. Suite completa sobre la rama: 1877 OK, 49 omitidas y 1 fallo en `tests/semgrep/test_scan_code_e2e.py::test_scan_code_long_windows_temp_path`, intermitente bajo carga (la suite tardó 21 min en vez de 11); repetida sola pasa y `tests/semgrep` completo da 48 OK. Ajeno a E78, que no toca código de Semgrep.
- **Último avance:** **demo de la action hecha** (2026-12-15) en el repo público de prueba [`alesobDPL/rastro-demo`](https://github.com/alesobDPL/rastro-demo), creado con el sí del propietario, con la action fijada en `e5babc4` y un runner Linux (`ubuntu-latest`): en el [PR 1](https://github.com/alesobDPL/rastro-demo/pull/1) (columnas `diagnostico_mascota`, sensible, y `email_dueno`, contacto) la primera ejecución falló por política (`fail-on: sensitive`, código 3), con dos anotaciones y un comentario del bot `github-actions[bot]` («Sin clasificar» más el fragmento de `rastro.yml`); tras clasificar las dos columnas en `rastro.yml` pasó y el **mismo comentario se actualizó en su sitio** («Sin pendientes», «Clasificadas en este PR»; un solo comentario). Cierra CA4 en Linux y CA5/DN2. No se miró el resumen del job (`GITHUB_STEP_SUMMARY`) ni se forzó un fallo de `GET /user`: solo consta que el comentario quedó a nombre de `github-actions[bot]` y se reencontró para actualizarlo. Antes: nota de [arquitectura de Privacy CI](arquitectura/privacy-ci.md) y bitácora de cierre escritas (CA7); `feat/privacy-ci` **publicada en origin** con el sí del propietario (2026-12-15, `e5babc4`, lote 5 incluido; `main` no se tocó). La [revisión final de F6](privado/fases-y-pruebas/revision-final-privacy-ci.md) ya se hizo y el propietario pidió no mergear todavía. La CI en Linux pasó también sobre `1eae061` (1713 OK, 29 omitidas; sin MySQL) y sobre `e5babc4`. Antes: E75 (README) **aceptado** e integrado (`2f9b072`). Antes, lote 3 completo e integrado el 2026-12-15: E73 (subcomando `check-migrations`) y E74 (action y prueba de punta a punta), **aceptados** por el propietario; punta `05ffe3d`, suite 1813 OK y 49 omitidas, `ruff` limpio, sin bases reales ni Linux. Antes, lote 2 (`fda3783`), lote 1 (`74c60b0`; con PostgreSQL y MySQL reales 1762 OK, 6 omitidas) y lote 0 (`c58cd15`). `actions/setup-python` v7.1.0 en lugar de v5: **Aprobado** 2026-12-14.
- **Bloqueos:** ninguno.
- **Siguiente paso:** que el propietario apruebe la enmienda E1 del [plan de F7](superpowers/plans/2026-12-16-publicacion.md) (**Propuesto** 2026-12-16) y después preparar los encargos del **lote 4 de F7** (T8b, T9, T10, T11). El [ajuste de licencias de Semgrep](superpowers/specs/2026-12-16-publicacion-licencias-terceros-design.md) (alternativa A, DL1–DL5) está **Aprobado** 2026-12-16 y sus datos (tarea S1) están commiteados en `feat/publicacion` (`2b37ffe`, sin push); antes de lanzar el lote 4 esa rama necesita estos documentos. **Lote 3 cerrado** el 2026-12-16: E86, E87 y E88 aceptados por el propietario («Sí, aceptar ambos»; «Sí, aceptar e integrar») e integrados en `feat/publicacion` (punta `219879e6e2`): conjunto 1973 OK y 48 omitidas en modo CI, en local; `ruff` limpio; **sin push**. Worktrees retirados, ramas conservadas. E88 necesitó una ronda de corrección (H1 Baja). Sin verificar: construir la imagen `linux/amd64` (T9) y ejecutar la action real. Antes se generaron y commitearon en `feat/publicacion` `requirements/action.in`, `image.lock` (86 entradas) y `action.lock` (26) (P1, `e4fbf37`, uv 0.13.16, sin construir ningún paquete; **sin push**). Las precisiones de E88 (`Dockerfile`) quedan **Propuestas**. **Textos de licencia versionados** el 2026-12-16 en `feat/publicacion` (`d105f61`, **sin push**): Claude los obtuvo de fuentes oficiales con el sí del propietario («Sí, obtenlos tú», «Sí, descarga»), incluido el `LICENSE` oficial de `opentelemetry-util-http`. Son 15 archivos en `docker/image/licenses/`, cada uno con su origen. El generador y su `--check` dan 0 sobre el contenido de las 83 ruedas `linux/amd64` del lock (sin instalarlas) y `tests/image` da 28 OK. Sin verificar: la imagen construida (T9), qué añade la imagen base, la versión exacta de libxcrypt (se tomó 4.5.2) y el aviso de copyright propio de keyutils (va solo el texto LGPL-2.1 de gnu.org). **Pendiente:** la rueda de Semgrep trae 26 bibliotecas nativas en `semgrep/bin/libs/` sin textos de licencia propios; los textos ya están en `feat/publicacion` (S1), pero el generador no las mira (solo `*.libs/`) hasta que se haga T8b. Hay que resolverlo antes de publicar la imagen. `feat/publicacion` se **subió a GitHub** el 2026-12-16 con su sí («Sí, push», `f5d3eff`; `main` no se publicó) y la [CI](https://github.com/alesobDPL/rastro/actions/runs/49850684381) **pasó**: job `tests` (1832 OK, 31 omitidas, en Linux) y `package` en las cuatro combinaciones. **E85**, que corrige las 4 pruebas `test_subcommand_help_keeps_its_own_options` de `tests/unit/test_cli_version.py`, se lanzó a Codex («Sí, preparar y lanzar»), se auditó sin hallazgos (`536b137`) y fue **aceptado por el propietario** el 2026-12-16 («Sí, aceptar e integrar»); integrado en `feat/publicacion` (punta `f5d3eff`): suite completa en modo CI (`GITHUB_ACTIONS=true`) 1935 OK y 48 omitidas (13 min) en local. Worktree retirado, rama conservada. Causa confirmada el 2026-12-16: Typer fuerza el color cuando existe `GITHUB_ACTIONS` y los códigos ANSI parten `--help` en la salida; en local, con esa variable fallan las mismas 4 y sin ella pasan las 7. El fallo es de la prueba, no del CLI (`tests/unit/test_cli.py` ya quita los ANSI). El plan de F7 quedó corregido el 2026-12-16 (`e6495f9`). **Aprobado** 2026-12-16 el [spec de F7](superpowers/specs/2026-12-16-publicacion-design.md): tres entregas (instalable, publicable, publicado), nombre `rastro-cl` con comando `rastro`, licencia `Apache-2.0` (con `CC-BY-4.0` para los datos de nombres), autoría `alesobDPL` sin correo, imagen en GHCR con Semgrep, `[mysql]` y `[llm]`, Trusted Publishing con ensayo en TestPyPI, primera versión `0.1.0` y demo en GIF. La action instala sus dependencias con hashes y después el checkout del SHA (opción S de P4). F7 incluye fijar esas dependencias (D22 / N6). Las cuentas de PyPI y TestPyPI las crea el propietario antes del ensayo. F6 está cerrada y publicada. El workflow de `rastro-demo` apunta al SHA `e5babc4`, que ahora también está en `main`.
- **Retoque del README:** hecho. **E79** (Codex, 0 rondas, auditado sin hallazgos) quitó la frase «la action todavía no está publicada» y puso `alesobDPL/rastro@<sha>` en el ejemplo; **aceptado por el propietario e integrado en `main` local** el 2026-12-15 (merge `98ce5e0`; `ruff` limpio); **`main` publicado en origin** (2026-12-15, `bc3e957`) con el sí del propietario. La CI sobre ese push no se ha mirado.
- **Pendiente del propietario:** R4 y R7 (la licencia quedó decidida y fijar por SHA las acciones de la CI pasa a F7); hallazgos menores sin encargo (F5: H2, H5, H7c; [revisión final de F4](privado/fases-y-pruebas/revision-final-mysql.md)).
- **Historial de F1 a F5:** en las [specs](superpowers/specs/README.md), los encargos, la bitácora y la versión anterior de este archivo (commit `bcd4541`).
- **Última bitácora:** [2026-12-15-1900-cierre-f6-privacy-ci](privado/bitacora/2026-12-15-1900-cierre-f6-privacy-ci.md).

| Encargo | Lote | Estado | Siguiente paso |
| --- | --- | --- | --- |
| E1 esqueleto y contrato | 0 | integrado | — |
| E2 detección | 1 | integrado | — |
| E3 dataset | 1 | integrado | — |
| E4 conector y enmascarador | 1 | integrado | — |
| E5 escáner y CLI | 2 | integrado | — |
| E6 evaluación | 2 | integrado | — |
| E7 ajuste de detección | 3 | integrado | — |
| E8 endurecer CLI (N1–N3) | Mant. 1 | integrado | merge a `main` con el sí del propietario |
| E9 contrato v2 y LLMClient (F2 T1) | 0 · F2 | integrado | — |
| E10 evaluación por capa (F2 T2) | 1 · F2 | integrado | — |
| E11 plurales N4 (F2 T3) | 1 · F2 | integrado | — |
| E12 enmascarador N7+N8 (F2 T4) | 1 · F2 | integrado | — |
| E13 candidatas, enmascarado, payload, prompt (F2 T5) | 2 · F2 | integrado | — |
| E14 precios, presupuesto, cliente OpenAI (F2 T6) | 2 · F2 | integrado | — |
| E15 conjunto sellado (F2 T7) | 2 · F2 | integrado | — |
| E16 escáner y CLI con capa IA (F2 T8) | 3 · F2 | integrado | — |
| E17 enmascarado de nombres adyacentes (H1) | 3 · F2 | integrado | — |
| E18 contrato v3, `rastro.yml` y esqueletos (F3 T1) | 0 · F3 | integrado | — |
| E19 marcas de `rastro.yml` en el escaneo (F3 T2) | 1 · F3 | integrado | — |
| E20 riesgo y recomendaciones (F3 T3) | 1 · F3 | integrado | — |
| E21 vista, Markdown, CSV y `rastro report` (F3 T4) | 1 · F3 | integrado | — |
| E22 reporte HTML (F3 T5) | 2 · F3 | integrado en feat/reportes (aceptado 2026-11-30) | — |
| E23 riesgo en el escaneo (F3 T6) | 2 · F3 | integrado en feat/reportes (aceptado 2026-11-30, 2 rondas) | — |
| E24 integración de reportes, marcas, empaquetado y README (F3 T7) | 3 · F3 | integrado en feat/reportes (aceptado 2026-11-30, 2 rondas; rueda verificada) | — |
| E25 rediseño del reporte HTML (F3 T8) | 4 · F3 | integrado en feat/reportes (aceptado 2026-11-30, 1 ronda; 786 pruebas OK con la BD; D1 repetida y aceptada) | — |
| E26 correcciones de F3: topes del contrato (C3) y encabezados de Markdown (C5) | 5 · F3 | integrado en feat/reportes (aceptado 2026-11-30, 2 rondas; 794 pruebas OK con la BD) | — |
| E27 correcciones de la revisión final: B1, N1–N4, N5 (README), N6–N8 | 6 · F3 | integrado en feat/reportes (aceptado 2026-11-30, 2 rondas; 824 pruebas OK con la BD) | — |
| E28 contrato v4 y lectores de versiones (F4 T1) | 0 · F4 | integrado en feat/mysql (aceptado 2026-12-01, 0 rondas; 1 prueba fallaba en Windows: la corrige E30) | — |
| E29 fábrica de conectores, muestreo común y CLI (F4 T2) | 0 · F4 | integrado en feat/mysql (aceptado 2026-12-01, 0 rondas) | — |
| E30 corrección de la prueba del esquema v4 (CRLF) | Corrección · F4 | integrado en feat/mysql (aceptado 2026-12-01, 1 ronda; conjunto 876 OK) | — |
| E31 conector `MySQLConnector` (F4 T3) | 1 · F4 | integrado en feat/mysql (aceptado 2026-12-01, 1 ronda) | — |
| E32 dataset en MySQL y Docker (F4 T4) | 1 · F4 | integrado en feat/mysql (aceptado 2026-12-01, 0 rondas; verificado con MySQL 8.4 real) | — |
| E33 comparador `eval.compare` (F4 T5) | 1 · F4 | integrado en feat/mysql (aceptado 2026-12-01, 0 rondas) | — |
| E34 integración MySQL de punta a punta (F4 T6) | 2 · F4 | integrado en feat/mysql (aceptado 2026-12-01, 1 ronda; 14 pruebas OK con MySQL 8.4) | — |
| E35 equivalencia Postgres ↔ MySQL (F4 T7) | 2 · F4 | integrado en feat/mysql (aceptado 2026-12-01, 0 rondas; escaneos equivalentes con ambas bases) | — |
| E36 README de MySQL (F4 T8) | 2 · F4 | integrado en feat/mysql (aceptado 2026-12-01, 1 ronda) | — |
| E37 marcas de `rastro.yml`: N9 y N10 (F4 M1) | M · F4 | integrado en feat/mysql (aceptado 2026-12-02, 0 rondas) | — |
| E38 controles bidi en el Markdown: N11 (F4 M2) | M · F4 | integrado en feat/mysql (aceptado 2026-12-02, 0 rondas) | — |
| E39 CSS y métricas del HTML: N12 y N13 (F4 M3) | M · F4 | integrado en feat/mysql (aceptado 2026-12-02, 0 rondas) | — |
| E40 enmascarado genérico (spec F1 § 7.8.1) | Corrección | integrado y en `main` (aceptado 2026-12-02, 0 rondas; 1054 OK sobre `main`) | — |
| E41 errores de conexión y de catálogo en MySQL (R1 y R2 de F4) | Corrección | integrado y en `main` local (aceptado 2026-12-03, 0 rondas; 1085 OK sobre `main`; enmienda del spec aplicada 2026-12-06; publicado en origin) | — |
| E42 errores de catálogo en PostgreSQL (R2 de F4) | Corrección | integrado y en `main` (aceptado 2026-12-06, 0 rondas; 1127 OK sobre `main`; enmienda del spec aplicada; publicado en origin) | — |
| E43 etiquetas YAML inválidas en `rastro.yml` (R6 de F4) | Corrección | integrado y en `main` (aceptado 2026-12-06, 0 rondas; 1140 OK, ruff limpio; publicado en origin) | — |
| E44 aviso de inventario parcial en MySQL (R3 de F4) | Corrección | aceptado, integrado y fusionado en `main` local (2026-12-12, `4f388cc`; 1184 OK, 1 omitida) | — (`main` publicada en origin 2026-12-13) |
| E45 spike de Semgrep (T1 de F5) | F5 · lote 0 | **aceptado e integrado** en `feat/escaneo-codigo` (2026-12-07, `1eaf9dd`; conjunto 1169 OK, 40 omitidas) | — |
| E46 contrato `CodeScan` v1 (T2 de F5) | F5 · lote 0 | **aceptado e integrado** en `feat/escaneo-codigo` (2026-12-07; conjunto 1153 OK, 40 omitidas) | — |
| E47 archivos compartidos y golden (T3 de F5) | F5 · lote 0 | **aceptado e integrado** en `feat/escaneo-codigo` (2026-12-07, punta `a6779c4156`) | — |
| E48 reglas Semgrep propias (T5 de F5) | F5 · lote 1 | **aceptado e integrado** en `feat/escaneo-codigo` (2026-12-08) | — |
| E49 runner de Semgrep (T6 de F5) | F5 · lote 1 | **aceptado e integrado** en `feat/escaneo-codigo` (2026-12-08) | — |
| E50 extractor de nombres (T7 de F5) | F5 · lote 1 | **aceptado e integrado** en `feat/escaneo-codigo` (2026-12-08, `0e28844`) | — |
| E51 clasificación e inventario (T8 de F5) | F5 · lote 2 | **aceptado e integrado** en `feat/escaneo-codigo` (2026-12-08, `5f9b312`) | — |
| E52 ejemplo de desarrollo (T9 de F5) | F5 · lote 2 | **aceptado e integrado** en `feat/escaneo-codigo` (2026-12-08, `5f9b312`) | — |
| E53 reserva de evaluación (T10 de F5) | F5 · lote 2 | **aceptado e integrado** en `feat/escaneo-codigo` (2026-12-08, `5f9b312`) | — |
| E54 comando `scan-code` (T11 de F5) | F5 · lote 3 | **aceptado e integrado** en `feat/escaneo-codigo` (2026-12-10, `fa5f456`) | — |
| E55 evaluador de código (T12 de F5) | F5 · lote 3 | **aceptado e integrado** en `feat/escaneo-codigo` (2026-12-09, `b75dccd`) | — |
| E56 reporte de código (T13 de F5) | F5 · lote 3 | **aceptado e integrado** en `feat/escaneo-codigo` (2026-12-09, `b75dccd`) | — |
| E57 prueba de reglas Semgrep estable | F5 · lote 3 | **aceptado e integrado** en `feat/escaneo-codigo` (2026-12-10, `af22fd2`) | — |
| E60 pruebas de punta a punta y privacidad (T15) | F5 · lote 4 | integrado (2026-12-11, `52fbeda`) | — |
| E61 README de F5 (T16) | F5 · lote 4 | **aceptado e integrado** (2026-12-12, `ccbe6ba`; 1 ronda; suite completa 1478 OK, 41 omitidas) | — |
| E62 archivos omitidos por tamaño (Enmienda 3) | F5 · lote 5 | integrado (2026-12-11, `f27951c`) | — |
| E63 correcciones de la revisión final de F5 (H1, H3, H4, H7a, H7b, H8) | F5 · lote 6 | aceptado e integrado (2026-12-12, `980406d`; 1491 OK, 41 omitidas) | Ninguno |
| E65 contrato `migration-check-v1` (T1 de F6) | F6 · lote 0 | **aceptado e integrado** en `feat/privacy-ci` (2026-12-14; su hallazgo H1 se resuelve en E69) | — |
| E66 `personal:` en `rastro.yml` (T2 de F6) | F6 · lote 0 | **aceptado e integrado** en `feat/privacy-ci` (2026-12-14) | — |
| E67 `action.yml` compuesta (T3 de F6) | F6 · lote 0 | **aceptado e integrado** en `feat/privacy-ci` (2026-12-14) | — |
| E68 lector SQL (T4 de F6) | F6 · lote 1 | **aceptado e integrado** en `feat/privacy-ci` (2026-12-14) | — |
| E69 recolector de migraciones (T5 de F6) | F6 · lote 1 | **aceptado e integrado** en `feat/privacy-ci` (2026-12-14) | — |
| E70 clasificación y política (T6 de F6) | F6 · lote 1 | **aceptado e integrado** en `feat/privacy-ci` (2026-12-14) | — |
| E71 Markdown y anotaciones (T7 de F6) | F6 · lote 2 | **aceptado e integrado** en `feat/privacy-ci` (2026-12-14, `fda3783`; 1 ronda) | — |
| E72 medición de `check-migrations` (T8 de F6) | F6 · lote 2 | **aceptado e integrado** en `feat/privacy-ci` (2026-12-14) | — |
| E73 subcomando `check-migrations` (T9 de F6) | F6 · lote 3 | **aceptado e integrado** en `feat/privacy-ci` (2026-12-15) | — |
| E74 action de GitHub y prueba de punta a punta (T10 de F6) | F6 · lote 3 | **aceptado e integrado** en `feat/privacy-ci` (2026-12-15) | — |
| E75 README «Privacy CI» (T11 de F6) | F6 · lote 4 | **aceptado e integrado** en `feat/privacy-ci` (2026-12-15) | — |
| E76 cobertura y comentario del PR (T12 de F6) | F6 · lote 5 | integrado en `feat/privacy-ci` (2026-12-15) | — |
| E77 silencios del lector SQL (T13 de F6) | F6 · lote 5 | integrado en `feat/privacy-ci` (2026-12-15) | — |
| E78 README y CLI (T14 de F6) | F6 · lote 5 | integrado y en `main` (2026-12-15, merge `c90375a`); publicado en origin; demo en Linux pasada | — |
| E79 README: la action ya está publicada | Mant. | integrado en `main` (2026-12-15, merge `98ce5e0`); publicado en origin | — |
| E80 metadatos, versión única y licencias (T1 de F7) | F7 · lote 0 | integrado en `feat/publicacion` (aceptado 2026-12-16, 1 ronda; conjunto 1884 OK) | — |
| E81 mensajes de instalación y `rastro --version` (T2 de F7) | F7 · lote 1 | integrado en `feat/publicacion` (aceptado 2026-12-16, 0 rondas; conjunto 1922 OK) | — |
| E82 README apto para PyPI (T3 de F7) | F7 · lote 1 | integrado en `feat/publicacion` (aceptado 2026-12-16, 0 rondas; conjunto 1922 OK) | — |
| E83 comprobador de sdist y wheel (T4 de F7) | F7 · lote 1 | integrado en `feat/publicacion` (aceptado 2026-12-16, 0 rondas; conjunto 1922 OK) | — |
| E84 job `package` de la CI y pruebas de humo (T5 de F7) | F7 · lote 2 | integrado en `feat/publicacion` (aceptado 2026-12-16, 1 ronda; conjunto 1935 OK) | — |
| E85 prueba de la ayuda sin códigos ANSI (corrige T2 de F7) | F7 · lote 1 | integrado en `feat/publicacion` (aceptado 2026-12-16, 0 rondas; conjunto 1935 OK) | — |
| E86 pruebas de `image.lock` y `action.lock` (T6 de F7) | F7 · lote 3 | integrado en `feat/publicacion` (2026-12-16) | — |
| E87 `action.yml` instala con hashes (T7 de F7) | F7 · lote 3 | integrado en `feat/publicacion` (2026-12-16) | — |
| E88 `Dockerfile`, avisos de terceros y verificación del wheel (T8 de F7) | F7 · lote 3 | integrado en `feat/publicacion` (2026-12-16) | — |

<!-- Fases: descubrimiento | diseño | plan | implementación | revisión | despliegue.
     Este bloque es el índice; el detalle de cada encargo vive en su Seguimiento (docs/privado/encargos/).
     Mantenerlo en unas 20 líneas. Repo público: si es público, sin datos sensibles aquí. -->

## Mapa de la documentación

| Carpeta | Contenido | ¿Va a GitHub? |
| --- | --- | --- |
| [hoja-de-ruta.md](hoja-de-ruta.md) | Funcionalidades en orden, con su estado: cuánto falta para terminar | Sí |
| [arquitectura/](arquitectura/README.md) | Visión general, convenciones y [criterios de desarrollo](arquitectura/criterios-desarrollo.md) | Sí |
| [decisiones/](decisiones/README.md) | Un ADR por decisión de arquitectura | Sí |
| [superpowers/specs/](superpowers/specs/README.md) | Diseños (brainstorming) | Sí |
| [superpowers/plans/](superpowers/plans/README.md) | Planes de implementación con lotes (writing-plans) | Sí |
| [privado/](privado/README.md) | Bitácora, encargos y sus ejecuciones, pruebas, infraestructura y producto | No: repo git propio |

## Estado de las decisiones

- **Pendiente:** no hay decisión; no usarla como requisito.
- **Propuesto:** alternativa presentada, sin aprobación.
- **Aprobado:** acuerdo explícito del propietario, con fecha y contexto.

