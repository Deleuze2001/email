"""DB-backed Apify Google search collection for discovery runs."""

from __future__ import annotations

import json
import time
from typing import Any

from collector import apify_google_newsletter_search as apify
from shared.db import execute_many
from shared.discovery import build_apify_actor_input, build_search_queries, normalize_config
from shared.repository import record_event, update_run


GOOGLE_RESULT_INSERT_SQL = """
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


def parse_optional_int(value: Any) -> int | None:
    if value in (None, ""):
        return None
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


def db_rows(discovery_run_id: int, batch_index: int, rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    source_batch_file = f"discovery_run_{discovery_run_id}/google_batch_{batch_index:06d}"
    db_ready: list[dict[str, Any]] = []
    for row_number, row in enumerate(rows, start=1):
        db_ready.append(
            {
                "discovery_run_id": discovery_run_id,
                "source_batch_file": source_batch_file,
                "source_batch_index": batch_index,
                "source_row_number": row_number,
                "query": row.get("query") or "",
                "search_url": row.get("search_url") or "",
                "search_page": parse_optional_int(row.get("search_page")),
                "result_type": row.get("result_type") or "",
                "position": parse_optional_int(row.get("position")),
                "absolute_position": parse_optional_int(row.get("absolute_position")),
                "title": row.get("title") or "",
                "url": row.get("url") or "",
                "displayed_url": row.get("displayed_url") or "",
                "description": row.get("description") or "",
                "retrieved_at": row.get("retrieved_at") or None,
                "run_id": row.get("run_id") or "",
                "dataset_id": row.get("dataset_id") or "",
                "raw": json.dumps(row, ensure_ascii=False, sort_keys=True),
            }
        )
    return db_ready


def run_google_search_db(
    conn: Any,
    *,
    discovery_run_id: int,
    config: dict[str, Any],
    token: str,
) -> dict[str, Any]:
    cfg = normalize_config(config)
    queries = build_search_queries(cfg)
    seen_keys: set[str] = set()
    batch_index = 1
    next_start = 0
    total_rows = 0
    completed_runs = 0
    requested_runs = cfg["maxGoogleSearchRuns"]
    target_rows = cfg["targetRows"]
    actor_id = cfg["actorId"]

    update_run(
        conn,
        discovery_run_id,
        google_started_at="now",
        google_requested_runs=requested_runs,
        current_step="google_search",
    )
    record_event(
        conn,
        discovery_run_id,
        "google_search",
        "info",
        f"Starting Google search discovery with {len(queries)} resolved queries.",
        {"queryCount": len(queries), "maxGoogleSearchRuns": requested_runs, "targetRows": target_rows},
    )
    conn.commit()

    while True:
        if requested_runs and batch_index > requested_runs:
            record_event(conn, discovery_run_id, "google_search", "info", "Reached configured Google run limit.")
            break
        if target_rows and total_rows >= target_rows:
            record_event(conn, discovery_run_id, "google_search", "info", "Reached configured target row count.")
            break

        actor_input = build_apify_actor_input(cfg, start=next_start)
        update_run(conn, discovery_run_id, apify_actor_input=actor_input)
        conn.commit()
        batch_started = time.monotonic()
        record_event(
            conn,
            discovery_run_id,
            "google_search",
            "info",
            f"Starting Apify Google run {batch_index}.",
            {"start": next_start, "actorInput": actor_input},
        )
        conn.commit()

        run = apify.start_run(token, actor_id, actor_input)
        run_id = str(run["id"])
        record_event(
            conn,
            discovery_run_id,
            "google_search",
            "info",
            f"Apify run {run_id} started.",
            {"runId": run_id, "batchIndex": batch_index},
        )
        conn.commit()
        run = apify.wait_for_run(token, run_id, cfg["pollInterval"], cfg["maxRunWaitSeconds"])
        dataset_id = str(run["defaultDatasetId"])
        items = apify.get_dataset_items(token, dataset_id)
        raw_rows = apify.flatten_items(items, batch_index, run, cfg["pageStride"], cfg["includePaid"])
        rows, duplicate_count = apify.filter_seen(raw_rows, seen_keys, cfg["dedupeMode"])
        db_ready = db_rows(discovery_run_id, batch_index, rows)
        if db_ready:
            execute_many(conn, GOOGLE_RESULT_INSERT_SQL, db_ready)

        total_rows += len(rows)
        returned_offsets = sorted(set(apify.item_start_offsets(items, cfg["pageStride"])))
        calculated_next_start = apify.next_start_from_items(items, next_start, cfg["pageStride"])
        metrics = {
            "batchIndex": batch_index,
            "runId": run_id,
            "datasetId": dataset_id,
            "datasetItemCount": len(items),
            "rawRowCount": len(raw_rows),
            "savedRowCount": len(rows),
            "duplicateRowCount": duplicate_count,
            "returnedStartOffsets": returned_offsets,
            "calculatedNextStart": calculated_next_start,
            "seconds": round(time.monotonic() - batch_started, 3),
        }
        completed_runs = batch_index
        update_run(
            conn,
            discovery_run_id,
            google_completed_runs=completed_runs,
            google_result_count=total_rows,
        )
        record_event(
            conn,
            discovery_run_id,
            "google_search",
            "info",
            f"Google run {batch_index} saved {len(rows)} rows.",
            metrics,
        )
        conn.commit()

        if not raw_rows:
            record_event(conn, discovery_run_id, "google_search", "info", "No raw rows returned; stopping Google phase.")
            break
        batch_index += 1
        next_start = calculated_next_start

    update_run(
        conn,
        discovery_run_id,
        google_completed_at="now",
        google_result_count=total_rows,
    )
    conn.commit()
    return {"savedRows": total_rows, "completedRuns": completed_runs}
