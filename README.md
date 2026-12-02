# rastro

Copiloto local de cumplimiento de la Ley 21.719 (Chile). Inventaría los datos personales de una base de datos PostgreSQL o MySQL, los clasifica por sensibilidad y entrega un reporte, **sin que los datos salgan de tu máquina**: todo corre en local y los valores de las muestras nunca se guardan en el reporte.

> **F1 (escaneo), F2 (capa de IA opcional) y F3 (reportes y recomendaciones de acciones) ya están en `main`.** El soporte de MySQL (F4) está en `feat/mysql` y queda pendiente de fusionar a `main`. Rastro escanea el esquema y una muestra de cada columna con reglas por nombre y por patrón. Si lo pides, una segunda capa de IA (OpenAI) revisa las columnas dudosas. Usa `rastro report` para generar reportes y `rastro.yml` para marcar falsos positivos. Rastro no escanea repositorios de código. Ver [hoja de ruta](docs/hoja-de-ruta.md).

## Qué hace hoy

- Lista las tablas y columnas de los esquemas de PostgreSQL o las bases de MySQL que elijas.
- Lee una muestra pequeña de cada columna (las primeras 50 filas por defecto, con consultas de solo lectura).
- Clasifica cada columna como **personal**, **ambigua** o **no personal**, con su categoría (identificador, contacto, financiero, salud, etc.), una confianza y los detectores que la respaldan.
- Opcional (`--llm`): una capa de IA revisa las candidatas y solo puede **subir** el estado de una columna a personal, nunca bajarlo. Sin `--llm`, nada sale de tu máquina.
- Escribe un reporte JSON donde los valores quedan enmascarados (contrato v4, [esquema](schemas/scan-v4.schema.json)).
- Incluye un dataset sintético etiquetado y un evaluador para medir la calidad de la detección con precisión y exhaustividad.

## Instalación

Requiere Python 3.11 o superior y Docker (solo para la base de desarrollo).

```powershell
pip install -e ".[dev]"
docker compose up -d db
```

