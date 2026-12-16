# F7 · Publicación

[Volver a specs](README.md) · [Hoja de ruta](../../hoja-de-ruta.md)

Estado: **Propuesto** (2026-12-16). Las decisiones de base las **aprobó** el propietario el 2026-12-16 («Sí, todas»): enfoque B en tres entregas, distribución `rastro-cl`, licencia Apache-2.0, imagen en GHCR con `[code]`, Trusted Publishing con ensayo en TestPyPI, action instalada desde el wheel publicado con `--require-hashes`, versión `0.1.0` con tag `v0.1.0` y demo con GIF más el PR 1 de `rastro-demo`. Lo que este spec añade por encima de eso está **Propuesto**, y lo que solo puede decidir el propietario está marcado **Pendiente** (§12).

## 1. Intención

Rastro ya funciona desde un clon (F1–F6). F7 lo hace usable por alguien que no clona el repo: `pip install rastro-cl`, `docker run ghcr.io/alesobdpl/rastro`, o la action, que deja de instalar dependencias sin fijar.

Condición de «terminada» (hoja de ruta): `pip install` del paquete publicado funciona en una máquina limpia y el README muestra las métricas medidas y la demo.

La promesa de privacidad no cambia. Ni la publicación ni la imagen añaden telemetría, y los metadatos públicos (PyPI, GHCR, LICENSE y NOTICE) no llevan datos personales del propietario.

## 2. Objetivos

1. Un wheel y un sdist de `rastro-cl` que se instalan y funcionan fuera del checkout, en Linux y en Windows. Llevan las licencias y atribuciones correctas.
2. La versión se define en un solo sitio.
3. Los mensajes de la CLI y el README nombran la distribución real.
4. Un workflow de publicación con Trusted Publishing (OIDC), sin tokens guardados, con entornos protegidos y ensayo previo en TestPyPI.
5. Una imagen `ghcr.io/alesobdpl/rastro` con `[code]`, base fijada por digest, usuario sin privilegios y avisos de licencia de todo lo que redistribuye.
6. La cadena de suministro queda fijada:
   - la action instala con `--require-hashes` desde un lock versionado (cierra D22/N6 de F6), según la opción W o S de §6.3.3 (P4);
   - las actions de `.github/workflows/` quedan fijadas por SHA.
7. El README muestra al principio las métricas medidas, el GIF de `check-migrations` y el enlace al PR 1 de `rastro-demo`, y se lee bien también en PyPI.

## 3. No objetivos

- Vídeo de demo.
- Publicar la action en GitHub Marketplace.
- Imagen multiarquitectura: en 0.1.0, solo `linux/amd64` (Propuesto).
- Conda, Homebrew, winget u otros canales.
- Dependabot o Renovate, firmas con Sigstore/cosign y SBOM. Las attestations de PyPI (PEP 740) las genera la action de publicación por defecto y se aceptan, pero no son un objetivo.
- Medir de nuevo el conjunto sellado o la capa IA (§6.3).
- Cambios de detección, de contrato JSON o de `rastro.yml`.

## 4. Hechos de partida (comprobados el 2026-12-16)

