import json
from collections.abc import Callable

from sqlalchemy import column, select
from sqlalchemy import table as sql_table
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.sql import quoted_name

from rastro.connectors.types import TableInfo, TableReadError, TableSample


def sample_table(
    connection,
    table: TableInfo,
    n: int,
    *,
    map_error: Callable[[BaseException], TableReadError],
    driver_errors: tuple[type[BaseException], ...],
) -> TableSample:
    names = [info.name for info in table.columns if info.sampled]
    if not names:
        return TableSample(rows=0, values={})

    relation = sql_table(
        quoted_name(table.name, True),
        *(column(quoted_name(name, True)) for name in names),
        schema=quoted_name(table.schema, True),
    )
    values: dict[str, list[str | None]] = {name: [] for name in names}
    rows = 0
    try:
        for row in connection.execute(select(*relation.c).limit(n)):
            rows += 1
            for name, value in zip(names, row, strict=True):
                if isinstance(value, (dict, list)):
                    value = json.dumps(value, ensure_ascii=False)
                values[name].append(None if value is None else str(value)[:1000])
    except (SQLAlchemyError, *driver_errors, TypeError, ValueError, RecursionError) as exc:
        raise map_error(getattr(exc, "orig", exc)) from None
    return TableSample(rows=rows, values=values)
