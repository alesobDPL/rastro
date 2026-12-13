"""Clasifica los nombres de un argumento con las reglas de F1 y su inventario."""

import re
from collections.abc import Sequence
from dataclasses import dataclass
from hashlib import sha256

from rastro.code.extract import ExtractedArg
from rastro.code.models import MatchedAs
from rastro.detection.classify import classify_column
from rastro.detection.detect import detect_column
from rastro.detection.normalize import normalize_name, singular_candidates
from rastro.detection.thresholds import CONFIDENCE_THRESHOLD
from rastro.models import Category, Scan, Status

_NORMALIZED_NAME = re.compile(r"[a-z0-9_]{1,64}")
_REQUEST_OBJECTS = frozenset(
    {"req.body", "request.json", "request.data", "request.POST", "request.form"}
)
_PERSON_OBJECTS = frozenset(
    {
        "user",
        "usuario",
        "customer",
        "cliente",
        "paciente",
        "alumno",
        "apoderado",
        "empleado",
        "patient",
    }
)
_MATCH_ORDER = (MatchedAs.NAME, MatchedAs.INVENTORY, MatchedAs.WHOLE_OBJECT)


@dataclass(frozen=True)
class InventoryEntry:
    categories: tuple[Category, ...]
    sensitive: bool
    tables: frozenset[str]


@dataclass(frozen=True)
class Inventory:
    sha256: str
    names: dict[str, InventoryEntry]


def load_inventory(scan: Scan, raw: bytes) -> Inventory:
    names: dict[str, InventoryEntry] = {}
    for table in scan.tables:
        for column in table.columns:
            if column.status != Status.PERSONAL or column.dismissal is not None:
                continue
            key = "_".join(normalize_name(column.name))
            categories = set(column.categories)
            sensitive = column.sensitive
            tables = frozenset({table.name})
            previous = names.get(key)
            if previous is not None:
                categories.update(previous.categories)
                sensitive |= previous.sensitive
                tables |= previous.tables
            names[key] = InventoryEntry(
                tuple(category for category in Category if category in categories),
                sensitive,
                tables,
            )
    return Inventory(sha256(raw).hexdigest(), names)


def normalized(name: str) -> str | None:
    key = "_".join(normalize_name(name))
    return key if _NORMALIZED_NAME.fullmatch(key) else None


@dataclass(frozen=True)
class ArgVerdict:
    categories: list[Category]
    sensitive: bool
    confidence: float
    matched_as: MatchedAs
    names: list[str]


@dataclass(frozen=True)
class _Match:
    categories: Sequence[Category]
    confidence: float
    matched_as: MatchedAs
    name: str | None
    sensitive: bool = False


def _matches_context(context: str, tables: frozenset[str]) -> bool:
    context_tokens = normalize_name(context)
    if not context_tokens:
        return False
    for table in tables:
        table_tokens = normalize_name(table)
        if context_tokens == table_tokens:
            return True
        if table_tokens and context_tokens[-1] in singular_candidates(table_tokens[-1]):
            return True
    return False


def classify_arg(arg: ExtractedArg, inventory: Inventory | None) -> ArgVerdict | None:
    matches: list[_Match] = []
    for extracted in arg.names:
        tokens = normalize_name(extracted.name)
        if tokens and tokens[-1] == "id":
            continue

        key = "_".join(tokens)
        name = key if _NORMALIZED_NAME.fullmatch(key) else None
        context = extracted.context or ""
        detections = detect_column(table=context, column=extracted.name, samples=[]).detections
        verdict = classify_column(detections, column=extracted.name, is_text=False, samples=[])
        if verdict.status == Status.PERSONAL:
            confidence = max(
                detection.confidence
                for detection in detections
                if detection.confidence >= CONFIDENCE_THRESHOLD
            )
            matches.append(_Match(verdict.categories, confidence, MatchedAs.NAME, name))

        entry = inventory.names.get(key) if inventory is not None and key else None
        if entry is not None:
            confidence = 0.8 if _matches_context(context, entry.tables) else 0.7
            matches.append(
                _Match(entry.categories, confidence, MatchedAs.INVENTORY, name, entry.sensitive)
            )

    if arg.whole_object is not None:
        name = normalized(arg.whole_object)
        if name in _PERSON_OBJECTS or arg.whole_object in _REQUEST_OBJECTS:
            matches.append(_Match((Category.IDENTIFIER,), 0.6, MatchedAs.WHOLE_OBJECT, name))

    if not matches:
        return None
    winner = max(
        matches, key=lambda match: (match.confidence, -_MATCH_ORDER.index(match.matched_as))
    )
    categories = {category for match in matches for category in match.categories}
    sensitive = bool(categories & {Category.SENSITIVE, Category.MINORS}) or any(
        match.sensitive for match in matches
    )
    names = list(dict.fromkeys(match.name for match in matches if match.name is not None))
    return ArgVerdict(
        [category for category in Category if category in categories],
        sensitive,
        winner.confidence,
        winner.matched_as,
        names[:5],
    )
