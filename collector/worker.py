"""Collector worker for queued discovery runs."""

from __future__ import annotations

import argparse
import logging
import os
import time
from multiprocessing import get_context
from typing import Any

from collector.browser_probe_db import run_browser_db_probe
from collector.google_search_db import run_google_search_db
from collector.page_probe_db import run_scrapy_db_probe
from shared.config import settings
from shared.db import connect, init_db
from shared.repository import (
    claim_next_discovery_run,
    get_apify_token,
    record_event,
    update_run,
)


LOGGER = logging.getLogger("newsletter_collector")
DEFAULT_USER_AGENT = (
    "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/125.0 Safari/537.36"
)


def _scrapy_child(
    database_url: str,
    discovery_run_id: int,
    limit: int,
    page_cfg: dict[str, Any],
    user_agent: str,
    queue: Any,
) -> None:
    try:
        with connect(database_url) as child_conn:
            summary = run_scrapy_db_probe(
                child_conn,
                limit=limit,
                concurrency=page_cfg["concurrency"],
                timeout=page_cfg["timeout"],
                download_delay=page_cfg["downloadDelay"],
                payload=page_cfg["payload"],
                max_objects=page_cfg["maxObjects"],
                max_object_text_chars=page_cfg["maxObjectTextChars"],
                log_level=page_cfg["logLevel"],
                user_agent=user_agent,
                discovery_run_id=discovery_run_id,
            )
        queue.put(("ok", summary))
    except Exception as exc:  # pragma: no cover - exercised through worker integration.
        queue.put(("error", str(exc)))


def configure_logging(level: str) -> None:
    logging.basicConfig(
        level=getattr(logging, level.upper(), logging.INFO),
        format="%(asctime)s %(levelname)s %(name)s %(message)s",
        datefmt="%Y-%m-%dT%H:%M:%S%z",
        force=True,
    )


def run_scrapy_step(conn: Any, database_url: str, run: dict[str, Any]) -> dict[str, Any]:
    discovery_run_id = int(run["id"])
    cfg = run["config"]
    page_cfg = cfg["pageProbe"]
    limit = max(1, int(run["google_result_count"] or 1))
    update_run(conn, discovery_run_id, current_step="scrapy_probe", scrapy_started_at="now")
    record_event(conn, discovery_run_id, "scrapy_probe", "info", f"Starting Scrapy probe for up to {limit} rows.")
    conn.commit()
    ctx = get_context("spawn")
    queue = ctx.Queue()
    process = ctx.Process(
        target=_scrapy_child,
        args=(database_url, discovery_run_id, limit, page_cfg, DEFAULT_USER_AGENT, queue),
    )
    process.start()
    process.join()
    if process.exitcode != 0:
        raise RuntimeError(f"Scrapy child process exited with code {process.exitcode}.")
    if queue.empty():
        raise RuntimeError("Scrapy child process did not return a summary.")
    status, payload = queue.get()
    if status != "ok":
        raise RuntimeError(str(payload))
    summary = payload
    update_run(
        conn,
        discovery_run_id,
        scrapy_completed_at="now",
        page_probe_count=summary["scheduled"],
        page_probe_success_count=summary["success"],
        page_probe_failure_count=summary["failure"],
    )
    record_event(conn, discovery_run_id, "scrapy_probe", "info", "Scrapy probe completed.", summary)
    conn.commit()
    return summary


def run_browser_step(conn: Any, run: dict[str, Any], test_email: str) -> dict[str, Any]:
    discovery_run_id = int(run["id"])
    cfg = run["config"]
    browser_cfg = cfg["browserProbe"]
    limit = max(1, int(run["page_probe_success_count"] or run["google_result_count"] or 1))
    update_run(conn, discovery_run_id, current_step="browser_probe", browser_started_at="now")
    record_event(conn, discovery_run_id, "browser_probe", "info", f"Starting browser probe for up to {limit} rows.")
    conn.commit()
    summary = run_browser_db_probe(
        conn,
        limit=limit,
        fill_email_locally=browser_cfg["fillEmailLocally"],
        test_email=test_email,
        timeout=browser_cfg["timeout"],
        action_timeout=browser_cfg["actionTimeout"],
        settle_ms=browser_cfg["settleMs"],
        log_level=browser_cfg["logLevel"],
        discovery_run_id=discovery_run_id,
    )
    update_run(
        conn,
        discovery_run_id,
        browser_completed_at="now",
        browser_probe_count=summary["scheduled"],
        browser_pipeline_worked_count=summary["pipeline_worked"],
        browser_pipeline_failed_count=summary["pipeline_failed"],
    )
    record_event(conn, discovery_run_id, "browser_probe", "info", "Browser probe completed.", summary)
    conn.commit()
    return summary


def process_one(database_url: str, test_email: str) -> bool:
    with connect(database_url) as conn:
        run = claim_next_discovery_run(conn)
        if run is None:
            return False
        discovery_run_id = int(run["id"])
        try:
            token = get_apify_token(conn) or os.environ.get("APIFY_API_TOKEN", "")
            if not token:
                raise RuntimeError("Missing Apify API key. Add it in the web UI or APIFY_API_TOKEN.")

            google_summary = run_google_search_db(
                conn,
                discovery_run_id=discovery_run_id,
                config=run["config"],
                token=token,
            )
            run = update_run(conn, discovery_run_id)
            record_event(conn, discovery_run_id, "google_search", "info", "Google search phase completed.", google_summary)
            conn.commit()

            scrapy_summary = run_scrapy_step(conn, database_url, run)
            run = update_run(conn, discovery_run_id)
            record_event(conn, discovery_run_id, "scrapy_probe", "info", "Scrapy phase summary stored.", scrapy_summary)
            conn.commit()

            browser_summary = run_browser_step(conn, run, test_email)
            update_run(
                conn,
                discovery_run_id,
                status="completed",
                current_step="completed",
                completed_at="now",
            )
            record_event(conn, discovery_run_id, "completed", "info", "Discovery run completed.", browser_summary)
            conn.commit()
            return True
        except Exception as exc:
            LOGGER.exception("Discovery run %s failed.", discovery_run_id)
            update_run(
                conn,
                discovery_run_id,
                status="failed",
                current_step="failed",
                error_message=str(exc),
                completed_at="now",
            )
            record_event(conn, discovery_run_id, "failed", "error", str(exc))
            conn.commit()
            return True


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Process queued newsletter discovery runs.")
    parser.add_argument("--env-file", default=".env")
    parser.add_argument("--once", action="store_true", help="Process at most one queued run, then exit.")
    parser.add_argument("--sleep-seconds", type=float, default=2.0, help="Idle sleep between queue polls.")
    parser.add_argument("--log-level", default="INFO")
    return parser


def main() -> int:
    parser = build_parser()
    args = parser.parse_args()
    configure_logging(args.log_level)
    cfg = settings(args.env_file)
    init_db(cfg.database_url)
    LOGGER.info("Collector ready.")
    while True:
        did_work = process_one(cfg.database_url, cfg.test_email)
        if args.once:
            return 0
        if not did_work:
            time.sleep(max(0.25, args.sleep_seconds))


if __name__ == "__main__":
    raise SystemExit(main())
