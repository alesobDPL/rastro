import math
import sys
from pathlib import Path
from typing import Annotated, NoReturn

import typer
from typer.core import TyperCommand

from rastro import DIST_NAME, __version__
from rastro.code.command import scan_code
from rastro.connectors.factory import engine_for_url, open_connector
from rastro.connectors.postgres import PostgresConnector
from rastro.connectors.types import (
    CatalogReadError,
    ConnectionFailed,
    InvalidUrl,
    MissingDriver,
    SchemaNotFound,
    UnsupportedEngine,
)
from rastro.llm.budget import UnknownModel, load_prices
from rastro.llm.client import LLMCallError
from rastro.llm.layer import BudgetExceeded, LLMOptions
from rastro.llm.openai_client import MissingExtra, MissingKey, make_openai_client
from rastro.llm.prompt import SYSTEM_PROMPT
from rastro.migrations.command import check_migrations
from rastro.report.command import report
from rastro.scanner import ScanRequest, run_scan

try:
    from typer._click.exceptions import UsageError
except ImportError:
    from click import UsageError


_make_llm_client = make_openai_client


def _positive_usd(value: float | None) -> float | None:
    if value is not None and (not math.isfinite(value) or value <= 0):
        raise UsageError("El tope en USD debe ser positivo.")
    return value


def _exit_with_error(message: str, code: int) -> NoReturn:
    typer.echo(message, err=True)
    raise typer.Exit(code) from None


class _ScanCommand(TyperCommand):
    def parse_args(self, ctx: typer.Context, args: list[str]) -> list[str]:
        try:
            return super().parse_args(ctx, args)
        except UsageError:
            _exit_with_error("Argumentos inválidos. Consulta rastro scan --help.", 2)


class _ScanCodeCommand(TyperCommand):
    def parse_args(self, ctx: typer.Context, args: list[str]) -> list[str]:
        try:
            return super().parse_args(ctx, args)
        except UsageError:
            _exit_with_error("Argumentos inválidos. Consulta rastro scan-code --help.", 2)


class _CheckMigrationsCommand(TyperCommand):
    def parse_args(self, ctx: typer.Context, args: list[str]) -> list[str]:
        try:
            return super().parse_args(ctx, args)
        except UsageError:
            _exit_with_error("Argumentos inválidos. Consulta rastro check-migrations --help.", 2)


app = typer.Typer(pretty_exceptions_enable=False)
app.command()(report)
app.command("scan-code", cls=_ScanCodeCommand)(scan_code)
app.command("check-migrations", cls=_CheckMigrationsCommand)(check_migrations)


def _show_version(value: bool) -> None:
    if value:
        typer.echo(f"rastro {__version__}")
        raise typer.Exit()


@app.callback()
def main(
    version: Annotated[bool, typer.Option(
        "--version", callback=_show_version, is_eager=True, help="Muestra la versión de rastro.",
    )] = False,
) -> None:
    """Herramienta de escaneo de bases de datos PostgreSQL o MySQL."""


