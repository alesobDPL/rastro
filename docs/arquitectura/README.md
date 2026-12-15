# Arquitectura

[Volver al inicio](../00-inicio.md)

Visión general del sistema: componentes, cómo se conectan, stack aprobado y convenciones (dónde va cada cosa). Se completa a partir del diseño aprobado y se mantiene al día cuando un ADR lo cambia.

Estado: **Pendiente** hasta aprobar el primer diseño.

Las reglas de alcance, calidad y proceso están en los [criterios de desarrollo](criterios-desarrollo.md).

## Componentes

- [Escaneo de código (F5)](escaneo-codigo.md): flujo, fronteras de confianza, qué se lee de Semgrep y qué se descarta.
- [Privacy CI (F6)](privacy-ci.md): `check-migrations` y la action de GitHub; fronteras de confianza, qué se lee del SQL, política y límites.
