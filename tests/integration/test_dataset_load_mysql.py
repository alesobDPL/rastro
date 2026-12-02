import pytest
from sqlalchemy import make_url

from eval.dataset.build import DEFAULT_SEED, build_dataset
from eval.dataset.load import load_dataset

pytestmark = [pytest.mark.integration, pytest.mark.mysql]


def test_load_mysql_from_scratch(mysql_url):
    import pymysql

    dataset = build_dataset(DEFAULT_SEED)
    schema_names = tuple(schema.name for schema in dataset.schemas)
    assert set(schema_names) == {"veterinaria", "ecommerce", "colegio", "rrhh", "municipio"}
    connect_args = make_url(mysql_url).translate_connect_args(username="user")
    placeholders = ", ".join(["%s"] * len(schema_names))

    for _ in range(2):
        load_dataset(mysql_url, DEFAULT_SEED)

        with pymysql.connect(**connect_args) as connection, connection.cursor() as cursor:
            cursor.execute(
                "SELECT SCHEMA_NAME, DEFAULT_CHARACTER_SET_NAME, DEFAULT_COLLATION_NAME "
                f"FROM information_schema.SCHEMATA WHERE SCHEMA_NAME IN ({placeholders})",
                schema_names,
            )
            assert set(cursor.fetchall()) == {
                (schema, "utf8mb4", "utf8mb4_0900_ai_ci") for schema in schema_names
            }

            for schema in dataset.schemas:
                cursor.execute(
                    "SELECT TABLE_NAME FROM information_schema.TABLES "
                    "WHERE TABLE_SCHEMA = %s AND TABLE_TYPE = 'BASE TABLE'",
                    (schema.name,),
                )
                assert {name for (name,) in cursor.fetchall()} == {
                    table.name for table in schema.tables
                }

                for table in schema.tables:
                    cursor.execute(f"SELECT COUNT(*) FROM `{schema.name}`.`{table.name}`")
                    assert cursor.fetchone() == (len(table.rows),)
