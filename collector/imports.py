"""Import preserved CSV batches into Postgres."""

from __future__ import annotations

import csv
import sys
from pathlib import Path
from typing import Any

from shared.db import execute_many


GOOGLE_INSERT_SQL = """
INSERT INTO google_results (
    discovery_run_id,
    source_batch_file,
    source_batch_index,
    source_row_number,
    query,
    search_url,
    search_page,
    result_type,
    position,
    absolute_position,
    title,
    url,
    displayed_url,
    description,
    retrieved_at,
    run_id,
    dataset_id,
    raw
) VALUES (
    %(discovery_run_id)s,
    %(source_batch_file)s,
    %(source_batch_index)s,
    %(source_row_number)s,
    %(query)s,
    %(search_url)s,
    %(search_page)s,
    %(result_type)s,
    %(position)s,
    %(absolute_position)s,
    %(title)s,
    %(url)s,
    %(displayed_url)s,
    %(description)s,
    %(retrieved_at)s,
    %(run_id)s,
    %(dataset_id)s,
    %(raw)s::jsonb
)
ON CONFLICT (source_batch_file, source_row_number)
DO UPDATE SET
    discovery_run_id = EXCLUDED.discovery_run_id,
    query = EXCLUDED.query,
    search_url = EXCLUDED.search_url,
    search_page = EXCLUDED.search_page,
    result_type = EXCLUDED.result_type,
    position = EXCLUDED.position,
    absolute_position = EXCLUDED.absolute_position,
    title = EXCLUDED.title,
    url = EXCLUDED.url,
    displayed_url = EXCLUDED.displayed_url,
    description = EXCLUDED.description,
    retrieved_at = EXCLUDED.retrieved_at,
    run_id = EXCLUDED.run_id,
    dataset_id = EXCLUDED.dataset_id,
    raw = EXCLUDED.raw,
    updated_at = now()
"""


def set_large_csv_field_limit() -> None:
    limit = sys.maxsize
    while True:
        try:
            csv.field_size_limit(limit)
            return
        except OverflowError:
            limit //= 10


def parse_int(value: str | None) -> int | None:
    if value in (None, ""):
        return None
    try:
        return int(value)
    except ValueError:
        return None


def parse_batch_index(path: Path) -> int:
    stem = path.stem
    if not stem.startswith("batch_"):
        return 0
    try:
        return int(stem.removeprefix("batch_"))
    except ValueError:
        return 0


def google_rows_from_csv(path: Path) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    batch_index = parse_batch_index(path)
    with path.open("r", encoding="utf-8", newline="") as file:
        reader = csv.DictReader(file)
        for row_number, row in enumerate(reader, start=1):
            rows.append(
                {
                    "source_batch_file": str(path),
                    "discovery_run_id": None,
                    "source_batch_index": batch_index,
                    "source_row_number": row_number,
                    "query": row.get("query") or "",
                    "search_url": row.get("search_url") or "",
                    "search_page": parse_int(row.get("search_page")),
                    "result_type": row.get("result_type") or "",
                    "position": parse_int(row.get("position")),
                    "absolute_position": parse_int(row.get("absolute_position")),
                    "title": row.get("title") or "",
                    "url": row.get("url") or "",
                    "displayed_url": row.get("displayed_url") or "",
                    "description": row.get("description") or "",
                    "retrieved_at": row.get("retrieved_at") or None,
                    "run_id": row.get("run_id") or "",
                    "dataset_id": row.get("dataset_id") or "",
                    "raw": dict(row),
                }
            )
    return rows


def import_google_csv_dir(conn: Any, input_dir: Path) -> int:
    set_large_csv_field_limit()
    total = 0
    for path in sorted(input_dir.glob("batch_*.csv")):
        rows = google_rows_from_csv(path)
        if rows:
            execute_many(conn, GOOGLE_INSERT_SQL, rows)
            total += len(rows)
    conn.commit()
    return total
