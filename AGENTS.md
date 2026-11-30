# Instrucciones para agentes de IA

rastro se desarrolla con agentes de IA bajo dirección y aprobación humana. Las instrucciones de Claude Code están en [CLAUDE.md](CLAUDE.md); ambos archivos deben mantenerse coherentes.

## Roles

- **Propietario:** aprueba el diseño y el plan, acepta o devuelve cada entrega y autoriza merges a `main`, despliegues y cambios de infraestructura.
- **Claude Code:** arquitecto. Diseña, planifica, prepara los encargos, lanza a Codex, audita las entregas e integra los lotes aceptados en la rama de la funcionalidad. No escribe código de aplicación.
- **Codex:** implementa el encargo recibido con código y pruebas, depura y corrige los hallazgos. Decide detalles de implementación dentro de lo aprobado. Rinde cuentas a Claude Code.

## Dónde está la información

- Estado y mapa: [docs/00-inicio.md](docs/00-inicio.md).
- Diseños: [docs/superpowers/specs/](docs/superpowers/specs/README.md). Planes: [docs/superpowers/plans/](docs/superpowers/plans/README.md).
- Decisiones: [docs/decisiones/](docs/decisiones/README.md). Criterios: [docs/arquitectura/criterios-desarrollo.md](docs/arquitectura/criterios-desarrollo.md).

## Reglas para Codex

El encargo es la fuente de verdad: no añadir nada que no esté en él.

1. **Ya estás en tu worktree y tu rama.** No crees ramas ni worktrees, no hagas merge, rebase, push ni despliegues. Pueden estar trabajando otros Codex en paralelo en otras ramas. Única excepción: si el prompt dice que el script dejó un **merge autorizado en curso**, resuelve solo los marcadores de conflicto de los archivos indicados, sin ejecutar comandos git; el script registra el merge.
2. **Solo los archivos permitidos.** Si necesitas tocar otro, detente y explícalo en `dudas`.
3. **Lee solo las lecturas del encargo** y el código que necesites para el paso en curso.
4. **Test primero:** escribe el test, míralo fallar, implementa, míralo pasar.
5. **No hagas commit ni cambies el estado de git** (tu sandbox no puede escribir en `.git`): deja tus cambios en la carpeta. El script de Claude los registra en un commit de tu rama al terminar cada ejecución, también si se corta, así que nada se pierde.
6. **Ante un fallo, busca la causa antes de cambiar código.** Si al segundo intento no se resuelve, detente y repórtalo.
7. **Nada está terminado sin evidencia:** ejecuta todas las verificaciones exigidas antes de entregar.
8. **No edites `docs/`.** Si algo de la documentación parece incorrecto, indícalo en `dudas`.
9. Ante una ambigüedad que obligue a cambiar la arquitectura, una interfaz o el alcance: pregunta en `dudas`, no decidas.
10. **Interfaz:** usa solo los tokens y componentes definidos en el spec, y cubre con pruebas de capturas las pantallas y estados que pida el encargo. No decidas el diseño.
11. Identificadores de código en inglés; mensajes y entrega en español. `.env.example` lleva solo valores ficticios.

## Entrega

Tu último mensaje es solo el JSON de entrega (el esquema lo envía Claude): commit (vacío), rama, estado (`completo`, `parcial` o `bloqueado`), archivos cambiados, pasos completados, verificaciones (comando, `ok`/`fallo`/`no_ejecutado` y una línea de detalle), lo no verificado, las desviaciones y las dudas. **Sin logs ni salidas completas**: una línea por verificación.

## Comandos

Fijados por el plan de F1 (Aprobado 2026-11-27). Las pruebas de integración necesitan la BD de desarrollo levantada y `RASTRO_TEST_DB_URL` definida (valor en `.env.example`); sin ella se omiten (`skipped`), no fallan.

| Acción | Comando |
| --- | --- |
| Instalar (encargos y CI) | `pip install -e ".[dev]"` |
| Instalar con la capa IA (solo H2 y M3, Claude) | `pip install -e ".[dev,llm]"` |
| Desarrollo | `docker compose up -d db` |
| Pruebas (todas) | `pytest` |
| Pruebas (un archivo) | `pytest tests/ruta/test_x.py` |
| Pruebas visuales (capturas) | no aplica (CLI sin interfaz gráfica). El HTML de F3 se prueba con `html.parser`; su revisión visual la hace Claude a mano en el paso D1 |
| Escanear con marcas (F3) | `rastro scan URL --config RUTA/rastro.yml -o scan.json` |
| Escanear sin marcas (F3) | `rastro scan URL --no-config -o scan.json` |
| Reporte (F3) | `rastro report scan.json [-f html\|md\|csv] [-o ARCHIVO]` |
| Lint | `ruff check .` |
| Regenerar el JSON Schema (v3 desde F3) | `python -m rastro.models` |
| Auditar el payload sin red ni clave | `rastro scan URL --llm-dry-run payload.jsonl -o scan.json` |
| Tipos | no aplica |

<!-- integrar-lote.ps1 ejecuta el comando de "Pruebas (todas)", escrito entre comillas invertidas, si no recibe -Prueba. -->
