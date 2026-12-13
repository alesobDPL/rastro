# Ejemplos de datos personales en código

`vet/` y `shop/` forman el conjunto `dev` de evaluación. Son aplicaciones ficticias con llamadas a logs y servicios de terceros sembradas para medir las reglas. Los SDK aparecen como ejemplos de integración. La prueba lee los archivos y compila la sintaxis de Python sin importar ni ejecutar las aplicaciones.

- `vet/` usa Flask para una agenda veterinaria, fichas clínicas, facturación e inscripciones a un taller escolar de tenencia responsable.
- `shop/` usa TypeScript y Express para el alta de clientes, el pago del carro y la cuenta de usuario. El catálogo en TSX contiene eventos de analítica de navegador.

Los datos son inventados y los correos de ejemplo usan el dominio `example.com`. La prueba de `dev` omite el directorio `holdout/` cuando está presente.

## Etiquetas

Cada sumidero tiene una etiqueta al final de la línea donde empieza la llamada, incluso si los argumentos continúan en las líneas siguientes. Se usa `#` en Python y `//` en JavaScript y TypeScript. Hay una sola llamada a sumidero por línea. En TSX las llamadas etiquetadas están dentro de funciones, fuera de los atributos JSX.

| Etiqueta | Significado |
| --- | --- |
| `expect: pii_in_logs` | La llamada registra datos personales. |
| `expect: pii_to_third_party` | La llamada entrega datos personales a un servicio de terceros. |
| `expect: none` | Trampa sin exposición de datos personales, como una métrica, un nombre de producto o una llamada comentada. |
| `expect: out_of_scope` | La exposición requiere seguir un flujo de datos, por ejemplo al pasar un parámetro a otra función. |

Sólo las etiquetas positivas pueden terminar en ` sensitive`. Ese sufijo marca casos con datos de salud vinculados al responsable de una mascota o con datos de menores. La expresión regular de la etiqueta es

```text
(?:#|//)\s*expect:\s*(pii_in_logs|pii_to_third_party|none|out_of_scope)(\s+sensitive)?\s*$
```

Por ejemplo, una llamada multilínea empieza con `logger.info(  # expect: pii_in_logs` y una llamada de analítica puede terminar como `mixpanel.identify(user.email); // expect: pii_to_third_party`. Las etiquetas describen qué datos llegan realmente a la llamada. El literal `CANARIO-7f3a` aparece en mensajes, comentarios, interpolaciones y valores de objetos para comprobar la presencia de texto sembrado.
