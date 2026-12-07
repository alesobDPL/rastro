# Reporte de pedidos

| Motor | Inicio | Versión de Rastro | Capas |
| --- | --- | --- | --- |
| postgresql | 2026-11-30T00:00:00+00:00 | 0.1 | nombre |

## Resumen

| Tablas | Columnas | Personales | Sensibles | Ambiguas | Marcadas |
| --- | --- | --- | --- | --- | --- |
| 99 | 98 | 97 | 96 | 95 | 94 |

| Nivel de riesgo | Columnas | Tablas |
| --- | --- | --- |
| crítico | 0 | 0 |
| alto | 0 | 0 |
| medio | 0 | 0 |
| bajo | 0 | 0 |

## Tablas por riesgo

## Inventario

Columnas no personales: 0.

### public · clientes

| Columna | Tipo | Estado | Sensible | Categorías | Confianza máxima | Detectores | Riesgo | Recomendaciones |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| rut\_cliente | text | personal | no | identificador | 0.9 | nombre |  |  |

| Columna | Categoría | Subcategoría | Confianza | Detector | Regla |
| --- | --- | --- | --- | --- | --- |
| rut\_cliente | identificador |  | 0.9 | nombre | name.rut |

### public · pedidos

| Columna | Tipo | Estado | Sensible | Categorías | Confianza máxima | Detectores | Riesgo | Recomendaciones |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| " a\|b \`x\` \!\[i\]\(u\) \[x\]\(http://e.com\) \<script\> \*negrita\* \# título: \\   {{ 7\*7 }} | text | personal | no | identificador | 0.9 | nombre |  |  |

| Columna | Categoría | Subcategoría | Confianza | Detector | Regla |
| --- | --- | --- | --- | --- | --- |
| " a\|b \`x\` \!\[i\]\(u\) \[x\]\(http://e.com\) \<script\> \*negrita\* \# título: \\   {{ 7\*7 }} | identificador |  | 0.9 | nombre | name.rut |

## Revisar

| Esquema | Tabla | Columna |
| --- | --- | --- |

## Marcadas como no personales

| Esquema | Tabla | Columna | Motivo | Marcada por | Fecha | Advertencia |
| --- | --- | --- | --- | --- | --- | --- |

## Cómo se calcula

| Factor | Puntos |
| --- | --- |

bajo \< 35 · medio 35–59 · alto 60–79 · crítico ≥ 80

## Límites

El reporte resume la detección automática sobre una muestra de las primeras filas.

La IA solo puede elevar la clasificación. Las cifras medidas se publican en el README.

Herramienta técnica de apoyo; no es asesoría legal

## Fragmentos YAML

```yaml
not_personal:
- schema: public
  table: clientes
  column: rut_cliente
  reason: ''
```

```yaml
not_personal:
- schema: public
  table: pedidos
  column: "\" a|b `x` ![i](u) [x](http://e.com) <script> *negrita* # título: \\ \n\
    \t{{ 7*7 }}"
  reason: ''
```
