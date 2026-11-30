"""Proyección inmutable de los datos que pueden aparecer en el reporte."""

import datetime as dt
import re
from collections import Counter, defaultdict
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
    started_at_text: str = ""
    layers_text: str = ""

    @property
    def show_llm(self) -> bool:
        return "llm" in self.layers and self.llm_cost_usd is not None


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

    @property
    def text(self) -> str:
        return f"{label(self.code)}: {self.points}"


@dataclass(frozen=True)
class Risk:
    level: RiskLevel
    score: int
    factors: tuple[Factor, ...] = ()

    @property
    def meter_width(self) -> int:
        return max(0, min(100, self.score))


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

    @property
    def categories_text(self) -> str:
        return ", ".join(map(label, self.categories))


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
    thresholds_text: str = "bajo < 35 · medio 35–59 · alto 60–79 · crítico ≥ 80"


LEVELS = (RiskLevel.CRITICAL, RiskLevel.HIGH, RiskLevel.MEDIUM, RiskLevel.LOW)


@dataclass(frozen=True)
class Link:
    href: str
    text: str


@dataclass(frozen=True)
class Distribution:
    level: RiskLevel
    tables: int
    columns: int


@dataclass(frozen=True)
class Verdict:
    level: RiskLevel | None
    table_count: int
    column_count: int
    personal_count: int
    personal_table_count: int
    total_tables: int
    schema_count: int

    @property
    def text(self) -> str:
        if self.level is None:
            return "Datos personales sin puntaje"
        return (
            f"{self.table_count} tablas y {self.column_count} columnas "
            f"en nivel {label(self.level)}"
        )

    @property
    def coverage(self) -> str:
        return (
            f"{self.personal_count} columnas personales en {self.personal_table_count} "
            f"de {self.total_tables} tablas, en {self.schema_count} esquemas. "
            "Rastro no calcula un puntaje único para toda la base: informa el nivel por tabla "
            "y por columna."
        )


@dataclass(frozen=True)
class RecommendationAggregate:
    id: str
    anchor: str
    reference: str
    title: str
    text: str
    table_count: int
    column_count: int
    levels: tuple[tuple[RiskLevel, int], ...]
    highest_level: RiskLevel | None

    @property
    def scope_text(self) -> str:
        return f"Aplica a {self.table_count} tablas · {self.column_count} columnas"

    @property
    def link(self) -> Link:
        return Link(f"#{self.anchor}", self.reference)


@dataclass(frozen=True)
class TableCard:
    anchor: str
    schema: str
    name: str
    risk: Risk | None
    personal: int
    ambiguous: int
    sensitive: int
    not_personal: int
    recommendation_ids: tuple[str, ...]
    columns: tuple[ColumnView, ...]
    findings: tuple[tuple[str, FindingView], ...]
    yaml_fragments: tuple[str, ...]

    @property
    def link(self) -> Link:
        return Link(f"#{self.anchor}", f"{self.schema} · {self.name}")

    @property
    def facts(self) -> str:
        return (
            f"{self.personal} personales · {self.ambiguous} ambiguas · "
            f"{self.sensitive} sensibles · {self.not_personal} no personales"
        )

    @property
    def measures(self) -> int:
        return len(self.recommendation_ids)

    @property
    def findings_title(self) -> str:
        return f"Hallazgos ({len(self.findings)})"

    @property
    def fragments_title(self) -> str:
        return f"Fragmentos para rastro.yml ({len(self.yaml_fragments)})"


@dataclass(frozen=True)
class SchemaGroup:
    name: str
    cards: tuple[TableCard, ...]
    tables: int
    not_personal: int
    levels: tuple[tuple[RiskLevel, int], ...]

    @property
    def heading(self) -> str:
        return f"Esquema {self.name}"

    @property
    def facts(self) -> str:
        return f"{self.tables} tablas · {self.not_personal} columnas no personales"


@dataclass(frozen=True)
class RiskGroup:
    level: RiskLevel
    anchor: str
    open: bool
    rows: tuple[TableCard, ...]

    @property
    def count(self) -> int:
        return len(self.rows)


