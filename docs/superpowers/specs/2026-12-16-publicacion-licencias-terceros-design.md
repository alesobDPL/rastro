# F7 · Licencias de las bibliotecas que Semgrep trae dentro (ajuste)

[Volver a specs](README.md) · [Spec de F7](2026-12-16-publicacion-design.md) · [Plan de F7](../plans/2026-12-16-publicacion.md)

Estado: **Aprobado** 2026-12-16 por el propietario: las recomendaciones de §6 (decisiones de §9) y la descarga de los textos de §7 (tarea S1). Los cambios al plan de §7 se aprueban con el plan. No modifica el texto **Aprobado** del spec ni del plan de F7: lo completa. **No es asesoría legal** (R5 del spec): donde se habla de obligaciones de una licencia, se dice qué está comprobado y qué es supuesto.

## 1. Problema

La imagen pública exige avisos de todo lo que redistribuye (objetivo 5, §6.2.4, CA11, D13). El generador `docker/image/third_party_notices.py` (rama `feat/publicacion`, E88) falla cerrado para:

- cada distribución instalada (texto propio de `dist-info` o complemento `dists/<nombre>.txt`);
- cada biblioteca de un directorio `*.libs/` de `site-packages` (DP8; hoy, las 14 de `psycopg_binary.libs/`).

La rueda `semgrep 1.189.0` (`manylinux_2_34_x86_64`) instala sus bibliotecas en `semgrep/bin/libs/`, que **no** casa con `*.libs/`. El generador no las ve y la comprobación pasaría sin sus avisos.

## 2. Hechos comprobados (2026-12-16)

Comprobado leyendo las 83 ruedas del lock con `zipfile` y un lector ELF propio (sin instalar ni ejecutar nada de ellas).

1. **Semgrep trae 26 bibliotecas** en `semgrep-1.189.0.data/purelib/semgrep/bin/libs/` y el ejecutable `semgrep/bin/semgrep-core` (271,6 MB). Todas con `RUNPATH=$ORIGIN`; `semgrep-core` tiene `RUNPATH` con `$ORIGIN/libs` (más una ruta de build ajena: `/src/semgrep-pro/_build/default/OSS/...`).
2. **La rueda no trae ningún texto de licencia**: ni en `dist-info` (solo `METADATA`, `WHEEL`, `entry_points.txt`, `top_level.txt`, `RECORD`) ni dentro del paquete. `METADATA` declara `License-Expression: LGPL-2.1-or-later`. El texto LGPL de Semgrep ya se suple con `dists/semgrep.txt`.
3. **Origen de las bibliotecas.** Salvo `libtree-sitter`, todas conservan la sección `.gnu_debuglink`, cuyo nombre lleva el paquete RPM de origen: son paquetes de **AlmaLinux 9 / EL9** (los `alma` y `el9_*` lo dicen). `libtree-sitter.so.0.26` no tiene debuglink; su `.comment` dice `GCC 11.5.0 (Red Hat 11.5.0-17)`, el mismo compilador que `semgrep-core`: la compiló el build de Semgrep (supuesto razonable).
4. **`semgrep-core` enlaza dinámicamente** (DT_NEEDED) `libtree-sitter`, `libzstd`, `libev`, `libgmp`, `libcurl`, `libpcre2-8`, `libdw`, `libelf`, `libbz2`, `libz`, `liblzma`, `libunwind`, `libstdc++`, `libm`, `libgcc_s` (y `libc`/`ld-linux` del sistema). Las demás bibliotecas son dependencias de esas (krb5, OpenSSL, nghttp2, keyutils, selinux, resolv, com_err).
5. **`semgrep-core` lleva además componentes enlazados estáticamente**, sin aviso: el runtime de OCaml (símbolos `caml_startup*`), libyaml (`yaml_parser_initialize`, sin `libyaml` en DT_NEEDED), gramáticas tree-sitter (p. ej. `tree_sitter_cpp_external_scanner_*`) y bibliotecas OCaml (cadenas `yojson`, `lwt`, `cohttp`, `digestif`, `mirage-crypto`, `re`, `atdgen`, `ctypes`). La lista no es exhaustiva: un binario no permite enumerarlo todo.
6. **Otras ruedas.** Ninguna otra trae bibliotecas nativas fuera de `*.libs/` ni ejecutables ELF. Sí hay código de terceros **enlazado estáticamente dentro de módulos de extensión**, sin aviso propio:
   - `cffi 2.1.1`: `_cffi_backend` no enlaza `libffi` dinámicamente y contiene cadenas de libffi (libffi estática; su `LICENSE` no la menciona).
   - `cryptography 51.0.1`: `_rust.abi3.so` contiene la cadena `OpenSSL 4.1.1` y no enlaza `libssl`/`libcrypto` (OpenSSL estática). Sus licencias (`LICENSE`, `.APACHE`, `.BSD`) no mencionan OpenSSL.
   - `cryptography`, `pydantic_core`, `jiter`, `rpds_py`: crates de Rust compilados dentro (`pyo3`, `regex-automata`, `aho-corasick`, `base64`, `asn1`, `openssl`…), sin sus avisos.
   - `openai` trae `openai/_vendor/httpx_aiohttp/` con su propio `LICENSE`, que el generador no recoge (solo mira `dist-info`).
