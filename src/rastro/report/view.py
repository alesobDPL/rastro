"""Proyección inmutable de los datos que pueden aparecer en el reporte."""

from dataclasses import dataclass
from datetime import date, datetime

import yaml

from rastro.models import Column, Dismissal, RiskLevel, Scan, Status, Table

LABELS = {
    "low": "bajo", "medium": "medio", "high": "alto", "critical": "crítico",
    "personal": "personal", "ambiguous": "ambiguo", "not_personal": "no personal",
    "identifier": "identificador", "contact": "contacto", "location": "ubicación",
    "financial": "financiero", "sensitive": "sensible", "minors": "menores",
    "health": "salud", "biometric": "biometría", "ethnic_origin": "origen étnico",
    "beliefs": "creencias", "sexual_orientation": "orientación sexual",
    "political_affiliation": "afiliación política", "union_affiliation": "afiliación sindical",
    "name": "nombre", "pattern": "patrón", "llm": "IA",
    "sensitivity_low": "sensibilidad baja", "sensitivity_medium": "sensibilidad media",
    "sensitivity_high": "sensibilidad alta", "identifiable": "identificable",
    "volume_1k": "volumen desde mil filas", "volume_100k": "volumen desde cien mil filas",
}


def label(value: str) -> str:
    return LABELS.get(value, value)


@dataclass(frozen=True)
class Header:
    database: str
    engine: str
    started_at: datetime
    rastro_version: str
    layers: tuple[str, ...]
    llm_model: str | None
    llm_cost_usd: float | None


@dataclass(frozen=True)
class LevelCounts:
    critical: int
    high: int
    medium: int
    low: int


@dataclass(frozen=True)
class ReportSummary:
    personal: int
    sensitive: int
    ambiguous: int
    dismissed: int
    columns: int
    tables: int
    column_risk: LevelCounts
    table_risk: LevelCounts
    failed_tables: tuple[tuple[str, str], ...]


@dataclass(frozen=True)
class Factor:
    code: str
    points: int


@dataclass(frozen=True)
class Risk:
    level: RiskLevel
    score: int
    factors: tuple[Factor, ...] = ()


@dataclass(frozen=True)
class RecommendationView:
    id: str
    title: str
    text: str


@dataclass(frozen=True)
class FindingView:
    category: str
    subcategory: str | None
    confidence: float
    detector: str
    rule_id: str


@dataclass(frozen=True)
class ColumnView:
    name: str
    data_type: str
    status: Status
    sensitive: bool
    categories: tuple[str, ...]
    max_confidence: float | None
    detectors: tuple[str, ...]
    findings: tuple[FindingView, ...]
    risk: Risk | None
    recommendations: tuple[RecommendationView, ...]


@dataclass(frozen=True)
class RiskTable:
    schema: str
    name: str
    risk: Risk
    columns: tuple[ColumnView, ...]
    recommendations: tuple[RecommendationView, ...]


@dataclass(frozen=True)
class InventoryTable:
    schema: str
    name: str
    columns: tuple[ColumnView, ...]
    open: bool


@dataclass(frozen=True)
class Inventory:
    tables: tuple[InventoryTable, ...]
    not_personal: int


@dataclass(frozen=True)
class ColumnLocation:
    schema: str
    table: str
    column: str


@dataclass(frozen=True)
class Dismissed:
    schema: str
    table: str
    column: str
    reason: str
    marked_by: str | None
    marked_at: date | None
    warning: str | None
    column_count: int


@dataclass(frozen=True)
class Stale:
    schema: str
    table: str
    column: str | None


@dataclass(frozen=True)
class ConfigView:
    file_name: str
    marks: int
    applied: int
    stale: tuple[Stale, ...]


@dataclass(frozen=True)
class Calculation:
    factors: tuple[Factor, ...]
    thresholds: str
    model_version: str | None


@dataclass(frozen=True)
class ReportView:
    header: Header
    summary: ReportSummary
    risk_tables: tuple[RiskTable, ...]
    inventory: Inventory
    review: tuple[ColumnLocation, ...]
    dismissed: tuple[Dismissed, ...]
    config: ConfigView | None
    calculation: Calculation
    limits: tuple[str, ...]
    yaml_fragments: tuple[str, ...]
    no_personal_columns: bool
    all_tables_failed: bool


def _column_view(
    column: Column, catalog: dict[str, RecommendationView],
) -> ColumnView:
    findings = tuple(
        FindingView(f.category, f.subcategory, f.confidence, f.detector, f.rule_id)
        for f in column.findings
    )
    risk = column.risk
    return ColumnView(
        column.name, column.data_type, column.status, column.sensitive,
        tuple(dict.fromkeys(column.categories)),
        max((finding.confidence for finding in findings), default=None),
        tuple(dict.fromkeys(finding.detector for finding in findings)),
        findings,
        Risk(risk.level, risk.score, tuple(Factor(f.code, f.points) for f in risk.factors))
        if risk else None,
        tuple(catalog[key] for key in dict.fromkeys(column.recommendations) if key in catalog),
    )