- PyPI: `rastro` está ocupado (v0.1.8, 2021). `rastro-cl` estaba libre (404). Un *pending publisher* **no** aparta el nombre: el nombre solo queda tomado con la primera subida (R1).
- `python -m build` funciona hoy (hatchling 1.33.0, sin fijar). El wheel trae todos los datos que lee el código: reglas YAML, reglas Semgrep, plantillas, `prices.yml` y los CSV del INE con `SOURCE.txt`. Instalado en venvs limpios con Python 3.11 y 3.13 en Windows, funcionan `--help`, `check-migrations`, `report` y `scan-code` con `[code]` (Semgrep 1.189.0).
- El sdist mete `tests/`, `eval/`, `docs/`, `CLAUDE.md`, `AGENTS.md` y `.github/`.
- No hay LICENSE ni NOTICE. `pyproject.toml` no tiene `description`, `readme`, `license`, `authors`, `urls` ni `classifiers`. La versión está repetida (`pyproject.toml` y `src/rastro/__init__.py`).
- `cli.py`, `code/command.py`, `code/runner.py` y el README (líneas 50 y 269) dicen `pip install "rastro[...]"`. Si rastro no está instalado desde un clon, eso instala el paquete ajeno.
- Licencias de terceros:
  - `psycopg` y `psycopg-binary` son LGPL-3.0-only y son dependencias obligatorias. `psycopg-binary` además trae libpq y sus bibliotecas dentro del wheel.
  - Semgrep es LGPL-2.1-or-later y va en el extra `[code]`.
  - Los CSV de nombres del INE son CC BY 4.0, con atribución obligatoria.
  - El wheel de rastro no redistribuye ninguna de estas dependencias; la imagen **sí** redistribuye `psycopg`, `psycopg-binary` y Semgrep.
- `action.yml` ya fija `setup-python` por SHA. `ci.yml` usa `actions/checkout@v4` y `actions/setup-python@v5`.

## 5. Enfoques

| | Enfoque | Coste | Problema |
| --- | --- | --- | --- |
| A | Una sola entrega: metadatos, imagen, workflow, README y subida | El más corto | Mezcla en un lote código, cuentas del propietario y un paso irreversible. Un error de empaquetado se descubre en PyPI, donde una versión no se puede reutilizar |
| **B** | **Tres entregas: B1 instalable → B2 publicable → B3 publicado** | Más encargos y una versión `rc` de ensayo | Ninguno grave: cada entrega se audita sola, y lo irreversible queda al final, tras un ensayo |
| C | Solo PyPI; imagen y demo fuera de F7 | El más barato | No cumple el objetivo de F7 (la imagen está en la hoja de ruta) |

**Elegido B** (Aprobado 2026-12-16):

- B1 no necesita nada del propietario y saca a la luz los errores reales de empaquetado.
- B2 prueba la cadena completa en TestPyPI sin quemar `0.1.0` en PyPI.
- B3 solo publica lo que ya se ensayó.

## 6. Diseño por entrega

### 6.1 B1 · Instalable (sin servicios externos)

1. **Nombre de la distribución.** `[project] name = "rastro-cl"`. El paquete importable y el comando siguen siendo `rastro`. Una constante única, `rastro.DIST_NAME = "rastro-cl"`, alimenta todos los mensajes de instalación (`pip install "rastro-cl[code]"` y `"rastro-cl[mysql]"`). Si hubiera que cambiar de nombre (R1), se toca esa constante, `pyproject.toml` y el README.
2. **Versión única.** `dynamic = ["version"]` con `[tool.hatch.version] path = "src/rastro/__init__.py"`. Una prueba exige que `importlib.metadata.version("rastro-cl") == rastro.__version__`. Se añade `rastro --version`, que imprime `rastro 0.1.0`, para las pruebas de humo.
3. **Licencia y avisos.**
   - `LICENSE`: el texto de Apache-2.0.
   - `NOTICE`: el copyright (§12, P1) y la atribución del INE, copiada de `SOURCE.txt`.
   - Metadatos según PEP 639: `license = "Apache-2.0 AND CC-BY-4.0"` (el código bajo Apache-2.0 y los CSV del INE bajo CC BY 4.0, para no presentarlos como Apache) y `license-files = ["LICENSE", "NOTICE", "src/rastro/llm/names/SOURCE.txt"]`. Sin clasificadores de licencia, porque PEP 639 los excluye cuando hay expresión.
   - `build-system.requires = ["hatchling>=1.27"]`, la primera versión con PEP 639.
