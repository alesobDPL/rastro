import json
import os
import sys
from pathlib import Path
from typing import Annotated, Literal, NoReturn

import typer

from rastro.code.models import CodeScan
from rastro.models import Scan
from rastro.report.code_csv import render_code_csv
from rastro.report.code_markdown import render_code_markdown
from rastro.report.code_view import build_code_view
from rastro.report.csv_report import render_csv
from rastro.report.markdown import render_markdown
from rastro.report.view import build_view

_INVALID_JSON = "El JSON del escaneo no es válido."
_INVALID_CODE_JSON = "El JSON del escaneo de código no es válido."


def _exit(message: str, code: int) -> NoReturn:
    typer.echo(message, err=True)
    raise typer.Exit(code)


def _read_scan_json(
    scan_file: Path,
    *,
    unreadable: str = "No se pudo leer el archivo de escaneo.",
    invalid: str = _INVALID_JSON,
) -> object:
    try:
        raw = scan_file.read_bytes()
    except OSError:
        _exit(unreadable, 1)

    try:
        return json.loads(raw)
    except (json.JSONDecodeError, RecursionError, UnicodeError):
        _exit(invalid, 2)


def _validate_scan(data: object) -> Scan:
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


def _load_scan(scan_file: Path) -> Scan:
    return _validate_scan(_read_scan_json(scan_file))


def _validate_code_scan(data: object) -> CodeScan:
    try:
        return CodeScan.model_validate(data)
    except ValueError:
        _exit(_INVALID_CODE_JSON, 2)


def _is_same_file(first: Path, second: Path) -> bool:
    return first.resolve() == second.resolve() or (
        first.exists() and second.exists() and os.path.samefile(first, second)
    )


def _render_report(scan: Scan | CodeScan, fmt: str, code: CodeScan | None) -> bytes:
    if isinstance(scan, CodeScan):
        if fmt == "csv":
            return render_code_csv(scan)
        code_view = build_code_view(scan)
        if fmt == "html":
            from rastro.report.code_html import render_code_html

            rendered = render_code_html(code_view)
        else:
            rendered = render_code_markdown(code_view)
    elif fmt == "csv":
        return render_csv(scan)
    else:
        view = build_view(scan)
        attached_view = build_code_view(code) if code is not None else None
        if fmt == "html":
            from rastro.report import html as html_module

            renderer = html_module.render_html
        else:
            renderer = render_markdown
        rendered = renderer(view) if attached_view is None else renderer(view, attached_view)
    return (rendered.rstrip("\r\n") + "\n").encode("utf-8")


def report(
    scan_file: Annotated[Path, typer.Argument(metavar="ESCANEO.json",
                                              help="Archivo JSON de un escaneo de Rastro.")],
    fmt: Annotated[
        Literal["html", "md", "csv"], typer.Option("-f", "--format", help="Formato del reporte."),
    ] = "html",
    output: Annotated[
        Path | None, typer.Option("-o", "--output", help="Archivo de salida del reporte."),
    ] = None,
    code: Annotated[
        Path | None,
        typer.Option(
            "--code", metavar="CODIGO.json", help="Agrega la sección de código al reporte.",
        ),
    ] = None,
) -> None:
    """Genera un reporte a partir de un escaneo."""
    try:
        if output is not None:
            if _is_same_file(output, scan_file) or (
                code is not None and _is_same_file(output, code)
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

        if code is not None and fmt == "csv":
            _exit("El CSV es por documento; genera uno por archivo", 2)

        data = _read_scan_json(scan_file)
        scan: Scan | CodeScan
        attached_code = None
        if isinstance(data, dict) and data.get("kind") == "code":
            if code is not None:
                _exit("--code solo se usa con un escaneo de base.", 2)
            scan = _validate_code_scan(data)
        else:
            scan = _validate_scan(data)
            if code is not None:
                attached_code = _validate_code_scan(_read_scan_json(
                    code,
                    unreadable="No se pudo leer el archivo de escaneo de código.",
                    invalid=_INVALID_CODE_JSON,
                ))
        payload = _render_report(scan, fmt, attached_code)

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
