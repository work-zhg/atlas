from __future__ import annotations

import threading
from typing import Any

import psycopg
from psycopg.rows import dict_row

from .config import Config

AT_ONCE = threading.BoundedSemaphore(3)


class Database:
    def __init__(self, config: Config) -> None:
        self._config = config

    def rows(self, database: str, query: str, **params: Any) -> list[dict[str, Any]]:
        with (
            AT_ONCE,
            psycopg.connect(
                host=self._config.db_host,
                port=self._config.db_port,
                user=self._config.db_user,
                password=self._config.db_password,
                dbname=database,
                options="-c default_transaction_read_only=on -c statement_timeout=10000",
                row_factory=dict_row,
            ) as connection,
        ):
            return connection.execute(query, params).fetchall()