4. **Metadatos.**
   - `description` en español.
   - `readme = "README.md"`.
   - `authors = [{ name = "alesobDPL" }]`, sin correo (P1).
   - `urls`: Homepage, Source e Issues de GitHub.
   - `keywords`.
   - `classifiers`: Development Status 3 - Alpha, `Environment :: Console`, `Operating System :: OS Independent`, las versiones de Python **probadas** y `Topic :: Security`.
5. **Contenido del sdist.** Una lista explícita: `src/rastro`, `LICENSE`, `NOTICE`, `README.md` y `pyproject.toml`. Sin `tests/`, `eval/`, `docs/`, `.github/` ni archivos de agentes. El wheel no cambia, salvo que gana los archivos de licencia en `dist-info/licenses/`.
6. **README apto para PyPI.**
   - Los enlaces relativos pasan a URLs absolutas de GitHub, y las imágenes a URLs absolutas de `raw.githubusercontent.com`.
   - La sección de instalación empieza por `pip install rastro-cl` y sus extras; la instalación desde un clon pasa a «Desarrollo».
   - Queda claro que la evaluación (`eval/`) solo se puede reproducir desde un clon.
7. **Comprobación en la CI** (job nuevo `package`, sin secretos):
   1. Construir el sdist y el wheel.
   2. Pasar `twine check --strict`.
   3. Comprobar el contenido de ambos contra listas esperadas: datos presentes, `SOURCE.txt`, `LICENSE` y `NOTICE`, y nada de `tests/`, `eval/` ni `docs/` en el sdist.
   4. Instalar el **wheel** en un venv limpio, con el directorio de trabajo fuera del checkout, en `ubuntu-latest` y `windows-latest`, con la versión mínima de Python (3.11) y la más reciente que soporten las dependencias.
   5. Pruebas de humo: `rastro --version`; `check-migrations` sobre un `.sql` de fixture; `report` desde un JSON de fixture; `scan-code` con `[code]` sobre una muestra pequeña. Además, comprobar que `rastro.__file__` está en `site-packages` y no en el checkout.
8. **Fijación de herramientas de build.** `build`, `hatchling` y `twine` se instalan en la CI desde un lock con hashes (`requirements/build.lock`). Se construye **siempre** con `python -m build --no-isolation`, en la CI y en `release.yml`, para que se use el hatchling del lock: con aislamiento, `build` descargaría un hatchling sin fijar. Una prueba exige `--no-isolation` en todo workflow que construya el paquete.

### 6.2 B2 · Publicable (requiere las tareas del propietario de §8, antes del ensayo)

1. **Locks con hashes.**
   - `requirements/build.lock`, que viene de B1.
   - `requirements/image.lock`: **solo las dependencias** de rastro con los extras de la imagen, compiladas desde `pyproject.toml`, para Linux y Python 3.12. No contiene `rastro-cl`: no se puede fijar el hash de una versión que todavía no existe.
   - `requirements/action.lock`, para Linux y macOS con Python 3.12. Su contenido depende de P4 (§6.3.3): con la opción S, las dependencias de rastro sin extras más `hatchling`; con la opción W, `rastro-cl` y sus dependencias, y se genera en B3, después de publicar.
   - Se generan con `uv pip compile --universal --generate-hashes` (Propuesto). Así no se pierden dependencias condicionadas por la plataforma, aunque el lock se genere en Windows.
   - Una prueba comprueba que los locks están al día con `pyproject.toml`.
2. **Workflow `release.yml`.** Se dispara al hacer push de un tag `v*`.
   - Job `build`, sin permisos de escritura. Comprueba que el tag es igual a `v` + `__version__`, construye una sola vez (`--no-isolation`) y sube los artefactos junto con un `SHA256SUMS` de esos archivos, que exporta también como salida del job.
   - Job `publish-testpypi`, en el entorno `testpypi`.
   - Job `publish-pypi`, en el entorno `pypi`, con revisor obligatorio. Solo corre con tags sin sufijo `rc`/`a`/`b`/`dev`.
   - Job `image`: construye y sube la imagen desde el **mismo wheel**.
   - `id-token: write` va solo en los jobs que publican en PyPI, y `packages: write` solo en `image`.
   - Publicación con `pypa/gh-action-pypi-publish`, fijada por SHA.
