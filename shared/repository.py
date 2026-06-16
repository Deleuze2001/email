"""Database repository helpers for discovery runs and UI summaries."""

from __future__ import annotations

import datetime as dt
import json
from typing import Any

from .db import fetch_all, fetch_one, json_dumps
from .discovery import build_apify_actor_input, normalize_config


APIFY_TOKEN_SETTING = "apify_api_token"


def utc_now() -> str:
    return dt.datetime.now(dt.timezone.utc).replace(microsecond=0).isoformat()


def set_setting(conn: Any, key: str, value: str, *, is_secret: bool = False) -> None:
    conn.execute(
        """
        INSERT INTO app_settings (key, value, is_secret)
        VALUES (%s, %s, %s)
        ON CONFLICT (key)
        DO UPDATE SET value = EXCLUDED.value, is_secret = EXCLUDED.is_secret, updated_at = now()
        """,
        (key, value, is_secret),
    )
    conn.commit()


def get_setting(conn: Any, key: str) -> str:
    row = fetch_one(conn, "SELECT value FROM app_settings WHERE key = %s", (key,))
    return str(row["value"]) if row else ""


def set_apify_token(conn: Any, token: str) -> None:
    set_setting(conn, APIFY_TOKEN_SETTING, token.strip(), is_secret=True)


def get_apify_token(conn: Any) -> str:
    return get_setting(conn, APIFY_TOKEN_SETTING)


def create_discovery_run(conn: Any, config: dict[str, Any]) -> dict[str, Any]:
    normalized = normalize_config(config)
    actor_input = build_apify_actor_input(normalized, start=0)
    row = fetch_one(
        conn,
        """
        INSERT INTO discovery_runs (status, current_step, config, apify_actor_input)
        VALUES ('queued', 'queued', %s::jsonb, %s::jsonb)
        RETURNING *
        """,
        (json_dumps(normalized), json_dumps(actor_input)),
    )
    if row is None:
        raise RuntimeError("Could not create discovery run.")
    record_event(conn, int(row["id"]), "queued", "info", "Discovery run queued.", actor_input)
    conn.commit()
    return row


def record_event(
    conn: Any,
    discovery_run_id: int,
    step: str,
    level: str,
    message: str,
    payload: dict[str, Any] | list[Any] | None = None,
) -> None:
    conn.execute(
        """
        INSERT INTO discovery_run_events (discovery_run_id, step, level, message, payload)
        VALUES (%s, %s, %s, %s, %s::jsonb)
        """,
        (discovery_run_id, step, level, message, json_dumps(payload or {})),
    )


def claim_next_discovery_run(conn: Any) -> dict[str, Any] | None:
    with conn.transaction():
        row = fetch_one(
            conn,
            """
            SELECT *
            FROM discovery_runs
            WHERE status = 'queued'
            ORDER BY id
            FOR UPDATE SKIP LOCKED
            LIMIT 1
            """,
        )
        if row is None:
            return None
        claimed = fetch_one(
            conn,
            """
            UPDATE discovery_runs
            SET status = 'running',
                current_step = 'google_search',
                started_at = coalesce(started_at, now()),
                updated_at = now()
            WHERE id = %s
            RETURNING *
            """,
            (row["id"],),
        )
        if claimed is None:
            raise RuntimeError(f"Could not claim discovery run {row['id']}.")
        record_event(conn, int(row["id"]), "google_search", "info", "Collector claimed discovery run.")
        return claimed


def update_run(conn: Any, discovery_run_id: int, **fields: Any) -> dict[str, Any]:
    if not fields:
        row = get_discovery_run(conn, discovery_run_id)
        if row is None:
            raise RuntimeError(f"Discovery run {discovery_run_id} not found.")
        return row
    allowed = {
        "status",
        "current_step",
        "error_message",
        "apify_actor_input",
        "google_started_at",
        "google_completed_at",
        "scrapy_started_at",
        "scrapy_completed_at",
        "browser_started_at",
        "browser_completed_at",
        "completed_at",
        "google_requested_runs",
        "google_completed_runs",
        "google_result_count",
        "page_probe_count",
        "page_probe_success_count",
        "page_probe_failure_count",
        "browser_probe_count",
        "browser_pipeline_worked_count",
        "browser_pipeline_failed_count",
    }
    assignments: list[str] = []
    params: list[Any] = []
    for key, value in fields.items():
        if key not in allowed:
            raise ValueError(f"Unsupported discovery_runs field: {key}")
        if key == "apify_actor_input":
            assignments.append(f"{key} = %s::jsonb")
            params.append(json_dumps(value))
        elif key.endswith("_at") and value == "now":
            assignments.append(f"{key} = now()")
        else:
            assignments.append(f"{key} = %s")
            params.append(value)
    assignments.append("updated_at = now()")
    params.append(discovery_run_id)
    row = fetch_one(
        conn,
        f"""
        UPDATE discovery_runs
        SET {", ".join(assignments)}
        WHERE id = %s
        RETURNING *
        """,
        tuple(params),
    )
    if row is None:
        raise RuntimeError(f"Discovery run {discovery_run_id} not found.")
    return row


