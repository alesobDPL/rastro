import pytest

pymysql = pytest.importorskip("pymysql")

from rastro.connectors import mysql  # noqa: E402
from rastro.connectors.types import TableReadError  # noqa: E402


@pytest.mark.parametrize(
    ("error_type", "code", "expected"),
    [
        (pymysql.err.OperationalError, 1142, "permiso denegado al leer la tabla"),
        (pymysql.err.OperationalError, 1143, "permiso denegado al leer la tabla"),
        (pymysql.err.OperationalError, 1044, "permiso denegado al leer la tabla"),
        (pymysql.err.OperationalError, 3024, "la consulta superó el tiempo máximo"),
        (pymysql.err.ProgrammingError, 1146, "error al leer la tabla (código 1146)"),
        (pymysql.err.ProgrammingError, None, "error al leer la tabla"),
        (TypeError, 1142, "error al leer la tabla"),
    ],
)
def test_table_read_error_hides_original_message(error_type, code, expected):
    message = "'u'@'h' SENTINEL"
    original = error_type(message) if code is None else error_type(code, message)

    error = mysql.table_read_error(original)

    assert isinstance(error, TableReadError)
    assert str(error) == expected
    assert "SENTINEL" not in repr(error)
