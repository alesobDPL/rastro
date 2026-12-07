import os
import shutil
import sys
from pathlib import Path

import psycopg
import pytest
from sqlalchemy import make_url


@pytest.fixture(scope="session")
def pg_url() -> str:
    url = os.environ.get("RASTRO_TEST_DB_URL")
    if not url:
        pytest.skip("RASTRO_TEST_DB_URL no está definida")

    try:
        with psycopg.connect(url, connect_timeout=3):
            pass
    except psycopg.Error:
        pytest.skip("La base de datos PostgreSQL de pruebas no está disponible")

    return url


@pytest.fixture(scope="session")
def semgrep_bin() -> Path:
    if sys.prefix:
        prefix = Path(sys.prefix)
        for candidate in (prefix / "Scripts" / "semgrep.exe", prefix / "bin" / "semgrep"):
            if candidate.is_file():
                return candidate

    binary = shutil.which("semgrep")
    if binary:
        return Path(binary)
    pytest.skip("Semgrep no está instalado")


@pytest.fixture(scope="session")
def mysql_url() -> str:
    url = os.environ.get("RASTRO_TEST_MYSQL_URL")
    if not url:
        pytest.skip("RASTRO_TEST_MYSQL_URL no está definida")
    try:
        import pymysql
    except ImportError:
        pytest.skip("PyMySQL no está disponible")

    try:
        connect_args = make_url(url).translate_connect_args(username="user")
        with pymysql.connect(**connect_args, connect_timeout=3):
            pass
    except Exception:
        pytest.skip("La base de datos MySQL de pruebas no está disponible")

    return url