def get_discovery_run(conn: Any, discovery_run_id: int) -> dict[str, Any] | None:
    return fetch_one(conn, "SELECT * FROM discovery_runs WHERE id = %s", (discovery_run_id,))


def latest_discovery_run(conn: Any) -> dict[str, Any] | None:
    return fetch_one(conn, "SELECT * FROM discovery_runs ORDER BY id DESC LIMIT 1")


def list_events(conn: Any, discovery_run_id: int, after_id: int = 0) -> list[dict[str, Any]]:
    return fetch_all(
        conn,
        """
        SELECT id, discovery_run_id, step, level, message, payload, created_at
        FROM discovery_run_events
        WHERE discovery_run_id = %s
          AND id > %s
        ORDER BY id
        LIMIT 200
        """,
        (discovery_run_id, after_id),
    )


def count_page_breakdowns(conn: Any, discovery_run_id: int) -> dict[str, Any]:
    return {
        "success": fetch_all(
            conn,
            """
            SELECT success::text AS label, count(*)::int AS count
            FROM page_probes pp
            JOIN google_results gr ON gr.id = pp.google_result_id
            WHERE gr.discovery_run_id = %s
            GROUP BY success
            ORDER BY count DESC
            """,
            (discovery_run_id,),
        ),
        "failureTypes": fetch_all(
            conn,
            """
            SELECT coalesce(nullif(failure_type, ''), 'none') AS label, count(*)::int AS count
            FROM page_probes pp
            JOIN google_results gr ON gr.id = pp.google_result_id
            WHERE gr.discovery_run_id = %s
              AND success = false
            GROUP BY label
            ORDER BY count DESC, label
            LIMIT 20
            """,
            (discovery_run_id,),
        ),
        "protectionVendors": fetch_all(
            conn,
            """
            SELECT coalesce(nullif(protection_vendor, ''), 'none') AS label, count(*)::int AS count
            FROM page_probes pp
            JOIN google_results gr ON gr.id = pp.google_result_id
            WHERE gr.discovery_run_id = %s
            GROUP BY label
            ORDER BY count DESC, label
            LIMIT 20
            """,
            (discovery_run_id,),
        ),
    }


def count_browser_breakdowns(conn: Any, discovery_run_id: int) -> dict[str, Any]:
    return {
        "pipelineWorked": fetch_all(
            conn,
            """
            SELECT pipeline_worked::text AS label, count(*)::int AS count
            FROM browser_probes bp
            JOIN google_results gr ON gr.id = bp.google_result_id
            WHERE gr.discovery_run_id = %s
            GROUP BY pipeline_worked
            ORDER BY count DESC
            """,
            (discovery_run_id,),
        ),
        "emailFound": fetch_all(
            conn,
            """
            SELECT email_input_found::text AS label, count(*)::int AS count
            FROM browser_probes bp
            JOIN google_results gr ON gr.id = bp.google_result_id
            WHERE gr.discovery_run_id = %s
            GROUP BY email_input_found
            ORDER BY count DESC
            """,
            (discovery_run_id,),
        ),
        "submitFound": fetch_all(
            conn,
            """
            SELECT submit_control_found::text AS label, count(*)::int AS count
            FROM browser_probes bp
            JOIN google_results gr ON gr.id = bp.google_result_id
            WHERE gr.discovery_run_id = %s
            GROUP BY submit_control_found
            ORDER BY count DESC
            """,
            (discovery_run_id,),
        ),
        "failureTypes": fetch_all(
            conn,
            """
            SELECT coalesce(nullif(browser_failure_type, ''), 'none') AS label, count(*)::int AS count
            FROM browser_probes bp
            JOIN google_results gr ON gr.id = bp.google_result_id
            WHERE gr.discovery_run_id = %s
            GROUP BY label
            ORDER BY count DESC, label
            LIMIT 20
            """,
            (discovery_run_id,),
        ),
    }


def sample_browser_probes(conn: Any, discovery_run_id: int) -> list[dict[str, Any]]:
    return fetch_all(
        conn,
        """
        SELECT
            bp.id,
            bp.browser_final_url,
            bp.pipeline_worked,
            bp.email_input_found,
            bp.email_input_selector,
            bp.submit_control_found,
            bp.submit_selector,
            bp.required_fields,
            bp.browser_failure_type
        FROM browser_probes bp
        JOIN google_results gr ON gr.id = bp.google_result_id
        WHERE gr.discovery_run_id = %s
        ORDER BY bp.pipeline_worked DESC, bp.id
        LIMIT 25
        """,
        (discovery_run_id,),
    )


def discovery_run_detail(conn: Any, discovery_run_id: int) -> dict[str, Any] | None:
    run = get_discovery_run(conn, discovery_run_id)
    if run is None:
        return None
    return {
        "run": run,
        "pageBreakdown": count_page_breakdowns(conn, discovery_run_id),
        "browserBreakdown": count_browser_breakdowns(conn, discovery_run_id),
        "browserSamples": sample_browser_probes(conn, discovery_run_id),
    }

