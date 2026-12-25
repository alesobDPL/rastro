# rastro

Copiloto local de cumplimiento de la Ley 21.719 (Chile). Inventaría los datos personales de una base de datos PostgreSQL o MySQL, los clasifica por sensibilidad y entrega un reporte. Todo corre en local, **sin que los datos salgan de tu máquina**, salvo que actives la [capa de IA](#capa-de-ia-opcional) (`--llm`), que envía a OpenAI los nombres de esquema, tablas y columnas, otros metadatos de las tablas y unas pocas muestras ya enmascaradas. Los valores de las muestras se guardan enmascarados en el JSON.

## Métricas medidas

| Medición | Fecha | Versión | Partición | Precisión | Exhaustividad | Exhaustividad en sensibles |
| --- | --- | --- | --- | --- | --- | --- |
| [Solo reglas (`rastro scan`)](#resultados-con-la-capa-de-ia-2026-11-30) | 2026-11-30 | 0.1.0 | `sealed` | 0,500 | 0,327 | 0,000 |
| [Reglas + capa de IA (`low`)](#resultados-con-la-capa-de-ia-2026-11-30) | 2026-11-30 | 0.1.0 | `sealed` | 0,689 | 0,843 | 0,509 |
| [Solo reglas (`rastro scan`)](#resultados-2026-11-27) | 2026-11-27 | 0.1.0 | `holdout` | 0,923 | 0,585 | 0,321 |
| [Escaneo de código (`scan-code`)](#resultados-del-escaneo-de-código-2026-12-10) | 2026-12-10 | 0.1.0 | `holdout` | 0,938 | 1,000 | 0,800 |
| [`check-migrations`](#medición-frente-a-rastro-scan) | 2026-12-14 | 0.1.0 | `holdout` | 0,9167 | 0,5366 | 0,3214 |

Para una base desconocida, la mejor estimación es la de `sealed` (sellado), con y sin IA: son dominios nuevos, creados después de congelar las reglas y el prompt. En ese conjunto, las reglas solas no detectaron ninguna columna sensible. `holdout` es un dato secundario para las reglas y sigue siendo la referencia para el escaneo de código y las migraciones, que no se midieron en `sealed` (ver [Medir la calidad](#medir-la-calidad)).

> Rastro escanea el esquema y una muestra de cada columna con reglas por nombre y por patrón. Si lo pides, una segunda capa de IA (OpenAI) revisa las columnas dudosas. Usa `rastro report` para generar reportes y `rastro.yml` para marcar falsos positivos. Con el extra `code`, `rastro scan-code` busca posibles fugas de datos personales en logs y SDK de analítica del código local (ver [Escaneo de código (extra `code`)](#escaneo-de-código-extra-code)). Ver [hoja de ruta](https://github.com/alesobDPL/rastro/blob/main/docs/hoja-de-ruta.md).

## Qué hace hoy

- Lista las tablas y columnas de los esquemas de PostgreSQL o las bases de MySQL que elijas.
- Lee una muestra pequeña de cada columna (las primeras 50 filas por defecto, con consultas de solo lectura).
- Clasifica cada columna como **personal**, **ambigua** o **no personal**, con su categoría (identificador, contacto, financiero, salud, etc.), una confianza y los detectores que la respaldan.
- Opcional (`--llm`): una capa de IA revisa las candidatas y solo puede **subir** el estado de una columna a personal, nunca bajarlo. Sin `--llm`, nada sale de tu máquina.
- Escribe un reporte JSON donde los valores quedan enmascarados (contrato v4, [esquema](https://github.com/alesobDPL/rastro/blob/main/schemas/scan-v4.schema.json)).
- Incluye un dataset sintético etiquetado y un evaluador para medir la calidad de la detección con precisión y exhaustividad.
- Con `rastro scan-code`, busca posibles fugas de datos personales en llamadas a logs y SDK de analítica en Python, JavaScript y TypeScript.
- Con [Privacy CI](#privacy-ci), revisa las migraciones SQL y señala las columnas personales que aún requieren clasificación.

## Instalación

```powershell
pip install rastro-cl
```

Requiere Python 3.11 o superior. Instala el extra que necesites para escanear código, usar MySQL o activar la capa de IA.

```powershell
pip install "rastro-cl[code]"
pip install "rastro-cl[mysql]"
pip install "rastro-cl[llm]"
```

Rastro lee la URL de la base de la variable de entorno `RASTRO_DB_URL`. Si guardas la URL en un archivo `.env`, cárgala en el entorno antes de ejecutar Rastro.

```powershell
$env:RASTRO_DB_URL = "postgresql://usuario:clave@host:5432/base"
```

## Docker

La imagen `ghcr.io/alesobdpl/rastro` incluye los extras `code`, `mysql` y `llm`.

```bash
docker run --rm -v "$PWD:/work" ghcr.io/alesobdpl/rastro:0.1.1 --help
docker run --rm -v "$PWD:/work" ghcr.io/alesobdpl/rastro:0.1.1 scan-code .
```

La imagen usa `WORKDIR /work` y `ENTRYPOINT ["rastro"]`. Corre con un usuario sin privilegios (uid 10001).

En Linux, `-o salida.json` falla si la carpeta montada no permite escribir al uid 10001. Para escribir con tu usuario, pasa `--user`:

```bash
docker run --rm --user "$(id -u):$(id -g)" -v "$PWD:/work" ghcr.io/alesobdpl/rastro:0.1.1 scan-code . -o salida.json
```

Para escanear una base que corre en el host, define `RASTRO_DB_URL` en tu shell y pásala con `-e`, sin escribir la clave en el comando. En la URL, el host es `host.docker.internal`. Primero ejecuta solo esta línea y pega la URL: `read -rs` no la muestra ni la guarda en el historial.

```bash
read -rs RASTRO_DB_URL && export RASTRO_DB_URL
```

Después, escanea:

```bash
docker run --rm --user "$(id -u):$(id -g)" -v "$PWD:/work" -e RASTRO_DB_URL --add-host=host.docker.internal:host-gateway ghcr.io/alesobdpl/rastro:0.1.1 scan -o reporte.json
```

En Linux, si la base solo escucha en `127.0.0.1`, el contenedor no la alcanza por `host.docker.internal`. La base tiene que escuchar también en la interfaz que usa Docker y permitir esa conexión en su configuración de acceso; no hace falta abrirla a todas las redes.

Usa la etiqueta de la versión exacta (`0.1.1`). La etiqueta `latest` solo existe para versiones finales. Si importa la reproducibilidad, fija la imagen por digest (`ghcr.io/alesobdpl/rastro@sha256:…`).

La imagen es pesada (cientos de MB) porque incluye Semgrep. Los avisos de licencia están dentro de la imagen, en `/usr/share/doc/rastro/` (`LICENSE`, `NOTICE`, `THIRD_PARTY_NOTICES.txt`). El archivo `THIRD_PARTY_NOTICES.txt` lista los componentes de terceros conocidos, pero algunos binarios, como `semgrep-core`, incluyen componentes enlazados estáticamente que no se pueden enumerar por completo, por lo que la lista es de mejor esfuerzo y no pretende ser exhaustiva.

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
pip install "rastro-cl[mysql]"
```

Para probar el escaneo con la base del repositorio, consulta [MySQL de desarrollo](#mysql-de-desarrollo).

Usa `RASTRO_DB_URL` para pasar la URL al escaneo. Si la pasas como argumento, la contraseña queda en el historial del shell y puede verse en la lista de procesos. Si omites `--schema`, Rastro escanea la base indicada en la URL. Puedes repetir `--schema` para elegir varias bases y usar `--exclude-table` con patrones de la forma `base.tabla`.

Rastro acepta `mysql://` y `mysql+pymysql://`. Si usas `mariadb://` u otro driver para MySQL o MariaDB, como `mysql+mysqldb://`, la CLI sale con código 2 y muestra este mensaje.

> Motor no soportado. Usa postgresql://, postgres://, mysql:// o mysql+pymysql://.

Para una base real, usa una cuenta con permiso `SELECT` únicamente sobre las bases que vas a escanear. Para una cuenta existente puedes usar `GRANT SELECT ON base.* TO 'rastro_lector'@'localhost';`.

TLS es opcional para Rastro. Configúralo en la URL con `ssl_ca`, `ssl_cert` y `ssl_key` según lo que requiera el servidor. Rastro pasa esos parámetros al driver.

### Límites

- MySQL 8.0 o superior. El entorno de desarrollo usa 8.4 LTS. MariaDB, Percona, Aurora y otros derivados quedan fuera de alcance y sin probar.
- MySQL solo muestra en `information_schema` las tablas y columnas sobre las que la cuenta tiene privilegios. Con una cuenta de solo lectura, las columnas sin `SELECT` y las tablas sin privilegios quedan fuera del inventario. Rastro escribe un aviso por stderr si no logra confirmar el permiso `SELECT` sobre todo el esquema, si detecta columnas ocultas o si encuentra una tabla que no puede leer. Las tablas y columnas ocultas no se cuentan como fallidas y el inventario puede quedar incompleto. La cuenta necesita `SELECT` en todas las tablas y columnas que quieras inventariar. Si restringes esos permisos, el inventario será parcial.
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
pip install "rastro-cl[llm]"
rastro scan --llm -o reporte.json                   # modelo gpt-6-luna, esfuerzo low, tope USD 0,15
rastro scan --llm --llm-effort none --llm-max-usd 0.05
rastro scan --llm-dry-run peticiones.jsonl          # guarda lo que se enviaría y estima el costo, sin red ni clave
```

**Qué sale hacia OpenAI.** Una petición por tabla (varias si tiene más de 25 candidatas) con: el nombre del esquema y de la tabla, y de **todas** sus columnas con su tipo, su estado por reglas y sus categorías (contexto); y, solo para las columnas candidatas (las ambiguas, o las no personales sin ningún hallazgo de las reglas y que no son claves), la fracción de nulos, el largo promedio y unas pocas muestras de valores **ya enmascaradas**. Las columnas ya marcadas como personales nunca envían muestras. Las columnas con nombre de credencial (contraseñas, tokens, claves de API, PIN) no se envían como candidatas y sus muestras no salen; su nombre sí, como contexto de la tabla. El enmascarado reemplaza nombres propios por `<NOMBRE>`, RUT por `<RUT>`, correos por `<EMAIL>`, teléfonos por `<TELEFONO>`, códigos por `<CODIGO>` y los dígitos por `#`, también en nombres adyacentes dentro de razones sociales y direcciones. Reconoce además los nombres frecuentes pegados por comas, puntos, guiones bajos o camelCase, o dentro de un JSON. Las peticiones van siempre a la URL oficial de OpenAI: `OPENAI_BASE_URL` no tiene efecto. Con `--llm-dry-run` puedes revisar el contenido exacto antes de enviar nada.

**Lo que puede salir igual.** El texto libre sin identificadores sigue legible, incluido contenido sensible como una descripción clínica («paciente felino con diabetes»). También pueden salir igual los nombres infrecuentes, los nombres pegados en minúsculas, los nombres de usuario abreviados (como `pperez`) y un secreto guardado en una columna cuyo nombre no lo delata: es un riesgo residual conocido y aceptado. Revisa con `--llm-dry-run` antes de usarlo con datos reales. Los datos enviados quedan sujetos a las condiciones de uso y de tratamiento de datos de OpenAI; consúltalas antes de usar la capa con una base real. Este documento no es asesoría legal.

**Costo.** Antes de cada llamada se comprueba que su cota de costo cabe en el tope del escaneo (`--llm-max-usd`, 0,15 por defecto). Si no cabe, la capa se detiene, las candidatas restantes quedan `skipped_budget` y el escaneo termina con código 0 y su JSON. Las llamadas de las tablas con columnas ambiguas se hacen primero. Tras 3 llamadas seguidas fallidas la capa se detiene. Si quedan candidatas sin revisar por el tope de costo o por fallos, Rastro lo avisa por stderr y lo registra en `summary.llm` (`failed_calls`, `skipped_budget`). El tope usa el consumo que informa el proveedor, así que una petición cortada por tiempo podría cobrarse sin aparecer. En la medición final, escanear los cinco esquemas del dataset (236 columnas candidatas, 66 llamadas, todas enviadas) costó entre USD 0,007 y 0,012 por escaneo (466 columnas en total, de las cuales el 51 % fue enviado al modelo), es decir, entre USD 0,0015 y 0,0026 por cada 100 columnas, con un escaneo de 2 a 5 minutos. Son precios de `gpt-6-luna` verificados el 2026-11-27 (USD 0,10 por millón de tokens de entrada, USD 0,50 de salida); cambian, revísalos en OpenAI.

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

**El JSON es un archivo sensible.** Las muestras enmascaradas conservan parte
de la forma del valor: iniciales, largo de las palabras y puntuación; en el RUT,
el primer dígito y el verificador; en teléfonos, tarjetas y patentes, algunos
dígitos o letras. Además, el JSON incluye el host, el puerto, la base y el
usuario de la conexión. Guárdalo como dato interno y, para compartir, usa el
reporte de `rastro report`.

Cada escaneo incluye un puntaje de riesgo de 0 a 100 para las tablas y columnas
evaluadas. Los niveles son bajo (menos de 35), medio (35–59), alto (60–79) y
crítico (80–100). El reporte explica los puntajes por factor en el inventario
y muestra cómo se calcula el riesgo. Los pesos están en
[risk.yml](https://github.com/alesobDPL/rastro/blob/main/src/rastro/risk/risk.yml).

Los cortes de nivel del reporte (bajo < 35 · medio 35–59 · alto 60–79 · crítico ≥ 80)
corresponden a `risk_model_version` 1. El reporte los lleva escritos y no los lee del escaneo.

Usa [rastro.example.yml](https://github.com/alesobDPL/rastro/blob/main/rastro.example.yml) como punto de partida para marcar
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
humanas. [eval/evaluate.py](https://github.com/alesobDPL/rastro/blob/main/eval/evaluate.py)

Herramienta técnica de apoyo; no es asesoría legal.

## Medir la calidad

La evaluación (`eval/`) solo se puede reproducir desde un clon del repositorio.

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

**Cómo leerlos con honestidad.** La mejora en `dev` es real, pero en gran parte es específica de ese vocabulario: en `holdout`, que no se tocó, la exhaustividad y la exhaustividad en sensibles no cambiaron, y solo mejoró la precisión (un falso positivo menos). En `holdout` se detectó **un 58 % de las columnas personales y un 32 % de las sensibles**, pero es un dato secundario. Para una base desconocida, la mejor estimación es el **sellado** (ver [Resultados con la capa de IA](#resultados-con-la-capa-de-ia-2026-11-30)): ahí las reglas solas no detectaron ninguna columna sensible. Con 70 columnas, además, cada columna mueve las cifras más de un punto. Son datos sintéticos; no equivalen a una base real.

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

### Resultados del escaneo de código (2026-12-10)

El ejemplo es sintético y propio del proyecto. `vet/` (Flask) y `shop/` (TypeScript/Express) forman `dev` y sirvieron para ajustar las reglas. `holdout/` no se usó para ajustar nada. Los casos marcados `out_of_scope` no cuentan.

```powershell
New-Item -ItemType Directory -Force eval/results
rastro scan-code eval/code_sample -o eval/results/code.json
python -m eval.evaluate_code eval/results/code.json eval/code_sample
```

En la medición M1 del 2026-12-10 en Windows con Semgrep CE 1.188.0 se escanearon 9 archivos, con 0 errores de análisis y 57 hallazgos (no medido en Linux).

| Partición | Categoría | Precisión | Exhaustividad | F1 | Exhaustividad en sensibles |
| --- | --- | --- | --- | --- | --- |
| dev | total | 0,951 | 1,000 | 0,975 | 0,889 |
| dev | `pii_in_logs` | 0,905 | 1,000 | 0,950 | 0,800 |
| dev | `pii_to_third_party` | 1,000 | 1,000 | 1,000 | 1,000 |
| holdout | total | 0,938 | 1,000 | 0,968 | 0,800 |
| holdout | `pii_in_logs` | 0,875 | 1,000 | 0,933 | 1,000 |
| holdout | `pii_to_third_party` | 1,000 | 1,000 | 1,000 | 0,667 |

En `dev` hubo 39 verdaderos positivos, 2 falsos positivos y 0 falsos negativos. En `holdout` hubo 15 verdaderos positivos, 1 falso positivo y 0 falsos negativos.

**Cómo leerlos con honestidad.** La exhaustividad de 1,000 se calcula solo sobre los casos sembrados dentro del alcance (ver [Qué no detecta](#qué-no-detecta)). `holdout` es pequeño. Con 15 casos esperados, cada caso mueve la exhaustividad unos 7 puntos porcentuales. Con 5 casos sensibles, cada uno mueve la exhaustividad en sensibles 20 puntos porcentuales. El ejemplo es sintético y lo hizo el propio proyecto. Sus cifras no equivalen a las de un repositorio real.

## Escaneo de código (extra `code`)

### Instalación y uso

Instala el extra `code`. Requiere Semgrep CE 1.188.0 o superior, menor que 2.

```powershell
pip install "rastro-cl[code]"
```

```powershell
rastro scan-code RUTA -o code.json
rastro scan-code RUTA --inventory scan.json -o code.json
rastro scan-code RUTA --exclude "vendor/**" -o code.json
rastro report code.json
rastro report scan.json --code code.json
```

`RUTA` es un directorio o archivo local. Rastro no clona repositorios. Si omites `-o`, el JSON sale por la salida estándar. El resumen sale por la salida de errores con la forma «Escaneados N archivos; M con errores de análisis; K hallazgos.» Para los archivos de más de 1 MB, ver [Qué no detecta](#qué-no-detecta).

`--inventory` recibe un JSON de `rastro scan`. Sus columnas personales sin marca amplían los nombres que reconoce el escaneo de código. El inventario solo amplía la detección y nunca quita hallazgos. `--exclude` se pasa a Semgrep y se puede repetir.

### Códigos de salida

- `0` indica que el escaneo se completó, con o sin hallazgos.
- `1` indica que Semgrep falló, superó el tiempo máximo o que no se pudo leer o escribir un archivo.
- `2` indica uso inválido, Semgrep ausente o una versión de Semgrep anterior a la mínima.

El comando muestra estos mensajes según el error.

- Para escanear código instala rastro-cl[code]: pip install "rastro-cl[code]".
- La versión de Semgrep instalada es anterior a la mínima (1.188.0); reinstala rastro-cl[code].
- Semgrep no pudo completar el análisis (código N).
- Semgrep superó el tiempo máximo de 300 s.
- Semgrep no pudo arrancar: la ruta de la carpeta temporal (TMP/TEMP) es demasiado larga. Define TMP y TEMP con una ruta corta (por ejemplo C:\Temp) y vuelve a intentarlo.

### Qué detecta

| Categoría | Python | JavaScript/TypeScript (incluidos JSX y TSX) |
| --- | --- | --- |
| `pii_in_logs` | `print(...)` y métodos `debug`, `info`, `warning`, `warn`, `error`, `exception`, `critical` y `log` de `logging` u otro objeto. | `console.log`, `console.info`, `console.warn`, `console.error`, `console.debug` y `console.trace`. En otros objetos, métodos `debug`, `info`, `warn`, `error`, `fatal` y `trace`. |
| `pii_to_third_party` | Segment (`analytics.track`, `analytics.identify`), Mixpanel (métodos `track` y `people_set` en cualquier objeto salvo `analytics` y `posthog`), PostHog (`posthog.capture`, `posthog.identify`) y Sentry (`sentry_sdk.set_user`, `sentry_sdk.set_context`, `sentry_sdk.set_extra`, `sentry_sdk.capture_message`). | Segment (`analytics.track`, `analytics.identify`, `analytics.page`), Mixpanel (`mixpanel.track`, `mixpanel.identify`, `mixpanel.people.set`), PostHog (`posthog.capture`, `posthog.identify`), Sentry (`Sentry.setUser`, `Sentry.setContext`, `Sentry.setExtra`, `Sentry.captureMessage`), Amplitude (`amplitude.track`, `amplitude.setUserId`), `gtag(...)`, `fbq(...)` y `dataLayer.push(...)`. |

En JavaScript y TypeScript, las reglas de `console` y de terceros incluyen los prefijos `window.` y `globalThis.` y el acceso opcional a propiedades con `?.`, como `window?.console.log(...)`, `globalThis?.gtag(...)` y `window.dataLayer?.push(...)`. El patrón de logging de otros objetos incluye `logger?.info(...)`.

Rastro clasifica los nombres que encuentra en los argumentos (variables, atributos y claves) con sus reglas de nombres o por coincidencia exacta con un nombre normalizado del inventario. También detecta objetos completos (`whole_object`), como `req.body`, `request.json`, `user` o `cliente`, cuando se pasan directamente a la llamada. El reporte indica «posible fuga» con una confianza.

### Qué no detecta

- Flujos entre expresiones, como `data = req.body; logger.info(data)`.
- Métodos: un dato seguido de una llamada, como `user.email.lower()` o `rut.strip()`.
- Objetos envueltos: un objeto completo dentro de otra expresión, como `JSON.stringify(user)`, `vars(user)`, `f"{user}"` o `{...user}`. Solo se reconoce cuando se pasa directamente.
- Envíos con `fetch` o `requests.post`, ni SDK que no estén en la tabla.
- Destinos de logs configurados fuera del código.
- Nombres opacos sin `--inventory` o que no figuran entre los nombres que aporta el inventario.
- Wrappers propios de logging, como `mi_log(...)`.
- Acceso por corchetes (`window['dataLayer']`), alias (`const dl = window.dataLayer`) y la aserción de no nulidad (`!`) de TypeScript.
- Nombres que pasan el tope de 2048 caracteres del argumento.
- Archivos de más de 1 MB (1.000.000 de bytes). `rastro scan-code` sí analiza los archivos de exactamente ese tamaño. Los omitidos quedan fuera del conteo de archivos escaneados y del de errores de análisis. Si hay alguno, Rastro muestra por la salida de errores, después del resumen, «Omitidos N archivos por superar 1 MB: no se analizaron.» En el JSON, el conteo aparece en `summary.files_skipped.too_large`, un entero mayor o igual a cero que siempre está presente. El reporte de código lo muestra en la fila «Omitidos por superar 1 MB».

En `dev`, un objeto completo pasado a un log, como `request.json`, se detecta como `whole_object` pero queda sin marcar como sensible porque no trae nombres de campos. `product.name` da falsos positivos.

### Ejecución de un binario de terceros

Rastro ejecuta Semgrep CE, un programa de terceros, sobre tu código. Semgrep analiza su sintaxis (lo parsea) sin ejecutar el código.

- El escaneo funciona sin conexión. Rastro invoca Semgrep sin shell y solo con las reglas locales empaquetadas. No usa la selección automática de reglas ni reglas del registro de Semgrep.
- La invocación lleva `--metrics=off` y `--disable-version-check`. El entorno del subproceso se limpia de todas las variables `SEMGREP_*` del usuario, incluido `SEMGREP_APP_TOKEN`, y se fija `SEMGREP_SEND_METRICS=off`.
- El stderr de Semgrep nunca se muestra. El JSON y los reportes incluyen rutas, líneas, nombres normalizados y categorías, sin código ni valores.
- El log de Semgrep va a un directorio temporal propio que se borra al terminar. Si se mata el proceso, el log puede quedar en la carpeta temporal.

El escaneo corre dos veces, una con `--disable-nosem` para contar los ignorados. Las dos pasadas tienen un tope total de 300 s.

### Licencias

Semgrep CE se distribuye bajo LGPL-2.1-or-later y pip lo instala como paquete aparte con el extra `code`. Las reglas de `src/rastro/code/rules/` son propias, escritas para rastro. Ninguna viene del registro de Semgrep, cuyas reglas tienen una licencia (Semgrep Rules License v1.0) que no permite redistribuirlas.

### Windows

Las reglas se prueban en la CI de Linux. Las cifras de calidad se midieron en Windows con Semgrep CE 1.188.0. Si una ruta larga de `TMP` o `TEMP` impide que Semgrep arranque, rastro muestra el mensaje de la carpeta temporal. Define `TMP` y `TEMP` con una ruta corta, por ejemplo `C:\Temp`. Si Semgrep no funciona en tu Windows, usa WSL o Docker con Linux.

### Ignorar hallazgos con `nosemgrep`

En la línea del hallazgo, agrega `# nosemgrep: rastro.python.logging` en Python o `// nosemgrep: <id>` en JavaScript y TypeScript. También se respeta `nosemgrep` sin id. El número de ignorados sale en `summary.nosemgrep_ignored`. `rastro.yml` no se aplica al escaneo de código.

### Exclusiones por defecto

- Fuera de un repositorio Git, Semgrep omite por defecto `tests/` y `node_modules/`.
- Dentro de un repositorio Git, analiza los archivos versionados y los no versionados, y omite los que ignora `.gitignore`.
- Para excluir otras rutas, usa `--exclude`.

## Privacy CI

Antes de integrar una migración `.sql`, puedes comprobar si agrega o renombra columnas que requieren una decisión en `rastro.yml`. Rastro aplica sus reglas solo a los nombres y tipos del esquema. No ejecuta el SQL, no se conecta a ninguna base de datos y no toma muestras de valores. Los literales de la migración quedan fuera de los informes y las anotaciones.

![`rastro check-migrations` revisa una migración SQL en la terminal y marca las columnas con datos personales pendientes](https://raw.githubusercontent.com/alesobDPL/rastro/main/.github/assets/check-migrations.gif)

El [pull request de ejemplo](https://github.com/alesobDPL/rastro-demo/pull/1) muestra la action comentando y marcando una migración real.

### Revisar una migración en local

```powershell
rastro check-migrations migraciones/crear_fichas.sql --fail-on sensitive -o revision.json --markdown revision.md
```

Pasa uno o varios archivos con rutas relativas al directorio actual. La CLI trabaja sin red y sin invocar Git. Por defecto escribe el JSON en la salida estándar y el resumen de conteos en la salida de errores.

| Opción | Uso |
| --- | --- |
| `--files-from LISTA` | Añade a los archivos posicionales las rutas de una lista separada por NUL, como la que produce `git diff --name-only -z`. |
| `--include GLOB` | Filtra ambas fuentes por ruta relativa sin distinguir mayúsculas y minúsculas. Se puede repetir. El patrón por defecto, `**/*.sql`, incluye la raíz. |
| `--dialect` | Admite `postgres` (por defecto) y `mysql`. |
| `--default-schema NOMBRE` | Asigna este esquema a las tablas sin esquema explícito. Por defecto, `public`. |
| `--config RUTA`, `--no-config` | Elige un archivo de configuración o desactiva su lectura. Las opciones son excluyentes. Si omites ambas, se usa el `rastro.yml` del directorio actual si existe. |
| `--base-config RUTA` | Compara las marcas con la configuración de la rama base para mostrar las clasificaciones añadidas en el PR. |
| `--fail-on` | Selecciona la política de la tabla siguiente. Por defecto, `none`. |
| `-o SALIDA.json` | Guarda el informe `migration-check-v1` en un archivo. |
| `--markdown SALIDA.md` | Escribe además un resumen en Markdown. |
| `--github-annotations` | Emite anotaciones de GitHub por la salida estándar. Requiere `-o` para que el JSON vaya a un archivo. |

**Política y códigos de salida.** Una columna queda pendiente si las reglas la consideran personal o ambigua y carece de una entrada aplicable en `rastro.yml`.

| `fail-on` | Resultado |
| --- | --- |
| `none` | `warn` si hay pendientes. |
| `sensitive` | `fail` si queda alguna columna personal sensible sin clasificar. Con otros pendientes, `warn`. |
| `personal` | `fail` si queda cualquier columna personal sin clasificar. Si solo quedan ambiguas, `warn`. |

Las tres políticas dan `pass` si no hay pendientes, incluso si el filtro deja la lista de archivos vacía. Una ambigua por sí sola nunca bloquea el check.

| Código | Significado |
| --- | --- |
| `0` | Revisión completada con `pass` o `warn`. |
| `1` | Error de E/S al escribir la salida. |
| `2` | Uso, ruta o configuración inválidos. También se devuelve si no se puede leer la lista de `--files-from`. |
| `3` | La política seleccionada dio `fail`. |

### Clasificar una columna en rastro.yml

Usa `personal:` para declarar una columna por su esquema, tabla y nombre exactos. Indica la categoría y el motivo. No escribas datos personales en `reason` ni en `marked_by`.

```yaml
version: 1
personal:
  - schema: public
    table: fichas
    column: diagnostico
    category: sensitive
    reason: "Registra información de salud"
```

Las categorías admitidas son `identifier`, `contact`, `location`, `financial`, `sensitive` y `minors`. Puedes añadir `marked_by` y `marked_at` (fecha YAML sin comillas). Para un falso positivo, usa `not_personal`. Una declaración `personal` prevalece sobre una marca `not_personal` de toda la tabla. Declarar la misma columna en ambas secciones es un error de configuración (código 2). Repetir una entrada en `personal:` genera un aviso. Hay un ejemplo de ambas secciones en [rastro.example.yml](https://github.com/alesobDPL/rastro/blob/main/rastro.example.yml).

### Usar la action en un pull request

En este ejemplo, sustituye `<sha>` por el SHA completo (40 caracteres) de un commit de `main` de `alesobDPL/rastro` y, para `actions/checkout`, por el SHA completo de la versión de `actions/checkout` que uses. Fija ambas actions por SHA para evitar que el workflow cambie de versión sin aviso al moverse una rama o una etiqueta. La action requiere un runner Linux porque ejecuta `bin/python` del entorno virtual que crea.

Al instalar Rastro, la action verifica los hashes de sus dependencias (`--require-hashes`) desde [requirements/action.lock](https://github.com/alesobDPL/rastro/blob/main/requirements/action.lock), con todas las dependencias transitivas fijadas.

El checkout necesita el historial para comparar las ramas. Usa `persist-credentials: false` porque la action comenta por HTTP con `github-token` y no usa las credenciales de Git del checkout. El permiso de escritura sobre pull requests permite actualizar el comentario.

```yaml
on: pull_request
permissions:
  contents: read
  pull-requests: write
jobs:
  privacy-ci:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@<sha>
        with: { fetch-depth: 0, persist-credentials: false }
      - uses: alesobDPL/rastro@<sha>
        with: { fail-on: sensitive }
```

| Input | Por defecto | Uso |
| --- | --- | --- |
| `fail-on` | `none` | Aplica la misma política que la CLI. |
| `dialect` | `postgres` | Dialecto del SQL (`postgres` o `mysql`). |
| `default-schema` | `public` | Esquema de las tablas sin prefijo. |
| `include` | `**/*.sql` | Patrones de rutas, uno por línea. |
| `config` | `rastro.yml` | Ruta relativa dentro del repositorio, sin `..`, guion inicial ni enlaces simbólicos. |
| `comment` | `true` | Con `false` se desactiva el comentario. |
| `github-token` | `${{ github.token }}` | Token para crear o actualizar el comentario. |

El output `outcome` indica el resultado de la política (`pass`, `warn` o `fail`). `unclassified` cuenta las columnas personales o ambiguas sin clasificar. `json-path` contiene la ruta al informe completo (`$RUNNER_TEMP/rastro-migration-check.json`).

La action selecciona las migraciones añadidas, modificadas o renombradas en el PR y compara la configuración con la de la rama base. El resumen del job muestra las columnas sin clasificar, las ambiguas por revisar y las **«Clasificadas en este PR»**. Incluye archivo y línea y propone entradas de `rastro.yml` para completar. Si falta la configuración base, se compara con una vacía. Si es inválida o supera 1 MiB, también se usa una base vacía y se emite un aviso.

El comentario y el resumen comparten la misma cabecera. Con `pass`, dice «Sin pendientes» si se analizaron todos los archivos y no quedaron sentencias sin reconocer. Si la cobertura fue parcial, muestra, por ejemplo, «Sin pendientes en lo analizado · 2 archivos omitidos · 1 sentencia no reconocida». Solo aparecen los conteos mayores que cero. Con `warn` o `fail`, esos mismos conteos siguen a «Advertencia» o «Falla por política `fail-on: …`».

«Cubiertas por marca de tabla» lista las columnas que rastro detecta como personales y que quedan cubiertas por una marca `not_personal` de toda la tabla, sin marca de columna propia. Revisa esas filas para comprobar que la marca de tabla siga siendo correcta. Las clasificaciones nuevas aparecen en «Clasificadas en este PR». Solo el Markdown distingue el origen de la marca. El JSON usa `marked_not_personal` en ambos casos.

En un PR del mismo repositorio, con el comentario habilitado, la action busca el comentario más antiguo de su autor con el marcador de Privacy CI entre un máximo de 10 páginas de 100 comentarios. Si lo encuentra, lo actualiza. Si no lo encuentra, basta una de las siguientes condiciones para que publique el primero.

- El resultado es `warn` o `fail`.
- Hay clasificaciones nuevas en el PR.
- Hay archivos omitidos o sentencias no reconocidas.
- Hay filas en «Cubiertas por marca de tabla».

Con el `GITHUB_TOKEN` de Actions, el autor esperado es `github-actions[bot]`. Si pasas un token propio en `github-token`, el comentario se publica con la identidad de ese token. Para localizar comentarios anteriores, la action consulta el login en `/user`. Si no lo obtiene, busca los de `github-actions[bot]`. Por eso, con un token de GitHub App puede quedar un comentario por ejecución.

Un error al comentar genera un aviso y conserva el resultado del check. **En PR desde forks no se publica comentario**. El resumen del job, las anotaciones, los tres outputs y el código de salida siguen disponibles.

Marca `privacy-ci` como **check obligatorio** en la protección de la rama y exige revisión de CODEOWNERS para `.github/` y `rastro.yml`. Quien abre el PR controla su workflow y su configuración, así que puede desactivar la comprobación o clasificar sus propias columnas. Revisa «Clasificadas en este PR» antes de aprobarlo.

### Límites de Privacy CI

- Un nombre opaco como `campo_7 TEXT` puede ocultar datos personales. El lector reconoce definiciones de columnas en `CREATE TABLE` y operaciones como `ADD COLUMN` o `RENAME COLUMN` en `ALTER TABLE`. Su cobertura de la sintaxis de cada versión es parcial. Las sentencias que se registran como no reconocidas se cuentan sin reproducir su texto.
- En `postgres`, el lector salta las líneas de metacomandos de psql, como `\set`, cuando `\` es el primer carácter no blanco de la línea y está fuera de cadenas, identificadores entre comillas y comentarios. En MySQL, `ADD PARTITION` añade una partición y se excluye del recuento de columnas.
- Una cadena, un identificador entre comillas, un comentario de bloque o un bloque de *dollar-quoting* sin cerrar cuentan como sentencia no reconocida. También cuentan como no reconocidas `CREATE OR REPLACE TABLE`, `CREATE FOREIGN TABLE` y `CREATE SCHEMA … CREATE TABLE`.
- Algunas sentencias se cuentan como no reconocidas sin analizar su contenido: en `postgres`, los bloques `DO`, `SELECT … INTO` y `CREATE TYPE … AS (…)`; en `mysql`, `PREPARE … FROM` y los comentarios ejecutables `/*! … */` (salvo los de `SET`). Lo mismo pasa con un `ALTER TABLE` cuya acción el lector no logra leer, como `ALTER TABLE t * ADD COLUMN`.
- Un `pass` con sentencias no reconocidas exige revisarlas a mano. En `postgres`, el cuerpo de funciones y procedimientos se ignora sin aviso.
- Con el checkout del ejemplo se lee el *merge commit* que GitHub prepara para el PR. Si se modifica una migración antigua, se revisa el archivo completo y pueden reaparecer pendientes de líneas anteriores. Cada aparición se informa por separado, sin reconstruir el esquema final.
- Rastro pasa a minúsculas los identificadores sin comillas en ambos dialectos. En MySQL, la distinción de mayúsculas en nombres de tabla depende del sistema. Escribe las marcas en minúsculas para esos identificadores.
- Se rechazan rutas absolutas y rutas que salen del directorio de trabajo. El análisis admite hasta 500 archivos y 1 MiB por archivo. El informe identifica los que exceden esos topes (`skipped_limit`, `skipped_too_large`), los enlaces simbólicos (`skipped_symlink`), los archivos que no son UTF-8 (`skipped_encoding`) y los ilegibles (`unreadable`). Una omisión por sí sola no cambia el código de salida.
- El Markdown se limita a 60 000 caracteres y recorta filas si hace falta. Se emiten hasta 10 anotaciones. Consulta el JSON para ver el detalle completo.

### Medición frente a rastro scan

```powershell
python -m eval.evaluate_migrations eval/dataset/labels.csv
```

El evaluador genera migraciones `CREATE TABLE` a partir de los esquemas sintéticos de `dev` y `holdout` y compara el resultado con las etiquetas. Solo el estado `personal` cuenta como detección. TP y TN son aciertos en columnas personales y no personales, respectivamente. FP y FN son falsos positivos y falsos negativos.

| Privacy CI | TP | FP | FN | TN | Ambiguas |
| --- | ---: | ---: | ---: | ---: | ---: |
| dev (280 columnas) | 77 | 2 | 35 | 166 | 3 |
| holdout (70 columnas) | 22 | 2 | 19 | 27 | 0 |

En `dev`, los dos falsos positivos fueron `patente_camion_flotante` y `patente_unidad_movil`. Entre las 35 columnas personales que quedaron fuera están `entrada_auxiliar` y `documento_x`. Las tres ambiguas tenían etiqueta no personal. El evaluador lista los errores individuales solo para `dev`.

| Conjunto | Herramienta (solo reglas) | Precisión | Exhaustividad (recall) | Recall en sensibles |
| --- | --- | ---: | ---: | ---: |
| dev | `check-migrations` | 0,9747 | 0,6875 | 0,4074 |
| dev | `scan` | 0,978 | 0,777 | 0,407 |
| holdout | `check-migrations` | 0,9167 | 0,5366 | 0,3214 |
| holdout | `scan` | 0,923 | 0,585 | 0,321 |

**Cómo leerlos con honestidad.** `check-migrations` solo ve nombres y tipos. `rastro scan` además examina una muestra de los valores y puede reconocer patrones que el nombre oculta. En `holdout`, Privacy CI acertó en 22 de las 24 columnas que señaló como personales, pero dejó sin detectar 19 de las 41 etiquetadas como personales. Ambos métodos reconocieron apenas un tercio de las sensibles. La medición usa solo 70 columnas sintéticas. Incluso con el check en verde, conviene revisar los archivos omitidos y las columnas cuyo nombre dice poco sobre su contenido.

## Límites conocidos de esta versión

Con reglas solas, Rastro no detecta bien dos tipos de columna. La capa de IA los mitiga, no los elimina:

- **Texto libre con datos personales dentro** (observaciones, notas de consulta, relatos, mensajes). El nombre de la columna no lo delata y el contenido es heterogéneo. Estas columnas se marcan **ambiguas** (revisar a mano); no se afirma que contengan datos personales.
- **Nombres de columna opacos o abreviados** (códigos internos, siglas, nombres sin relación con su contenido) cuando el contenido no calza con un patrón.
- Los datos **sensibles** (salud, etc.) dependen casi por completo del nombre de la columna; por eso su exhaustividad es la más baja.
- La muestra son las primeras filas, no una muestra aleatoria.
- **JSON:** una columna `json` o `jsonb` se muestrea, pero no se revisan sus claves ni sus valores internos. Si su nombre no la delata, las reglas la dejan **no personal** aunque contenga RUT o correos.
- **Columnas poco pobladas:** los patrones por valor necesitan al menos 5 valores no nulos dentro de la muestra; con menos, solo cuenta el nombre.
- **Solo tablas, no vistas:** las vistas no se escanean.
- **La precisión sintética es optimista:** algunos tokens de nombre son amplios (por ejemplo `monto` o `menor`) y pueden dar falsos positivos en bases reales, que el dataset sintético no ejercita.

- **La capa de IA solo sube estados:** no corrige falsos positivos de las reglas, y puede equivocarse por el contexto de la tabla (por ejemplo, marcar como salud un número de días de internación).
- **Enmascarado semántico, no garantía:** reduce lo que sale hacia OpenAI pero no lo elimina; ver «Capa de IA (opcional)».
- **Sensibles:** incluso con IA, aproximadamente la mitad de las columnas sensibles del conjunto sellado quedó sin detectar.
- Para la revisión de migraciones, consulta los [límites de Privacy CI](#límites-de-privacy-ci).

## Documentación

- [Estado y mapa del proyecto](https://github.com/alesobDPL/rastro/blob/main/docs/00-inicio.md)
- [Arquitectura](https://github.com/alesobDPL/rastro/blob/main/docs/arquitectura/README.md) · [decisiones (ADR)](https://github.com/alesobDPL/rastro/blob/main/docs/decisiones/README.md)
- [Diseño de F1](https://github.com/alesobDPL/rastro/blob/main/docs/superpowers/specs/2026-11-26-escaneo-postgres-medible-design.md) · [diseño de F2 (capa de IA)](https://github.com/alesobDPL/rastro/blob/main/docs/superpowers/specs/2026-11-27-capa-ia-design.md)

## Licencia

Rastro se distribuye bajo la licencia Apache-2.0 ([LICENSE](https://github.com/alesobDPL/rastro/blob/main/LICENSE)). Los CSV del INE incluidos en el paquete (datos de nombres) están bajo CC BY 4.0 ([NOTICE](https://github.com/alesobDPL/rastro/blob/main/NOTICE)).

## Desarrollo

Instala las dependencias de desarrollo desde la raíz de un clon del repositorio.

```powershell
pip install -e ".[dev]"
```

Para desarrollar el escaneo de código, instala también el extra `code`.

```powershell
pip install -e ".[dev,code]"
```

### PostgreSQL de desarrollo

Levanta la base de desarrollo con Docker. Queda en `localhost:54329` con las credenciales ficticias de `.env.example`.

```powershell
docker compose up -d db
$env:RASTRO_DB_URL = "postgresql://rastro:rastro_dev@localhost:54329/rastro"
```

### MySQL de desarrollo

Instala el [extra de MySQL](#mysql) y levanta el perfil `mysql` desde la raíz del repositorio. La base `rastro` queda en `localhost:33069` con las credenciales ficticias de `.env.example`.

```powershell
docker compose --profile mysql up -d
$env:RASTRO_DB_URL = "mysql://rastro:rastro_dev@localhost:33069/rastro"
rastro scan --no-config -o mysql.json
```

### Pruebas

```powershell
pytest          # integración: base levantada y RASTRO_TEST_DB_URL (PostgreSQL) o RASTRO_TEST_MYSQL_URL (MySQL)
ruff check .
```

Rastro se desarrolla con agentes de IA bajo dirección y aprobación humana. Las reglas están en [AGENTS.md](https://github.com/alesobDPL/rastro/blob/main/AGENTS.md).
