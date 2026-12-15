"""Comando de revisión local de migraciones SQL."""

import sys
from datetime import UTC, datetime
from functools import partial
from pathlib import Path
from typing import Annotated

import typer

from rastro.config import ConfigError, config_keys, load_config
from rastro.migrations.annotations import render_annotations
from rastro.migrations.check import build_check, exit_code, summary_line
from rastro.migrations.files import PathError, collect_files, parse_files_from
from rastro.migrations.markdown import render_markdown
from rastro.migrations.models import Dialect, FailOn
from rastro.migrations.records import CheckOptions
from rastro.migrations.sql_reader import read_sql


def check_migrations(
    paths: Annotated[list[str] | None, typer.Argument(metavar="[ARCHIVO.sql ...]")] = None,
    files_from: Annotated[Path | None, typer.Option(
        "--files-from", metavar="LISTA", help="Lee rutas separadas por NUL.",
    )] = None,
    include: Annotated[list[str] | None, typer.Option(
        "--include", metavar="GLOB", help="Filtra rutas. Por defecto se usa **/*.sql.",
    )] = None,
    dialect: Annotated[Dialect, typer.Option("--dialect")] = Dialect.POSTGRES,
    default_schema: Annotated[str, typer.Option("--default-schema", metavar="NOMBRE")] = "public",
    config: Annotated[Path | None, typer.Option("--config", metavar="RUTA")] = None,
    no_config: Annotated[bool, typer.Option(
        "--no-config", help="Desactiva la lectura de rastro.yml.",
    )] = False,
    base_config: Annotated[Path | None, typer.Option(
        "--base-config", metavar="RUTA", help="Compara las clasificaciones con la rama base.",
    )] = None,
    fail_on: Annotated[FailOn, typer.Option("--fail-on")] = FailOn.NONE,
    output: Annotated[Path | None, typer.Option("-o", metavar="SALIDA.json")] = None,
    markdown: Annotated[Path | None, typer.Option("--markdown", metavar="SALIDA.md")] = None,
    github_annotations: Annotated[bool, typer.Option(
        "--github-annotations", help="Escribe anotaciones en stdout. Requiere -o.",
    )] = False,
) -> None:
    """Revisa las columnas nuevas de las migraciones SQL."""
    from rastro.cli import _exit_with_error

    started_at = datetime.now(UTC)
    if config is not None and no_config:
        _exit_with_error("Usa --config o --no-config, no ambos.", 2)
    if github_annotations and output is None:
        _exit_with_error("Usa -o con --github-annotations.", 2)
    for option, values in (("--default-schema", [default_schema]), ("--include", include or [])):
        try:
            for value in values:
                value.encode("utf-8")
        except UnicodeEncodeError:
            _exit_with_error(f"Error: {option} contiene texto que no es UTF-8 válido.", 2)

    root = Path.cwd()
    if config is None and not no_config and (root / "rastro.yml").is_file():
        config = root / "rastro.yml"
    try:
        loaded = load_config(config) if config is not None else None
        base = load_config(base_config) if base_config is not None else None
    except ConfigError as exc:
        _exit_with_error(str(exc), 2)

    candidates = list(paths or [])
    if files_from is not None:
        try:
            candidates.extend(parse_files_from(files_from.read_bytes()))
        except OSError:
            _exit_with_error("No se pudo leer el archivo de --files-from.", 2)

    options = CheckOptions(dialect, default_schema, fail_on, tuple(include or ["**/*.sql"]))
    try:
        files = collect_files(candidates, root=root, include=options.include)
    except PathError as exc:
        _exit_with_error(str(exc), 2)
    check = build_check(
        files, read=partial(read_sql, dialect=dialect, default_schema=default_schema),
        options=options, config=loaded, base_config=base, compare_with_base=base is not None,
        started_at=started_at,
    )
    try:
        payload = check.to_json() + "\n"
        if output is None:
            sys.stdout.buffer.write(payload.encode("utf-8"))
            sys.stdout.buffer.flush()
        else:
            output.write_text(payload, encoding="utf-8")
        if markdown is not None:
            column_marks = config_keys(loaded).column_marks if loaded is not None else None
            markdown.write_text(render_markdown(check, column_marks=column_marks) + "\n",
                                encoding="utf-8")
        if github_annotations:
            for annotation in render_annotations(check):
                typer.echo(annotation)
    except OSError:
        _exit_with_error("No se pudo escribir el archivo de salida.", 1)

    for source in (loaded, base):
        if source is not None:
            for index in source.personal_duplicates:
                typer.echo(f"Aviso. Entrada personal repetida: entrada {index}", err=True)
    typer.echo(summary_line(check), err=True)
    raise typer.Exit(exit_code(check.summary.outcome))