@dataclass(frozen=True)
class Priorities:
    tables: tuple[Link, ...] = ()
    table_count: int = 0
    remaining_count: int = 0
    ambiguous: int = 0
    recommendations: tuple[Link, ...] = ()

    @property
    def more_text(self) -> str:
        return f"y {self.remaining_count} más" if self.remaining_count else ""

    @property
    def urgent_text(self) -> str:
        return f"Atender las {self.table_count} tablas críticas o altas."

    @property
    def review_link(self) -> Link:
        return Link("#revisar", f"Revisar las {self.ambiguous} columnas ambiguas")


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
    verdict: Verdict | None = None
    priorities: Priorities = Priorities()
    risk_groups: tuple[RiskGroup, ...] = ()
    unscored_tables: tuple[TableCard, ...] = ()
    recommendations: tuple[RecommendationAggregate, ...] = ()
    recommendation_links: tuple[tuple[str, Link], ...] = ()
    schemas: tuple[SchemaGroup, ...] = ()
    review_count: int = 0
    marked_count: int = 0
    not_personal_total: int = 0
    distribution: tuple[Distribution, ...] = ()
    toc: tuple[Link, ...] = ()
    review_open: bool = True
    failed_table_names: tuple[str, ...] = ()

    def recommendation_link(self, key: str) -> Link:
        return next(link for item_id, link in self.recommendation_links if item_id == key)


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


def _level_counts(counts: Counter) -> tuple[tuple[RiskLevel, int], ...]:
    return tuple((level, counts[level]) for level in LEVELS if counts[level])


def _aggregate_recommendations(
    cards: list[TableCard], catalog: dict[str, RecommendationView],
) -> tuple[RecommendationAggregate, ...]:
    tables: Counter[str] = Counter()
    columns: Counter[str] = Counter()
    levels: defaultdict[str, Counter] = defaultdict(Counter)
    for card in cards:
        tables.update(card.recommendation_ids)
        for key in card.recommendation_ids:
            if card.risk:
                levels[key][card.risk.level] += 1
        columns.update(
            item.id for column in card.columns if column.status == Status.PERSONAL
            for item in column.recommendations
        )

    def order(key: str) -> tuple[int, int, str]:
        rank = next((i for i, level in enumerate(LEVELS) if levels[key][level]), len(LEVELS))
        return rank, -tables[key], key

    return tuple(
        RecommendationAggregate(
            key, f"rec-{key}", f"Medida {index}", catalog[key].title, catalog[key].text,
            tables[key], columns[key], _level_counts(levels[key]),
            next((level for level in LEVELS if levels[key][level]), None),
        )
        for index, key in enumerate(sorted(tables, key=order), start=1)
    )


