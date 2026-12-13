"""Vista inmutable del reporte de código."""

from dataclasses import dataclass

from rastro.code.models import CodeFindingKind, CodeScan, MatchedAs, Sink
from rastro.report.view import RecommendationView, label

_KIND_LABELS = {
    CodeFindingKind.PII_IN_LOGS: "Datos personales en logs",
    CodeFindingKind.PII_TO_THIRD_PARTY: "Envío a terceros",
}
_SINK_LABELS = {
    Sink.LOGGING: "Logging",
    Sink.CONSOLE: "Consola",
    Sink.PRINT: "print",
    Sink.SEGMENT: "Segment",
    Sink.MIXPANEL: "Mixpanel",
    Sink.POSTHOG: "PostHog",
    Sink.SENTRY: "Sentry",
    Sink.AMPLITUDE: "Amplitude",
    Sink.GTAG: "Google Analytics (gtag)",
    Sink.META_PIXEL: "Meta Pixel",
    Sink.DATA_LAYER: "Google Tag Manager (dataLayer)",
}
_MATCH_LABELS = {
    MatchedAs.NAME: "por nombre",
    MatchedAs.INVENTORY: "por inventario",
    MatchedAs.WHOLE_OBJECT: "objeto completo",
}
_BIDI = dict.fromkeys(map(ord, "\u061c\u200e\u200f\u202a\u202b\u202c\u202d\u202e"
                              "\u2066\u2067\u2068\u2069"), "�")
EMPTY_MESSAGE = (
    "No se encontraron datos personales en logs ni en SDKs de terceros con las reglas de rastro"
)
_LIMITS = (
    "El análisis se limita a la misma expresión.",
    "La cobertura abarca los SDKs listados y los sumideros reconocidos en el código. "
    "Quedan fuera los envíos genéricos por red, los destinos de logs externos "
    "y los wrappers propios.",
    "Los nombres opacos solo se detectan mediante el inventario "
    "o como parte de un objeto completo.",
    "Las reglas de Semgrep CE se prueban en Linux.",
    "Cada hallazgo indica una posible fuga con un nivel de confianza. "
    "Los niveles de log y los filtros pueden impedir que el dato llegue a producción.",
)
FINDING_HEADERS = (
    "Ruta", "Línea", "Tipo", "Sumidero o proveedor", "Categorías", "Confianza",
    "Cómo se detectó", "Recomendaciones",
)


def _visible_text(value: str) -> str:
    return str(value).translate(_BIDI)


@dataclass(frozen=True)
class CodeFindingRow:
    path: str
    line: str
    kind: str
    sink: str
    categories: str
    sensitive: bool
    confidence: float
    matched_as: str
    recommendations: str


@dataclass(frozen=True)
class CodeReportView:
    root_name: str
    metadata: tuple[tuple[str, str], ...]
    summary: tuple[tuple[str, int], ...]
    rows: tuple[CodeFindingRow, ...]
    recommendations: tuple[RecommendationView, ...]
    limits: tuple[str, ...]
    empty: bool


def build_code_view(scan: CodeScan) -> CodeReportView:
    recommendations = tuple(
        RecommendationView(
            _visible_text(item.id), _visible_text(item.title), _visible_text(item.text),
        )
        for item in scan.recommendations
    )
    titles = {item.id: item.title for item in recommendations}
    rows = tuple(
        CodeFindingRow(
            path=_visible_text(item.path),
            line=str(item.line_start) if item.line_start == item.line_end else (
                f"{item.line_start}–{item.line_end}"
            ),
            kind=_KIND_LABELS[item.kind],
            sink=_SINK_LABELS[item.sink],
            categories=", ".join(map(label, item.data_categories)),
            sensitive=item.sensitive,
            confidence=item.confidence,
            matched_as=_MATCH_LABELS[item.matched_as],
            recommendations="; ".join(titles[identifier] for identifier in item.recommendations),
        )
        for item in scan.findings
    )
    summary = scan.summary
    errors = summary.files_with_errors
    return CodeReportView(
        root_name=_visible_text(scan.source.root_name),
        metadata=(
            ("Versión de Rastro", _visible_text(scan.rastro_version)),
            ("Versión de Semgrep", _visible_text(scan.settings.semgrep_version)),
            ("Versión del esquema", scan.schema_version),
            ("Fecha de inicio", scan.started_at.isoformat()),
            ("Fecha de término", scan.finished_at.isoformat()),
        ),
        summary=(
            ("Hallazgos", summary.findings),
            (_KIND_LABELS[CodeFindingKind.PII_IN_LOGS], summary.by_category.pii_in_logs),
            (
                _KIND_LABELS[CodeFindingKind.PII_TO_THIRD_PARTY],
                summary.by_category.pii_to_third_party,
            ),
            ("Sensibles", summary.sensitive_findings),
            ("Archivos escaneados", summary.files_scanned),
            ("Omitidos por superar 1 MB", summary.files_skipped.too_large),
            ("Archivos con errores", errors.parse + errors.timeout + errors.other),
            ("Errores de análisis", errors.parse),
            ("Tiempos de espera agotados", errors.timeout),
            ("Otros errores", errors.other),
            ("Ignorados con nosemgrep", summary.nosemgrep_ignored),
        ),
        rows=rows,
        recommendations=recommendations,
        limits=_LIMITS,
        empty=not rows,
    )
