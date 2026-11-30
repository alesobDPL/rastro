from hashlib import sha256

import pytest

from rastro.config import load_config
from rastro.connectors.types import TableInfo, TableSample
from rastro.llm.fake_client import FakeClient, FakeRule
from rastro.llm.layer import LLMOptions
from rastro.models import Category, LLMReason, StaleMark, Status
from rastro.scanner import ScanRequest, run_scan
from tests.unit.test_scanner import MemoryConnector, text_column


@pytest.fixture
def marked_scan_inputs(tmp_path):
    names = ("diagnostico", "notas_tesela", "observaciones_tesela")
    connector = MemoryConnector((
        TableInfo("vidriera", "teselas", 1, [text_column(name) for name in names]),
        TableSample(1, {
            "notas_tesela": ["granulado claro"],
            "observaciones_tesela": ["granulado oscuro"],
        }),
    ))
    path = tmp_path / "criterios.yml"
    path.write_text(
        "version: 1\nnot_personal:\n"
        "  - {schema: vidriera, table: teselas, column: diagnostico, reason: Motivo reservado}\n"
        "  - {schema: vidriera, table: teselas, column: notas_tesela, reason: Motivo privado, "
        "marked_by: Autor reservado}\n"
        "  - {schema: mosaicos, table: teselas, reason: Otro esquema}\n"
        "  - {schema: vidriera, table: teselas, column: notas_tesela, reason: Motivo repetido}\n"
        "  - {schema: vidriera, table: teselas, column: ausente, reason: Otra columna}\n",
        encoding="utf-8",
    )
    return connector, path


def test_marks_change_summary_and_log_only_counts_and_names(marked_scan_inputs):
    connector, path = marked_scan_inputs
    base_messages = []
    base = run_scan(connector, ScanRequest(schemas=["vidriera"]), base_messages.append)
    assert base.settings.config is None
    assert base.summary.dismissed == 0
    assert (base.summary.columns, base.summary.personal, base.summary.sensitive,
            base.summary.ambiguous) == (3, 1, 1, 2)
    messages = []

    scan = run_scan(
        connector, ScanRequest(schemas=["vidriera"], config=load_config(path)), messages.append,
    )

    assert connector.list_args == (["vidriera"], [])
    assert (scan.summary.columns, scan.summary.personal, scan.summary.sensitive,
            scan.summary.ambiguous, scan.summary.dismissed) == (3, 0, 0, 1, 2)
    settings = scan.settings.config
    assert settings.file_name == path.name
    assert settings.sha256 == sha256(path.read_bytes()).hexdigest()
    assert (settings.marks, settings.applied) == (4, 2)
    assert settings.stale == [
        StaleMark(schema="mosaicos", table="teselas"),
        StaleMark(schema="vidriera", table="teselas", column="ausente"),
    ]
    assert messages == base_messages + [
        "Marcas de rastro.yml: 2 aplicadas, 2 obsoletas.",
        "Aviso. Marca obsoleta: mosaicos.teselas",
        "Aviso. Marca obsoleta: vidriera.teselas.ausente",
        "Aviso. Marca repetida: entrada 4",
    ]


def test_dismissed_ambiguous_column_stays_in_llm_context(marked_scan_inputs):
    connector, path = marked_scan_inputs
    client = FakeClient([FakeRule("observaciones_tesela", Category.MINORS, None, 0.8,
                                  LLMReason.TABLE_CONTEXT)])

    scan = run_scan(
        connector, ScanRequest(config=load_config(path), llm=LLMOptions()), llm_client=client,
    )

    request, = client.requests
    assert [column.name for column in request.columns] == [
        "diagnostico", "notas_tesela", "observaciones_tesela",
    ]
    assert [candidate.name for candidate in request.candidates] == ["observaciones_tesela"]
    _, marked, reviewed = scan.tables[0].columns
    assert marked.status == Status.AMBIGUOUS
    assert marked.llm_review is None
    assert reviewed.llm_review is not None
    assert (scan.summary.personal, scan.summary.sensitive, scan.summary.ambiguous) == (1, 1, 0)
