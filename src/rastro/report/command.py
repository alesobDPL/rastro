from pathlib import Path
from typing import Annotated, Literal

import typer


def report(
    scan_file: Path,
    fmt: Annotated[Literal["html", "md", "csv"], typer.Option("-f", "--format")] = "html",
    output: Annotated[Path | None, typer.Option("-o", "--output")] = None,
) -> None:
    typer.echo("Comando aún no disponible.", err=True)
    raise typer.Exit(1)
