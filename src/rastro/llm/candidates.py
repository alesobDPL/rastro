from rastro.detection.normalize import normalize_name
from rastro.models import Column, Detector, Status, Table


def select_candidates(table: Table, primary_keys: set[str]) -> list[Column]:
    candidates = []
    for column in table.columns:
        if column.dismissal is not None:
            continue
        if column.status == Status.AMBIGUOUS:
            candidates.append(column)
        elif column.status == Status.NOT_PERSONAL and not column.suppressed:
            if any(f.detector in (Detector.NAME, Detector.PATTERN) for f in column.findings):
                continue
            tokens = normalize_name(column.name)
            if column.name not in primary_keys and not (tokens and tokens[-1] in ("id", "uuid")):
                candidates.append(column)
    return candidates