3. **Imagen.**
   - Base `python:3.12-slim@sha256:…`.
   - La instalación se hace en dos pasos de pip:
     1. `pip install --require-hashes --no-deps -r image.lock`, para las dependencias;
     2. `pip install --no-deps` del wheel que entrega el job `build`, después de comprobar su SHA-256 contra el `SHA256SUMS` de ese job; si no coincide, el build falla.
   - Usuario sin privilegios (uid 10001), `WORKDIR /work`, `ENTRYPOINT ["rastro"]`.
   - Tags: la versión exacta (`0.1.0`), y `latest` **solo con tags finales**. Un tag de ensayo (`0.1.0rc1`) publica solo su propio tag y nunca mueve `latest`. En el README se recomienda fijar por digest.
   - Etiquetas OCI `org.opencontainers.image.source`, `.version` y `.licenses = "Apache-2.0 AND CC-BY-4.0"`.
   - Extras: `[code]` está aprobado; incluir también `[mysql]` y `[llm]` queda Pendiente (P2).
4. **Avisos de licencia en la imagen.** En `/usr/share/doc/rastro/` van:
   - `LICENSE` y `NOTICE` de rastro;
   - `THIRD_PARTY_NOTICES.txt`, generado en el build, con nombre, versión, licencia y URL del código fuente de cada distribución instalada, y los textos de licencia de cada una (incluidas las de LGPL-3.0 de `psycopg` y `psycopg-binary`, la de LGPL-2.1 de Semgrep y las de las bibliotecas que `psycopg-binary` trae dentro).

   Con el código fuente se cumple poniendo un enlace a los sdist en PyPI de las versiones exactas del lock. Las bibliotecas LGPL quedan como archivos reemplazables dentro de la imagen. Las licencias de la propia imagen base las trae la imagen base. Una prueba en el job `image` exige que toda distribución instalada aparezca en `THIRD_PARTY_NOTICES.txt` con su texto de licencia. **No es asesoría legal**: R5.
5. **Fijación por SHA de las actions de la CI.** Todo `uses:` de `.github/workflows/*.yml` pasa a un SHA de 40 caracteres, con la versión en un comentario. La prueba que ya lo exige en `action.yml` se extiende a todos los workflows.
6. **Ensayo.** Se cambia `__version__` a `0.1.0rc1` y se hace push del tag `v0.1.0rc1`. Ese tag publica en TestPyPI y sube la imagen `0.1.0rc1` a GHCR, pero no toca PyPI. Comprobación en un runner limpio, sin checkout:
   1. las dependencias se instalan desde PyPI con `--require-hashes` y el lock (`image.lock`, que incluye `[code]`);
   2. después, `pip install --no-deps --index-url https://test.pypi.org/simple/ "rastro-cl==0.1.0rc1"`;
   3. por último, las pruebas de humo de B1.

   Nunca se usa `--extra-index-url` mezclando TestPyPI y PyPI: cualquiera puede subir a TestPyPI un nombre igual al de una dependencia (confusión de dependencias). Para la imagen: `docker run` de la imagen rc con `--version`, `check-migrations` y `scan-code`.

### 6.3 B3 · Publicado

