"""DB-backed Scrapy page probe runner."""

from __future__ import annotations

import datetime as dt
import json
from collections import Counter
from typing import Any

from shared.db import fetch_all


PAGE_PROBE_JOB_SQL = """
SELECT
    gr.id AS search_result_id,
    gr.source_batch_file,
    gr.source_batch_index,
    gr.source_row_number,
    gr.query,
    gr.search_page,
    gr.result_type,
    gr.position,
    gr.absolute_position,
    gr.title,
    gr.url,
    gr.displayed_url,
    gr.description
FROM google_results gr
LEFT JOIN page_probes pp ON pp.google_result_id = gr.id
WHERE pp.id IS NULL
  AND gr.url <> ''
  {run_filter}
ORDER BY gr.id
LIMIT %s
"""


def utc_now() -> str:
    return dt.datetime.now(dt.timezone.utc).replace(microsecond=0).isoformat()


def build_jobs(conn: Any, limit: int, discovery_run_id: int | None = None) -> list[dict[str, Any]]:
    run_filter = ""
    params: list[Any] = []
    if discovery_run_id is not None:
        run_filter = "AND gr.discovery_run_id = %s"
        params.append(discovery_run_id)
    params.append(limit)
    rows = fetch_all(conn, PAGE_PROBE_JOB_SQL.format(run_filter=run_filter), tuple(params))
    jobs: list[dict[str, Any]] = []
    for row in rows:
        source_row = {
            "query": row["query"],
            "search_page": row["search_page"],
            "result_type": row["result_type"],
            "position": row["position"],
            "absolute_position": row["absolute_position"],
            "title": row["title"],
            "url": row["url"],
            "displayed_url": row["displayed_url"],
            "description": row["description"],
        }
        jobs.append(
            {
                "search_result_id": row["search_result_id"],
                "source_batch_file": row["source_batch_file"],
                "source_batch_index": row["source_batch_index"],
                "source_row_number": row["source_row_number"],
                "source_row": source_row,
                "url": row["url"],
            }
        )
    return jobs


