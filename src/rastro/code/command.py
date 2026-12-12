"""Comando de escaneo local de código."""

import json
import os
import sys
from datetime import UTC, datetime
from pathlib import Path
from typing import Annotated

import typer

from rastro.code import runner
from rastro.code.build import build_code_scan
from rastro.code.classify import Inventory, load_inventory
from rastro.code.extract import extract_message
from rastro.models import Scan
from rastro.report.command import _INVALID_JSON, _validate_scan


def _load_inventory_scan(raw: bytes) -> Scan:
    from rastro.cli import _exit_with_error

    try:
        data = json.loads(raw)
    except (json.JSONDecodeError, RecursionError, UnicodeError):
        _exit_with_error(_INVALID_JSON, 2)
    return _validate_scan(data)


def scan_code(
    root: Annotated[Path, typer.Argument(metavar="RUTA")],
    output: Annotated[Path | None, typer.Option("-o", metavar="ARCHIVO")] = None,
    inventory: Annotated[Path | None, typer.Option("--inventory", metavar="ESCANEO.json")] = None,
    exclude: Annotated[list[str], typer.Option("--exclude", metavar="PATRÓN")] = None,
) -> None:
    """Escanea código local en busca de datos personales."""
    from rastro.cli import _exit_with_error

    started_at = datetime.now(UTC)
    try:
        if not root.exists():
            _exit_with_error("La ruta a escanear no existe.", 2)
        if output is not None:
            if inventory is not None and (
                output.resolve() == inventory.resolve()
                or (output.exists() and inventory.exists() and os.path.samefile(output, inventory))
            ):
                _exit_with_error("El archivo de salida no puede ser el del escaneo.", 2)
            if not output.parent.is_dir():
                _exit_with_error(
                    "La carpeta del archivo de salida no existe. Créala antes de escanear.", 2
                )
            if output.is_dir():
                _exit_with_error("La ruta de salida es una carpeta; indica un archivo.", 2)

        loaded_inventory: Inventory | None = None
        if inventory is not None:
            try:
                raw = inventory.read_bytes()
            except OSError:
                _exit_with_error("No se pudo leer el archivo de escaneo.", 1)
            loaded_inventory = load_inventory(_load_inventory_scan(raw), raw)

        target = root.resolve()
        base = target.parent if target.is_file() else target
        binary = runner.find_semgrep()
        if binary is None:
            raise runner.SemgrepNotFound() from None
        version = runner.semgrep_version(binary)
        rules_hash = runner.rules_sha256(runner.RULES_DIR)
        excludes = exclude or []
        result = runner.run_semgrep(base, target, excludes=excludes, extract=extract_message)
        code_scan = build_code_scan(
            root_name=target.name or "raiz", output=result, inventory=loaded_inventory,
            excluded=excludes,
            semgrep_version=version, rules_sha256=rules_hash,
            started_at=started_at, finished_at=datetime.now(UTC),
        )
        payload = code_scan.to_json()
        if output is None:
            sys.stdout.buffer.write((payload + "\n").encode("utf-8"))
            sys.stdout.buffer.flush()
        else:
            try:
                output.write_text(payload + "\n", encoding="utf-8")
            except OSError:
                _exit_with_error("No se pudo escribir el archivo de salida.", 1)
    except typer.Exit:
        raise
    except runner.SemgrepNotFound:
        _exit_with_error(
            'Para escanear código instala rastro[code]: pip install "rastro[code]".', 2,
        )
    except runner.SemgrepTooOld:
        _exit_with_error(
            "La versión de Semgrep instalada es anterior a la mínima (1.188.0); "
            "reinstala rastro[code].", 2,
        )
    except runner.SemgrepFailed as exc:
        _exit_with_error(f"Semgrep no pudo completar el análisis (código {exc.returncode}).", 1)
    except runner.SemgrepTimeout:
        _exit_with_error("Semgrep superó el tiempo máximo de 300 s.", 1)
    except runner.SemgrepTempPathTooLong:
        _exit_with_error(
            "Semgrep no pudo arrancar: la ruta de la carpeta temporal (TMP/TEMP) "
            "es demasiado larga. "
            r"Define TMP y TEMP con una ruta corta (por ejemplo C:\Temp) y vuelve a intentarlo.", 1,
        )
    except Exception:
        _exit_with_error("Ocurrió un error inesperado durante el escaneo de código.", 1)

    summary = code_scan.summary
    errors = summary.files_with_errors
    typer.echo(
        f"Escaneados {summary.files_scanned} archivos; "
        f"{errors.parse + errors.timeout + errors.other} con errores de análisis; "
        f"{summary.findings} hallazgos.",
        err=True,
    )
    too_large = summary.files_skipped.too_large
    if too_large > 0:
        typer.echo(f"Omitidos {too_large} archivos por superar 1 MB: no se analizaron.", err=True)
