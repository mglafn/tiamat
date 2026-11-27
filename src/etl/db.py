"""
src/etl/db.py
-------------
Shared DuckDB connection context managers, memory profiles, and named row helpers.
"""

from contextlib import contextmanager
from pathlib import Path
from typing import Any, Iterator, Mapping, Optional, Sequence

import duckdb

BUILD_DB_CONFIG: dict[str, str] = {
    "max_memory": "2GB",
    "threads": "4",
    "preserve_insertion_order": "false",
}

PRUNE_DB_CONFIG: dict[str, str] = {
    "max_memory": "1.5GB",
    "threads": "2",
    "preserve_insertion_order": "false",
}


@contextmanager
def read_only_connection(db_path: Path) -> Iterator[duckdb.DuckDBPyConnection]:
    """Open a read-only DuckDB connection and ensure it closes cleanly."""
    conn = duckdb.connect(str(db_path), read_only=True)
    try:
        yield conn
    finally:
        conn.close()


@contextmanager
def write_connection(
    db_path: Path, config: Optional[Mapping[str, str]] = None
) -> Iterator[duckdb.DuckDBPyConnection]:
    """Open a writable DuckDB connection with bounded memory/thread configuration."""
    conn = duckdb.connect(str(db_path), config=dict(config or BUILD_DB_CONFIG))
    try:
        yield conn
    finally:
        conn.close()


def fetch_dicts(
    db_conn: duckdb.DuckDBPyConnection, query: str, params: Sequence[Any] = ()
) -> list[dict[str, Any]]:
    """Execute a SQL query and return rows keyed by column name."""
    cursor = db_conn.cursor()
    cursor.execute(query, list(params))
    cols = [desc[0] for desc in cursor.description]
    return [dict(zip(cols, row, strict=True)) for row in cursor.fetchall()]


def fetch_one_dict(
    db_conn: duckdb.DuckDBPyConnection, query: str, params: Sequence[Any] = ()
) -> Optional[dict[str, Any]]:
    """Execute a SQL query and return a single row keyed by column name, or None."""
    cursor = db_conn.cursor()
    cursor.execute(query, list(params))
    row = cursor.fetchone()
    if row is None:
        return None
    cols = [desc[0] for desc in cursor.description]
    return dict(zip(cols, row, strict=True))