1. Se cambia `__version__` a `0.1.0`; merge a `main` y push del tag `v0.1.0`, con un sí del propietario para cada paso. El propietario aprueba el despliegue en el entorno `pypi`. Se publican PyPI y GHCR.
2. **Máquina limpia.** Un workflow `post-release-smoke`, lanzado a mano, en `ubuntu-latest` y `windows-latest`, sin checkout: `pip install "rastro-cl[code]==0.1.0"` desde PyPI y las pruebas de humo. Para la imagen: `docker pull` por digest y las mismas pruebas.
3. **Cómo instala la action (cierra D22/N6).** Hay dos opciones; la decisión es del propietario (P4).
   - **Opción W (la que se aprobó en D6): el wheel publicado.** `action.lock` incluye `rastro-cl==X` con sus hashes de PyPI, y la action hace `pip install --require-hashes --only-binary=:all: --no-deps -r action.lock`. Consecuencias:
     - La action ya no ejecuta el código del SHA que el usuario fijó, sino el paquete publicado que nombra el lock de ese SHA.
     - Los cambios en `src/` entre una versión y otra no llegan a la action hasta que se publica.
     - La CI tiene que probar la action contra un wheel construido del mismo commit antes de publicar, y hay un orden obligado: subir la versión, publicar, y solo después regenerar `action.lock` e integrarlo (la ventana de R6).
     - D22 se cierra en B3.
   - **Opción S (recomendada): el código del SHA, con hashes.**
     1. `pip install --require-hashes --only-binary=:all: --no-deps -r action.lock`: las dependencias más `hatchling`, todas con hash.
     2. `pip install --no-deps --no-build-isolation "$GITHUB_ACTION_PATH"`: el checkout del SHA, construido con ese hatchling fijado.

     Conserva lo que el usuario fija (el SHA es exactamente el código que se ejecuta), no depende de publicar ni de un orden de pasos, y todo lo que se descarga lleva hash. Por eso puede ir en **B2** y cierra D22 antes de publicar. Cuesta unos segundos de build por ejecución.
   - En las dos opciones se ajustan las pruebas de `action.yml`. Una prueba exige `--require-hashes`, y en la opción S también `--no-build-isolation`. La regeneración de `action.lock` cuando cambian las dependencias la comprueba la prueba de «locks al día» (§6.2.1).
4. **Demo otra vez.** Se actualiza `rastro-demo` al SHA nuevo, con un sí del propietario para el push, y el PR 1 (o uno nuevo equivalente) vuelve a pasar con la action instalando con hashes, según la opción que se elija en P4. Con la opción S, esta comprobación puede adelantarse a B2.
5. **README.**
   - Al principio, una tabla corta de **métricas medidas**, con fecha, versión y partición, tomada de las cifras que ya están en el README: reglas en `holdout`; capa IA en el sellado; escaneo de código; migraciones. Se dice cuál estima mejor el rendimiento en una base desconocida, y se enlaza a la sección completa.
   - Como comprobación de reproducibilidad, se vuelve a ejecutar con `0.1.0` solo la evaluación **sin IA** de `dev` y `holdout`. Si una cifra cambia, se informa al propietario y no se actualiza en silencio. No se vuelve a medir el sellado ni la capa IA (coste, y para no gastar el sellado).
   - El GIF de `check-migrations` (≤ 2 MB, solo datos sintéticos de la demo) va en `.github/assets/`, generado con un script de grabación versionado (la herramienta, Propuesta, es VHS; si exige bajar una imagen o un binario de terceros, se pide permiso entonces). También el enlace al PR 1 de `rastro-demo`.
6. **GitHub Release** `v0.1.0`, con notas breves; la crea el propietario o se crea con su sí.
7. Nota de arquitectura `docs/arquitectura/publicacion.md` y bitácora (Claude).

## 7. Criterios de aceptación

**B1**

