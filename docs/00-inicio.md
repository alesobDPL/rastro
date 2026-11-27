# rastro

Copiloto local de cumplimiento de la Ley 21.719: inventaria los datos personales de una base de datos y un repositorio, los clasifica por sensibilidad y recomienda acciones, sin que los datos salgan del servidor.

## Estado actual · actualizado 2026-11-27

- **Fase:** F1 y E8 (endurecer CLI) terminadas y en `main` (push a origin, 2026-11-27); F2 en implementación: spec y plan **Aprobados** (2026-11-27), rama `feat/capa-ia`.
- **Funcionalidad activa:** F2 Capa IA con OpenAI (`feat/capa-ia`). Lote 0 (E9, T1) integrado; lote 1 (E10, E11, E12) lanzado y pausado por cuota de Codex.
- **Lote en curso:** lote 1 de F2 (E10, E11, E12), pausado por cuota sin commits. E1–E9 integrados; 295 pruebas, ruff OK en `feat/capa-ia`.
- **Último avance:** E9 (contrato v2, `LLMClient`/`FakeClient`, lectura v1/v2 en `evaluate.py`) aceptado por el propietario e integrado en `feat/capa-ia` (2026-11-27).
- **Bloqueos:** cuota de Codex agotada (vuelve a las 8:46 PM del 2026-11-27, según el aviso). No se rotan cuentas sin tu orden.
- **Siguiente paso:** relanzar E10, E11 y E12 con `enviar-encargo.ps1` cuando haya cuota (retoman desde su rama). Luego recoger, auditar y pedir la aceptación al propietario.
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
| E10 evaluación por capa (F2 T2) | 1 · F2 | pausado por cuota | relanzar |
| E11 plurales N4 (F2 T3) | 1 · F2 | pausado por cuota | relanzar |
| E12 enmascarador N7+N8 (F2 T4) | 1 · F2 | pausado por cuota | relanzar |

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
