import json
import os
import sys
from pathlib import Path
from typing import Annotated, Literal, NoReturn

import typer

from rastro.models import Scan
from rastro.report.csv_report import render_csv
from rastro.report.markdown import render_markdown
from rastro.report.view import build_view

_INVALID_JSON = "El JSON del escaneo no es válido."


def _exit(message: str, code: int) -> NoReturn:
    typer.echo(message, err=True)
    raise typer.Exit(code)


def _load_scan(scan_file: Path) -> Scan:
    try:
        raw = scan_file.read_bytes()
    except OSError:
        _exit("No se pudo leer el archivo de escaneo.", 1)

    try:
        data = json.loads(raw)
    except (json.JSONDecodeError, RecursionError, UnicodeError):
        _exit(_INVALID_JSON, 2)

    version = data.get("schema_version") if isinstance(data, dict) else None
    if version in ("1", "2"):
        _exit(
            "El escaneo es de una versión anterior; vuelve a escanear con esta versión de Rastro.",
            2,
        )
    if version == "3":
        data = {**data, "schema_version": "4"}
    elif version != "4":
        _exit(_INVALID_JSON, 2)
    try:
        return Scan.model_validate(data)
    except ValueError:
        _exit(_INVALID_JSON, 2)


def report(
    scan_file: Annotated[Path, typer.Argument(metavar="ESCANEO.json",
                                              help="Archivo JSON de un escaneo de Rastro.")],
    fmt: Annotated[
        Literal["html", "md", "csv"], typer.Option("-f", "--format", help="Formato del reporte."),
    ] = "html",
    output: Annotated[
        Path | None, typer.Option("-o", "--output", help="Archivo de salida del reporte."),
    ] = None,
) -> None:
    """Genera un reporte a partir de un escaneo."""
    try:
        if output is not None:
            if output.resolve() == scan_file.resolve() or (
                output.exists() and scan_file.exists() and os.path.samefile(output, scan_file)
            ):
                _exit("El archivo de salida no puede ser el del escaneo.", 2)
            if not output.parent.is_dir():
                _exit(
                    "La carpeta del archivo de salida no existe. "
                    "Créala antes de generar el reporte.",
                    2,
                )
            if output.is_dir():
                _exit("La ruta de salida es una carpeta; indica un archivo.", 2)

        scan = _load_scan(scan_file)
        if fmt == "csv":
            payload = render_csv(scan)
        else:
            view = build_view(scan)
            if fmt == "html":
                from rastro.report import html as html_module

                rendered = html_module.render_html(view)
            else:
                rendered = render_markdown(view)
            payload = (rendered.rstrip("\r\n") + "\n").encode("utf-8")

        try:
            if output is None:
                sys.stdout.buffer.write(payload)
                sys.stdout.buffer.flush()
            else:
                output.write_bytes(payload)
        except OSError:
            _exit("No se pudo escribir el archivo de salida.", 1)
    except typer.Exit:
        raise
    except Exception:
        _exit("Ocurrió un error inesperado al generar el reporte.", 1)