1. `python -m build --no-isolation`, con `build`, `hatchling` y `twine` instalados desde `build.lock` con `--require-hashes`, genera `rastro_cl-<v>-py3-none-any.whl` y `rastro_cl-<v>.tar.gz`; `twine check --strict` pasa.
2. El wheel contiene todos los archivos de datos de `src/rastro` (la lista la mantiene una prueba), y `dist-info/licenses/` contiene `LICENSE`, `NOTICE` y `SOURCE.txt`.
3. El sdist no contiene `tests/`, `eval/`, `docs/`, `.github/`, `CLAUDE.md`, `AGENTS.md` ni `.env*`, y contiene `LICENSE`, `NOTICE` y `SOURCE.txt`. A partir de él se construye un wheel idéntico en contenido.
4. Los metadatos dicen `Name: rastro-cl` y `License-Expression: Apache-2.0 AND CC-BY-4.0`, autoría sin correo y URLs de GitHub.
5. La versión está definida en un solo archivo; `rastro --version` imprime `rastro <v>`; una prueba compara `importlib.metadata` con `__version__`.
6. Ningún mensaje de la CLI ni el README recomienda `pip install "rastro[...]"` o `pip install rastro`. Todos usan `DIST_NAME`, o en el README `rastro-cl`, y una prueba lo exige en el código.
7. El job `package` pasa en `ubuntu-latest` y `windows-latest` con las dos versiones de Python: instala el wheel fuera del checkout, `rastro.__file__` está en `site-packages`, y las pruebas de humo de §6.1.7 pasan, `scan-code` incluido.
8. Los enlaces e imágenes del README son absolutos; ninguno apunta a `docs/privado/`.

**B2**

9. Todo `uses:` de `.github/workflows/*.yml` y de `action.yml` está fijado por SHA de 40 caracteres; la prueba lo exige.
10. `release.yml`: permisos mínimos por job; un solo build; se niega a publicar si el tag no coincide con `__version__`; `publish-pypi` solo corre con tags finales y en el entorno `pypi`; no hay ningún secreto de PyPI en el repo ni en los ajustes del repo.
11. La imagen:
    - base por digest y usuario no root;
    - dependencias instaladas desde `image.lock` con `--require-hashes`, que no contiene `rastro-cl`;
    - el wheel instalado con `--no-deps`, y el build falla si su SHA-256 no coincide con el `SHA256SUMS` del job `build` (una prueba lo fuerza con un hash alterado);
    - `THIRD_PARTY_NOTICES.txt` completo (con la prueba de §6.2.4) y etiquetas OCI;
    - un tag `rc` no mueve `latest`.
12. Ensayo `v0.1.0rc1`: en un runner limpio, las dependencias se instalan desde PyPI con `--require-hashes` y `rastro-cl` desde TestPyPI con `--no-deps` e `--index-url` única. Ningún paso usa `--extra-index-url` (lo comprueba una prueba sobre el workflow). Las pruebas de humo pasan, y la imagen rc de GHCR pasa las suyas.

**B3**

13. `rastro-cl 0.1.0` está en PyPI con wheel, sdist y attestations, y `ghcr.io/alesobdpl/rastro:0.1.0` es público.
14. **«Terminada cuando» de la hoja de ruta, parte 1:** `post-release-smoke` pasa en `ubuntu-latest` y `windows-latest` instalando desde PyPI, sin checkout.
15. **Parte 2:** el README muestra la tabla de métricas medidas, con fecha y partición, el GIF y el enlace al PR 1; en la página de PyPI se ven bien el GIF y los enlaces.
16. La evaluación sin IA de `dev` y `holdout` con `0.1.0` coincide con las cifras del README, o la diferencia se ha informado al propietario.
17. `action.yml` instala todo lo descargado desde `requirements/action.lock` con `--require-hashes --only-binary=:all: --no-deps`.
    - Con la opción S, además, instala el checkout con `--no-deps --no-build-isolation`, usando el hatchling del lock.
    - Con la opción W, el lock nombra `rastro-cl` con una versión exacta, y la CI ha probado la action contra el wheel del mismo commit antes de publicar.

    `rastro-demo` pasa con el SHA nuevo. Con esto **D22/N6 quedan cerrados**: en B2 con S, en B3 con W.

## 8. Tareas que solo puede hacer el propietario

