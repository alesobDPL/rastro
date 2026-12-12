from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import UTC, datetime
from itertools import islice

from rastro import __version__
from rastro.config import LoadedConfig, apply_marks
from rastro.connectors.types import (
    CatalogNotice,
    ColumnInfo,
    Connector,
    TableReadError,
    TableSample,
)
from rastro.detection.classify import classify_column
from rastro.detection.detect import Detection, detect_column
from rastro.llm.client import LLMClient
from rastro.llm.layer import LLMOptions, run_llm_layer
from rastro.masking import mask
from rastro.models import (
    Column,
    Detector,
    Finding,
    Scan,
    Settings,
    Status,
    Summary,
    Suppression,
    Table,
    ValueKind,
)
from rastro.risk import assess

_CATALOG_NOTICE_MESSAGES = {
    "schema": (
        "Aviso. No se pudo confirmar que la cuenta tenga SELECT sobre todo el esquema {schema}: "
        "MySQL oculta las tablas y columnas sin permiso, "
        "así que el inventario puede estar incompleto."
    ),
    "hidden_columns": (
        "Aviso. La cuenta no ve todas las columnas de {schema}.{table}: "
        "el inventario de esa tabla está incompleto."
    ),
    "unreadable": "Aviso. La cuenta no puede leer {schema}.{table}: puede tener columnas ocultas.",
}


@dataclass
class ScanRequest:
    sample_size: int = 50
    schemas: list[str] = field(default_factory=list)
    exclude_tables: list[str] = field(default_factory=list)
    llm: LLMOptions | None = None
    config: LoadedConfig | None = None


def _to_finding(detection: Detection) -> Finding:
    evidence = detection.raw_evidence
    if detection.detector == Detector.PATTERN:
        evidence = mask(evidence, detection.kind or ValueKind.GENERIC)
    return Finding(
        category=detection.category,
        subcategory=detection.subcategory,
        sensitivity=detection.sensitivity,
        confidence=detection.confidence,
        detector=detection.detector,
        rule_id=detection.rule_id,
        evidence=evidence,
    )


def _scan_column(table_name: str, info: ColumnInfo, sample: TableSample) -> Column:
    sampled_rows = sample.rows if info.sampled else 0
    values = sample.values.get(info.name, []) if sampled_rows else []
    detection = detect_column(table=table_name, column=info.name, samples=values)
    verdict = classify_column(
        detection.detections, column=info.name, is_text=info.is_text, samples=values
    )
    strongest_pattern = max(
        (item for item in detection.detections if item.detector == Detector.PATTERN),
        key=lambda item: item.confidence,
        default=None,
    )
    pattern_kind = strongest_pattern.kind if strongest_pattern else None
    sample_kind = pattern_kind or ValueKind.GENERIC
    distinct_values = dict.fromkeys(value for value in values if value and value.strip())
    return Column(
        name=info.name,
        data_type=info.data_type,
        nullable=info.nullable,
        null_ratio=values.count(None) / sampled_rows if sampled_rows else None,
        status=verdict.status,
        sensitive=verdict.sensitive,
        categories=verdict.categories,
        masked_samples=[mask(value, sample_kind) for value in islice(distinct_values, 3)],
        findings=[_to_finding(item) for item in detection.detections],
        suppressed=[
            Suppression(rule_id=record.rule_id, context=record.context, detector=record.detector)
            for record in detection.suppressed
        ],
    )


def run_scan(
    connector: Connector, request: ScanRequest, progress: Callable[[str], None] | None = None,
    llm_client: LLMClient | None = None,
) -> Scan:
    started_at = datetime.now(UTC)
    source = connector.source()
    table_infos = connector.list_tables(schemas=request.schemas, exclude=request.exclude_tables)
    if progress is not None:
        catalog_notices = getattr(connector, "catalog_notices", None)
        if callable(catalog_notices):
            notices = catalog_notices(table_infos)
            if isinstance(notices, (list, tuple)):
                for notice in notices:
                    if isinstance(notice, CatalogNotice):
                        template = _CATALOG_NOTICE_MESSAGES[notice.kind]
                        progress(template.format(schema=notice.schema, table=notice.table))
    tables: list[Table] = []
    samples = {}
    for index, info in enumerate(table_infos, start=1):
        if progress is not None:
            progress(f"Escaneando {info.schema}.{info.name} ({index}/{len(table_infos)})")
        sample = TableSample(rows=0, values={})
        error = None
        if any(column.sampled for column in info.columns):
            try:
                sample = connector.sample(info, request.sample_size)
            except TableReadError as exc:
                error = str(exc)
        if request.llm is not None:
            samples[info.schema, info.name] = sample.values
        tables.append(Table(
            schema_name=info.schema,
            name=info.name,
            estimated_rows=info.estimated_rows,
            sampled_rows=sample.rows,
            error=error,
            columns=[_scan_column(info.name, column, sample) for column in info.columns],
        ))

    config_settings = None
    if request.config is not None:
        config_settings = apply_marks(tables, request.config)
        if progress is not None:
            progress(
                f"Marcas de rastro.yml: {config_settings.applied} aplicadas, "
                f"{len(config_settings.stale)} obsoletas."
            )
            for mark in config_settings.stale:
                location = f"{mark.schema_name}.{mark.table}"
                if mark.column is not None:
                    location += f".{mark.column}"
                progress(f"Aviso. Marca obsoleta: {location}")
            for index in request.config.duplicates:
                progress(f"Aviso. Marca repetida: entrada {index}")

    layers = ["name", "pattern"]
    llm_settings = llm_summary = None
    if request.llm is not None:
        tables, llm_settings, llm_summary = run_llm_layer(
            tables, samples, primary_keys={}, options=request.llm,
            client=llm_client, progress=progress,
        )
        layers.append("llm")
    assessment = assess(tables)
    columns = [column for table in tables for column in table.columns]
    active_columns = [column for column in columns if column.dismissal is None]
    return Scan(
        rastro_version=__version__,
        started_at=started_at,
        finished_at=datetime.now(UTC),
        source=source,
        settings=Settings(
            sample_size=request.sample_size,
            schemas=request.schemas,
            excluded_tables=request.exclude_tables,
            layers=layers,
            llm=llm_settings,
            config=config_settings,
            risk_model_version=assessment.model_version,
        ),
        summary=Summary(
            tables=len(tables),
            columns=len(columns),
            personal=sum(column.status == Status.PERSONAL for column in active_columns),
            sensitive=sum(column.sensitive for column in active_columns),
            ambiguous=sum(column.status == Status.AMBIGUOUS for column in active_columns),
            dismissed=len(columns) - len(active_columns),
            failed_tables=sum(table.error is not None for table in tables),
            llm=llm_summary,
            risk=assessment.summary,
        ),
        tables=tables,
        recommendations=assessment.recommendations,
    )
