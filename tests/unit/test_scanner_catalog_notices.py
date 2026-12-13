import json
from unittest.mock import Mock

import pytest

from rastro.connectors import types
from rastro.models import Source
from rastro.scanner import ScanRequest, run_scan

_SCHEMA_NOTICE = (
    "Aviso. No se pudo confirmar que la cuenta tenga SELECT sobre todo el esquema permisos: "
    "MySQL oculta las tablas y columnas sin permiso, así que el inventario puede estar incompleto."
)


class MemoryConnector:
    def __init__(self):
        self.tables = [types.TableInfo("permisos", "restringida", 1, [
            types.ColumnInfo("id", "int", False, True, False),
        ])]

    def source(self):
        return Source(engine="mysql", database="permisos", host=None, port=None, user="lector")

    def list_tables(self, schemas=(), exclude=()):
        return self.tables

    def sample(self, table, n):
        return types.TableSample(1, {"id": ["1"]})

    def close(self):
        pass


class ConnectorWithNotices(MemoryConnector):
    def __init__(self, result):
        super().__init__()
        self.catalog_notices = Mock(return_value=result)


@pytest.mark.parametrize("container", [list, tuple])
def test_scan_emits_catalog_notices_before_scanning(container):
    connector = ConnectorWithNotices(container([
        types.CatalogNotice("schema", "permisos"),
        object(),
        types.CatalogNotice("hidden_columns", "permisos", "restringida"),
        types.CatalogNotice("unreadable", "permisos", "ilegible"),
    ]))
    progress = []

    run_scan(connector, ScanRequest(), progress.append)

    connector.catalog_notices.assert_called_once_with(connector.tables)
    assert progress == [
        _SCHEMA_NOTICE,
        "Aviso. La cuenta no ve todas las columnas de permisos.restringida: "
        "el inventario de esa tabla está incompleto.",
        "Aviso. La cuenta no puede leer permisos.ilegible: puede tener columnas ocultas.",
        "Escaneando permisos.restringida (1/1)",
    ]


@pytest.mark.parametrize("result", [Mock(), ["Aviso. texto ajeno", object()]])
def test_scan_ignores_unexpected_notice_results(result):
    connector = ConnectorWithNotices(result)
    progress = []

    run_scan(connector, ScanRequest(), progress.append)

    connector.catalog_notices.assert_called_once_with(connector.tables)
    assert progress == ["Escaneando permisos.restringida (1/1)"]


def test_scan_json_is_identical_with_and_without_catalog_notices():
    connector = ConnectorWithNotices([types.CatalogNotice("schema", "permisos")])
    progress = []
    without_progress = run_scan(connector, ScanRequest(), progress=None)
    connector.catalog_notices.assert_not_called()
    with_notices = run_scan(connector, ScanRequest(), progress.append)
    assert progress[0] == _SCHEMA_NOTICE

    other_progress = []
    run_scan(MemoryConnector(), ScanRequest(), other_progress.append)
    assert other_progress == ["Escaneando permisos.restringida (1/1)"]

    payloads = [json.loads(scan.to_json()) for scan in (without_progress, with_notices)]
    for payload in payloads:
        del payload["started_at"], payload["finished_at"]
    assert payloads[0] == payloads[1]


def test_scan_propagates_catalog_connection_failure():
    connector = ConnectorWithNotices(None)
    failure = types.ConnectionFailed()
    connector.catalog_notices.side_effect = failure
    progress = []

    with pytest.raises(types.ConnectionFailed) as caught:
        run_scan(connector, ScanRequest(), progress.append)

    assert caught.value is failure
    assert progress == []