| Momento | Tarea |
| --- | --- |
| Antes de cerrar B1 | Confirmar la autoría y la línea de copyright (P1), la expresión de licencia de §6.1.3 y los extras de la imagen (P2) |
| Antes del ensayo de B2 | Crear las cuentas de PyPI y TestPyPI, con 2FA |
| Antes del ensayo de B2 | Registrar en las dos un *pending publisher*: repo `alesobDPL/rastro`, workflow `release.yml`, entornos `testpypi` y `pypi` |
| Antes del ensayo de B2 | Crear en GitHub los entornos `testpypi` y `pypi`, con él como revisor obligatorio y solo tags `v*` |
| Antes del ensayo de B2 | Opcional (recomendado): una regla que proteja los tags `v*` |
| Ensayo de B2 | Dar el sí al push de `v0.1.0rc1` y aprobar el entorno `testpypi` |
| B3 | Comprobar que `rastro-cl` sigue libre justo antes de la subida (R1) |
| B3 | Dar el sí al merge, al push y al tag `v0.1.0`, y aprobar el entorno `pypi` |
| B3 | Hacer público el paquete de GHCR y vincularlo al repo |
| B3 | Crear la GitHub Release, o dar el sí para crearla |
| B3 | Dar el sí al push en `rastro-demo` |

## 9. Pasos irreversibles y su confirmación

| Paso | Por qué no tiene vuelta atrás | Confirmación |
| --- | --- | --- |
| Subida de `0.1.0rc1` a TestPyPI | Esa versión no se puede volver a subir en TestPyPI | Sí del propietario al push del tag, y aprobación del entorno `testpypi` |
| Subida de `0.1.0` a PyPI | El nombre queda tomado; la versión no se puede reutilizar nunca (solo *yank*) | Sí al push del tag `v0.1.0` **y** aprobación del entorno `pypi`: dos pasos separados |
| Imagen pública en GHCR | Se puede borrar, pero alguien ya pudo descargarla | El propietario la hace pública él mismo |
| Tag `v0.1.0` en el repo público | Se puede borrar, pero otros ya pueden haberlo copiado o referenciado | Sí al push |
| Push en `rastro-demo` | Repo público | Sí al push |

Si una subida falla a medias (TestPyPI bien y PyPI mal), no se reintenta con la misma versión en ningún índice donde ya exista: se sube un parche (`0.1.1`) con el sí del propietario.

## 10. Consecuencias para los contratos

Desde `0.1.0`, `rastro.yml` y los JSON Schema (`schemas/`) cuentan como públicos. Hasta ahora, F6 justificaba no versionar el contrato porque el paquete no estaba en PyPI; eso deja de valer, y un cambio incompatible exigirá subir la versión del contrato. F7 no cambia ningún contrato.

## 11. Riesgos

- **R1 · Nombre ocupado antes de la primera subida.** El *pending publisher* no aparta el nombre. Mitigación: comprobarlo justo antes del ensayo y justo antes de B3, y que el ensayo y la subida estén cerca en el tiempo. Si `rastro-cl` ya no está libre: **se para** y no se sube con otro nombre sin un sí. Alternativa propuesta, `rastro-pii` (libre el 2026-12-16): P3. El cambio de nombre se limita a `DIST_NAME`, `pyproject.toml`, el README y los locks. El nombre también puede estar ocupado en TestPyPI, que es otro espacio de nombres; en ese caso el ensayo necesita el mismo cambio y se consulta.
- **R2 · El README en español en PyPI.** Puede verse mal. Se mitiga con enlaces absolutos y con el criterio 15.
- **R3 · Peso de la imagen.** Semgrep la hace pesada (cientos de MB). Es aceptable en 0.1.0, y el README lo dice.
- **R4 · Universalidad de los locks.** Si `uv --universal` no resuelve alguna dependencia con marcadores de plataforma, la action o la imagen fallan al instalar. Las pruebas de humo en el runner real lo detectan.
- **R5 · Cumplimiento de licencias.** La imagen redistribuye LGPL-3.0, LGPL-2.1 y lo que lleva dentro `psycopg-binary`. El diseño cubre los textos, los avisos y el acceso al código fuente, pero no es asesoría legal: la responsabilidad es del propietario.
- **R6 · Solo con la opción W.**
  - Entre la subida y la integración del lock, la action del tag `v0.1.0` sigue instalando desde el código fuente sin fijar (D22).
  - A partir de entonces, el SHA fijado deja de ser el código que se ejecuta, y los cambios en `src/` no llegan a la action hasta la siguiente publicación.

  La opción S evita las dos cosas.
