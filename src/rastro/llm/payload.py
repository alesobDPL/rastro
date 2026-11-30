from rastro.llm.client import Candidate, ColumnContext, TableRequest
from rastro.llm.masking import semantic_mask
from rastro.models import Column, Table


def _candidate(column: Column, values: list[str | None]) -> Candidate:
    samples: list[str] = []
    count = total_length = 0
    for value in values:
        if value is None:
            continue
        count += 1
        total_length += len(value)
        if len(samples) < 5:
            masked = semantic_mask(value)
            if masked.strip() and masked not in samples:
                samples.append(masked)
    return Candidate(name=column.name, data_type=column.data_type, null_ratio=column.null_ratio,
                     avg_length=round(total_length / count, 1) if count else None, samples=samples)


def build_requests(
    table: Table, samples: dict[str, list[str | None]], candidates: list[Column],
    max_per_call: int = 25,
) -> list[TableRequest]:
    if max_per_call < 1:
        raise ValueError("El máximo de candidatas por petición debe ser positivo.")
    columns = [
        ColumnContext(name=c.name, data_type=c.data_type, status=c.status, categories=c.categories)
        for c in table.columns
    ]
    return [
        TableRequest(
            schema_name=table.schema_name, table=table.name, columns=columns,
            candidates=[_candidate(c, samples.get(c.name, []))
                        for c in candidates[start:start + max_per_call]],
        )
        for start in range(0, len(candidates), max_per_call)
    ]
