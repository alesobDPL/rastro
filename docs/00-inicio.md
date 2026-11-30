# rastro

Copiloto local de cumplimiento de la Ley 21.719: inventaria los datos personales de una base de datos y un repositorio, los clasifica por sensibilidad y recomienda acciones, sin que los datos salgan del servidor.

## Estado actual · actualizado 2026-11-30

- **Fase:** F1, E8 y F2 (capa IA) terminadas y en `main` (F2: merge `5416ea6` y push, 2026-11-30; 624 pruebas OK con la BD, ruff limpio). F3 (reportes) en implementación: spec y plan **Aprobados** (2026-11-30).
- **Funcionalidad activa:** F3 Reportes HTML, Markdown y CSV con puntaje de riesgo y marcas en `rastro.yml`. Spec: [2026-11-30-reportes-design.md](superpowers/specs/2026-11-30-reportes-design.md). Plan: [2026-11-30-reportes.md](superpowers/plans/2026-11-30-reportes.md). Rama `feat/reportes`.
- **Lote en curso:** lote 0 integrado (E18 en `feat/reportes`, 667 pruebas OK, ruff limpio); lote 1 integrado completo: E19, E20 y E21 en `feat/reportes` (747 pruebas OK con la BD, ruff limpio); lote 2 (E22 HTML, E23 riesgo en el escaneo) con la ronda 1 entregada y auditada: E22 verde (761 pruebas con la BD, ruff limpio), E23 con 1 prueba aún roja por un falso positivo de la propia prueba de privacidad (hojas booleanas); lote 3 (T7) y la demo D1 siguen.
- **Último avance:** E18 aceptado por el propietario e integrado (2026-11-30); los hallazgos menores quedan para una etapa de corrección, en `docs/privado/fases-y-pruebas/f3-correcciones-pendientes.md`. Redactados los encargos E19, E20 y E21.
- **Bloqueos:** ninguno.
- **Siguiente paso:** esperar a Codex (E23 ronda 2, autorizada el 2026-11-30: omitir hojas bool/None en _payload_haystacks); auditar y presentar. E22 aceptado e integrado. Contexto de las rondas (E22: ajustar `test_command.py::test_unexpected_error`, que esperaba el fallo del esqueleto; E23: `test_scan_e2e.py::test_privacy_no_raw_values`, falso positivo `leve` ⊂ `level`). Los menores van a `f3-correcciones-pendientes.md` (C5, C6). Decidido antes (2026-11-30): la baja precisión de las reglas en dominios nuevos (sellado 0,50) queda como limitación conocida; una fase de mejora de reglas se verá más adelante. Detalle de M3 en `docs/privado/fases-y-pruebas/2026-11-30-m3-medicion-final.md`.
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
| E23 riesgo en el escaneo (F3 T6) | 2 · F3 | devuelto (ronda 2, en Codex) | Codex: omitir hojas bool/None en la prueba de privacidad; luego auditar |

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
