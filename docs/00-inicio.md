# rastro

Copiloto local de cumplimiento de la Ley 21.719: inventaria los datos personales de una base de datos y un repositorio, los clasifica por sensibilidad y recomienda acciones, sin que los datos salgan del servidor.

## Estado actual · actualizado 2026-12-25

- **Fase:** F1 a F5 terminadas, en `main` y publicadas en origin; la CI en Linux pasó ([ejecución](https://github.com/alesobDPL/rastro/actions/runs/49343396713): 1436 OK, 27 omitidas). F6 terminada, **fusionada en `main` y publicada en origin** (2026-12-15, merge `c90375a`, punta `0970b1d`); la CI en Linux pasó ([ejecución](https://github.com/alesobDPL/rastro/actions/runs/49640857092): 1778 OK, 29 omitidas; sin MySQL).
- **Funcionalidad activa:** F7 Publicación; [spec](superpowers/specs/2026-12-16-publicacion-design.md) y [plan](superpowers/plans/2026-12-16-publicacion.md) (15 tareas en 8 lotes) **Aprobados** el 2026-12-16; rama `feat/publicacion`. Anterior, ya en `main`: F6 Privacy CI (una GitHub Action que comenta en los PR cuando una migración `.sql` añade una columna con datos personales sin clasificar). [Spec](superpowers/specs/2026-12-14-privacy-ci-design.md) y [plan](superpowers/plans/2026-12-14-privacy-ci.md) **Aprobados** el 2026-12-14. Merge local y push de `main` **Aprobados** por el propietario el 2026-12-15 («Sí, merge local», «Sí, push»): sin conflictos; sobre `main` fusionado, 1878 OK y 49 omitidas (15 min 39 s), `ruff` limpio. La rama `feat/privacy-ci` y sus worktrees siguen sin borrar.
- **Última versión publicada:** `0.1.1` (rama `feat/version-0-1-1`, desde `feat/publicacion`). [Plan](superpowers/plans/2026-12-24-version-0-1-1.md), enmiendas EN-1 y EN-2 y precisiones P-A a P-C **Aprobados** el 2026-12-24, ya aplicados en los specs de F2 y F6. Origen: revisión completa del proyecto (informe **Propuesto**, en `docs/privado/`). Lotes 1 a 3 (E99 a E104) **aceptados e integrados** en la rama (2026-12-25; conjunto 2292 pasadas, 48 omitidas, sin bases levantadas; `ruff` limpio; medición de migraciones sin cambios). Revisión final de la rama hecha (subagente Opus, informe **Propuesto** en `docs/privado/`): E105 y E106 corrigen sus tres hallazgos principales, **aceptados e integrados** (2026-12-25; conjunto 2401 pasadas, 48 omitidas). Comprobaciones previas al release **hechas** (2026-12-25): suite con PostgreSQL y MySQL 2442 pasadas, 7 omitidas (una corrida anterior, con la máquina cargada, tuvo 4 fallos de `scan-code` que no se reprodujeron; causa sin confirmar); payload de `--llm-dry-run` frente a `0.1.0`: las mismas 236 candidatas y 1 muestra más enmascarada; ejemplo de Docker con `--user` probado en un volumen Linux con la imagen `0.1.0` (el `Dockerfile` no cambia). `__version__` es `0.1.1` (E107 **aceptado e integrado**, 2026-12-25; conjunto 2401 pasadas, 48 omitidas). Rama subida a origin y CI **en verde** (2026-12-25, [ejecución](https://github.com/alesobDPL/rastro/actions/runs/51850582467): con PostgreSQL y MySQL, 2441 OK y 8 omitidas; paquete, imagen y *locks* correctos). **Fusionada en `main` y subida a origin** (2026-12-25, merge `a42953a`), sin ensayo. **`0.1.1` publicada** (2026-12-25, tag `v0.1.1` sobre `a42953a`, [release](https://github.com/alesobDPL/rastro/actions/runs/51853419265) en verde): PyPI con los mismos archivos que TestPyPI e imagen GHCR `0.1.1` y `latest`. Prueba posterior al release **en verde** ([ejecución](https://github.com/alesobDPL/rastro/actions/runs/51856335811): PyPI en Windows y Ubuntu con Python 3.11 y 3.13, e imagen GHCR). **GitHub Release `v0.1.1` publicado** (2026-12-25, [release](https://github.com/alesobDPL/rastro/releases/tag/v0.1.1)), con los 5 SRPM verificados por SHA-256. `release.yml` no crea el GitHub Release: se publica a mano y debe llevar esas fuentes mientras la imagen incluya las bibliotecas. `OPENAI_BASE_URL` deja de tener efecto en `0.1.1`, sin opción alternativa.
- **Lote en curso:** ninguno; F7 cerrada (lotes 0 a 8 integrados y publicados). Lotes 0 a 4 de F7 cerrados e integrados en `feat/publicacion`. Lote 5 (T12, `0.1.0rc1`): **E94 aceptado e integrado** en `feat/publicacion` (2026-12-21; suite del conjunto: 2045 pasadas, 48 omitidas, sin Postgres ni MySQL). Las tareas O1–O5 del propietario están hechas (2026-12-21): cuentas de PyPI y TestPyPI, *pending publishers*, entornos `testpypi` y `pypi`, ruleset de tags `v*`, y el nombre `rastro-cl` libre en ambos (404 el 2026-12-21, repetido tras integrar E94; se vuelve a repetir justo antes del tag, R1). El propietario aún debe confirmar en los ajustes de cada entorno que figura como revisor.
- **Último avance:** 2026-12-17: E89 a E93 **aceptados** por el propietario e integrados en `feat/publicacion` local; E91 con una ronda. Suite completa 2045 OK, 48 omitidas (sin bases levantadas); con PostgreSQL y MySQL, sobre el mismo código, 2086 OK y 7 omitidas; `ruff` limpio. `feat/publicacion` subida con autorización y la CI de `a4bab7a` **pasó** ([ejecución](https://github.com/alesobDPL/rastro/actions/runs/50101733186): en Linux, con PostgreSQL y MySQL, 2086 OK y 7 omitidas; paquete, imagen y *locks* correctos). El humo real contra TestPyPI, PyPI y GHCR sigue sin ejecutar.
- **Siguiente paso:** ninguno obligatorio; `0.1.1` está cerrada. Abiertos sin bloquear: aclarar en F2 § 7.5 que el reintento por JSON inválido es otra petición (hasta 6 por tabla), decidir si se amplía la lista de nombres de credencial y los hallazgos R4 a R9 de la revisión final (candidatos a `0.1.2`).
- **Bloqueos:** ninguno. En Windows, dos cuentas de Codex a la vez bloquean los usuarios del sandbox: no lanzar con otro Codex de distinta cuenta en el equipo.
- **Historial de `0.1.0`:** ensayo `0.1.0rc1` cerrado y en verde (2026-12-22): TestPyPI, imagen GHCR (tras reintentar `image` con el sí del propietario) y `smoke-rc`. O8 y O9 hechos: `rastro-demo` fija `alesobDPL/rastro@5deda56` y el check del PR 1 pasa; B2 y D22/N6 (CA17) cerrados. VHS 2.0.1 y ttyd 1.7.7 descargados con el sí del propietario, fuera del repo y con hash verificado. Encargo E95 (T13: guion VHS, datos de la demo y prueba) aceptado e integrado en `feat/publicacion` (2026-12-22; suite 2052 pasadas, 48 omitidas). GIF grabado y commiteado en `feat/publicacion` (`3bba0f1`). Lote 7 (E96 T14 README y E97 T15 `0.1.0`) aceptado e integrado en `feat/publicacion` (2026-12-22; suite 2056 pasadas, 48 omitidas). `__version__` ya es `0.1.0` en la rama. Reproducibilidad (CA16) **hecha** el 2026-12-22: la evaluación sin IA de `dev` y `holdout` coincide con la tabla del README. Revisión final de la rama (subagente Opus, 2026-12-22, informe **Propuesto**): publicar `0.1.0` tras corregir dos frases del README (B1 estado «en curso», B2 aviso de MySQL) y tres menores; el encargo **E98** (README, lote 8) está **integrado** en `feat/publicacion` (2026-12-22; conjunto 2056 pasadas, 48 omitidas). **F7 terminada: `0.1.0` publicada el 2026-12-22.** Con el sí del propietario se subió `main` y `feat/publicacion` (`65ce65f`; CI en verde), se creó el tag `v0.1.0` y el propietario aprobó los entornos `testpypi` y `pypi`. El workflow `Publicación` pasó entero: PyPI `rastro-cl 0.1.0` (instalado en un venv limpio: `rastro --version` da `rastro 0.1.0`) e imagen `ghcr.io/alesobdpl/rastro` con las etiquetas `0.1.0` y `latest` (mismo digest; `docker run --version` da `rastro 0.1.0`; 783 MB). GHCR y `rastro-demo` ya eran públicos. **GitHub Release `v0.1.0` publicada (2026-12-22, Q2 resuelta con la opción B):** [release](https://github.com/alesobDPL/rastro/releases/tag/v0.1.0), con notas y los 5 SRPM de AlmaLinux 9.9 adjuntos (gcc, glibc, elfutils, gmp, keyutils; 114 MB; tamaños verificados tras la subida). **Pendiente:** causa del primer `denied` de GHCR (no reapareció en `0.1.0`); observaciones N4 a N7 de la revisión final. Un cambio en el README o el paquete exige `0.1.1`: PyPI no permite reutilizar la versión.
- **F7, licencias:** el [ajuste de licencias de Semgrep](superpowers/specs/2026-12-16-publicacion-licencias-terceros-design.md) (alternativa A, DL1–DL5) está **Aprobado** 2026-12-16; sus datos (S1, `2b37ffe`) están en `feat/publicacion`, y el generador los usa desde E89, ya integrado. La CI del 2026-12-17 lo ejecutó, con `--check`, sobre las ruedas reales de Linux.
- **F7, sin verificar:** action real sin ejecutar; versión de libxcrypt (se tomó 4.5.2), aviso de copyright de keyutils y lo que añade la imagen base. Precisiones de E88: **Propuestas**. E93 hace que la CI instale el extra `mysql` y levante MySQL; **verificado** en el runner Linux el 2026-12-17.
- **F7, publicación:** `feat/publicacion` se subió entera a GitHub el 2026-12-17 con autorización del propietario; la CI de esa subida (`0cb8afe`) **pasó** ([ejecución](https://github.com/alesobDPL/rastro/actions/runs/49982787968): en Linux 1942 OK, 31 omitidas; paquete en Ubuntu y Windows; imagen `linux/amd64` construida por primera vez; *locks* sin cambios). No se publicó nada. Las cuentas de PyPI y TestPyPI, los tags, GHCR y la Release son del propietario. `rastro-demo` apunta a `e5babc4`.
- **Retoque del README:** hecho. **E79** (Codex, 0 rondas, auditado sin hallazgos) quitó la frase «la action todavía no está publicada» y puso `alesobDPL/rastro@<sha>` en el ejemplo; **aceptado por el propietario e integrado en `main` local** el 2026-12-15 (merge `98ce5e0`; `ruff` limpio); **`main` publicado en origin** (2026-12-15, `bc3e957`) con el sí del propietario. La CI sobre ese push no se ha mirado.
- **Pendiente del propietario:** R4 y R7 (la licencia quedó decidida y fijar por SHA las acciones de la CI pasa a F7); hallazgos menores sin encargo (F5: H2, H5, H7c; [revisión final de F4](privado/fases-y-pruebas/revision-final-mysql.md)).
- **Historial de F1 a F5:** en las [specs](superpowers/specs/README.md), los encargos, la bitácora y la versión anterior de este archivo (commit `bcd4541`).
- **Última bitácora:** [2026-12-22-2330-release-v0-1-0](privado/bitacora/2026-12-22-2330-release-v0-1-0.md).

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
| E89 generador por componentes (T8b de F7) | F7 · lote 4 | integrado en `feat/publicacion` (aceptado 2026-12-17, 0 rondas; conjunto 2018 OK) | — |
| E90 imagen y locks en la CI (T9 de F7) | F7 · lote 4 | integrado en `feat/publicacion` (aceptado 2026-12-17, 0 rondas; conjunto 1991 OK) | — |
| E91 `release.yml` (T10 de F7) | F7 · lote 4 | integrado en `feat/publicacion` (aceptado 2026-12-17, 1 ronda; conjunto 2045 OK) | — |
| E92 humo posterior a la publicación (T11 de F7) | F7 · lote 4 | integrado en `feat/publicacion` (aceptado 2026-12-17, 0 rondas; conjunto 1991 OK) | — |
| E93 la CI prueba MySQL (añadido fuera del plan) | F7 · lote 4 | integrado en `feat/publicacion` (aceptado 2026-12-17, 0 rondas; conjunto 2045 OK) | — |
| E94 versión `0.1.0rc1` (T12) | F7 · lote 5 | integrado; tag `v0.1.0rc1` subido (2026-12-21); ensayo en verde (TestPyPI, imagen GHCR y `smoke-rc`, 2026-12-22) | ninguno (O8 y O9 hechos 2026-12-22) |
| E95 guion VHS del GIF (T13) | F7 · lote 6 | integrado; GIF grabado (`3bba0f1`) | Ninguno |
| E96 README de `0.1.0`: métricas, demo y Docker (T14) | F7 · lote 7 | integrado | Ninguno |
| E97 versión final `0.1.0` (T15) | F7 · lote 7 | integrado | Ninguno |
| E99 enmascarado por subpalabra y tokens opacos (0.1.1) | 0.1.1 · lote 1 | integrado en `feat/version-0-1-1` (aceptado 2026-12-25; conjunto 2211 OK) | — |
| E100 credenciales fuera de las candidatas de la IA (0.1.1) | 0.1.1 · lote 1 | integrado en `feat/version-0-1-1` (aceptado 2026-12-25; conjunto 2211 OK) | — |
| E103 cliente OpenAI: reintentos y URL oficial (0.1.1) | 0.1.1 · lote 1 | integrado en `feat/version-0-1-1` (aceptado 2026-12-25; conjunto 2211 OK) | — |
| E102 presupuesto con resultado parcial y fallos visibles (0.1.1) | 0.1.1 · lote 2 | integrado en `feat/version-0-1-1` (aceptado 2026-12-25; conjunto 2292 OK) | — |
| E104 SQL no leído registrado como `unparsed` (0.1.1) | 0.1.1 · lote 2 | integrado en `feat/version-0-1-1` (aceptado 2026-12-25; conjunto 2292 OK) | — |
| E101 README de 0.1.1 | 0.1.1 · lote 3 | integrado en `feat/version-0-1-1` (aceptado 2026-12-25; conjunto 2292 OK) | — |
| E105 enmascarado: escapes de JSON y propagación (0.1.1) | 0.1.1 · lote 4 | integrado en `feat/version-0-1-1` (aceptado 2026-12-25; conjunto 2401 OK) | — |
| E106 credenciales escritas todo junto (0.1.1) | 0.1.1 · lote 4 | integrado en `feat/version-0-1-1` (aceptado 2026-12-25; conjunto 2401 OK) | — |
| E107 versión `0.1.1` | 0.1.1 · lote 5 | integrado en `feat/version-0-1-1` (aceptado 2026-12-25; conjunto 2401 OK) | — |

Desde el 2026-12-24 y hasta aviso del propietario, los encargos los implementa un subagente Sonnet 5.5 (Codex sin cuota); Claude audita igual que antes.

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