7. **PyPI** publica para Semgrep 1.189.0 un sdist (`semgrep-1.189.0.tar.gz`, 560,7 kB; según su tamaño, solo la parte Python) y ruedas `manylinux_2_34` y `musllinux_1_2` (x86_64 y aarch64), Windows y macOS arm64. El sdist no contiene el código de estas bibliotecas.
8. **Riesgo funcional, no de licencias.** Semgrep trae `libm.so.6` y `libresolv.so.2` de glibc 2.34 (EL9); la imagen base (Debian trixie) trae otra glibc. Con `RUNPATH`, `semgrep-core` carga la `libm` empaquetada junto a la `libc` del sistema. Un empaquetado de Gentoo para Semgrep quita precisamente esas dos ([ebuild](https://gpo.zugaina.org/AJAX/Ebuild/56477839/View)). La imagen no se ha construido (T9): la prueba de humo de `scan-code` lo dirá.

## 3. Inventario por biblioteca

**Comprobado:** nombre, tamaño, SONAME y el nombre del paquete leído del debuglink (columna *Paquete EL9*). **Supuesto:** la licencia, tomada de la licencia conocida del proyecto de origen en esa versión; se confirma con el campo `License:` del `.spec` del SRPM y con el archivo de licencia del tarball al obtener los textos. «Copyleft» indica si la licencia es de las que piden ofrecer el código fuente al redistribuir binarios; **no** afirma cómo se cumple en este caso.

| Biblioteca | Proyecto | Paquete EL9 (debuglink) | Licencia (supuesta) | Copyleft |
| --- | --- | --- | --- | --- |
| `libm.so.6` | glibc | `glibc 2.34-290.el9_9` | LGPL-2.1-or-later | Sí |
| `libresolv.so.2` | glibc | `glibc 2.34-290.el9_9` | LGPL-2.1-or-later (con partes BSD/ISC) | Sí |
| `libgcc_s.so.1` | GCC | `gcc 11.5.0-17.el9_9.alma.1` | GPL-3.0-or-later WITH GCC-exception-3.1 | Sí, con excepción (alcance: §6, pregunta 3) |
| `libstdc++.so.6` | GCC | `gcc 11.5.0-17.el9_9.alma.1` | GPL-3.0-or-later WITH GCC-exception-3.1 | Ídem |
| `libgmp.so.10` | GMP | `gmp 6.2.0-13.el9` | LGPL-3.0-or-later OR GPL-2.0-or-later | Sí |
| `libdw.so.1` | elfutils | `elfutils 0.195-1.el9.alma.1` | GPL-2.0-or-later OR LGPL-3.0-or-later | Sí |
| `libelf.so.1` | elfutils | `elfutils 0.195-1.el9.alma.1` | GPL-2.0-or-later OR LGPL-3.0-or-later | Sí |
| `libkeyutils.so.1` | keyutils | `keyutils 1.6.3-1.el9` | LGPL-2.1-or-later | Sí |
| `libcrypto.so.3` | OpenSSL | `openssl 3.5.9-1.el9_9` | Apache-2.0 | No |
| `libssl.so.3` | OpenSSL | `openssl 3.5.9-1.el9_9` | Apache-2.0 | No |
| `libcurl.so.4` | curl | `curl 7.76.1-43.el9` (`curl-minimal`) | curl | No |
| `libnghttp2.so.14` | nghttp2 | `nghttp2 1.43.0-8.el9` | MIT | No |
| `libgssapi_krb5.so.2` | MIT krb5 | `krb5 1.21.1-10.el9_8.1` | MIT y otras (NOTICE de krb5) | No |
| `libk5crypto.so.3` | MIT krb5 | ídem | ídem | No |
| `libkrb5.so.3` | MIT krb5 | ídem | ídem | No |
| `libkrb5support.so.0` | MIT krb5 | ídem | ídem | No |
| `libcom_err.so.2` | e2fsprogs | `e2fsprogs 1.46.5-8.el9` | MIT-like (lib/et) | No |
| `libselinux.so.1` | SELinux | `libselinux 3.6-4.el9` | dominio público (archivo LICENSE) | No |
| `libpcre2-8.so.0` | PCRE2 | `pcre2 10.40-7.el9_8` | BSD-3-Clause WITH PCRE2-exception | No |
| `libev.so.4` | libev | `libev 4.33-6.el9` | BSD-2-Clause OR GPL-2.0-or-later | No (si se elige BSD) |
| `libunwind.so.8` | libunwind | `libunwind 1.8.0-4.el9` (EPEL, supuesto) | MIT | No |
| `libz.so.1` | zlib | `zlib 1.2.11-40.el9` | Zlib | No |
| `libzstd.so.1` | zstd | `zstd 1.5.5-1.el9` | BSD-3-Clause OR GPL-2.0-only | No (si se elige BSD) |
| `liblzma.so.5` | XZ Utils | `xz 5.2.5-8.el9_9.1` | dominio público (liblzma 5.2.x) | No |
| `libbz2.so.1` | bzip2 | `bzip2 1.0.8-11.el9` | bzip2-1.0.6 | No |
| `libtree-sitter.so.0.26` | tree-sitter | sin debuglink; versión 0.26.x (del SONAME), parche desconocido | MIT | No |

Son **19 proyectos** para 26 archivos. Ya hay en `docker/image/licenses/psycopg_binary.libs/` textos de OpenSSL (3.5.10, Apache-2.0), krb5, keyutils (LGPL-2.1) y com_err; sirven de base, pero hay que comprobar la versión (el NOTICE de krb5 cambia entre versiones).

**Código fuente de los siete con copyleft:** los SRPM exactos de AlmaLinux (`vault.almalinux.org`, por NVR) y el tarball de origen. El sdist de Semgrep en PyPI **no** los contiene, así que el criterio del spec («enlace a los sdist en PyPI», §6.2.4) **no basta** para estos. Si un enlace a un servidor de terceros (AlmaLinux) cumple, o hay que alojar copia propia, no lo puedo respaldar: es la pregunta 2.

## 4. Alternativas

| | Alternativa | Coste | Riesgos | Mantenimiento al subir Semgrep |
| --- | --- | --- | --- | --- |
| **A** | **Versionar los textos y generalizar el generador** para que falle cerrado con toda biblioteca o ejecutable ELF empaquetado, no solo `*.libs/`, fijando cada uno por SHA-256 | Un encargo Codex (generador + pruebas) y una tarea de datos de Sonnet (19 textos, con permiso de descarga); ~1 lote | Quedan residuos: componentes estáticos de `semgrep-core` (lista incompleta) y de los módulos de extensión; cómo ofrecer el código fuente (pregunta 2) | Alto pero **seguro**: el pin por SHA-256 hace fallar el build ante cualquier biblioteca nueva o cambiada; hay que rehacer filas y, si cambia la versión, textos (un script de inventario lo acelera) |
| B | **Imagen sin `[code]`**: sin Semgrep; `scan-code` solo con `pip install "rastro-cl[code]"` | Bajo: quitar el extra de `image.lock`, el humo `--code` de T9/T10/T11 y `dists/semgrep.txt`; README | **Cambia D4 y CA11 (Aprobados)**; se pierde `scan-code` en Docker. Desaparecen las 26 bibliotecas, `semgrep-core`, LGPL-2.1 de Semgrep, R3 (peso) y el riesgo de §2.8 | Ninguno por Semgrep |
| B′ | B ahora y una imagen `-code` aparte más adelante, con A | B ahora; A después | Dos imágenes que mantener | Como A, solo en la segunda |
| C | Borrar `semgrep/bin/libs/` en la imagen y usar las bibliotecas de Debian (`apt`), cuyos avisos ya están en `/usr/share/doc` | Medio | Modifica una instalación con hashes (el `RECORD` deja de cuadrar); ABI distinta a la que probó Semgrep; Debian trixie no tiene `libtree-sitter.so.0.26`; reproducibilidad del `apt` sin fijar | Muy alto: cada versión puede pedir otras SONAME |
| D | Otra variante de Semgrep (rueda `musllinux_1_2`, 81,5 MB, imagen Alpine, o la imagen oficial de Semgrep) | Alto: cambia la base y todo `image.lock` (musl) | Si el binario es estático, los mismos componentes van dentro **sin poder verse**: el problema empeora. Sin verificar: habría que descargar la rueda | Alto |
| E | Publicar sin esos avisos | Nulo | Incumple el objetivo 5 y CA11 | — |

Se descartan C, D y E. La elección real es **A o B**.

## 5. Recomendación: A, con B como salida si el propietario no quiere el coste

A mantiene D4 tal como se aprobó y deja un generador que ya no depende de cómo nombre cada proyecto su carpeta de bibliotecas. Si el propietario prefiere no asumir el mantenimiento ni la pregunta del código fuente, B es la alternativa honesta y barata, pero necesita enmendar D4.

### 5.1 Diseño de A

1. **Inventario generalizado.** Bajo `purelib` y `platlib`, todo archivo regular cuyos primeros 4 bytes sean `\x7fELF` y que **no** sea un módulo de extensión de Python (sufijo de `importlib.machinery.EXTENSION_SUFFIXES`) es un *componente empaquetado*: las 14 de `psycopg_binary.libs/`, las 26 de `semgrep/bin/libs/` y `semgrep-core`. Se decide por contenido, no por nombre de carpeta ni por extensión.
2. **Dueño por `RECORD`.** Cada componente se asigna a la distribución cuyo `RECORD` lo lista. Sin dueño → error (falla cerrado).
3. **Manifiesto versionado** `docker/image/licenses/bundled.csv`, una fila por componente: `distribución`, `ruta` (relativa a `site-packages`), `sha256`, `proyecto`, `versión`, `licencia` (SPDX), `texto` (ruta de un archivo de `docker/image/licenses/projects/`), `fuente` (URL HTTPS del código fuente: SRPM o tarball). El generador exige, para cada componente, una fila con **el mismo SHA-256** y un texto válido (`Origen: https://…`, línea en blanco, cuerpo, como hoy). Falla también con filas que no corresponden a ningún componente instalado (manifiesto viejo).
4. **Textos por proyecto, no por archivo**: `projects/<proyecto>-<versión>.txt` (p. ej. `glibc-2.34.txt`, con COPYING.LIB; `gcc-11.5.0.txt`, con COPYING3 y COPYING.RUNTIME; `gmp-6.2.0.txt`, con LGPL-3 y GPL-2). Se elimina la duplicación (krb5 ×4, glibc ×2, OpenSSL ×2, GCC ×2, elfutils ×2). Los 14 textos de `psycopg_binary.libs/` se migran a este formato, con su SHA-256.
5. **Ejecutable `semgrep-core`.** Su fila apunta a un texto `semgrep-core-1.189.0.txt` que dice que el binario lleva enlazados estáticamente, como mínimo, los componentes de §2.5, con sus licencias y la fuente (el repo de Semgrep en el tag `v1.189.0`), y que la lista no es exhaustiva. Es el residuo que se acepta o no en la pregunta 4.
6. **Avisos adicionales de distribuciones** (nuevo, opcional, pregunta 5): `docker/image/licenses/extra/<distribución>.txt` se **añade** al bloque de esa distribución aunque tenga texto propio. Para `cffi` (libffi, MIT), `cryptography` (OpenSSL 4.x, Apache-2.0) y el `LICENSE` vendorizado de `openai`. Los crates de Rust quedan como residuo documentado.
7. **Bloque de salida** por componente: ruta, distribución dueña, proyecto, versión, licencia, `Fuente:` y texto. `--check` exige el bloque y su texto como hoy.
8. **Script de inventario** `docker/image/bundled_inventory.py --path DIR`: lista cada componente con SHA-256, dueño y el nombre del debuglink, para que al subir Semgrep Sonnet rellene filas sin adivinar. Solo lee archivos; no ejecuta nada.
9. **Sin cambios en el `Dockerfile`** salvo, si se aprueba, copiar también `bundled.csv` (ya está dentro de `docker/image/`, que el contexto admite).

### 5.2 Mantenimiento al subir Semgrep (A)

Cambia `image.lock` → el job `image` falla por SHA-256 distinto → Sonnet ejecuta el inventario sobre la rueda nueva → actualiza filas; si cambia una versión o aparece un proyecto, obtiene el texto (con permiso de descarga) → revisión normal. No puede colarse una biblioteca sin aviso.

## 6. Preguntas que deciden el diseño

1. **A o B.** Recomendación: A.
2. **Código fuente de las siete con copyleft** (glibc ×2, GCC ×2, GMP, elfutils ×2, keyutils): (a) enlace al SRPM exacto de AlmaLinux y al tarball de origen en `THIRD_PARTY_NOTICES.txt`; (b) además, copia de esos SRPM como archivos de la GitHub Release de cada versión. Recomendación: (a) para el ensayo rc1 y decidir (b) antes de B3; (b) es la opción conservadora. Tamaño de (b) **sin verificar**: del orden de 100 MB (el SRPM de GCC es el grande).
3. **GCC (`libgcc_s`, `libstdc++`).** No puedo respaldar si la excepción de runtime de GCC exime de ofrecer el código fuente de la biblioteca redistribuida por sí sola. Recomendación: tratarlas como copyleft (dentro de la pregunta 2).
4. **Residuo de componentes estáticos** (`semgrep-core`, `cffi`, `cryptography`, crates de Rust): aceptar «mejor esfuerzo documentado» o no. Recomendación: aceptarlo, dicho en el README y en `THIRD_PARTY_NOTICES.txt`.
5. **Avisos adicionales** (§5.1.6) para libffi, OpenSSL de `cryptography` y el vendorizado de `openai`. Recomendación: sí; son tres textos pequeños.

## 7. Cambios en el plan (Propuestos)

Ninguno toca el texto Aprobado; se añadirían como enmienda con el sí del propietario.

- **Nueva tarea de datos S1 (Sonnet, antes del lote 4, con permiso de descarga):** obtener los 19 textos de licencia de los proyectos de §3 desde sus fuentes oficiales, en la versión exacta (tag del repo de origen o tarball), cada uno con su `Origen:`; y los 3 de §5.1.6 si se aprueban. Tamaño: textos de pocos KB cada uno, < 500 KB en total (supuesto). libev puede exigir bajar su tarball (~0,5 MB) para leer `LICENSE`. Calcular los SHA-256 de los 41 componentes desde las ruedas ya descargadas y escribir `bundled.csv`. Si se aprueba la pregunta 2 (b), bajar los SRPM aparte, con su propio permiso.
- **Nueva tarea T8b (Codex), en el lote 4 junto a T9–T11** (no comparte archivos con ellas; la interfaz `--licenses-dir` / `--check` no cambia):
  - *Files:* Modify `docker/image/third_party_notices.py`, `tests/image/test_third_party_notices.py`; Create `docker/image/bundled_inventory.py`, `tests/image/test_bundled_inventory.py`; mover los 14 textos de `docker/image/licenses/psycopg_binary.libs/` a `projects/` y sus filas a `bundled.csv` (los provee S1).
  - *Criterios de aceptación* (fixtures sintéticos: ELF mínimos de pocos bytes con cabecera válida, sin ejecutar nada):
    - un `.so` en `pkg/bin/libs/` (fuera de `*.libs/`) sin fila → 1;
    - un ELF sin extensión (ejecutable) sin fila → 1;
    - un módulo de extensión (`*.cpython-312-x86_64-linux-gnu.so`, `*.abi3.so`) no se exige en el manifiesto;
    - fila con SHA-256 distinto → 1, con un mensaje que nombra la ruta;
    - fila sin componente instalado → 1;
    - componente sin dueño en `RECORD` → 1;
    - texto sin `Origen: https://` → 1;
    - caso completo → 0 y `--check` de la salida → 0; `--check` con un bloque de componente quitado → 1;
    - con §5.1.6: el texto de `extra/` aparece además del propio;
    - `bundled_inventory.py`: lista ruta, SHA-256, dueño y debuglink de un ELF de fixture; no escribe nada.
  - *Verificación:* `pytest tests/image` en verde; Sonnet ejecuta el generador y `--check` sobre el contenido de las 83 ruedas (sin instalarlas) → 0, y comprueba que quitar una fila de Semgrep da 1.
- **T9 (job `image`):** sin cambios de interfaz. Añadir al criterio: el `--check` dentro de la imagen cubre los componentes de `bundled.csv`; si la prueba de humo de `scan-code` falla por `libm`/`libresolv` (§2.8), se para y se consulta (no se borran bibliotecas de Semgrep sin decisión).
- **DP8 (enmienda):** «El generador falla cerrado con todo ELF empaquetado que no sea módulo de extensión, esté donde esté, fijado por SHA-256 en `bundled.csv`».
- **R-P4 (enmienda):** añade el residuo de componentes estáticos y la pregunta del código fuente.
- **Tabla de lotes:** lote 4 = T8b, T9, T10, T11; depende de 3 y de S1.
- **Si se elige B:** sin S1 ni T8b; enmienda de D4, P2 y CA11; T6 regenera `image.lock` sin `[code]` (Sonnet, con red); T9, T10 y T11 quitan `--code` del humo de la imagen; T14 dice que la imagen no trae `scan-code`; se borra `docker/image/licenses/dists/semgrep.txt`.

## 8. Riesgos

- **RL1 · Licencias supuestas.** La tabla de §3 se confirma al obtener los textos; si alguna difiere, se corrige antes de la tarea T8b.
- **RL2 · Residuo estático.** No se puede enumerar todo lo enlazado dentro de un binario. Se documenta.
- **RL3 · Fuente en servidor ajeno.** Si AlmaLinux retira un SRPM viejo de `vault`, el enlace muere (pregunta 2).
- **RL4 · `libm` de glibc 2.34 con otra `libc`** (§2.8): riesgo funcional que T9 destapa.
- **RL5 · Ruta de build `semgrep-pro` en `semgrep-core`.** Solo indica dónde se compiló; la licencia declarada es LGPL-2.1-or-later. No se ha comprobado qué contiene más allá de lo de §2.5.

## 9. Decisiones

| # | Decisión | Estado |
| --- | --- | --- |
| DL1 | Alternativa A (textos versionados + generador generalizado con SHA-256) | **Aprobado** 2026-12-16 |
| DL2 | Manifiesto `bundled.csv` y textos por proyecto; migrar los 14 de `psycopg_binary.libs/` | **Aprobado** 2026-12-16 |
| DL3 | Código fuente de las bibliotecas copyleft (GCC incluidas): enlace a SRPM y tarball para rc1 | **Aprobado** 2026-12-16 |
| DL4 | Residuo estático aceptado y documentado | **Aprobado** 2026-12-16 |
| DL5 | Avisos adicionales para libffi, OpenSSL de `cryptography` y el vendorizado de `openai` | **Aprobado** 2026-12-16 |

**Pendiente:** decidir antes de B3 si además se adjuntan copias de los SRPM a cada GitHub Release.