def build_view(scan: Scan) -> ReportView:
    settings, summary = scan.settings, scan.summary
    header = Header(
        scan.source.database, scan.source.engine, scan.started_at, scan.rastro_version,
        tuple(settings.layers),
        settings.llm.model if summary.llm and settings.llm else None,
        summary.llm.cost_usd if summary.llm else None,
        started_at_text=(
            scan.started_at.replace(tzinfo=scan.started_at.tzinfo or dt.UTC)
            .astimezone(dt.UTC).strftime("%Y-%m-%d %H:%M UTC")
        ),
        layers_text=", ".join(map(label, settings.layers)),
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
    cards: list[TableCard] = []
    schema_tables: Counter[str] = Counter()
    schema_not_personal: Counter[str] = Counter()
    tables = sorted(
        scan.tables, key=lambda t: (-(t.risk.score if t.risk else -1), t.schema_name, t.name),
    )
    for table in tables:
        whole_mark = _table_mark(table)
        dismissed.extend(_dismissals(table, whole_mark))
        if whole_mark:
            continue
        columns = []
        fragment_start = len(fragments)
        table_not_personal = 0
        if table.error is None:
            schema_tables[table.schema_name] += 1
        for column in table.columns:
            if column.dismissal:
                continue
            if column.status == Status.NOT_PERSONAL:
                not_personal += 1
                table_not_personal += 1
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
            recommendation_ids = {
                item.id for column in columns if column.status == Status.PERSONAL
                for item in column.recommendations
                if re.fullmatch(r"[a-zA-Z0-9_-]+", item.id)
            }
            cards.append(TableCard(
                f"t-{len(cards)}", table.schema_name, table.name,
                Risk(risk.level, risk.score) if risk else None,
                sum(column.status == Status.PERSONAL for column in columns),
                sum(column.status == Status.AMBIGUOUS for column in columns),
                sum(column.sensitive for column in columns), table_not_personal,
                tuple(key for key in catalog if key in recommendation_ids),
                tuple(columns),
                tuple((column.name, finding) for column in columns for finding in column.findings),
                tuple(fragments[fragment_start:]),
            ))
        schema_not_personal[table.schema_name] += table_not_personal

    cards_by_level: defaultdict[RiskLevel, list[TableCard]] = defaultdict(list)
    cards_by_schema: defaultdict[str, list[TableCard]] = defaultdict(list)
    for card in cards:
        cards_by_schema[card.schema].append(card)
        if card.risk:
            cards_by_level[card.risk.level].append(card)
    groups = tuple(
        RiskGroup(level, f"nivel-{level.value}", level in LEVELS[:2], tuple(cards_by_level[level]))
        for level in LEVELS if cards_by_level[level]
    )
    column_levels = Counter(
        column.risk.level for card in cards for column in card.columns if column.risk
    )
    distribution = tuple(
        Distribution(level, len(cards_by_level[level]), column_levels[level]) for level in LEVELS
    )
    schemas = tuple(
        SchemaGroup(
            name, tuple(cards_by_schema[name]), schema_tables[name], schema_not_personal[name],
            _level_counts(Counter(card.risk.level for card in cards_by_schema[name] if card.risk)),
        )
        for name in sorted(schema_tables.keys() | cards_by_schema.keys())
    )
    personal_count = sum(card.personal for card in cards)
    personal_tables = sum(card.personal > 0 for card in cards)
    highest = next((row for row in distribution if row.tables or row.columns), None)
    verdict = Verdict(
        highest.level if highest else None,
        highest.tables if highest else 0, highest.columns if highest else 0,
        personal_count, personal_tables, len(scan.tables),
        len({card.schema for card in cards if card.personal}),
    ) if personal_count else None
    recommendations = _aggregate_recommendations(cards, catalog)
    urgent = [card.link for group in groups if group.open for card in group.rows]
    frequent = sorted(recommendations, key=lambda item: -item.table_count)[:3]
    priorities = Priorities(
        tuple(urgent[:6]), len(urgent), max(0, len(urgent) - 6),
        len(review), tuple(item.link for item in frequent),
    )
    marked_count = sum(row.column_count for row in dismissed)
    config = settings.config
    toc = tuple(Link(f"#{anchor}", f"{title} ({count})") for anchor, title, count in (
        ("resumen", "Resumen", personal_count),
        ("riesgo", "Tablas por riesgo", len(cards)),
        ("recomendaciones", "Recomendaciones", len(recommendations)),
        ("inventario", "Inventario", len(cards)),
        ("revisar", "Revisar", len(review)),
        ("marcadas", "Marcadas", marked_count),
        ("calculo", "Cómo se calcula", len(factors)),
        ("limites", "Límites", 3),
    ))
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
        verdict=verdict,
        priorities=priorities,
        risk_groups=groups,
        unscored_tables=tuple(card for card in cards if card.risk is None),
        recommendations=recommendations,
        recommendation_links=tuple((item.id, item.link) for item in recommendations),
        schemas=schemas,
        review_count=len(review),
        marked_count=marked_count,
        not_personal_total=not_personal,
        distribution=distribution,
        toc=toc,
        review_open=len(review) <= 10,
        failed_table_names=tuple(f"{schema} · {table}" for schema, table in failed),
    )
