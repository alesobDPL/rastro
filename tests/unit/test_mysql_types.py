import pytest

pytest.importorskip("pymysql")

from rastro.connectors import mysql  # noqa: E402


@pytest.mark.parametrize(
    ("data_type", "column_type", "expected"),
    [
        ("char", "char(5)", (True, True)),
        ("varchar", "varchar(255)", (True, True)),
        ("tinytext", "tinytext", (True, True)),
        ("text", "text", (True, True)),
        ("mediumtext", "mediumtext", (True, True)),
        ("longtext", "longtext", (True, True)),
        ("enum", "enum('a','b')", (True, True)),
        ("set", "set('a','b')", (True, True)),
        ("smallint", "smallint", (False, True)),
        ("mediumint", "mediumint", (False, True)),
        ("int", "int unsigned", (False, True)),
        ("bigint", "bigint", (False, True)),
        ("decimal", "decimal(8,2)", (False, True)),
        ("float", "float", (False, True)),
        ("double", "double", (False, True)),
        ("tinyint", "tinyint", (False, True)),
        ("tinyint", "tinyint(4)", (False, True)),
        ("tinyint", "tinyint unsigned", (False, True)),
        ("json", "json", (False, True)),
        ("tinyint", "tinyint(1)", (False, False)),
        ("tinyint", "tinyint(1) unsigned", (False, False)),
        ("bit", "bit(1)", (False, False)),
        ("date", "date", (False, False)),
        ("datetime", "datetime", (False, False)),
        ("timestamp", "timestamp", (False, False)),
        ("time", "time", (False, False)),
        ("year", "year", (False, False)),
        ("binary", "binary(16)", (False, False)),
        ("varbinary", "varbinary(16)", (False, False)),
        ("tinyblob", "tinyblob", (False, False)),
        ("blob", "blob", (False, False)),
        ("mediumblob", "mediumblob", (False, False)),
        ("longblob", "longblob", (False, False)),
        ("geometry", "geometry", (False, False)),
        ("point", "point", (False, False)),
        ("linestring", "linestring", (False, False)),
        ("polygon", "polygon", (False, False)),
        ("multipoint", "multipoint", (False, False)),
        ("multilinestring", "multilinestring", (False, False)),
        ("multipolygon", "multipolygon", (False, False)),
        ("geometrycollection", "geometrycollection", (False, False)),
        ("otro", "otro", (False, False)),
    ],
)
def test_classify(data_type, column_type, expected):
    assert mysql.classify(data_type, column_type) == expected
    assert mysql.classify(data_type.upper(), column_type.upper()) == expected