class DbProbeStore:
    """Store object compatible with scrapy_page_probe.PageProbeSpider."""

    def __init__(self, conn: Any, jobs: list[dict[str, Any]]) -> None:
        self.conn = conn
        self.job_ids = {
            (job["source_batch_file"], int(job["source_row_number"])): int(job["search_result_id"])
            for job in jobs
        }
        self.status_counts: Counter[str] = Counter()
        self.failure_counts: Counter[str] = Counter()

    def record(self, batch_index: int, row: dict[str, Any]) -> None:
        key = (str(row.get("source_batch_file") or ""), int(row.get("source_row_number") or 0))
        google_result_id = self.job_ids[key]
        success = str(row.get("success") or "").lower() == "true"
        self.conn.execute(
            """
            INSERT INTO page_probes (
                google_result_id,
                probed_at,
                request_url,
                final_url,
                redirect_urls,
                redirect_reasons,
                success,
                failure_type,
                failure_reason,
                protection_vendor,
                http_status,
                content_type,
                server,
                body_length,
                html_length,
                response_sha256,
                elapsed_seconds,
                detection_signals,
                error_type,
                error_message,
                body_preview,
                payload_type,
                object_count,
                form_count,
                control_count,
                input_count,
                button_count,
                select_count,
                textarea_count,
                signup_link_count,
                iframe_count,
                page_objects,
                html
            ) VALUES (
                %(google_result_id)s,
                %(probed_at)s,
                %(request_url)s,
                %(final_url)s,
                %(redirect_urls)s::jsonb,
                %(redirect_reasons)s::jsonb,
                %(success)s,
                %(failure_type)s,
                %(failure_reason)s,
                %(protection_vendor)s,
                %(http_status)s,
                %(content_type)s,
                %(server)s,
                %(body_length)s,
                %(html_length)s,
                %(response_sha256)s,
                %(elapsed_seconds)s,
                %(detection_signals)s::jsonb,
                %(error_type)s,
                %(error_message)s,
                %(body_preview)s,
                %(payload_type)s,
                %(object_count)s,
                %(form_count)s,
                %(control_count)s,
                %(input_count)s,
                %(button_count)s,
                %(select_count)s,
                %(textarea_count)s,
                %(signup_link_count)s,
                %(iframe_count)s,
                %(page_objects)s::jsonb,
                %(html)s
            )
            ON CONFLICT (google_result_id)
            DO UPDATE SET
                probed_at = EXCLUDED.probed_at,
                request_url = EXCLUDED.request_url,
                final_url = EXCLUDED.final_url,
                redirect_urls = EXCLUDED.redirect_urls,
                redirect_reasons = EXCLUDED.redirect_reasons,
                success = EXCLUDED.success,
                failure_type = EXCLUDED.failure_type,
                failure_reason = EXCLUDED.failure_reason,
                protection_vendor = EXCLUDED.protection_vendor,
                http_status = EXCLUDED.http_status,
                content_type = EXCLUDED.content_type,
                server = EXCLUDED.server,
                body_length = EXCLUDED.body_length,
                html_length = EXCLUDED.html_length,
                response_sha256 = EXCLUDED.response_sha256,
                elapsed_seconds = EXCLUDED.elapsed_seconds,
                detection_signals = EXCLUDED.detection_signals,
                error_type = EXCLUDED.error_type,
                error_message = EXCLUDED.error_message,
                body_preview = EXCLUDED.body_preview,
                payload_type = EXCLUDED.payload_type,
                object_count = EXCLUDED.object_count,
                form_count = EXCLUDED.form_count,
                control_count = EXCLUDED.control_count,
                input_count = EXCLUDED.input_count,
                button_count = EXCLUDED.button_count,
                select_count = EXCLUDED.select_count,
                textarea_count = EXCLUDED.textarea_count,
                signup_link_count = EXCLUDED.signup_link_count,
                iframe_count = EXCLUDED.iframe_count,
                page_objects = EXCLUDED.page_objects,
                html = EXCLUDED.html,
                updated_at = now()
            """,
            {
                "google_result_id": google_result_id,
                "probed_at": row.get("probed_at") or utc_now(),
                "request_url": row.get("request_url") or "",
                "final_url": row.get("final_url") or "",
                "redirect_urls": row.get("redirect_urls") or "[]",
                "redirect_reasons": row.get("redirect_reasons") or "[]",
                "success": success,
                "failure_type": row.get("failure_type") or "",
                "failure_reason": row.get("failure_reason") or "",
                "protection_vendor": row.get("protection_vendor") or "",
                "http_status": row.get("http_status") or None,
                "content_type": row.get("content_type") or "",
                "server": row.get("server") or "",
                "body_length": row.get("body_length") or None,
                "html_length": row.get("html_length") or None,
                "response_sha256": row.get("response_sha256") or "",
                "elapsed_seconds": row.get("elapsed_seconds") or None,
                "detection_signals": row.get("detection_signals") or "[]",
                "error_type": row.get("error_type") or "",
                "error_message": row.get("error_message") or "",
                "body_preview": row.get("body_preview") or "",
                "payload_type": row.get("payload_type") or "",
                "object_count": row.get("object_count") or None,
                "form_count": row.get("form_count") or None,
                "control_count": row.get("control_count") or None,
                "input_count": row.get("input_count") or None,
                "button_count": row.get("button_count") or None,
                "select_count": row.get("select_count") or None,
                "textarea_count": row.get("textarea_count") or None,
                "signup_link_count": row.get("signup_link_count") or None,
                "iframe_count": row.get("iframe_count") or None,
                "page_objects": row.get("page_objects") or "[]",
                "html": row.get("html") or "",
            },
        )
        self.status_counts[str(success).lower()] += 1
        if row.get("failure_type"):
            self.failure_counts[str(row["failure_type"])] += 1

    def close(self) -> None:
        self.conn.commit()


def run_scrapy_db_probe(
    conn: Any,
    *,
    limit: int,
    concurrency: int,
    timeout: int,
    download_delay: float,
    payload: str,
    max_objects: int,
    max_object_text_chars: int,
    log_level: str,
    user_agent: str,
    discovery_run_id: int | None = None,
) -> dict[str, Any]:
    from collector import scrapy_page_probe
    from scrapy.crawler import CrawlerProcess

    jobs = build_jobs(conn, limit, discovery_run_id)
    if not jobs:
        return {"scheduled": 0, "success": 0, "failure": 0, "failures": {}}

    store = DbProbeStore(conn, jobs)
    process = CrawlerProcess(
        {
            "BOT_NAME": "email_bomb_collector_page_probe",
            "CONCURRENT_REQUESTS": concurrency,
            "CONCURRENT_REQUESTS_PER_DOMAIN": max(1, min(concurrency, 4)),
            "DOWNLOAD_DELAY": download_delay,
            "DOWNLOAD_TIMEOUT": timeout,
            "HTTPERROR_ALLOW_ALL": True,
            "LOG_LEVEL": log_level,
            "REDIRECT_ENABLED": True,
            "RETRY_ENABLED": False,
            "ROBOTSTXT_OBEY": False,
            "USER_AGENT": user_agent,
            "AUTOTHROTTLE_ENABLED": True,
            "AUTOTHROTTLE_TARGET_CONCURRENCY": 2.0,
        }
    )
    process.crawl(
        scrapy_page_probe.PageProbeSpider,
        jobs=jobs,
        store=store,
        payload=payload,
        max_objects=max_objects,
        max_object_text_chars=max_object_text_chars,
    )
    process.start()
    return {
        "scheduled": len(jobs),
        "success": store.status_counts.get("true", 0),
        "failure": store.status_counts.get("false", 0),
        "failures": dict(store.failure_counts),
    }
