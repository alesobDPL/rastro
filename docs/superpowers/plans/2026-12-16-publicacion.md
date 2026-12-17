# Plan · F7 Publicación

[Volver a planes](README.md) · [Spec](../specs/2026-12-16-publicacion-design.md)

Estado: **Aprobado** el 2026-12-16 por el propietario («Sí, aprobar plan»), con las cuatro recomendaciones de § Preguntas. Lanzar cada lote, instalar herramientas, publicar la rama y todo lo que sale a internet siguen necesitando su sí. El spec está **Aprobado** el 2026-12-16 con D1–D14 y P1–P4; este plan no cambia ninguna de esas decisiones. Lo que el spec deja abierto se resuelve en § Decisiones del plan (DP), como margen del arquitecto, y lo que no se puede planificar tal como está va en § Preguntas. **Corregido** el 2026-12-16 con el sí del propietario: cómo se saltan las pruebas según la versión de `hatchling` (restricción 4 y T1) y `.gitignore` en el contenido del sdist (T4).

**Enmienda E1** (**Aprobado** 2026-12-16): licencias de los componentes nativos empaquetados. Añade S1 y T8b, ajusta T9, DP8, R-P4 y el lote 4. Está en [§ Enmienda E1](#enmienda-e1--componentes-nativos-empaquetados-aprobado-2026-12-16) al final. Donde difiera del texto de arriba, manda E1.

- **Objetivo:** `pip install rastro-cl` y `docker run ghcr.io/alesobdpl/rastro` funcionan en una máquina limpia; la action instala todo con hashes; el README muestra métricas y demo.
- **Arquitectura:** sin código nuevo de detección. Cambian los metadatos (`pyproject.toml`), dos constantes en `rastro/__init__.py`, cuatro mensajes de instalación y `--version` en la CLI. Lo demás es infraestructura de publicación fuera del paquete: locks en `requirements/`, `Dockerfile` y scripts de build en `docker/image/`, workflows en `.github/workflows/`, y pruebas estáticas y de humo en `tests/`.
- **Entregas:** B1 instalable (lotes 0–2, sin servicios externos), B2 publicable (lotes 3–5 y ensayo `v0.1.0rc1`), B3 publicado (lotes 6–7 y subida `v0.1.0`). Cada entrega se audita e integra sola en `feat/publicacion`.
- **Spec:** [2026-12-16-publicacion-design.md](../specs/2026-12-16-publicacion-design.md). Los § remiten a él; CA*n* es su criterio *n* de §7.

## Restricciones globales

Valen para todos los encargos.

1. Pruebas primero. Solo se tocan los archivos de la tarea; lo que falte va a `dudas`. Sin commit. Ningún encargo edita `docs/`.
2. No cambian la detección (`src/rastro/detection/**`), los contratos JSON (`schemas/`, modelos), `rastro.yml` ni `eval/` (§3). Ningún encargo lee el conjunto `sealed`.
3. Los SHA de las actions y el digest de la imagen base **no los inventa Codex**: Sonnet los resuelve (`git ls-remote` sobre la última etiqueta estable; `docker buildx imagetools inspect` o la API del registro para el digest) y los escribe en el encargo con la versión en un comentario. Igual que en F6 (T3).
4. Ningún encargo tiene red hacia PyPI, TestPyPI, GHCR ni GitHub. Las pruebas que construyen el paquete usan `pytest.importorskip("hatchling.__about__", minversion="1.27")` (`hatchling` no expone `__version__`), y además `importorskip("build")` solo las que invocan `build`; lo que exige red se comprueba en la CI. Los locks: ver P1.
5. Ningún `run:` de un workflow contiene `${{`: las expresiones van en `env:` o `with:` (regla de F6, D13, extendida a los workflows). Toda invocación de Python en un `run:` de `action.yml` lleva `-I`.
6. Ningún archivo nuevo lleva datos personales del propietario, rutas locales ni correo. Autoría `alesobDPL` (P1). Los fixtures son sintéticos.
7. Identificadores en inglés y mensajes en español. ruff con `line-length` 100.
8. La máquina del propietario es Windows y la CI corre en Linux: la suite completa debe pasar en los dos. Las pruebas que necesitan Docker, red o `bash` se omiten en local con `pytest.skip` explícito, nunca en silencio, y corren en la CI.

## Comandos

| Para | Comando (Windows; en Linux, `python` del venv) |
| --- | --- |
| Pruebas | `.venv\Scripts\python.exe -m pytest` |
| Solo F7 | `.venv\Scripts\python.exe -m pytest tests/package tests/image tests/ci tests/smoke tests/unit/test_metadata.py tests/unit/test_install_messages.py tests/unit/test_readme.py` |
| Lint | `.venv\Scripts\python.exe -m ruff check .` |
| Construir | `.venv\Scripts\python.exe -m build --no-isolation --outdir dist` |
| Contenido | `.venv\Scripts\python.exe tests/package/check_dist.py dist` |

Tras integrar el lote 0, el `.venv` de desarrollo tiene instalada la distribución `rastro` y no `rastro-cl`. Sonnet lo arregla una vez, con el sí del propietario: `pip uninstall -y rastro`, `pip install --require-hashes --no-deps -r requirements/build.lock` (cuando exista, lote 1) y `pip install -e ".[dev,code]"`. Ver R-P2.

## Review Focus

Al revisar cada lote, Claude mira primero:

- **Hashes:** toda descarga de la action, la imagen y el ensayo pasa por un lock con `--require-hashes`; ningún `--extra-index-url`; `--no-isolation` / `--no-build-isolation` en todo build.
- **Permisos de los workflows:** `permissions` mínimos por job; `id-token: write` solo en los dos jobs que publican en PyPI; `packages: write` solo en `image`; ningún `secrets.*` de PyPI.
- **Lo irreversible:** ningún camino de `release.yml` publica en PyPI con un tag `rc`/`a`/`b`/`dev`, ni mueve `latest` en GHCR.
- **Licencias:** `LICENSE`, `NOTICE` y `SOURCE.txt` en el wheel, el sdist y la imagen; `THIRD_PARTY_NOTICES.txt` completo.
- **Fuera del checkout:** las pruebas de humo comprueban que `rastro` se importa desde `site-packages`.
- **Privacidad:** metadatos sin correo; nada de `docs/privado/` en enlaces, sdist ni imagen.

---

# B1 · Instalable

## Lote 0 · Metadatos, versión y licencias

### Tarea T1 · `pyproject.toml`, versión única, `LICENSE` y `NOTICE` (Codex)

**Lecturas del encargo:** spec §4, §6.1.1–§6.1.5, CA1–CA5; `pyproject.toml`; `src/rastro/llm/names/SOURCE.txt`; `tests/unit/test_packaging.py`.

**Files**
- Modify: `pyproject.toml`
- Modify: `src/rastro/__init__.py`
- Create: `LICENSE` (texto íntegro de Apache-2.0, sin modificar; el aviso de copyright va en `NOTICE`)
- Create: `NOTICE`
- Create (test): `tests/unit/test_metadata.py`
- Modify (test): `tests/unit/test_packaging.py`

**Interfaces (Produces)**
- `rastro.__version__ = "0.1.0"` (sin cambio de valor) y `rastro.DIST_NAME = "rastro-cl"`. Las dos, literales de nivel de módulo, sin imports.
- `pyproject.toml`:
  - `[build-system] requires = ["hatchling>=1.27"]`;
  - `[project] name = "rastro-cl"`, `dynamic = ["version"]`, sin `version`; `[tool.hatch.version] path = "src/rastro/__init__.py"`;
  - `description` en español, `readme = "README.md"`, `license = "Apache-2.0 AND CC-BY-4.0"`, `license-files = ["LICENSE", "NOTICE", "src/rastro/llm/names/SOURCE.txt"]`, `authors = [{ name = "alesobDPL" }]`, `keywords`;
  - `[project.urls]`: `Homepage`, `Source` e `Issues` en `https://github.com/alesobDPL/rastro`;
  - `classifiers`: `Development Status :: 3 - Alpha`, `Environment :: Console`, `Operating System :: OS Independent`, `Programming Language :: Python :: 3`, `:: 3.11`, `:: 3.12`, `:: 3.13` (DP2), `Topic :: Security`. Ninguno `License ::`;
  - `[tool.hatch.build.targets.sdist] only-include = ["src/rastro", "LICENSE", "NOTICE", "README.md", "pyproject.toml"]`;
  - la clave `[tool.hatch.build.targets.wheel] packages = ["src/rastro"]` **no cambia** (la leen cuatro pruebas existentes).
- `NOTICE`: `rastro`, `Copyright 2026 alesobDPL`, la frase de Apache-2.0 sobre el código, y la atribución del INE copiada de `SOURCE.txt` con su licencia CC BY 4.0 y la aclaración de que esos CSV no están bajo Apache-2.0.

**Criterios de aceptación**
- La versión aparece en un solo archivo (`src/rastro/__init__.py`).
- `tests/unit/test_metadata.py` (sin red; lee `pyproject.toml` con `tomllib`):
  - las claves y valores de arriba; ningún clasificador `License ::`; sin `email` en `authors`;
  - `DIST_NAME == project.name`;
  - `__version__` es una versión PEP 440 válida (`packaging.version.Version`, ya instalado con pytest);
  - `LICENSE` contiene «Apache License» y «Version 2.0»; `NOTICE` contiene «Copyright 2026 alesobDPL», «CC BY 4.0» y el nombre del INE;
  - el literal `"rastro-cl"` solo aparece en `src/rastro/__init__.py` dentro de `src/` (los demás usan `DIST_NAME`);
  - con `hatchling ≥ 1.27` disponible (si no, `skip`): construir el wheel con `pip wheel . --no-deps --no-build-isolation` en `tmp_path` y comprobar en `METADATA` `Name: rastro-cl`, `Version: <__version__>`, `License-Expression: Apache-2.0 AND CC-BY-4.0`, `License-File` de los tres archivos y ningún `Author-email`.
- `test_packaging.py`: solo cambia `importorskip("hatchling", ...)` a `importorskip("hatchling.__about__", minversion="1.27")`, para que un hatchling viejo dé `skip` y no un fallo de PEP 639.

**Verificación:** `.venv\Scripts\python.exe -m pytest tests/unit/test_metadata.py tests/unit/test_packaging.py tests/unit/code tests/unit/report` en verde (las pruebas de datos del wheel siguen pasando); `ruff check .` en verde.

---

## Lote 1 · Mensajes y CLI, README y herramientas de build (depende del lote 0)

### Tarea T2 · `DIST_NAME` en los mensajes y `rastro --version` (Codex)

**Lecturas del encargo:** spec §6.1.1, §6.1.2, CA5 y CA6; `src/rastro/cli.py` (líneas 73–82 y 195–200); `src/rastro/code/command.py` (88–98); `src/rastro/code/runner.py` (45–50); `src/rastro/llm/openai_client.py` (18–20).

**Files**
- Modify: `src/rastro/cli.py`
- Modify: `src/rastro/code/command.py`
- Modify: `src/rastro/code/runner.py`
- Modify: `src/rastro/llm/openai_client.py`
- Create (test): `tests/unit/test_install_messages.py`
- Create (test): `tests/unit/test_cli_version.py`
- Modify (test): `tests/unit/code/test_command.py`, `tests/unit/test_cli_engines.py`, `tests/unit/llm/test_openai_client.py` (solo el texto esperado de los mensajes)

**Criterios de aceptación**
- Mensajes, construidos con `DIST_NAME` (DP3):
  - `Para MySQL instala rastro-cl[mysql]: pip install "rastro-cl[mysql]".`
  - `Para escanear código instala rastro-cl[code]: pip install "rastro-cl[code]".` (en `command.py` y en `runner.SemgrepNotFound`)
  - `La versión de Semgrep instalada es anterior a la mínima (1.188.0); reinstala rastro-cl[code].`
  - `Falta el extra de la capa IA. Instala: pip install "rastro-cl[llm]"` (hoy dice `pip install -e ".[llm]"`, que solo sirve desde un clon; ver R-P1).
- `rastro --version` imprime exactamente `rastro <__version__>` y sale con 0; es una opción *eager* del callback, no un subcomando. `rastro` sin argumentos y los `--help` de los subcomandos no cambian.
- `test_install_messages.py` recorre `src/rastro/**/*.py` y falla si encuentra `pip install` seguido de `rastro[`, `"rastro[`, `rastro` como palabra final, o `-e "`. Incluye casos negativos con cadenas construidas en la prueba.

**Verificación:** `.venv\Scripts\python.exe -m pytest tests/unit/test_install_messages.py tests/unit/test_cli_version.py tests/unit/code/test_command.py tests/unit/test_cli_engines.py tests/unit/llm/test_openai_client.py tests/unit/test_cli.py` en verde; suite completa en verde.

### Tarea T3 · README apto para PyPI (Codex)

**Lecturas del encargo:** spec §6.1.6 y CA6, CA8; `README.md` completo.

**Files**
- Modify: `README.md`
- Create (test): `tests/unit/test_readme.py`

**Criterios de aceptación**
- Todo enlace Markdown `](…)` y todo `src=`/`href=` es `https://…` o un ancla `#…`. Los de archivos del repo pasan a `https://github.com/alesobDPL/rastro/blob/main/<ruta>`; las imágenes, a `https://raw.githubusercontent.com/alesobDPL/rastro/main/<ruta>` (DP4).
- «Instalación» empieza por `pip install rastro-cl` y los extras `"rastro-cl[code]"`, `"rastro-cl[mysql]"` y `"rastro-cl[llm]"`. `pip install -e ".[dev]"` y la base de Docker pasan a una sección «Desarrollo».
- Se dice en un párrafo que la evaluación (`eval/`) solo se reproduce desde un clon.
- Ningún enlace apunta a `docs/privado/`. No aparece `pip install rastro` (sin `-cl`) ni `"rastro[` ni `rastro[x]` como nombre de instalación; los títulos que hoy dicen «(rastro[code])» pasan a «(extra `code`)» y se actualizan sus anclas.
- No cambian las cifras ni el contenido técnico de las secciones (las métricas al principio son de B3, T15).
- `test_readme.py` comprueba los cuatro puntos anteriores, y que toda ancla `#x` usada exista como título (normalización de GitHub).

**Verificación:** `.venv\Scripts\python.exe -m pytest tests/unit/test_readme.py` en verde. Revisión de Claude del texto.

### Tarea T4 · `build.lock` y comprobador de contenido (Codex)

**Lecturas del encargo:** spec §6.1.5, §6.1.7.1–3, §6.1.8, CA1–CA3; D11; la lista de datos de `git ls-files src/rastro` que no son `.py` (Sonnet la pega).

**Files**
- Create: `requirements/build.in` (`build`, `hatchling>=1.27`, `twine>=6.1`, `uv`)
- Create: `requirements/build.lock` (generado; ver P1 y DP5)
- Create: `tests/package/check_dist.py`
- Create (test): `tests/package/test_check_dist.py`
- Create (test): `tests/package/test_build_lock.py`

**Interfaces (Produces)**
- `python -I tests/package/check_dist.py DIST_DIR` sale con 0 si en `DIST_DIR` hay exactamente un `rastro_cl-<v>-py3-none-any.whl` y un `rastro_cl-<v>.tar.gz` con la misma `<v>` y:
  - el wheel contiene todos los `.py` de `src/rastro` y los datos de `EXPECTED_DATA` (constante del script: los 17 archivos no `.py`), y `rastro_cl-<v>.dist-info/licenses/` con `LICENSE`, `NOTICE` y `src/rastro/llm/names/SOURCE.txt` (ruta que use hatchling, fijada en la prueba);
  - el sdist contiene `LICENSE`, `NOTICE`, `README.md`, `pyproject.toml`, `PKG-INFO`, `.gitignore` (hatchling lo añade siempre), `src/rastro/**` y nada más: ningún `tests/`, `eval/`, `docs/`, `.github/`, `CLAUDE.md`, `AGENTS.md`, `.env*`, `requirements/` ni `docker/`;
  - con `--rebuild-from-sdist` (DP6): extrae el sdist en un temporal, construye un wheel con `python -I -m build --wheel --no-isolation` y compara con el wheel original nombre a nombre y byte a byte, salvo `RECORD`.
- En caso contrario sale con 1 y una línea por discrepancia, sin rutas absolutas.

**Criterios de aceptación**
- `build.lock` lo genera `uv pip compile requirements/build.in --universal --generate-hashes --python-version 3.11 --exclude-newer <fecha ISO> -o requirements/build.lock`; la cabecera conserva el comando. Cada línea de requisito lleva al menos un `--hash=sha256:`.
- `test_build_lock.py` (sin red): todas las entradas fijadas con `==`, todas con hash, `hatchling ≥ 1.27`, `twine ≥ 6.1`, y la cabecera con `--universal`, `--generate-hashes` y `--exclude-newer`.
- `test_check_dist.py`: con wheels y sdist **sintéticos** construidos en `tmp_path` con `zipfile`/`tarfile`, un caso válido sale con 0, y cada uno de estos sale con 1: falta `NOTICE`, falta un YAML de reglas, el sdist trae `tests/x.py`, el sdist trae `.env`, versiones distintas, dos wheels. Con `build` y `hatchling ≥ 1.27` disponibles (si no, `skip`), además construye el paquete real con `--no-isolation` y pasa `--rebuild-from-sdist`.

**Verificación:** `.venv\Scripts\python.exe -m pytest tests/package` en verde; `.venv\Scripts\python.exe -m build --no-isolation --outdir dist` seguido de `check_dist.py dist --rebuild-from-sdist` → código 0.

---

## Lote 2 · Job `package` y pruebas de humo (depende del lote 1)

### Tarea T5 · Job `package` de la CI y `smoke.py` (Codex)

**Lecturas del encargo:** spec §6.1.7, §6.1.8, CA1, CA5, CA7; `.github/workflows/ci.yml`; `tests/migrations/fixtures/demo/migrations/001_clinica.sql`; la interfaz de `check_dist.py` de T4. Los SHA de `actions/checkout` y `actions/setup-python` los pone Sonnet.

**Files**
- Modify: `.github/workflows/ci.yml` (solo añadir el job `package`; el job `tests` no cambia en este lote)
- Create: `tests/smoke/smoke.py`
- Create (fixtures): `tests/smoke/fixtures/migrations/001_clinica.sql` (mismo contenido que el fixture de F6), `tests/smoke/fixtures/scan.json` (JSON v4 sintético), `tests/smoke/fixtures/code/app.py` (una llamada a un log con un dato personal sintético)
- Create (test): `tests/smoke/test_smoke.py`
- Create (test): `tests/ci/test_workflows.py`

**Interfaces (Produces)**
- `python -I smoke.py --fixtures DIR --expect-version V [--python VENV_PY] [--rastro-cmd JSON] [--forbid-root DIR] [--code]`:
  - `--rastro-cmd` es un prefijo en JSON (por defecto `["rastro"]`); para Docker, `["docker","run","--rm","-v","DIR:/work:ro","IMG"]`;
  - siempre: `rastro --version` → `rastro V`; `check-migrations migrations/001_clinica.sql --no-config` → código 0, JSON con `outcome == "warn"` y `diagnostico_mascota` `personal`; `report scan.json -f md` y `-f html` → código 0 y salida no vacía;
  - con `--code`: `scan-code code` → código 0 y al menos un hallazgo;
  - con `--python`: en ese intérprete, `importlib.metadata.version(DIST_NAME) == rastro.__version__ == V` (DP7), y `rastro.__file__` está bajo `sysconfig.get_paths()["purelib"]` y fuera de `--forbid-root`;
  - imprime una línea por comprobación y sale con 1 a la primera que falla.
- Job `package` en `ci.yml`:
  - `strategy.matrix`: `os` `ubuntu-latest` y `windows-latest`; `python` `3.11` y `3.13` (DP2); `fail-fast: false`; `permissions: contents: read`; todos los pasos `shell: bash`;
  - venv de build en `$RUNNER_TEMP` con `pip install --require-hashes --no-deps -r requirements/build.lock`; `python -I -m build --no-isolation --outdir "$RUNNER_TEMP/dist"`; `twine check --strict`; `check_dist.py "$RUNNER_TEMP/dist" --rebuild-from-sdist`;
  - venv limpio aparte; instala `"<ruta del wheel>[code]"`; `cd` a un directorio vacío de `$RUNNER_TEMP`; `smoke.py` con `--python`, `--forbid-root "$GITHUB_WORKSPACE"`, `--code` y los fixtures **copiados** a `$RUNNER_TEMP`.

**Criterios de aceptación**
- `tests/ci/test_workflows.py` (sin red; carga cada `.github/workflows/*.yml` con `yaml.safe_load`; aplica a los workflows que existan, también a los que creen T9–T11):
  - todo `run:` que invoque `build` contiene `--no-isolation`;
  - ningún `run:` contiene `--extra-index-url` ni `${{`;
  - todo `pip install -r` de un archivo de `requirements/` lleva `--require-hashes`;
  - casos negativos construidos en la prueba para las tres reglas.
- `scan.json` valida contra `schemas/scan-v4.schema.json` y solo lleva valores sintéticos.
- `test_smoke.py` ejecuta `smoke.py` contra un `rastro` falso (un script de la prueba que imita las salidas) y comprueba que un fallo de `--version` o de `outcome` da código 1; y, si `rastro` está en el `PATH` del `.venv`, una corrida real sin `--python` ni `--code`.
- La suite y el job `tests` existentes no cambian.

**Verificación:**
- `.venv\Scripts\python.exe -m pytest tests/smoke tests/ci` en verde; suite completa en verde.
- `.venv\Scripts\python.exe tests/smoke/smoke.py --fixtures tests/smoke/fixtures --expect-version 0.1.0` → código 0 en Windows.
- Tras integrar el lote y con el sí del propietario al push de la rama, el job `package` en verde en las cuatro combinaciones (CA7). Si el propietario no quiere aún la rama en GitHub, este punto pasa al ensayo de B2 y la aceptación de B1 queda condicionada (ver P3).

**Cierre de B1:** auditoría e integración normales; Claude anota en la bitácora. Sin acción externa.

---

# B2 · Publicable

## Lote 3 · Locks, action e imagen (depende del lote 2)

### Tarea T6 · `image.lock` y `action.lock` (Codex)

**Lecturas del encargo:** spec §6.2.1, §6.3.3, D11, P2, P4; `pyproject.toml`; `requirements/build.lock` (para el pin de hatchling).

**Files**
- Create: `requirements/action.in` (solo `hatchling==<la versión de build.lock>`)
- Create: `requirements/image.lock`
- Create: `requirements/action.lock`
- Create (test): `tests/package/test_runtime_locks.py`

**Criterios de aceptación**
- Comandos (DP5), con la misma `--exclude-newer` que `build.lock` en la primera generación:
  - `uv pip compile pyproject.toml --extra code --extra mysql --extra llm --universal --generate-hashes --python-version 3.12 --exclude-newer <fecha> -o requirements/image.lock`;
  - `uv pip compile pyproject.toml requirements/action.in --universal --generate-hashes --python-version 3.12 --exclude-newer <fecha> -o requirements/action.lock`.
- Ninguno contiene `rastro-cl` ni `rastro` como requisito.
- `test_runtime_locks.py` (sin red, con `packaging`), «locks al día» en la parte que se puede comprobar sin red (DP5):
  - cada dependencia directa de `pyproject.toml` (más los extras `code`, `mysql`, `llm` en `image.lock`) aparece en el lock con una versión que cumple su especificador, evaluando los marcadores para `linux` y `darwin` con Python 3.12;
  - `action.lock` no contiene `semgrep`, `openai` ni `pymysql`, y su `hatchling` es igual al de `build.lock` y al de `action.in`;
  - toda entrada lleva `==` y `--hash`; la cabecera conserva el comando con `--universal --generate-hashes`;
  - casos negativos: un `pyproject` modificado en memoria con una dependencia nueva o un mínimo más alto hace fallar la comprobación.

**Verificación:** `.venv\Scripts\python.exe -m pytest tests/package` en verde.

### Tarea T7 · `action.yml` con la opción S (Codex)

**Lecturas del encargo:** spec §6.3.3 y CA17; `action.yml`; `tests/ci/test_action_yml.py`. Depende solo de la ruta `requirements/action.lock`, fijada en este plan; T6 la crea en el mismo lote.

**Files**
- Modify: `action.yml`
- Modify (test): `tests/ci/test_action_yml.py`

**Criterios de aceptación**
- El paso de instalación queda, exactamente:

  ```
  set -euo pipefail
  "$RASTRO_PYTHON" -I -m venv "$RUNNER_TEMP/rastro-venv"
  "$RUNNER_TEMP/rastro-venv/bin/python" -I -m pip install --disable-pip-version-check --no-input --require-hashes --only-binary=:all: --no-deps -r "$GITHUB_ACTION_PATH/requirements/action.lock"
  "$RUNNER_TEMP/rastro-venv/bin/python" -I -m pip install --disable-pip-version-check --no-input --no-deps --no-build-isolation "$GITHUB_ACTION_PATH"
  ```
- El resto de `action.yml` no cambia (inputs, outputs, `setup-python` por SHA, paso `rastro`).
- `test_action_yml.py`: cambia la lista esperada de líneas de instalación; añade que la primera instalación lleva `--require-hashes`, `--only-binary=:all:` y `--no-deps`, y la segunda `--no-deps` y `--no-build-isolation`; y dos casos negativos (sin `--require-hashes`; sin `--no-build-isolation`).

**Verificación:** `.venv\Scripts\python.exe -m pytest tests/ci/test_action_yml.py` en verde. La comprobación real es `rastro-demo` (tarea del propietario O9).

### Tarea T8 · `Dockerfile`, avisos de terceros y verificación del wheel (Codex)

**Lecturas del encargo:** spec §6.2.3, §6.2.4, CA11, D13, P2, R5. El digest de `python:3.12-slim` (linux/amd64) lo pone Sonnet. Depende solo de la ruta `requirements/image.lock`.

**Files**
- Create: `Dockerfile`
- Create: `.dockerignore`
- Create: `docker/image/verify_wheel.py`
- Create: `docker/image/third_party_notices.py`
- Create (test): `tests/image/test_dockerfile.py`
- Create (test): `tests/image/test_verify_wheel.py`
- Create (test): `tests/image/test_third_party_notices.py`

**Interfaces (Produces)**
- Contexto de build: la raíz del repo con `dist/` (el wheel y `SHA256SUMS` del job `build`). `.dockerignore` excluye todo (`*`) y admite solo `dist/`, `requirements/image.lock`, `docker/image/`, `LICENSE` y `NOTICE`.
- `python -I verify_wheel.py DIST_DIR`: exige un único `*.whl` y que su SHA-256 coincida con su línea de `SHA256SUMS` (formato de `sha256sum`); si no, código 1 con «El SHA-256 del wheel no coincide con SHA256SUMS.». Imprime la ruta relativa del wheel.
- `python -I third_party_notices.py [--check FILE]`: sin `--check`, escribe en stdout, ordenado por nombre normalizado, un bloque por distribución instalada (`importlib.metadata.distributions()`): nombre, versión, licencia (`License-Expression`, si no `License`, si no los clasificadores `License ::`), `https://pypi.org/project/<nombre>/<versión>/#files` como fuente, y el texto de cada archivo de licencia (`License-File` o `*.dist-info/licenses/**`, o `LICENSE*`/`COPYING*` de `dist-info`). Además, por cada biblioteca compartida dentro de un directorio `*.libs/` de `site-packages` (las de `psycopg_binary.libs/`), un bloque con el nombre del archivo y su texto de licencia (DP8). Con `--check FILE`, sale con 1 si alguna distribución instalada o biblioteca empaquetada falta en `FILE` o no tiene texto de licencia.
- `Dockerfile` (una sola etapa; DP9):
  - `FROM python:3.12-slim@sha256:<digest>` con la etiqueta en un comentario;
  - `pip install --no-cache-dir --require-hashes --no-deps -r requirements/image.lock`;
  - `python -I docker/image/verify_wheel.py dist` y `pip install --no-cache-dir --no-deps` de ese wheel, en el mismo `RUN`, para que un hash alterado haga fallar el build;
  - `/usr/share/doc/rastro/` con `LICENSE`, `NOTICE` y `THIRD_PARTY_NOTICES.txt` generado en el build y comprobado con `--check` en el mismo `RUN`;
  - se borran `dist/` y `docker/image/` de la imagen final;
  - usuario `rastro` con uid y gid 10001 y `HOME=/home/rastro` (Semgrep escribe en el home), `USER 10001`, `WORKDIR /work`, `ENTRYPOINT ["rastro"]`;
  - `ARG VERSION`; `LABEL org.opencontainers.image.source="https://github.com/alesobDPL/rastro"`, `.version="$VERSION"`, `.licenses="Apache-2.0 AND CC-BY-4.0"`.

**Criterios de aceptación**
- `test_dockerfile.py` (estático): `FROM` con `@sha256:` de 64 hex; los dos `pip install` con sus banderas exactas; `verify_wheel.py` antes del `pip install` del wheel en el mismo `RUN`; `USER 10001`; `ENTRYPOINT ["rastro"]`; las tres etiquetas OCI; `.dockerignore` con `*` y solo las excepciones de arriba (sin `docs`, `tests`, `eval`, `.env`).
- `test_verify_wheel.py`: hash correcto → 0; hash alterado → 1 con el mensaje exacto; sin `SHA256SUMS`, dos wheels o línea ausente → 1.
- `test_third_party_notices.py`: sobre el entorno actual, la salida contiene `pydantic` y `PyYAML` con texto de licencia, y `--check` de esa misma salida → 0; con una distribución quitada del archivo, o un bloque sin texto, → 1; un directorio `*.libs/` falso con un `.so` sin texto asociado → 1.

**Verificación:** `.venv\Scripts\python.exe -m pytest tests/image` en verde. El build real lo hace la CI en T9.

---

## Lote 4 · Workflows (depende del lote 3)

### Tarea T9 · `ci.yml`: SHA, job `image` y job `locks` (Codex)

**Lecturas del encargo:** spec §6.2.1 (última viñeta), §6.2.3–§6.2.5, CA9, CA11; `.github/workflows/ci.yml`; las interfaces de T6 y T8. SHA de todas las actions, de Sonnet.

**Files**
- Modify: `.github/workflows/ci.yml`
- Create (test): `tests/ci/test_workflow_pins.py`

**Criterios de aceptación**
- Todo `uses:` del archivo, fijado por SHA de 40 con `# vX.Y.Z`. `permissions: contents: read` en la raíz.
- Job `image` (`ubuntu-latest`, sin secretos, sin `push`):
  - construye el wheel como `package` (build.lock, `--no-isolation`), escribe `SHA256SUMS` con `sha256sum` y lo copia a `dist/`;
  - `docker build --platform linux/amd64 --build-arg VERSION=<versión>`;
  - smoke con `smoke.py --rastro-cmd '["docker","run","--rm",…]' --code`;
  - `docker run --rm --entrypoint python IMG -I - --check /usr/share/doc/rastro/THIRD_PARTY_NOTICES.txt < docker/image/third_party_notices.py` → 0;
  - `docker run --rm --entrypoint id IMG -u` → `10001`;
  - **negativo:** altera una cifra de `SHA256SUMS` y exige que `docker build` falle (CA11).
- Job `locks` (`ubuntu-latest`): instala `build.lock` con `--require-hashes` (trae `uv`), vuelve a ejecutar el comando de la cabecera de cada lock y exige `git diff --exit-code requirements/` (DP5).
- `tests/ci/test_workflow_pins.py`: la comprobación de SHA de `test_action_yml.py` (`owner/repo[/path]@[0-9a-f]{40}`) aplicada a cada `uses:` de `.github/workflows/*.yml` y de `action.yml`, con un caso negativo `@v4` (CA9).

**Verificación:** `.venv\Scripts\python.exe -m pytest tests/ci` en verde; tras el push, jobs `tests`, `package`, `image` y `locks` en verde.

### Tarea T10 · `release.yml` (Codex)

**Lecturas del encargo:** spec §6.2.2, §6.2.3 (tags), §9, CA10, CA11; interfaces de T4, T8 y T9. SHA de `actions/checkout`, `actions/setup-python`, `actions/upload-artifact`, `actions/download-artifact` y `pypa/gh-action-pypi-publish`, de Sonnet.

**Files**
- Create: `.github/workflows/release.yml`
- Create (test): `tests/ci/test_release_yml.py`

**Criterios de aceptación**
- `on: push: tags: ["v*"]` y nada más. `permissions: {}` en la raíz; cada job declara los suyos.
- Job `build` (`contents: read`):
  - compara `GITHUB_REF_NAME` con `v` + `__version__` (leído con `python -I` sin importar el paquete, con la misma regex que hatch) y falla con «El tag no coincide con __version__.» si difieren;
  - output `final`: `true` solo si la versión casa con `^\d+\.\d+\.\d+$` (DP10);
  - construye **una vez** con build.lock y `--no-isolation`, `twine check --strict`, `check_dist.py`, escribe `SHA256SUMS`, sube `dist/` como artefacto y exporta `SHA256SUMS` como output multilínea.
- `publish-testpypi`: `needs: build`, `environment: testpypi`, `permissions: id-token: write`; descarga el artefacto, comprueba `SHA256SUMS` contra el output de `build` y publica con `repository-url: https://test.pypi.org/legacy/`.
- `publish-pypi`: `needs: [build, publish-testpypi]`, `if: needs.build.outputs.final == 'true'`, `environment: pypi`, `permissions: id-token: write`; misma comprobación; publica en PyPI.
- `image`: `needs: [build, publish-testpypi, publish-pypi]` con `if: always()` y la condición de DP10 (build y testpypi `success`, y pypi `success` o, solo si no es final, `skipped`); `permissions: contents: read, packages: write`; descarga el artefacto, comprueba `SHA256SUMS` contra el output de `build`, `docker build` del mismo `dist/` (DP11: CLI de Docker, sin actions de terceros), smoke, `--check` de avisos, login en GHCR con `GITHUB_TOKEN` por `env` y `--password-stdin`, y push de `ghcr.io/alesobdpl/rastro:<versión>`; `latest` solo si `final == 'true'`. Output `digest` (`sha256:…`, leído con `docker inspect` tras el push) e impreso en el resumen del job.
- `smoke-rc` (DP14): `needs: [build, image]`, `if: needs.build.outputs.final != 'true'`, `permissions: contents: read, packages: read` (el techo de permisos del workflow llamado), y `uses: ./.github/workflows/post-release-smoke.yml` con `with: version`, `source: testpypi` e `image-digest: ${{ needs.image.outputs.digest }}` (es `with:`, no `run:`). Sin `secrets: inherit`. Para un tag final no corre: la comprobación de PyPI es O15.
  - **Errata (aprobada 2026-12-17, tras auditar E91):** la condición de `smoke-rc` es `${{ !cancelled() && needs.build.result == 'success' && needs.image.result == 'success' && needs.build.outputs.final != 'true' }}`. Sin una función de estado, GitHub aplica `success()` y el `publish-pypi` omitido en una versión no final impide que el job corra. No cambia DP14, O8 ni CA12.
- La subida a PyPI y TestPyPI se queda en `release.yml` (nunca en el workflow llamado), porque el *pending publisher* nombra `release.yml`.
- Ningún `secrets.` salvo `secrets.GITHUB_TOKEN` en `image`; ningún `password:` ni `user:` en el paso de publicación.
- `test_release_yml.py` comprueba todo lo anterior sobre el YAML (incluido que `smoke-rc` usa la ruta local, `source: testpypi`, la condición de no final y ningún `secrets:`) y, con una función pura extraída en la prueba, la decisión de DP10 para `v0.1.0`, `v0.1.0rc1`, `v0.1.0a1`, `v0.1.0b2`, `v0.1.0.dev1` y `v0.1.0.post1`.

**Verificación:** `.venv\Scripts\python.exe -m pytest tests/ci` en verde (incluye `test_workflows.py` y `test_workflow_pins.py` sobre el archivo nuevo).

### Tarea T11 · `post-release-smoke.yml` (Codex)

**Lecturas del encargo:** spec §6.2.6, §6.3.2, CA12, CA14; la interfaz de `smoke.py`; el job `smoke-rc` de T10 (la interfaz `workflow_call` la fija este plan). SHA de `actions/checkout` y `actions/setup-python`, de Sonnet.

**Files**
- Create: `.github/workflows/post-release-smoke.yml`
- Create (test): `tests/ci/test_post_release_smoke.py`

**Criterios de aceptación**
- Dos disparadores con los mismos inputs (DP14): `workflow_call` (lo usa `release.yml` en tags no finales: el ensayo de B2 corre así, porque `workflow_dispatch` solo se puede lanzar si el archivo ya está en la rama por defecto) y `workflow_dispatch` (para `pypi` tras el merge, O15, y para relanzar). Inputs: `version` (obligatorio), `source` (`testpypi` | `pypi`; en `workflow_call`, tipo `string`, validado igual) e `image-digest` (opcional). Los tres pasan por `env:` y se validan en el primer paso: `version` con la regex PEP 440 simple, `image-digest` con `^sha256:[0-9a-f]{64}$`; si no, el job falla con «Input no válido: <nombre>.».
- Ningún job instala desde el checkout. Para tener los fixtures y el lock se usa `actions/checkout` con `sparse-checkout` de `tests/smoke` y `requirements/image.lock` en `$RUNNER_TEMP/smoke-src`, y `smoke.py` corre con `--forbid-root` sobre esa carpeta (P2).
- El checkout disperso usa el ref que dispara el workflow (con `workflow_call`, el commit del tag; con `workflow_dispatch`, el ref elegido), nunca `main` fijo.
- Job `pip-testpypi` (`source == 'testpypi'`, `ubuntu-latest`, Python 3.12): venv limpio; `pip install --require-hashes --no-deps -r image.lock`; después `pip install --no-deps --index-url https://test.pypi.org/simple/ "rastro-cl==<version>"`, con hasta 10 reintentos de 30 s porque el índice tarda en mostrar la subida recién hecha (también en `pip-pypi`); smoke con `--python` y `--code`.
- Job `pip-pypi` (`source == 'pypi'`, matriz `ubuntu-latest`/`windows-latest` × `3.11`/`3.13`): `pip install "rastro-cl[code]==<version>"` desde PyPI; smoke con `--python` y `--code`.
- Job `image` (si hay `image-digest`): `docker pull ghcr.io/alesobdpl/rastro@<digest>` (con login de `GITHUB_TOKEN` y `packages: read` solo si `source == 'testpypi'`, porque el paquete aún es privado; DP12) y smoke con `--rastro-cmd` y `--code`.
- `permissions: contents: read` en la raíz. Ninguna línea con `--extra-index-url` (lo comprueba también `test_workflows.py`).
- `test_post_release_smoke.py` comprueba lo anterior sobre el YAML, incluidos los dos disparadores con los mismos nombres de inputs y que los permisos de cada job no pasan de `contents: read, packages: read` (el techo que da `smoke-rc`).

**Verificación:** `.venv\Scripts\python.exe -m pytest tests/ci` en verde.

---

## Lote 5 · Versión de ensayo (depende del lote 4 y de O1–O5)

### Tarea T12 · `__version__ = "0.1.0rc1"` (Codex)

**Files**
- Modify: `src/rastro/__init__.py`

**Criterios de aceptación:** solo cambia ese literal. Ninguna prueba fija `0.1.0`.

**Verificación:** suite completa en verde; `rastro --version` → `rastro 0.1.0rc1`; `build --no-isolation` + `check_dist.py` → `rastro_cl-0.1.0rc1-…`.

**Ensayo (CA12):** O6–O8. Lo comprueba el job `smoke-rc` de `release.yml`, que llama a `post-release-smoke` con `source=testpypi` y el digest de la imagen rc, en la misma ejecución del tag y sin merge a `main` (DP14). Si falla, el arreglo es un encargo de corrección y un `0.1.0rc2`, nunca reutilizar `rc1` (§9).

**Cierre de B2:** auditoría, integración y bitácora. Con O9 en verde, D22/N6 quedan cerrados (CA17).

---

# B3 · Publicado

## Lote 6 · GIF de la demo (depende del cierre de B2; se puede preparar antes de publicar)

### Tarea T13 · Guion de grabación del GIF (Codex)

**Lecturas del encargo:** spec §6.3.5 (GIF), D8; el fixture `tests/migrations/fixtures/demo/`.

**Files**
- Create: `.github/assets/check-migrations.tape` (guion VHS)
- Create (fixtures): `.github/assets/demo/migrations/001_clinica.sql`, `.github/assets/demo/rastro.yml` (copias sintéticas del fixture de F6)
- Create (test): `tests/unit/test_demo_assets.py`

**Criterios de aceptación**
- El guion se ejecuta desde `.github/assets/demo`, escribe `Output ../check-migrations.gif`, muestra `rastro check-migrations migrations/001_clinica.sql --no-config` y después con `--fail-on sensitive`, sin rutas locales, nombres de usuario ni variables de entorno en pantalla (`Set Shell bash` y un `PS1` fijo).
- `test_demo_assets.py`: el guion no contiene rutas absolutas ni `RASTRO_DB_URL`; si existe `check-migrations.gif`, pesa ≤ 2 MB y empieza por `GIF89a`.

**Verificación:** `.venv\Scripts\python.exe -m pytest tests/unit/test_demo_assets.py` en verde.

**Fuera de Codex, tras T13:** Sonnet graba el GIF con VHS en la rama, si el propietario autoriza descargar VHS (§6.3.5), y lo revisa a mano: solo datos de la demo. El GIF se añade como archivo del lote 7.

## Lote 7 · README final y versión 0.1.0 (depende del lote 6 y del GIF)

### Tarea T14 · README de B3 (Codex)

**Lecturas del encargo:** spec §6.3.5, CA15; `README.md` (sección de métricas completa); el enlace al PR 1 de `rastro-demo` (Sonnet lo pega).

**Files**
- Modify: `README.md`
- Create (test): `tests/unit/test_readme_release.py`

**Criterios de aceptación**
- Tras el párrafo inicial, una tabla «Métricas medidas» con fecha, versión y partición de: reglas en `holdout`, capa IA en `sealed`, escaneo de código y migraciones. Cifras **copiadas** de las secciones actuales (sin medir nada); una frase dice cuál estima mejor una base desconocida, y un enlace a la sección completa.
- El GIF (`https://raw.githubusercontent.com/alesobDPL/rastro/main/.github/assets/check-migrations.gif`) con texto alternativo, y el enlace al PR 1 de `rastro-demo`.
- Sección «Docker»: `docker run --rm -v "$PWD:/work" ghcr.io/alesobdpl/rastro:0.1.0 …`, la recomendación de fijar por digest (sin escribir un digest concreto; DP13), el peso aproximado (R3) y `/usr/share/doc/rastro/`.
- La action en el README dice que instala con hashes desde `requirements/action.lock`.
- El párrafo de estado de la línea 5 se reduce a lo vigente.
- `test_readme_release.py`: la tabla tiene las cuatro filas y las columnas fecha, versión y partición; el GIF y el enlace al PR existen; cada cifra de la tabla aparece también en su sección (para no desalinear); `test_readme.py` sigue en verde.

**Verificación:** `.venv\Scripts\python.exe -m pytest tests/unit/test_readme.py tests/unit/test_readme_release.py` en verde.

### Tarea T15 · `__version__ = "0.1.0"` (Codex)

**Files**
- Modify: `src/rastro/__init__.py`

**Verificación:** suite completa y `ruff` en verde; `rastro --version` → `rastro 0.1.0`; `check_dist.py` sobre un build nuevo → 0.

**Fuera de Codex, tras el lote 7 (antes de publicar):**
- **Reproducibilidad (CA16, D14):** Sonnet ejecuta la evaluación **sin IA** de `dev` y `holdout` con los comandos del README y compara con la tabla. Si una cifra cambia, se informa al propietario y no se toca el README sin su sí.
- **Revisión final** de la rama por el subagente Opus; correcciones como encargos.

## Lo que depende de haber publicado

| Ya preparado antes de publicar | Solo después de O12–O13 |
| --- | --- |
| `post-release-smoke.yml` (T11, B2), GIF (T13), README (T14), `0.1.0` (T15), reproducibilidad, nota de arquitectura (borrador), `rastro-demo` con el SHA nuevo (O9, B2) | Correr `post-release-smoke` con `source=pypi` y el digest de `0.1.0` (CA14), ver la página de PyPI (CA15), hacer pública la imagen (O14), la Release (O17), cerrar la nota de arquitectura y la bitácora |

**Fuera de Codex, al final:** Claude escribe `docs/arquitectura/publicacion.md`, su enlace en `docs/arquitectura/README.md`, la bitácora, el estado y la hoja de ruta (§6.3.7).

---

## Tareas del propietario y pasos irreversibles

Ninguna es un encargo. Van en este orden; cada una dice qué desbloquea. Las marcadas ⚠ son irreversibles (§9) y necesitan un sí explícito en ese momento.

| # | Cuándo | Tarea | Desbloquea |
| --- | --- | --- | --- |
| O0 | Tras integrar el lote 0 | Sí para reinstalar el `.venv` (§ Comandos) | Pruebas locales con `rastro-cl` |
| O0b | Tras el lote 2 (opcional) | Sí al push de `feat/publicacion` para correr `package` en GitHub | CA7 antes de B2 (P3) |
| O1 | Tras el lote 4 | Crear cuentas de PyPI y TestPyPI con 2FA | O2 |
| O2 | Tras O1 | *Pending publisher* en las dos: repo `alesobDPL/rastro`, workflow `release.yml`, entorno `testpypi` (TestPyPI) y `pypi` (PyPI) | Publicar con OIDC |
| O3 | Tras el lote 4 | Entornos de GitHub `testpypi` y `pypi`: él como revisor obligatorio; en *Deployment branches and tags*, «Selected branches and tags» con una regla de **tag** `v*` (una regla de rama no deja pasar el tag); sin secretos | Jobs de publicación |
| O4 | Opcional | Regla que proteja los tags `v*` | — |
| O5 | Justo antes de O6 | Comprobar que `rastro-cl` sigue libre en TestPyPI y PyPI (R1); si no, **parar** (P3 del spec) | T12 y ensayo |
| O6 ⚠ | Tras T12 integrado | Sí al push de la rama y del tag `v0.1.0rc1` | `release.yml` |
| O7 ⚠ | Durante `release.yml` | Aprobar el entorno `testpypi` (sube `0.1.0rc1`, no reutilizable) | Imagen rc y ensayo |
| O8 | Tras O7 | Revisar el resultado del job `smoke-rc` de `release.yml` (corre solo, sin aprobación aparte; si falla por la demora del índice, «Re-run failed jobs» con su sí) | CA12, cierre de B2 |
| O9 | Tras O6 | Sí al push en `rastro-demo` con el SHA nuevo; el PR 1 (o uno nuevo) vuelve a pasar | CA17, D22/N6 |
| O10 | Tras el lote 7, la reproducibilidad y la revisión final | Sí al merge de `feat/publicacion` en `main` | O11 |
| O11 | Justo antes de O12 | Comprobar otra vez que `rastro-cl` sigue libre en PyPI (R1) | O12 |
| O12 ⚠ | Tras O10 y O11 | Sí al push de `main` y del tag `v0.1.0` | `release.yml` |
| O13 ⚠ | Durante `release.yml` | Aprobar `testpypi` y después `pypi` (dos pasos separados) | CA13 |
| O14 ⚠ | Tras el job `image` | Hacer público el paquete de GHCR y vincularlo al repo | CA13, smoke de la imagen sin login |
| O15 | Tras O14 (el archivo ya está en `main` desde O10) | Sí para lanzar `post-release-smoke` por `workflow_dispatch` sobre `main` con `source=pypi` y el digest de `0.1.0` | CA14 |
| O16 | Tras O13 | Revisar la página de PyPI (GIF, enlaces) | CA15 |
| O17 | Tras O15 | Crear la GitHub Release `v0.1.0`, o dar el sí para crearla | Cierre de F7 |

Si una subida falla a medias, no se reintenta la misma versión en ningún índice donde ya exista: parche `0.1.1` con su sí (§9).

## Cobertura de criterios de aceptación

| CA | Tareas | Verificación |
| --- | --- | --- |
| CA1 | T1, T4, T5 | job `package` (build, `twine check --strict`) |
| CA2 | T4 | `check_dist.py` (datos y `licenses/`) |
| CA3 | T1, T4 | `check_dist.py --rebuild-from-sdist` |
| CA4 | T1 | `test_metadata.py` (METADATA del wheel) |
| CA5 | T1, T2, T5 | `test_metadata.py`, `test_cli_version.py`, `smoke.py --python` |
| CA6 | T2, T3 | `test_install_messages.py`, `test_readme.py` |
| CA7 | T5 | job `package` en las cuatro combinaciones |
| CA8 | T3 | `test_readme.py` |
| CA9 | T9 | `test_workflow_pins.py` |
| CA10 | T10, O3 | `test_release_yml.py`; ajustes del repo sin secretos (propietario) |
| CA11 | T8, T9, T10 | `tests/image`, job `image` (con el negativo del hash) |
| CA12 | T10, T11, T12, O6–O8 | job `smoke-rc` de `release.yml` (`workflow_call`, `testpypi`); `test_workflows.py`, `test_release_yml.py` |
| CA13 | O12–O14 | PyPI y GHCR |
| CA14 | T11, O15 | `post-release-smoke` `pypi` |
| CA15 | T13, T14, O16 | `test_readme_release.py`; página de PyPI |
| CA16 | Sonnet | evaluación sin IA, comparada |
| CA17 | T6, T7, O9 | `test_action_yml.py`, `test_runtime_locks.py`, `rastro-demo` |

## Decisiones del plan

Margen del arquitecto, **Propuestas**. Ninguna cambia D1–D14 ni P1–P4.

- **DP1 · Orden.** B1 en tres lotes porque los mensajes (T2), el README (T3) y el lock (T4) dependen de la constante y los metadatos de T1, y el job de la CI (T5) de los tres. T7 y T8 dependen de T6 solo por la ruta del lock, fijada aquí, como el fixture compartido de F6.
- **DP2 · Versiones de Python.** Mínima 3.11 y «la más reciente que soporten las dependencias» = **3.13**, la comprobada en §4 con Semgrep. Los clasificadores declaran 3.11–3.13 (3.12 la prueban la imagen, la action y el ensayo). Subir a 3.14 es un cambio aparte.
- **DP3 · Mensajes.** Se construyen con f-strings sobre `DIST_NAME`. Se incluye el de la capa IA, que el spec no lista (R-P1), porque cumple el objetivo 3 y hoy solo funciona desde un clon.
- **DP4 · Enlaces del README.** Apuntan a `main`, no al tag: en GitHub se mantienen vivos. En TestPyPI (rc) el GIF no existe aún; es aceptable.
- **DP5 · Locks.** `--exclude-newer` hace la regeneración determinista; la prueba sin red cubre dependencias directas y especificadores, y el job `locks` de la CI (con red) regenera y compara byte a byte. Juntos cumplen «locks al día» (§6.2.1). `uv` entra en `build.lock` para que la CI lo instale con hash.
- **DP6 · «Wheel idéntico en contenido»** (CA3): mismos nombres y bytes en todos los miembros salvo `RECORD`.
- **DP7 · `importlib.metadata`.** La prueba `version("rastro-cl") == __version__` corre en `smoke.py` sobre el wheel instalado, no en la suite: los worktrees de Codex usan un `.venv` con la distribución vieja (R-P2). En la suite, `test_metadata.py` compara la `Version` del `METADATA` construido.
- **DP8 · Bibliotecas empaquetadas.** El generador falla cerrado si una biblioteca de `*.libs/` no tiene texto de licencia. Si el wheel de `psycopg-binary` no los trae, sus textos se versionan en `docker/image/licenses/<archivo>.txt` con su origen (P4). **Enmendado por E1.4** (2026-12-16).
- **DP9 · Imagen de una etapa.** Sin etapa de build: no hay nada que compilar, y el wheel y los scripts se borran en la misma capa donde se usan.
- **DP10 · Tag final.** `final` solo si la versión es `X.Y.Z`. Cualquier otro sufijo (`rc`, `a`, `b`, `.dev`, `.post`) se trata como no final: no publica en PyPI ni mueve `latest`. `image` espera a `publish-pypi` en los finales, para que GHCR no se adelante a PyPI.
- **DP11 · Docker sin actions de terceros.** `docker build`/`login`/`push` por CLI: menos actions que fijar y auditar.
- **DP12 · Pull de la imagen rc.** El paquete de GHCR es privado hasta O14: el ensayo hace login con `GITHUB_TOKEN`; la comprobación de `0.1.0` (O15), sin login, como un usuario.
- **DP14 · Smoke del ensayo como workflow reutilizable.** GitHub solo deja lanzar `workflow_dispatch` si el archivo está en la rama por defecto, y el ensayo de B2 es anterior al merge (O10). Por eso `release.yml` llama a `post-release-smoke.yml` con `workflow_call` en tags no finales (la referencia local resuelve al mismo commit del tag), y `workflow_dispatch` queda para `pypi` tras el merge (O15), como pide §6.3.2 («lanzado a mano»). El spec no dice cómo se lanza el ensayo (§6.2.6), así que no hay contradicción. Revisado lo demás con la misma clase de límite: el push de un tag usa el `release.yml` del commit del tag (no hace falta merge); `rastro-demo` puede fijar el SHA de una rama ya subida (O6 antes de O9); las reglas de los entornos deben admitir **tags** `v*` («Selected branches and tags»), no solo ramas (O3); el workflow llamado no puede pedir más permisos que el job que lo llama; el paquete de GHCR que crea `GITHUB_TOKEN` queda privado y ligado al repo por la etiqueta `org.opencontainers.image.source`, y por eso el pull rc con `GITHUB_TOKEN` funciona hasta O14.
- **DP13 · Digest en el README.** No se escribe un digest concreto: el README de PyPI queda congelado en la subida y el digest se conoce después. Se explica cómo obtenerlo.

## Riesgos del plan

- **R-P1 · Mensaje de la capa IA.** El spec (§4) no lista `openai_client.py`, que dice `pip install -e ".[llm]"`. El plan lo cambia (DP3) y cambia su prueba.
- **R-P2 · `.venv` y worktrees.** Al pasar de `rastro` a `rastro-cl`, el `.venv` compartido conserva la distribución vieja; `pip install -e` desde un worktree reapuntaría el `.venv` de todos. Por eso DP7 y el paso O0 de Sonnet. Hasta O0, las pruebas que construyen el wheel pueden dar `skip` con un hatchling < 1.27.
- **R-P3 · Sin red para Codex.** Generar locks exige PyPI (P1). Todo lo que necesita Docker, red o `bash` se verifica en la CI, después de un push que decide el propietario (P3).
- **R-P4 · Licencias empaquetadas** (R5 del spec). Si `psycopg-binary` o Semgrep no traen los textos de sus bibliotecas internas, hay que obtenerlos fuera del sandbox (P4). **Enmendado por E1.4** (2026-12-16).
- **R-P5 · Anclas en PyPI.** Las anclas `#…` pueden no funcionar en PyPI (R2); se verifican en O16.
- **R-P7 · Demora del índice.** TestPyPI y PyPI pueden tardar en servir una versión recién subida; `smoke-rc` corre justo después. Mitigado con reintentos (T11) y relanzando el job (O8).
- **R-P6 · Windows y Semgrep** (R7). El job `package` en `windows-latest` es la primera comprobación de `scan-code` fuera del checkout en un runner limpio de Windows.

## Preguntas para el propietario

Las cuatro recomendaciones quedaron **Aprobadas** el 2026-12-16 junto con el plan.

- **P1 · Quién genera los locks.** Codex no tiene red a PyPI. **Recomendación:** antes de lanzar T4 y T6, que Sonnet escriba los `.in` de cada tarea, genere sus locks con `uv pip compile` (los comandos de T4 y T6) y los commitee en `feat/publicacion`; en esos encargos `.in` y locks son lectura, no entrega, y Codex escribe y pasa las pruebas sobre ellos. `uv` no está instalado en este equipo: instalarlo necesita el sí del propietario en su momento.
- **P2 · «Sin checkout» del ensayo y de `post-release-smoke`.** El spec (§6.2.6.1) pide instalar desde `image.lock` «sin checkout», pero el lock y los fixtures están en el repo. **Recomendación:** checkout disperso solo de `tests/smoke` y `requirements/image.lock` en otra carpeta, que nunca se instala, con la comprobación de que `rastro.__file__` está en `site-packages`.
- **P3 · Push de la rama antes de B2.** CA7 (job `package`) solo se ve en GitHub. **Recomendación:** dar el sí a O0b tras el lote 2, para descubrir los errores de empaquetado en B1 y no en el ensayo.
- **P4 · Textos de licencia de las bibliotecas internas.** **Recomendación:** si el job `image` los echa en falta, que Sonnet los obtenga de las fuentes oficiales con su permiso y se versionen en `docker/image/licenses/` (DP8).

## Lotes

| Lote | Tareas | Archivos que tocan | Pruebas existentes que cambia | Depende de |
| --- | --- | --- | --- | --- |
| 0 | T1 | `pyproject.toml`, `src/rastro/__init__.py`, `LICENSE`, `NOTICE`, `tests/unit/test_metadata.py`, `tests/unit/test_packaging.py` | `tests/unit/test_packaging.py` (`minversion="1.27"`) | — |
| 1 | T2, T3, T4 | T2: `src/rastro/cli.py`, `src/rastro/code/command.py`, `src/rastro/code/runner.py`, `src/rastro/llm/openai_client.py`, `tests/unit/test_install_messages.py`, `tests/unit/test_cli_version.py`, `tests/unit/code/test_command.py`, `tests/unit/test_cli_engines.py`, `tests/unit/llm/test_openai_client.py` · T3: `README.md`, `tests/unit/test_readme.py` · T4: `requirements/build.in`, `requirements/build.lock`, `tests/package/check_dist.py`, `tests/package/test_check_dist.py`, `tests/package/test_build_lock.py` | T2: `tests/unit/code/test_command.py`, `tests/unit/test_cli_engines.py`, `tests/unit/llm/test_openai_client.py` (texto de los mensajes de instalación) | 0 |
| 2 | T5 | `.github/workflows/ci.yml`, `tests/smoke/smoke.py`, `tests/smoke/fixtures/**`, `tests/smoke/test_smoke.py`, `tests/ci/test_workflows.py` | — | 1 |
| 3 | T6, T7, T8 | T6: `requirements/action.in`, `requirements/image.lock`, `requirements/action.lock`, `tests/package/test_runtime_locks.py` · T7: `action.yml`, `tests/ci/test_action_yml.py` · T8: `Dockerfile`, `.dockerignore`, `docker/image/verify_wheel.py`, `docker/image/third_party_notices.py`, `tests/image/test_dockerfile.py`, `tests/image/test_verify_wheel.py`, `tests/image/test_third_party_notices.py` | T7: `tests/ci/test_action_yml.py` (líneas del paso de instalación y casos negativos nuevos) | 2 (cierre de B1) |
| 4 | T8b, T9, T10, T11 (E1) | T8b: `docker/image/third_party_notices.py`, `tests/image/test_third_party_notices.py`, `tests/image/test_bundled_manifest.py`, borra `docker/image/licenses/psycopg_binary.libs/*` · T9: `.github/workflows/ci.yml`, `tests/ci/test_workflow_pins.py` · T10: `.github/workflows/release.yml`, `tests/ci/test_release_yml.py` · T11: `.github/workflows/post-release-smoke.yml`, `tests/ci/test_post_release_smoke.py` | T8b: `tests/image/test_third_party_notices.py` (marcador `component` en vez de `library`) | 3 y S1 en `feat/publicacion` |
| 5 | T12 | `src/rastro/__init__.py` | — | 4 y O1–O5 |
| 6 | T13 | `.github/assets/check-migrations.tape`, `.github/assets/demo/**`, `tests/unit/test_demo_assets.py` | — | 5 y cierre de B2 (O6–O9) |
| 7 | T14, T15 | T14: `README.md`, `tests/unit/test_readme_release.py`, `.github/assets/check-migrations.gif` (lo graba Sonnet) · T15: `src/rastro/__init__.py` | — | 6 y el GIF |

Notas:
- Lotes 0, 2, 5 y 6 tienen una sola tarea porque todo lo demás depende de ellas o de lo externo.
- `test_workflows.py` (T5) y `test_workflow_pins.py` (T9) se aplican a todo `*.yml` de `.github/workflows/`, así que en el lote 4 cada tarea debe cumplirlos con su propio archivo; no comparten archivos.
- T6 genera los locks con la `--exclude-newer` de `build.lock`, para que el `hatchling` sea el mismo.
- T10 y T11 siguen en el mismo lote sin compartir archivos: `smoke-rc` (T10) depende solo de la ruta y los inputs de `post-release-smoke.yml`, fijados en este plan (DP14). La revisión del lote comprueba que coinciden.
- Con E1 el lote 4 tiene cuatro tareas y el máximo es de tres encargos en paralelo: la cuarta se lanza cuando termine una.

## Dependencias nuevas

- `build`, `hatchling` (ya era el backend, ahora fijado), `twine` y `uv`: herramientas de build y de locks, solo en `requirements/build.lock`; no son dependencias de `rastro-cl` ni de `[dev]`.
- Sin dependencias nuevas de ejecución. `pyproject.toml` no añade ninguna a `dependencies` ni a los extras.

---

## Enmienda E1 · Componentes nativos empaquetados (**Aprobado** 2026-12-16)

Desarrolla el [ajuste del spec](../specs/2026-12-16-publicacion-licencias-terceros-design.md), cuyas decisiones (alternativa A, DL1–DL5) aprobó el propietario el 2026-12-16. Esta enmienda es **Propuesta** hasta su sí. No cambia D1–D14 ni P1–P4. Dos ajustes de detalle respecto al §5.1 de ese spec, con el mismo efecto: el nombre del texto se deriva de `project` y `version` en vez de ir en una columna `texto`, y el inventario es una opción del generador (`--inventory`) en vez de un script aparte (con `python -I`, un script no puede importar otro de su carpeta).

### E1.1 · Formato de los datos (contrato entre S1 y T8b)

Todo bajo `docker/image/licenses/`. Solo se admiten estas entradas; cualquier otra (archivo o carpeta) es un error:

| Entrada | Contenido |
| --- | --- |
| `bundled.csv` | Manifiesto de componentes (abajo) |
| `dists/<distribución>.txt` | Igual que hoy: texto de una distribución sin licencia propia en `dist-info` |
| `projects/<project>-<version>.txt` | Texto de licencia de un proyecto de origen, compartido por todos sus componentes |
| `extra/<distribución>.txt` | Aviso adicional que se **añade** al bloque de esa distribución, tenga o no texto propio |

`<distribución>` es siempre el nombre normalizado: `re.sub(r"[-_.]+", "-", nombre).lower()` (`semgrep`, `psycopg-binary`, `cffi`).

**Componente empaquetado.** Bajo cada raíz (`purelib` y `platlib`, o cada `--path`), recursivamente, todo archivo regular cuyos 4 primeros bytes son `\x7fELF` y cuyo nombre **no** casa con `^[A-Za-z0-9_]+\.(cpython-[0-9]+[A-Za-z0-9_-]*|abi3)\.so$` (módulo de extensión de Python). Se decide por contenido y nombre, no por carpeta ni por la plataforma que ejecuta el script. Con las 83 ruedas de `image.lock` salen exactamente 41: 26 de `semgrep/bin/libs/`, `semgrep/bin/semgrep-core` y 14 de `psycopg_binary.libs/`. Comprobado el 2026-12-16 sobre las ruedas: ningún otro ELF queda fuera del patrón. El módulo de `tomli`, cuyo nombre empieza por cifra, sí casa.

**`bundled.csv`**
- UTF-8 sin BOM, fin de línea LF, separador `,`, dialecto por defecto de `csv` (comillas dobles solo si un campo lleva coma, comilla o salto de línea; ninguno debería).
- Cabecera exacta, en este orden: `distribution,path,sha256,project,version,license,source`.
- Una fila por componente. Las filas van ordenadas por `path` (orden de cadenas de Python) y sin `path` repetido.
- `distribution`: nombre normalizado de la distribución que lista el archivo en su `RECORD`.
- `path`: ruta relativa a la raíz de `site-packages` tal como queda instalada y como la escribe el `RECORD` instalado. Separador `/`, sin `./`, sin `..` y sin `/` inicial. Para Semgrep se quita el prefijo de la rueda `semgrep-1.189.0.data/purelib/`: `semgrep/bin/libs/libm.so.6`, `semgrep/bin/semgrep-core`, `psycopg_binary.libs/libpq-<hash>.so.<n>`.
- `sha256`: 64 hexadecimales en minúscula del contenido del archivo.
- `project`: `^[a-z0-9][a-z0-9._+-]*$` (`glibc`, `gcc`, `krb5`, `openssl`, `tree-sitter`, `semgrep-core`).
- `version`: versión de origen, no la del paquete de la distribución: `^[A-Za-z0-9][A-Za-z0-9._+~-]*$` (`2.34`, `11.5.0`, `3.5.9`, `0.26`, `1.189.0`).
- `license`: expresión SPDX, no vacía.
- `source`: una o más URL `https://`, separadas por un espacio. Para los ocho componentes copyleft (DL3), el SRPM exacto de AlmaLinux y el tarball de origen; para los demás basta una.

**Texto de cada componente:** `projects/<project>-<version>.txt`, derivado de su fila (`projects/glibc-2.34.txt`, `projects/gcc-11.5.0.txt`). Si falta → error. Un texto de `projects/` que ninguna fila usa → error.

**Formato de todo texto** (`dists/`, `projects/` y `extra/`; extiende el de hoy y lo sigue admitiendo):
1. Una o más líneas seguidas `Origen: https://…`, cada una con la expresión regular actual. Una por archivo de origen: GCC lleva dos (COPYING3 y COPYING.RUNTIME) y GMP dos (COPYING.LESSERv3 y COPYINGv2).
2. Exactamente una línea en blanco.
3. Cuerpo no vacío. Con varios archivos, sus textos van en el orden de las líneas `Origen:`, cada uno precedido de una línea `==> <nombre del archivo original> <==`. Es una convención de S1; el generador no la valida.

### E1.2 · Tarea S1 · Datos de licencia de los componentes (Sonnet, antes del lote 4)

Con el permiso de descarga que el propietario dio el 2026-12-16 (solo textos de licencia y, si hace falta, el tarball de libev).

- Escribe `projects/` con los textos de los 19 proyectos del §3 del spec, en la versión exacta, desde el tag del repo de origen o el tarball. Añade los de `psycopg_binary.libs/`, ya versionados, pasados a este formato y nombre. Escribe también `projects/semgrep-core-1.189.0.txt`, con los componentes estáticos del §2.5 del spec, sus licencias, su fuente y la advertencia de que la lista no es exhaustiva (DL4).
- Escribe `extra/cffi.txt` (libffi), `extra/cryptography.txt` (OpenSSL) y `extra/openai.txt` (el `LICENSE` de `_vendor/httpx_aiohttp`) (DL5). El residuo de crates de Rust se declara en `extra/` de `pydantic-core`, `jiter`, `rpds-py` y `cryptography`, tomado del SBOM CycloneDX que cada rueda instala (`<nombre>-<versión>.dist-info/sboms/`), con `Origen: https://pypi.org/project/<nombre>/<versión>/` y el nombre, la versión y la licencia declarada de cada crate, sin reproducir sus textos.
- Escribe `bundled.csv` con las 41 filas, con `sha256` calculado sobre las ruedas ya descargadas.
- Confirma la licencia de cada fila con el texto obtenido. Si alguna difiere de la tabla del spec (RL1), la corrige aquí y lo anota en la bitácora.
- **Migración, para que la rama no quede rota:** S1 **solo añade** archivos y **no borra** `docker/image/licenses/psycopg_binary.libs/`. El generador actual solo lee `dists/<nombre>.txt` y `<carpeta>.libs/<base>.txt` e ignora lo demás, así que tras el commit de S1 el `--check` y el `Dockerfile` siguen como antes. Los 13 textos viejos se borran en la entrega de T8b, en el mismo commit de integración que cambia el generador. No hay ningún commit en que el generador nuevo vea la carpeta vieja ni en que el viejo pierda sus textos.
- **Fin de línea:** S1 añade `.gitattributes` con `docker/image/licenses/** text eol=lf`, para que los textos y `bundled.csv` salgan con LF aun con `core.autocrlf=true`.
- **Hecho** el 2026-12-16 en `feat/publicacion` (`2b37ffe`, sin push): 41 filas, 28 textos en `projects/` y 6 en `extra/`; la comprobación del punto siguiente dio 0 errores.
- **Verificación de S1:** la de T8b. Hasta que exista el generador nuevo, S1 solo comprueba que hay 41 filas, ordenadas, que cada `sha256` coincide con el miembro de la rueda y que cada texto cumple E1.1.

### E1.3 · Tarea T8b · Generador generalizado (Codex, lote 4)

**Lecturas del encargo:** spec de F7 §6.2.4, CA11; spec del ajuste §2, §5.1; E1.1 completo (se copia al encargo); `docker/image/licenses/` tal como lo deja S1.

**Files**
- Modify: `docker/image/third_party_notices.py`
- Modify (test): `tests/image/test_third_party_notices.py`
- Create (test): `tests/image/test_bundled_manifest.py`
- Delete: los 13 archivos de `docker/image/licenses/psycopg_binary.libs/`
- Lectura, no entrega: `docker/image/licenses/bundled.csv`, `projects/`, `extra/`, `dists/`

**Interfaces**
- Línea de comandos sin cambios: `python -I third_party_notices.py [--path DIR]... [--licenses-dir DIR] [--check FILE]`. El `Dockerfile` y el job `image` de T9 no cambian. Se añade `--inventory`: imprime CSV con cabecera `distribution,path,sha256,debuglink`, una fila por componente ordenada por `path`, con el nombre de la sección `.gnu_debuglink` (vacío si no tiene o si el ELF no es de 64 bits little-endian). `distribution` queda vacío si ningún `RECORD` lo lista. Solo lee archivos, sale con 0 y no exige `--licenses-dir`.
- Bloques de salida, en este orden: distribuciones (como hoy) y después componentes, ordenados por `path`. Un bloque de componente:
  ```
  #### rastro-notices: component <path>
  Distribución: <Nombre> <versión>
  SHA-256: <sha256>
  Proyecto: <project> <version>
  Licencia: <license>
  Fuente: <source>
  Origen: <…>            (una línea por cada Origen del texto)
  #### rastro-notices: text projects/<project>-<version>.txt
  <cuerpo>
  ```
  El marcador `library` desaparece. Un `extra/<d>.txt` añade, al final del bloque de su distribución, sus líneas `Origen:` y `#### rastro-notices: text extra/<d>.txt` con su cuerpo. Un texto de `dists/` imprime todas sus líneas `Origen:`.
- `--check FILE`: como hoy, pero exige un bloque `component <path>` con texto por cada componente instalado, en vez de los bloques `library`.
- Mensajes de error (una línea cada uno, en stderr, salida 1 y nada en stdout):
  - `Falta fila en bundled.csv: <path> (distribución <d>, sha256 <hex>)`
  - `Componente sin distribución en RECORD: <path>`
  - `SHA-256 distinto en bundled.csv: <path>`
  - `Distribución distinta en bundled.csv: <path>`
  - `Fila de bundled.csv sin componente instalado: <path>`
  - `bundled.csv inválido: <motivo>` (cabecera, columnas, orden, repetidos, campo que no casa con E1.1)
  - `Falta texto de licencia: <etiqueta> (añade <ruta relativa>)` (el formato de hoy, también para `projects/`)
  - `Texto sin uso en projects/: <archivo>`
  - `Aviso adicional de una distribución no instalada: extra/<archivo>`
  - `Archivo no admitido en el directorio de licencias: <ruta relativa>`

  Sin `--licenses-dir`, cada componente da `Falta fila…`. Así la prueba del entorno instalado sigue generando sus complementos a partir de los mensajes, sea cual sea la versión de Semgrep del `.venv`.

**Criterios de aceptación** (fixtures sintéticos en `tmp_path`: archivos que empiezan por `\x7fELF` y, cuando hace falta, una cabecera ELF64 mínima con `.gnu_debuglink`; distribuciones falsas con su `RECORD`; nada se ejecuta)
- Un ELF en `pkg/bin/libs/libx.so.1` sin fila → 1 con `Falta fila…`. El mismo caso fuera de cualquier `*.libs/`, y un ELF sin extensión (ejecutable) → 1.
- `m.cpython-312-x86_64-linux-gnu.so`, `m.abi3.so` y `0abc__mypyc.cpython-312-x86_64-linux-gnu.so` con cabecera ELF no se exigen. `libfoo.so` sí. Un `.so` que no es ELF no se exige.
- Fila con `sha256` o `distribution` distintos → 1 con su mensaje y la ruta. Fila de más → 1. Componente que no está en ningún `RECORD` → 1.
- `bundled.csv` con la cabecera en otro orden, con BOM, desordenado, con `path` repetido, con `path` que tiene `..` o `\`, o con `sha256` en mayúsculas → 1 con `bundled.csv inválido`.
- Texto con dos líneas `Origen:` → válido, y las dos aparecen en el bloque. `Origen:` con `http://`, sin línea en blanco o sin cuerpo → 1. Texto de `projects/` sin usar, `extra/` de una distribución no instalada o una carpeta `psycopg_binary.libs/` en el directorio de licencias → 1.
- Caso completo → 0. `--check` de esa salida → 0, y con un bloque `component` quitado o sin texto → 1. El texto de `extra/` aparece además del propio de la distribución.
- `--inventory` sobre el fixture imprime la cabecera, `path`, `sha256`, dueño y el debuglink del ELF con cabecera, y sale con 0.
- Las pruebas de hoy se adaptan a `component` y siguen cubriendo distribuciones, `dists/` y `test_installed_environment`. Esta última construye filas y textos a partir de los mensajes `Falta fila…` y `Falta texto…`.
- `test_bundled_manifest.py` (estático, sobre los datos reales del repo): `bundled.csv` cumple E1.1 (cabecera, orden, campos), cada fila tiene su texto en `projects/` y es válido, no sobra ningún texto, las entradas del directorio son solo las admitidas y existen las 41 filas con las rutas de `semgrep/bin/` y `psycopg_binary.libs/`. Es la prueba que detecta si S1 y T8b no coinciden.

**Verificación:** `.venv\Scripts\python.exe -m pytest tests/image` en verde, en Windows y en Linux. Tras integrar, Sonnet, con el sí del propietario, instala las ruedas ya descargadas en una carpeta aparte sin ejecutar código de ellas: `pip install --no-index --find-links <ruedas> --no-deps --require-hashes --target DIR --platform manylinux_2_34_x86_64 --python-version 3.12 --only-binary=:all: -r requirements/image.lock`. Después ejecuta el generador con `--path DIR --licenses-dir docker/image/licenses` → 0, y `--check` de su salida → 0. Comprueba también que, con una fila de Semgrep quitada de una copia del manifiesto, el resultado es 1. La comprobación final es el job `image` (T9).

### E1.4 · Ajustes de T9, DP8, R-P4, P4 y del lote 4

- **T9** (se añade a sus criterios; su interfaz no cambia): el `--check` dentro de la imagen cubre los 41 componentes. Si el humo con `--code` falla por `libm.so.6` o `libresolv.so.2` de Semgrep (RL4 del spec del ajuste), el lote se para y se consulta. No se borra ninguna biblioteca de Semgrep sin decisión.
- **DP8** (enmienda): el generador falla cerrado con todo ELF empaquetado que no sea módulo de extensión, esté en la carpeta que esté, fijado por SHA-256 en `docker/image/licenses/bundled.csv`, con su texto en `projects/` (E1.1). La regla de `*.libs/` y `docker/image/licenses/<archivo>.txt` queda sustituida.
- **R-P4** (enmienda): quedan dos residuos documentados. Uno son los componentes estáticos de `semgrep-core`, `cffi`, `cryptography` y los crates de Rust (DL4). El otro, que los enlaces a los SRPM dependen de que AlmaLinux los mantenga (RL3). Las copias en la Release quedan **Pendientes**, antes de B3 (DL3). Cada subida de Semgrep o de `psycopg-binary` rompe el job `image` por SHA-256: hay que repetir `--inventory` y S1 con las ruedas nuevas.
- **P4:** se cumple con S1.
- **Lote 4** (sustituye la fila del lote 4 de § Lotes al aprobarse):

| Lote | Tareas | Archivos que tocan | Pruebas existentes que cambia | Depende de |
| --- | --- | --- | --- | --- |
| 4 | T8b, T9, T10, T11 | T8b: `docker/image/third_party_notices.py`, `tests/image/test_third_party_notices.py`, `tests/image/test_bundled_manifest.py`, borra `docker/image/licenses/psycopg_binary.libs/*` · T9, T10, T11: como en § Lotes | T8b: `tests/image/test_third_party_notices.py` (marcador `component` en vez de `library`) | 3 y S1 integrada en `feat/publicacion` |

T8b no comparte archivos con T9–T11. T9 depende de T8b solo en la CI: el job `image` usa el generador nuevo una vez integrado el lote entero.