def _dismissed_row(
    table: Table, name: str, mark: Dismissal, sensitive: bool, count: int,
) -> Dismissed:
    return Dismissed(
        table.schema_name, table.name, name, mark.reason, mark.marked_by, mark.marked_at,
        "las reglas la consideraban sensible" if sensitive else None, count,
    )


def _dismissals(table: Table, whole_mark: Dismissal | None) -> tuple[Dismissed, ...]:
    if whole_mark:
        count = len(table.columns)
        return (_dismissed_row(
            table, f"todas ({count})", whole_mark, any(c.sensitive for c in table.columns), count,
        ),)
    return tuple(
        _dismissed_row(table, c.name, c.dismissal, c.sensitive, 1)
        for c in table.columns if c.dismissal and c.dismissal.scope == "column"
    )


def _table_mark(table: Table) -> Dismissal | None:
    if table.columns and all(c.dismissal and c.dismissal.scope == "table" for c in table.columns):
        return table.columns[0].dismissal
    return None


def build_view(scan: Scan) -> ReportView:
    settings, summary = scan.settings, scan.summary
    header = Header(
        scan.source.database, scan.source.engine, scan.started_at, scan.rastro_version,
        tuple(settings.layers),
        settings.llm.model if summary.llm and settings.llm else None,
        summary.llm.cost_usd if summary.llm else None,
    )
    failed = tuple((t.schema_name, t.name) for t in scan.tables if t.error is not None)
    report_summary = ReportSummary(
        summary.personal, summary.sensitive, summary.ambiguous, summary.dismissed,
        summary.columns, summary.tables, LevelCounts(**summary.risk.columns.model_dump()),
        LevelCounts(**summary.risk.tables.model_dump()), failed,
    )
    catalog = {r.id: RecommendationView(r.id, r.title, r.text) for r in scan.recommendations}
    risk_tables = []
    inventory = []
    review = []
    dismissed = []
    fragments = []
    factors = {}
    not_personal = 0
    tables = sorted(
        scan.tables, key=lambda t: (-(t.risk.score if t.risk else -1), t.schema_name, t.name),
    )
    for table in tables:
        whole_mark = _table_mark(table)
        dismissed.extend(_dismissals(table, whole_mark))
        if whole_mark:
            continue
        columns = []
        for column in table.columns:
            if column.dismissal:
                continue
            if column.status == Status.NOT_PERSONAL:
                not_personal += 1
                continue
            projected = _column_view(column, catalog)
            columns.append(projected)
            if projected.risk:
                factors.update(dict.fromkeys(projected.risk.factors))
            location = ColumnLocation(table.schema_name, table.name, column.name)
            if column.status == Status.AMBIGUOUS:
                review.append(location)
            fragments.append(yaml.safe_dump(
                {"not_personal": [{
                    "schema": location.schema, "table": location.table,
                    "column": location.column, "reason": "",
                }]},
                sort_keys=False, allow_unicode=True,
            ))
        risk = table.risk
        if risk:
            personal = tuple(c for c in columns if c.status == Status.PERSONAL)
            used = {r.id for column in personal for r in column.recommendations}
            risk_tables.append(RiskTable(
                table.schema_name, table.name, Risk(risk.level, risk.score), personal,
                tuple(r for r in catalog.values() if r.id in used),
            ))
        if columns:
            inventory.append(InventoryTable(
                table.schema_name, table.name, tuple(columns),
                bool(risk and risk.level in (RiskLevel.HIGH, RiskLevel.CRITICAL)),
            ))
    config = settings.config
    return ReportView(
        header, report_summary, tuple(risk_tables), Inventory(tuple(inventory), not_personal),
        tuple(review), tuple(dismissed),
        ConfigView(config.file_name, config.marks, config.applied, tuple(
            Stale(mark.schema_name, mark.table, mark.column) for mark in config.stale
        )) if config else None,
        Calculation(tuple(factors), "bajo menos de 35, medio de 35, alto de 60, crítico de 80",
                    settings.risk_model_version),
        (
            "El reporte resume la detección automática sobre una muestra de las primeras filas.",
            "La IA solo puede elevar la clasificación. "
            "Las cifras medidas se publican en el README.",
            "Herramienta técnica de apoyo; no es asesoría legal",
        ),
        tuple(fragments), not inventory, bool(scan.tables) and len(failed) == len(scan.tables),
    )
