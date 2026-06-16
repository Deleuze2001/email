"""Small psycopg wrapper and SQL helpers shared across containers."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Iterable

try:
    import psycopg
    from psycopg.rows import dict_row
except ImportError as exc:  # pragma: no cover - environment dependent.
    psycopg = None
    dict_row = None
    PSYCOPG_IMPORT_ERROR = exc
else:
    PSYCOPG_IMPORT_ERROR = None


SCHEMA_PATH = Path(__file__).resolve().parents[1] / "sql" / "001_schema.sql"


def require_psycopg() -> None:
    if PSYCOPG_IMPORT_ERROR is not None or psycopg is None:
        raise RuntimeError(
            "Missing psycopg. Install dependencies with `python3 -m pip install -r requirements.txt`."
        ) from PSYCOPG_IMPORT_ERROR


def connect(database_url: str):
    require_psycopg()
    return psycopg.connect(database_url, row_factory=dict_row)


def init_db(database_url: str) -> None:
    with connect(database_url) as conn:
        conn.execute(SCHEMA_PATH.read_text(encoding="utf-8"))
        conn.commit()


def json_dumps(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, sort_keys=True)


def execute_many(conn: Any, sql: str, rows: Iterable[dict[str, Any]]) -> None:
    with conn.cursor() as cur:
        cur.executemany(sql, rows)


def fetch_all(conn: Any, sql: str, params: tuple[Any, ...] = ()) -> list[dict[str, Any]]:
    with conn.cursor() as cur:
        cur.execute(sql, params)
        return list(cur.fetchall())


def fetch_one(conn: Any, sql: str, params: tuple[Any, ...] = ()) -> dict[str, Any] | None:
    with conn.cursor() as cur:
        cur.execute(sql, params)
        return cur.fetchone()