La base de desarrollo de PostgreSQL queda en `localhost:54329` con credenciales ficticias. Para MySQL, instala el extra opcional y activa el perfil de Docker descrito en [MySQL](#mysql). Rastro lee la URL de la variable de entorno `RASTRO_DB_URL` (no lee archivos `.env`; `.env.example` solo documenta el valor):

```powershell
$env:RASTRO_DB_URL = "postgresql://rastro:rastro_dev@localhost:54329/rastro"
```

## Uso

```powershell
# Escanear una base y guardar el reporte
rastro scan postgresql://usuario:clave@host:5432/base -o reporte.json

# Opciones útiles
rastro scan --schema ventas --schema clientes --exclude-table "ventas.log_*" --sample-size 100
```

La URL también puede venir de la variable `RASTRO_DB_URL`. El progreso sale por la salida de errores; el reporte JSON se escribe en el archivo de `-o` o, si se omite, en la salida estándar. `--exclude-table` acepta patrones tipo glob sobre `esquema.tabla`.

## MySQL

El soporte de MySQL se instala como extra opcional.

```powershell
pip install "rastro[mysql]"
```

Para desarrollo, levanta el perfil `mysql` desde la raíz del repositorio. La base `rastro` queda en `localhost:33069` con las credenciales ficticias de `.env.example`.

```powershell
docker compose --profile mysql up -d
$env:RASTRO_DB_URL = "mysql://rastro:rastro_dev@localhost:33069/rastro"
rastro scan --no-config -o mysql.json
```

Usa `RASTRO_DB_URL` para pasar la URL al escaneo. Si la pasas como argumento, la contraseña queda en el historial del shell y puede verse en la lista de procesos. Si omites `--schema`, Rastro escanea la base indicada en la URL. Puedes repetir `--schema` para elegir varias bases y usar `--exclude-table` con patrones de la forma `base.tabla`.

Rastro acepta `mysql://` y `mysql+pymysql://`. Si usas `mariadb://` u otro driver para MySQL o MariaDB, como `mysql+mysqldb://`, la CLI sale con código 2 y muestra este mensaje.

> Motor no soportado. Usa postgresql://, postgres://, mysql:// o mysql+pymysql://.

Para una base real, usa una cuenta con permiso `SELECT` únicamente sobre las bases que vas a escanear. Para una cuenta existente puedes usar `GRANT SELECT ON base.* TO 'rastro_lector'@'localhost';`.

TLS es opcional para Rastro. Configúralo en la URL con `ssl_ca`, `ssl_cert` y `ssl_key` según lo que requiera el servidor. Rastro pasa esos parámetros al driver.

### Límites

- MySQL 8.0 o superior. El entorno de desarrollo usa 8.4 LTS. MariaDB, Percona, Aurora y otros derivados quedan fuera de alcance y sin probar.
- MySQL solo muestra en `information_schema` las tablas y columnas sobre las que la cuenta tiene privilegios. Con una cuenta de solo lectura, las columnas sin `SELECT` y las tablas sin privilegios quedan fuera del inventario. Rastro no avisa de estas omisiones ni cuenta esas tablas como fallidas. La cuenta necesita `SELECT` en todas las tablas y columnas que quieras inventariar. Si restringes esos permisos, el inventario será parcial.
- `TABLE_ROWS` da una estimación de filas. La equivalencia prescinde de ese valor.
- `lower_case_table_names` depende del sistema del servidor y afecta el uso de mayúsculas y minúsculas en los nombres de bases y tablas. El dataset usa nombres en minúsculas.
- El muestreo toma las primeras filas sin `ORDER BY`. Con muestras parciales pueden cambiar las muestras enmascaradas y, en columnas límite, el veredicto.
- El `data_type` que recibe la capa de IA puede variar entre motores, por ejemplo `varchar(255)` en MySQL y `text` en PostgreSQL. Eso puede cambiar el veredicto de la IA, que queda fuera de la comparación de equivalencia.
- El muestreo aleatorio, las vistas, las rutinas, los disparadores y el tratamiento específico de columnas generadas quedan fuera del alcance.

### Equivalencia con PostgreSQL

Escanea el mismo dataset en PostgreSQL y MySQL con `--no-config`, sin activar la IA y con un `--sample-size` suficiente para leer cada tabla completa. Guarda los escaneos como `A.json` y `B.json` y compáralos desde la raíz del repositorio.

```powershell
python -m eval.compare A.json B.json
```

El comparador revisa los veredictos por columna y compara la precisión y la exhaustividad por partición con `eval/dataset/labels.csv`. Usa `--labels RUTA` para elegir otro CSV o `--no-labels` para omitir las métricas por partición.

- `0` significa que los escaneos son equivalentes en los campos comparados.
- `1` significa que el comparador encontró diferencias.
- `2` indica argumentos inválidos o un error al leer o validar los archivos de escaneo o de etiquetas.

## Capa de IA (opcional)

Está apagada por defecto. Para usarla hace falta el extra `llm` y una clave de OpenAI en la variable de entorno `OPENAI_API_KEY` (Rastro no lee archivos `.env`):

```powershell
pip install -e ".[llm]"
rastro scan --llm -o reporte.json                   # modelo gpt-6-luna, esfuerzo low, tope USD 0,15
rastro scan --llm --llm-effort none --llm-max-usd 0.05
rastro scan --llm-dry-run peticiones.jsonl          # guarda lo que se enviaría y estima el costo, sin red ni clave
```

**Qué sale hacia OpenAI.** Una petición por tabla con: el nombre del esquema y de la tabla, y de **todas** sus columnas con su tipo, su estado por reglas y sus categorías (contexto); y, solo para las columnas candidatas (las ambiguas, o las no personales sin ningún hallazgo de las reglas y que no son claves), la fracción de nulos, el largo promedio y unas pocas muestras de valores **ya enmascaradas**. Las columnas ya marcadas como personales nunca envían muestras. El enmascarado reemplaza nombres propios por `<NOMBRE>`, RUT por `<RUT>`, correos por `<EMAIL>`, teléfonos por `<TELEFONO>`, códigos por `<CODIGO>` y los dígitos por `#`, también en nombres adyacentes dentro de razones sociales y direcciones. Con `--llm-dry-run` puedes revisar el contenido exacto antes de enviar nada.

**Lo que puede salir igual.** El texto libre sin identificadores sigue legible, incluido contenido sensible como una descripción clínica («paciente felino con diabetes»). Un nombre infrecuente aislado, o seguido de minúsculas, puede escaparse del enmascarado: es un riesgo residual conocido y aceptado. Revisa con `--llm-dry-run` antes de usarlo con datos reales. Los datos enviados quedan sujetos a las condiciones de uso y de tratamiento de datos de OpenAI; consúltalas antes de usar la capa con una base real. Este documento no es asesoría legal.

**Costo.** Una llamada por tabla, con tope por escaneo (`--llm-max-usd`, 0,15 por defecto): al alcanzarlo, las columnas restantes quedan sin revisar por la IA (se registran como `skipped_budget` en el reporte). En la medición final, escanear los cinco esquemas del dataset (236 columnas candidatas, 66 llamadas, todas enviadas) costó entre USD 0,007 y 0,012 por escaneo (466 columnas en total, de las cuales el 51 % fue enviado al modelo), es decir, entre USD 0,0015 y 0,0026 por cada 100 columnas, con un escaneo de 2 a 5 minutos. Son precios de `gpt-6-luna` verificados el 2026-11-27 (USD 0,10 por millón de tokens de entrada, USD 0,50 de salida); cambian, revísalos en OpenAI.

## Reportes y rastro.yml

```powershell
rastro report scan.json
rastro report scan.json -f md -o reporte.md
rastro report scan.json -f csv -o reporte.csv
```

El formato por defecto es HTML. Usa `-f md` para Markdown y `-f csv` para CSV. Con
`-o ARCHIVO` se guarda el reporte en ese archivo. Si omites `-o`, se escribe
en la salida estándar.

El reporte es una vista del JSON v3 o v4 y se genera sin conectarse a la base.
Omite las muestras enmascaradas y la evidencia de los hallazgos. Del origen
solo muestra el motor y el nombre de la base, sin host, puerto ni usuario.
Si tienes un JSON de una versión anterior, vuelve a generarlo con `rastro scan`.

Cada escaneo incluye un puntaje de riesgo de 0 a 100 para las tablas y columnas
evaluadas. Los niveles son bajo (menos de 35), medio (35–59), alto (60–79) y
crítico (80–100). El reporte explica los puntajes por factor en el inventario
y muestra cómo se calcula el riesgo. Los pesos están en
[risk.yml](src/rastro/risk/risk.yml).

Los cortes de nivel del reporte (bajo < 35 · medio 35–59 · alto 60–79 · crítico ≥ 80)
corresponden a `risk_model_version` 1. El reporte los lleva escritos y no los lee del escaneo.

Usa [rastro.example.yml](rastro.example.yml) como punto de partida para marcar
falsos positivos. Cada marca se aplica a una columna o a toda una tabla si
omites `column`. Los nombres de esquema, tabla y columna deben coincidir
exactamente. Las marcas sin coincidencias se informan como obsoletas.

```powershell
rastro scan URL --config RUTA/rastro.yml -o scan.json
rastro scan URL --no-config -o scan.json
```

Si omites ambas opciones, Rastro lee `./rastro.yml` del directorio actual si
existe. El archivo admite hasta 1 MiB y rechaza alias YAML (`&` y `*`).
`marked_at` debe ser una fecha YAML sin comillas, como `2026-11-30`. Un texto
entre comillas se rechaza.

**Advertencia.** No escribas datos personales en `reason` ni en `marked_by`,
porque aparecen en el JSON y en los reportes. Las marcas no se envían a la IA
y las columnas marcadas quedan fuera de sus candidatas. El evaluador avisa
cuando un escaneo aplicó marcas, porque sus métricas ya incluyen decisiones
humanas. [eval/evaluate.py](eval/evaluate.py)

Herramienta técnica de apoyo; no es asesoría legal.

## Medir la calidad

El repositorio trae un dataset sintético con cinco esquemas, 466 columnas etiquetadas junto con su definición y datos generados con Faker (semilla fija 21719):

- `veterinaria` y `ecommerce` (**dev**, 280 columnas): sirven para ajustar las reglas y el prompt.
- `colegio` (**holdout**, 70 columnas): no se usa para ajustar nada; solo mide si las mejoras generalizan.
- `rrhh` y `municipio` (**sellado**, 116 columnas): dominios nuevos con trampas de precisión, creados después de congelar reglas y prompt y medidos una sola vez. El evaluador solo muestra cifras agregadas de `holdout` y `sellado`, nunca la lista de sus errores.

```powershell
New-Item -ItemType Directory -Force eval/results   # `-o` no crea la carpeta
python -m eval.dataset.load
rastro scan -o eval/results/scan.json                          # solo reglas
rastro scan --llm -o eval/results/scan-llm.json                # reglas + IA (cuesta unos centavos de dólar)
python eval/evaluate.py eval/results/scan-llm.json eval/dataset/labels.csv
```

Una columna cuenta como detectada solo si queda como *personal*; *ambigua* cuenta como no detectada.

### Resultados (2026-11-27)

| | dev antes | dev después | holdout antes | holdout después |
| --- | --- | --- | --- | --- |
| Precisión | 0,875 | **0,978** | 0,889 | **0,923** |
| Exhaustividad (recall) | 0,625 | **0,777** | 0,585 | **0,585** |
| F1 | 0,729 | **0,866** | 0,706 | **0,716** |
| Exhaustividad en datos sensibles | 0,259 | **0,407** | 0,321 | **0,321** |

«Antes» es la línea base con las reglas del primer lote; «después», con la ronda de ajuste hecha mirando solo `dev`.

**Cómo leerlos con honestidad.** La mejora en `dev` es real, pero en gran parte es específica de ese vocabulario: en `holdout`, que no se tocó, la exhaustividad y la exhaustividad en sensibles no cambiaron, y solo mejoró la precisión (un falso positivo menos). La cifra que mejor estima el desempeño sobre una base desconocida es la de `holdout`: **un 58 % de las columnas personales y un 32 % de las sensibles**. Con 70 columnas, además, cada columna mueve las cifras más de un punto. Son datos sintéticos; no equivalen a una base real.

### Resultados con la capa de IA (2026-11-30)

Medición final de F2: `gpt-6-luna`, prompt `f2-1` congelado, reglas sin cambios, los cinco esquemas en cada escaneo. Seis corridas (esfuerzo `none` y `low`, tres de cada uno); se muestra el promedio y, entre paréntesis, el rango.

| Partición | Configuración | Precisión | Exhaustividad | F1 | Exhaustividad en sensibles |
| --- | --- | --- | --- | --- | --- |
| dev (280) | solo reglas | 0,978 | 0,777 | 0,866 | 0,407 |
| dev | reglas + IA (`low`) | 0,948 | 0,929 (0,920–0,938) | 0,938 (0,932–0,942) | 0,778 (0,741–0,815) |
| holdout (70) | solo reglas | 0,923 | 0,585 | 0,716 | 0,321 |
| holdout | reglas + IA (`low`) | 0,941 | 0,780 (0,756–0,805) | 0,853 (0,838–0,868) | 0,536 (0,500–0,571) |
| sellado (116) | solo reglas | 0,500 | 0,327 | 0,395 | 0,000 |
| sellado | reglas + IA (`low`) | 0,689 | 0,843 (0,816–0,857) | 0,759 (0,748–0,764) | 0,509 (0,474–0,526) |

Con esfuerzo `none` el resultado es prácticamente el mismo (F1 en sellado 0,741, en dev y holdout 0,938 y 0,853) y cuesta algo menos; por eso `low` queda como valor por defecto sin ser una diferencia clara con solo tres corridas.

**Cómo leerlos con honestidad.**

- La cifra que mejor estima el desempeño sobre una base desconocida es la del **sellado**: la capa de IA lleva el F1 de 0,40 a 0,76 y la exhaustividad en sensibles de 0 a 0,51. Aun así, **solo la mitad de las columnas sensibles** se detecta, y de cada tres columnas marcadas como personales **una es un falso positivo** (precisión 0,69).
- Las reglas solas rinden mucho peor en dominios nuevos (sellado: precisión 0,50, exhaustividad 0,33) que en `dev` (0,98 y 0,78): se ajustaron a ese vocabulario. La mayor parte de los falsos positivos del sellado ya los daban las reglas, no la IA; no se ajustó nada tras ver esas cifras, para no invalidar la medición.
- Con 116 columnas en el sellado, cada columna mueve las cifras casi un punto. Son datos sintéticos y generados por el propio proyecto; no equivalen a una base real.
- En `dev` y `holdout` la IA sube la exhaustividad a costa de algo de precisión en `dev` (0,978 → 0,948).

## Límites conocidos de esta versión

Con reglas solas, Rastro no detecta bien dos tipos de columna. La capa de IA los mitiga, no los elimina:

- **Texto libre con datos personales dentro** (observaciones, notas de consulta, relatos, mensajes). El nombre de la columna no lo delata y el contenido es heterogéneo. Estas columnas se marcan **ambiguas** (revisar a mano); no se afirma que contengan datos personales.
- **Nombres de columna opacos o abreviados** (códigos internos, siglas, nombres sin relación con su contenido) cuando el contenido no calza con un patrón.
- Los datos **sensibles** (salud, etc.) dependen casi por completo del nombre de la columna; por eso su exhaustividad es la más baja.
- La muestra son las primeras filas, no una muestra aleatoria.
- **Solo tablas, no vistas:** las vistas no se escanean.
- **La precisión sintética es optimista:** algunos tokens de nombre son amplios (por ejemplo `monto` o `menor`) y pueden dar falsos positivos en bases reales, que el dataset sintético no ejercita.

- **La capa de IA solo sube estados:** no corrige falsos positivos de las reglas, y puede equivocarse por el contexto de la tabla (por ejemplo, marcar como salud un número de días de internación).
- **Enmascarado semántico, no garantía:** reduce lo que sale hacia OpenAI pero no lo elimina; ver «Capa de IA (opcional)».
- **Sensibles:** incluso con IA, aproximadamente la mitad de las columnas sensibles del conjunto sellado quedó sin detectar.

## Documentación

- [Estado y mapa del proyecto](docs/00-inicio.md)
- [Arquitectura](docs/arquitectura/README.md) · [decisiones (ADR)](docs/decisiones/README.md)
- [Diseño de F1](docs/superpowers/specs/2026-11-26-escaneo-postgres-medible-design.md) · [diseño de F2 (capa de IA)](docs/superpowers/specs/2026-11-27-capa-ia-design.md)

## Desarrollo

```powershell
pytest          # integración: base levantada y RASTRO_TEST_DB_URL (PostgreSQL) o RASTRO_TEST_MYSQL_URL (MySQL)
ruff check .
```

Rastro se desarrolla con agentes de IA bajo dirección y aprobación humana; las reglas están en [AGENTS.md](AGENTS.md).
