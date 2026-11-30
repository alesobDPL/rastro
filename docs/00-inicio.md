# rastro

Copiloto local de cumplimiento de la Ley 21.719: inventaria los datos personales de una base de datos y un repositorio, los clasifica por sensibilidad y recomienda acciones, sin que los datos salgan del servidor.

## Estado actual · actualizado 2026-11-30

- **Fase:** F1 y E8 (endurecer CLI) terminadas y en `main` (push a origin, 2026-11-27); F2 en implementación: spec y plan **Aprobados** (2026-11-27), rama `feat/capa-ia`.
- **Funcionalidad activa:** F2 Capa IA con OpenAI (`feat/capa-ia`). Lotes 0 a 2 (E9 a E14) y lote 3 (E16, E17) integrados, más E15 (conjunto sellado); M3 (medición final) hecha.
- **Lote en curso:** cierre del lote 3 de F2. E16 (escáner y CLI con la capa IA) y E17 (enmascarado de nombres adyacentes, enmienda del spec §7.3 aprobada 2026-11-30) aceptados e integrados en `feat/capa-ia`; E15 (conjunto sellado) aceptado e integrado (2026-11-30, prompt congelado).
- **Último avance:** E16 y E17 auditados e integrados; suite completa con la BD 613 pruebas OK, 0 omitidas, ruff limpio; CA17 (privacidad del payload) en verde (2026-11-30).
- **Bloqueos:** ninguno.
- **Siguiente paso:** M3 hecho (2026-11-30): `gpt-6-luna` `none` ×3 y `low` ×3 sobre dev, holdout y sellado, prompt `f2-1` congelado. Con `low`, F1 reglas → reglas + IA: dev 0,866 → 0,938, holdout 0,716 → 0,853, **sellado 0,395 → 0,759** (precisión 0,69, sensibles 0,51); `none` equivale dentro del ruido. Costo USD 0,007–0,012 por escaneo de los cinco esquemas, ≤ 322 s; acumulado de F2 USD 0,059 de 1,50. README actualizado. Decidido (propietario, 2026-11-30): la baja precisión de las reglas en dominios nuevos (sellado 0,50) queda como limitación conocida; una fase de mejora de reglas se verá más adelante. Merge local de `feat/capa-ia` a `main` hecho (2026-11-30, `5416ea6`), 624 pruebas OK con la BD y ruff limpio; sin push. Pendiente: push de `main` (con el sí del propietario). Detalle en `docs/privado/fases-y-pruebas/2026-11-30-m3-medicion-final.md`.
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
