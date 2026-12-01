from collections.abc import Callable
from typing import Literal

from rastro.connectors.postgres import PostgresConnector
from rastro.connectors.types import Connector, InvalidUrl, MissingDriver, UnsupportedEngine


def engine_for_url(url: str) -> Literal["postgresql", "mysql"]:
    scheme, separator, _ = url.partition("://")
    if not separator:
        raise InvalidUrl()
    if scheme in ("postgresql", "postgres"):
        return "postgresql"
    if scheme in ("mysql", "mysql+pymysql"):
        return "mysql"

    engine, _, driver = scheme.partition("+")
    if scheme == "mariadb" or (engine in ("mysql", "mariadb") and driver):
        raise UnsupportedEngine()
    raise InvalidUrl()


def open_connector(
    url: str,
    *,
    postgres: Callable[[str], Connector] = PostgresConnector,
    mysql: Callable[[str], Connector] | None = None,
) -> Connector:
    if engine_for_url(url) == "postgresql":
        return postgres(url)
    if mysql is not None:
        return mysql(url)

    try:
        import pymysql  # noqa: F401
    except ImportError:
        raise MissingDriver() from None

    from rastro.connectors.mysql import MySQLConnector

    return MySQLConnector(url)
