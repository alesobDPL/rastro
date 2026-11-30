import subprocess
import sys
from textwrap import dedent


def test_plain_scan_neither_imports_sdk_nor_contacts_external_hosts():
    script = dedent("""
        import json
        import socket
        import sys

        destinations = []

        def intercept(sock, address):
            destinations.append(address[0])
            raise OSError("Conexión interceptada")

        def intercept_create(address, *args, **kwargs):
            return intercept(None, address)

        socket.socket.connect = intercept
        socket.socket.connect_ex = intercept
        socket.create_connection = intercept_create

        from unittest.mock import Mock
        from typer.testing import CliRunner
        from rastro import cli
        from rastro.connectors.types import ColumnInfo, TableInfo, TableSample
        from rastro.models import Source

        db = Mock()
        db.source.return_value = Source(engine="postgresql", host=None, port=None,
                                        database="prueba", user="lector")
        db.list_tables.return_value = [
            TableInfo("taller", "hojas", 1, [ColumnInfo("pieza", "text", True, True, True)])
        ]
        db.sample.return_value = TableSample(1, {"pieza": ["ejemplo"]})
        cli.PostgresConnector = Mock(return_value=db)
        result = CliRunner().invoke(cli.app, ["scan", "postgresql://localhost/prueba"])
        assert result.exit_code == 0 and json.loads(result.stdout)["summary"]["tables"] == 1
        print("openai" in sys.modules)
        print(json.dumps([d for d in destinations if d not in ("localhost", "127.0.0.1", "::1")]))
    """)
    result = subprocess.run([sys.executable, "-c", script], check=True, capture_output=True,
                            text=True, timeout=30)
    assert result.stdout.splitlines() == ["False", "[]"]