- **R7 · Semgrep en Windows.** Funciona en las pruebas, pero depende de la ruta de `TMP`. El README ya lo documenta.

## 12. Decisiones

| # | Decisión | Estado |
| --- | --- | --- |
| D1 | Enfoque B: B1 instalable, B2 publicable, B3 publicado | **Aprobado** 2026-12-16 |
| D2 | Distribución `rastro-cl`; import y comando `rastro` | **Aprobado** 2026-12-16 |
| D3 | Licencia Apache-2.0 para el código | **Aprobado** 2026-12-16 |
| D4 | Imagen en GHCR con `[code]` y base fijada por digest | **Aprobado** 2026-12-16 |
| D5 | Trusted Publishing con entornos protegidos y ensayo en TestPyPI | **Aprobado** 2026-12-16 |
| D6 | La action instala el wheel publicado con versión exacta y `--require-hashes` desde un lock; las actions de la CI se fijan por SHA en B2 | **Aprobado** 2026-12-16; la parte de «wheel publicado» se revisa en P4 |
| D7 | Primera versión `0.1.0`, en un solo sitio, tag `v0.1.0` | **Aprobado** 2026-12-16 |
| D8 | Demo: GIF de `check-migrations` y PR 1 de `rastro-demo`; sin vídeo | **Aprobado** 2026-12-16 |
| D9 | Expresión `Apache-2.0 AND CC-BY-4.0` en los metadatos y en la imagen; `NOTICE` con la atribución del INE | Propuesto |
| D10 | `DIST_NAME` único para los mensajes de instalación; `rastro --version` | Propuesto |
| D11 | Locks con `uv pip compile --universal --generate-hashes` | Propuesto |
| D12 | Ensayo con `0.1.0rc1`, que publica en TestPyPI y GHCR pero no en PyPI | Propuesto |
| D13 | Imagen solo `linux/amd64`, usuario no root, `THIRD_PARTY_NOTICES.txt` generado y probado | Propuesto |
| D14 | Comprobación de reproducibilidad: solo reglas, en `dev` y `holdout`; sin volver a medir el sellado ni la IA | Propuesto |
| P1 | Autoría `alesobDPL` sin correo, y copyright «Copyright 2026 alesobDPL» en `LICENSE`/`NOTICE` | **Pendiente** (propietario) |
| P2 | ¿La imagen incluye también `[mysql]` (PyMySQL, MIT) y `[llm]` (openai, Apache-2.0)? Recomendación: **sí**, para que `scan` funcione con MySQL y con `--llm` sin otra imagen | **Pendiente** (propietario) |
| P3 | Nombre de reserva si `rastro-cl` se ocupa (R1). Recomendación: `rastro-pii`, siempre con un sí antes de subir | **Pendiente** (propietario) |
| P4 | Cómo instala la action (§6.3.3): W, el wheel publicado (lo aprobado en D6), o S, el checkout del SHA con dependencias y hatchling desde `action.lock` con hashes. Recomendación: **S**, que conserva la semántica del SHA, no depende del orden de publicación y cierra D22 en B2. Si se elige S, se modifica D6 en ese punto | **Pendiente** (propietario) |
