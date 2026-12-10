# rastro

Copiloto local de cumplimiento de la Ley 21.719: inventaria los datos personales de una base de datos y un repositorio, los clasifica por sensibilidad y recomienda acciones, sin que los datos salgan del servidor.

## Estado actual · actualizado 2026-12-10

- **Fase:** F1, E8 y F2 (capa IA) terminadas y en `main` (F2: merge `5416ea6` y push, 2026-11-30; 624 pruebas OK con la BD, ruff limpio). F3 (reportes) en `main` (2026-12-01).
- **Funcionalidad activa:** F5 Escaneo de código con Semgrep, con el diseño **Aprobado** el 2026-12-06 ([spec](superpowers/specs/2026-12-06-escaneo-codigo-semgrep-design.md); decisiones D1–D9 por el propietario, D10–D15 por Claude); el plan ([2026-12-06-escaneo-codigo-semgrep.md](superpowers/plans/2026-12-06-escaneo-codigo-semgrep.md)) quedó **Aprobado** el 2026-12-06 con DN-1 (aislar el estado de Semgrep), DN-2 (leer `$K` si `$ARG` no trae la clave) y DN-3 (aceptar las exclusiones por defecto y documentarlas); rama `feat/escaneo-codigo` creada (spec y plan commiteados). Lote 0 (E45 spike de Semgrep, E46 contrato `CodeScan`, E47 archivos compartidos y golden) **lanzado y entregado** (2026-12-06; sin integrar); Semgrep 1.188.0 instalado en `.venv`. E46 y E47 **aceptados e integrados** (2026-12-07). La **Enmienda 1** (interpolar `$ARG` en `message`; spec §15 y plan T1, T5–T7, T11, T15) quedó **Aprobada** el 2026-12-07. El spike E45 está medido y anotado (§ Resultados del spike) y trae un hallazgo de diseño: **Semgrep CE no emite `extra.metavars`**, así que el diseño de §7.4 (leer el rango de `$ARG`) no funciona; resuelto con la Enmienda 1. La **ronda 1 de E45** fue entregada y auditada (2026-12-07; 14 de 16 pruebas pasan en Windows): validó la interpolación en `message` y aportó dos hallazgos que ya están en el plan y el spec (truncado del `message` en ≈ 2080 caracteres, tope `MESSAGE_CAP = 2048`; la falla por `TMP` largo no trae «socketpair», se detecta por longitud de `TMP`). La **ronda 2** quedó auditada (16 de 16 en Windows). **E45 aceptado e integrado** (2026-12-07, `1eaf9dd`; conjunto 1169 OK, 40 omitidas). Lote 1 (E48 reglas, E49 runner, E50 extractor) **aceptado e integrado** en `feat/escaneo-codigo` (2026-12-08, `0e28844`; conjunto 1300 OK, 41 omitidas; 17 pruebas con Semgrep real OK). Lote 2 (E51, E52, E53) **aceptado e integrado** (2026-12-08, `5f9b312`). La **Enmienda 2** (spec §16: todo código de Semgrep distinto de 0 es fallo; sumideros JS con `window.`, `globalThis.` y `?.`) quedó **Aprobada** el 2026-12-08 por Claude según la instrucción del propietario para F5; se implementa en T11 y M1. Antes, F4 Soporte MySQL está en `main` (merge local 2026-12-02; push de `main` a origin **Aprobado** el 2026-12-03). Spec: [2026-12-01-soporte-mysql-design.md](superpowers/specs/2026-12-01-soporte-mysql-design.md) (**Aprobado** 2026-12-01). Plan: [2026-12-01-soporte-mysql.md](superpowers/plans/2026-12-01-soporte-mysql.md) (**Aprobado** 2026-12-01). Rama `feat/mysql` creada (spec y plan commiteados). Lote 0 (E28 contrato v4, E29 fábrica y CLI) **aceptado e integrado en `feat/mysql`** (2026-12-01, `51fc6a1`): la corrección E30 (prueba del esquema v4 y CRLF) también está aceptada e integrada: el conjunto da 876 pruebas OK, 1 omitida, ruff limpio.
- **Lote en curso:** ninguno lanzado. **E58** (sumideros JavaScript con `window.`, `globalThis.` y `?.`; paso 0 de M1) y **E59** (T14: `rastro report` con código) están `listo` desde el 2026-12-10, sin archivos en común. El lote 3 de F5 (T11 comando, T12 evaluador, T13 reporte) quedó **cerrado** el 2026-12-10: encargos E54–E56 **entregados y auditados** el 2026-12-09 (el intento del 2026-12-08 se pausó por cuota sin ningún cambio). E55 y E56 **aceptados e integrados** en `feat/escaneo-codigo` (2026-12-09, `b75dccd`; conjunto 1370 OK, 41 omitidas). E54 **devuelto** por el propietario el 2026-12-09 y **aceptado e integrado** el 2026-12-10 tras su ronda 1 (`fa5f456`; E54-H1 y H2 corregidos). La prueba de reglas Semgrep, intermitente en Windows y anterior a E54, la corrigió **E57**, **aceptado e integrado** el 2026-12-10 (`af22fd2`); pruebas del conjunto: 1416 OK, 41 omitidas (39 con base de datos real, sin Docker; 1 de enlaces simbólicos y 1 del wheel), ruff limpio. El lote 2 (E51 clasificación, E52 ejemplo de desarrollo, E53 reserva) quedó **aceptado e integrado** en `feat/escaneo-codigo` (2026-12-08, `5f9b312`; conjunto 1357 OK, 41 omitidas, ruff limpio; 17 pruebas con Semgrep real OK). Corrección fuera de lote E41 (errores de conexión y de catálogo en MySQL) **aceptada** por el propietario el 2026-12-03 e integrada en la rama `feat/errores-mysql` (`8087c03f80`; pruebas del conjunto: 1085 OK con Postgres y MySQL, 1 omitida, ruff limpio); fusionada en `main` local con el sí del propietario (2026-12-03, avance rápido a `e0b58ba`; sobre `main`, 1085 OK, 1 omitida, ruff limpio); `main` publicada en origin (**Aprobado** y hecho el 2026-12-06, `4e39e18`). Antes, corrección fuera de lote E40 (enmascarado genérico, [spec F1 § 7.8.1](superpowers/specs/2026-11-26-escaneo-postgres-medible-design.md)) **aceptado e integrado** en la rama `feat/enmascarado-valores-cortos` (2026-12-02, `d95813c`; sin hallazgos; pruebas del conjunto: 1054 OK con Postgres y MySQL 8.4, 1 omitida, ruff limpio). Enmienda, lanzamiento, aceptación y merge a `main` **Aprobados** (2026-12-02); fusionada en `main`; push de `main` a origin **Aprobado** el 2026-12-03.
- **Último avance:** lote 3 de F5 cerrado y E58 y E59 preparados (2026-12-10). Antes, E43 aceptado, fusionado en `main` y publicado (2026-12-06). Antes, E42 en `main`. E41 aceptada y fusionada en `main` local (2026-12-03). Antes, corrección E40 (`feat/enmascarado-valores-cortos`) fusionada en `main` local con el sí del propietario (2026-12-02, avance rápido a `2fb22ef`; sobre `main`, 1054 pruebas OK con Postgres y MySQL 8.4, 1 omitida, ruff limpio). Antes, ese día, `feat/mysql` (`00645e7`). Las ramas se conservan y no se publican.
- **Bloqueos:** ninguno.
- **Siguiente paso:** el propietario autoriza lanzar **E58** y **E59** a Codex (en paralelo). Después de E58, Claude hace la medición M1, que va antes de T15 y T16. **E44** sigue `listo` sin lanzar: el propietario autoriza lanzarlo a Codex (rama base `feat/visibilidad-mysql`, creada desde `main`). **E44** (R3 de la revisión final de F4: aviso por stderr cuando una cuenta MySQL restringida da un inventario parcial) tiene el diseño **Aprobado** el 2026-12-06 y está `listo`, sin lanzar; el JSON, el código de salida y PostgreSQL no cambian, y la enmienda del spec F4 y del README quedó **Aprobada** y se aplicará al aceptarlo. Después, el propietario elige entre R4, R7 o las funcionalidades siguientes (F5…F7). **E43** quedó **aceptado** el 2026-12-06, integrado en `feat/etiquetas-yaml` y fusionado en `main` (`273cd03`) (0 rondas; punta `5758350`; 1140 pruebas OK con PostgreSQL y MySQL, 1 omitida, `ruff` limpio): una etiqueta YAML inválida en `rastro.yml` da `ConfigError`, mensaje «rastro.yml: el YAML no es válido.» y código 2, sin traceback; es la corrección R6 de la revisión final de F4, sin cambio de spec. `main` publicada en origin el 2026-12-06 con el sí del propietario. **E42** (los mismos errores de catálogo en PostgreSQL) quedó **aceptado**, integrado en `feat/errores-postgres` y fusionado en `main` local el 2026-12-06 (1127 pruebas OK con PostgreSQL y MySQL, `ruff` limpio); la enmienda del spec F1 § 7.3 y MySQL § 7.2 quedó **Aprobada** y aplicada. Con eso R2 de la revisión final de F4 queda resuelto en ambos motores. `main` quedó publicada el 2026-12-06. La enmienda del spec F4 § 7.2 y § 7.5 con los errores de E41 (R1 y R2 de la [revisión final de F4](privado/fases-y-pruebas/revision-final-mysql.md), R2 solo en MySQL) quedó **Aprobada** y aplicada el 2026-12-06. Las demás correcciones de ese informe siguen **Pendientes** (R8 y R9 hechas el 2026-12-03). Historial: D1 con el HTML original no se aceptó (ilegible); el rediseño ([spec](superpowers/specs/2026-11-30-reportes-rediseno-html-design.md)) quedó **Aprobado** el 2026-11-30 y E25 (lote 4) **aceptado e integrado** (2026-11-30). **D1 repetida con el HTML nuevo y aceptada por el propietario (2026-11-30)**; registro en `docs/privado/fases-y-pruebas/2026-11-30-f3-d1-demo.md`. Etapa de corrección decidida por el propietario (2026-11-30): C1 y C2 ya documentadas en el README, C4 cubierta, C6 resuelta, C3 y C5 resueltas con el encargo **E26**, aceptado e integrado en `feat/reportes` (2026-11-30; 794 pruebas OK con la BD, ruff limpio). Revisión final de la rama hecha por el subagente Opus (2026-11-30, **Propuesto**, [informe](privado/fases-y-pruebas/revision-final-reportes.md)): veredicto «sí, con correcciones»; 1 bloqueante (B1: marcas de tabla y de columna mezcladas ocultan columnas en HTML y Markdown) y 13 no bloqueantes. El propietario decidió («Sí, E27 completo», 2026-11-30): E27 corrige B1, N1–N4 y N6–N8, documenta N5 y deja N9–N13 para F4; **E27 aceptado e integrado en `feat/reportes`** (2026-11-30, 2 rondas; 824 pruebas OK con la BD, ruff limpio): B1, N1–N4 y N6–N8 corregidos, N5 documentado; N9–N13 quedan para F4. **F3 (reportes) fusionada en `main`** (2026-12-01, avance rápido; 824 pruebas OK con la BD sobre `main`, ruff limpio; rama `feat/reportes` borrada). **`main` publicada en origin** (2026-12-01, `0c72264`). **F4: spec Aprobado el 2026-12-01** con las seis decisiones recomendadas por Opus (contrato v4; `rastro[mysql]` opcional; MySQL ≥ 8.0, MariaDB fuera; N9–N13 como lote de mantenimiento aparte; equivalencia de §7.8). **F4: plan Aprobado el 2026-12-01** con las seis decisiones recomendadas (DP1…); `feat/mysql` creada. Lote 0 aceptado e integrado (2026-12-01). **Lote 1 (E31, E32, E33) aceptado e integrado en `feat/mysql`** (2026-12-01, `aa7be7a`; 985 pruebas OK con Postgres y MySQL 8.4, 1 omitida, ruff limpio). **Lote 2 (E34 integración MySQL, E35 equivalencia Postgres↔MySQL, E36 README) aceptado e integrado en `feat/mysql`** (2026-12-01, punta `92e28de01f`; 1000 pruebas OK con Postgres y MySQL 8.4, 1 omitida, ruff limpio). Hallazgo de la auditoría (**Propuesto**, spec § 10): MySQL oculta en `information_schema` las columnas y tablas sin privilegios, así que una cuenta restringida da un inventario parcial sin error; está documentado en el README. Lote M de mantenimiento (N9–N13: E37, E38, E39) lanzado el 2026-12-02, con las precisiones **Aprobadas** ese día (plan, DP7). **Lote M aceptado e integrado** el 2026-12-02; dos hallazgos bajos anteriores al lote quedan anotados en sus encargos. **D1 de F4 aceptada por el propietario** el 2026-12-02 (inventarios Postgres y MySQL equivalentes, reportes OK). **Revisión final de `feat/mysql` hecha** por el subagente Opus (2026-12-02, **Propuesto**, [informe](privado/fases-y-pruebas/revision-final-mysql.md)): sin hallazgos bloqueantes; quedan hallazgos abiertos, algunos anteriores a F4. **F4 fusionada en `main` local** (2026-12-02, **Aprobado** por el propietario; sin push). Quedaron pendientes del propietario las correcciones que propone el informe; el push se aprobó el 2026-12-03. Decidido antes (2026-11-30): la baja precisión de las reglas en dominios nuevos (sellado 0,50) queda como limitación conocida; una fase de mejora de reglas se verá más adelante. Detalle de M3 en `docs/privado/fases-y-pruebas/2026-11-30-m3-medicion-final.md`.
- **Última bitácora:** ninguna todavía.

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
| E44 aviso de inventario parcial en MySQL (R3 de F4) | Corrección | listo (diseño aprobado 2026-12-06) | Propietario: autorizar el lanzamiento a Codex |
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
| E58 sumideros JavaScript (paso 0 de M1) | F5 · M1 | listo (2026-12-10) | Propietario: autorizar el lanzamiento a Codex |
| E59 `rastro report` con código (T14) | F5 · lote 4 | listo (2026-12-10) | Propietario: autorizar el lanzamiento a Codex |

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