@app.command(cls=_ScanCommand)
def scan(
    url: Annotated[str | None, typer.Argument(envvar="RASTRO_DB_URL", metavar="URL")] = None,
    output: Annotated[Path | None, typer.Option("-o", metavar="ARCHIVO")] = None,
    schema: Annotated[list[str] | None, typer.Option("--schema", metavar="NOMBRE")] = None,
    exclude_table: Annotated[
        list[str] | None, typer.Option("--exclude-table", metavar="PATRÓN")
    ] = None,
    sample_size: Annotated[int, typer.Option("--sample-size", min=1)] = 50,
    llm: Annotated[bool, typer.Option("--llm", help="Revisa las candidatas con IA.")] = False,
    llm_model: Annotated[str | None, typer.Option(
        "--llm-model", help="Modelo de IA (por defecto: gpt-6-luna).",
    )] = None,
    llm_effort: Annotated[str | None, typer.Option(
        "--llm-effort", help="Esfuerzo de razonamiento (por defecto: low).",
    )] = None,
    llm_max_usd: Annotated[float | None, typer.Option(
        "--llm-max-usd", callback=_positive_usd, help="Tope del costo en USD (por defecto: 0.15).",
    )] = None,
    llm_max_columns: Annotated[int | None, typer.Option(
        "--llm-max-columns", min=1, help="Máximo de candidatas por escaneo (por defecto: 300).",
    )] = None,
    llm_dry_run: Annotated[Path | None, typer.Option(
        "--llm-dry-run", metavar="ARCHIVO.jsonl",
        help="Guarda las peticiones y estima su costo sin llamar al proveedor.",
    )] = None,
    config: Annotated[Path | None, typer.Option(
        "--config", metavar="RUTA", help="Lee las marcas del archivo indicado.",
    )] = None,
    no_config: Annotated[bool, typer.Option(
        "--no-config", help="Desactiva la lectura de rastro.yml.",
    )] = False,
) -> None:
    """Escanea bases de datos PostgreSQL o MySQL."""
    from rastro.config import ConfigError, load_config

    if config is not None and no_config:
        _exit_with_error("Usa --config o --no-config, no ambos.", 2)
    if not url:
        _exit_with_error(
            "Falta la URL de PostgreSQL o MySQL. Usa el argumento URL o RASTRO_DB_URL.", 2,
        )
    try:
        engine = engine_for_url(url)
    except InvalidUrl:
        _exit_with_error("La URL debe comenzar con postgresql://, postgres:// o mysql://.", 2)
    except UnsupportedEngine:
        _exit_with_error(
            "Motor no soportado. Usa postgresql://, postgres://, mysql:// o mysql+pymysql://.", 2,
        )
    engine_name = "MySQL" if engine == "mysql" else "PostgreSQL"
    if output is not None:
        if not output.parent.is_dir():
            _exit_with_error(
                "La carpeta del archivo de salida no existe. Créala antes de escanear.", 2
            )
        if output.is_dir():
            _exit_with_error("La ruta de salida es una carpeta; indica un archivo.", 2)

    options = None
    if llm or llm_dry_run is not None:
        if llm_dry_run is not None:
            if not llm_dry_run.parent.is_dir():
                _exit_with_error(
                    "La carpeta del archivo JSONL no existe. Créala antes de escanear.", 2
                )
            if llm_dry_run.is_dir():
                _exit_with_error("La ruta del archivo JSONL es una carpeta; indica un archivo.", 2)
        options = LLMOptions(
            model=llm_model if llm_model is not None else LLMOptions.model,
            effort=llm_effort if llm_effort is not None else LLMOptions.effort,
            max_usd=llm_max_usd if llm_max_usd is not None else LLMOptions.max_usd,
            max_columns=llm_max_columns if llm_max_columns is not None else LLMOptions.max_columns,
            dry_run=llm_dry_run,
        )
    elif any(value is not None for value in (llm_model, llm_effort, llm_max_usd, llm_max_columns)):
        _exit_with_error("Las opciones de la capa IA requieren --llm.", 2)

    loaded = None
    if not no_config:
        if config is None:
            default_config = Path.cwd() / "rastro.yml"
            if default_config.is_file():
                config = default_config
        if config is not None:
            try:
                loaded = load_config(config)
            except ConfigError as exc:
                _exit_with_error(str(exc), 2)

    request = ScanRequest(sample_size=sample_size, schemas=schema or [],
                          exclude_tables=exclude_table or [], llm=options, config=loaded)
    try:
        client = None
        if options is not None:
            load_prices().for_model(options.model)
            if options.dry_run is None:
                client = _make_llm_client(
                    options.model, options.effort, system_prompt=SYSTEM_PROMPT
                )
        connector = open_connector(url, postgres=PostgresConnector)
        try:
            result = run_scan(connector, request, lambda message: typer.echo(message, err=True),
                              llm_client=client)
        finally:
            connector.close()

        text = result.to_json()
        if output is None:
            sys.stdout.buffer.write((text + "\n").encode("utf-8"))
            sys.stdout.buffer.flush()
            return
    except (BudgetExceeded, UnknownModel, MissingKey, MissingExtra, LLMCallError) as exc:
        _exit_with_error(str(exc), 2)
    except MissingDriver:
        _exit_with_error(
            f'Para MySQL instala {DIST_NAME}[mysql]: pip install "{DIST_NAME}[mysql]".', 2,
        )
    except ConnectionFailed:
        _exit_with_error(f"No se pudo conectar a {engine_name}.", 1)
    except CatalogReadError as exc:
        _exit_with_error(f"No se pudo leer el catálogo de {engine_name}: {exc}.", 1)
    except SchemaNotFound:
        _exit_with_error("No existe uno de los esquemas solicitados.", 1)
    except Exception:
        _exit_with_error("Ocurrió un error inesperado durante el escaneo.", 1)

    try:
        output.write_text(text + "\n", encoding="utf-8")
    except OSError:
        _exit_with_error("No se pudo escribir el archivo de salida.", 1)
