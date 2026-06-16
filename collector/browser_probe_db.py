"""DB-backed Playwright form discovery runner."""

from __future__ import annotations

import json
from typing import Any

from shared.db import fetch_all


BROWSER_JOB_SQL = """
SELECT
    gr.id AS google_result_id,
    pp.id AS page_probe_id,
    gr.source_batch_file,
    gr.source_batch_index,
    gr.source_row_number,
    gr.query,
    gr.search_page,
    gr.result_type,
    gr.position,
    gr.absolute_position,
    gr.title,
    gr.url AS source_url,
    gr.displayed_url,
    gr.description,
    pp.request_url,
    pp.final_url,
    pp.success,
    pp.failure_type,
    pp.http_status
FROM page_probes pp
JOIN google_results gr ON gr.id = pp.google_result_id
LEFT JOIN browser_probes bp ON bp.page_probe_id = pp.id
WHERE pp.success = true
  AND bp.id IS NULL
  {run_filter}
ORDER BY
    CASE
        WHEN lower(coalesce(pp.final_url, '') || ' ' || coalesce(gr.url, '')) ~
             '(subscribe|newsletter|signup|sign-up|email-signup|list-manage|substack|beehiiv|buttondown|ghost\\.io)'
        THEN 0
        WHEN coalesce(pp.signup_link_count, 0) > 0 THEN 1
        WHEN lower(coalesce(gr.title, '') || ' ' || coalesce(gr.description, '')) ~
             '(subscribe|newsletter|signup|sign up|email)'
        THEN 2
        WHEN lower(coalesce(pp.final_url, '') || ' ' || coalesce(gr.url, '')) ~
             '(podcast|youtube\\.com|spotify\\.com|play\\.google\\.com|/pdf|\\.pdf)'
        THEN 9
        ELSE 5
    END,
    pp.id
LIMIT %s
"""


def build_jobs(conn: Any, limit: int, discovery_run_id: int | None = None) -> list[dict[str, Any]]:
    run_filter = ""
    params: list[Any] = []
    if discovery_run_id is not None:
        run_filter = "AND gr.discovery_run_id = %s"
        params.append(discovery_run_id)
    params.append(limit)
    rows = fetch_all(conn, BROWSER_JOB_SQL.format(run_filter=run_filter), tuple(params))
    jobs: list[dict[str, Any]] = []
    for row in rows:
        source_row = {
            "source_batch_file": row["source_batch_file"],
            "source_batch_index": row["source_batch_index"],
            "source_row_number": row["source_row_number"],
            "source_query": row["query"],
            "source_search_page": row["search_page"],
            "source_result_type": row["result_type"],
            "source_position": row["position"],
            "source_absolute_position": row["absolute_position"],
            "source_title": row["title"],
            "source_url": row["source_url"],
            "source_displayed_url": row["displayed_url"],
            "source_description": row["description"],
            "request_url": row["request_url"],
            "final_url": row["final_url"],
            "success": str(row["success"]).lower(),
            "failure_type": row["failure_type"],
            "http_status": row["http_status"],
        }
        jobs.append(
            {
                "google_result_id": row["google_result_id"],
                "page_probe_id": row["page_probe_id"],
                "source_batch_file": row["source_batch_file"],
                "source_batch_index": row["source_batch_index"],
                "source_row_number": row["source_row_number"],
                "source_row": source_row,
                "url": row["final_url"] or row["request_url"] or row["source_url"],
            }
        )
    return jobs


def as_bool(value: Any) -> bool:
    return str(value).lower() == "true"


def json_or_empty(value: Any) -> Any:
    if not value:
        return []
    if isinstance(value, str):
        try:
            return json.loads(value)
        except json.JSONDecodeError:
            return []
    return value


def insert_browser_probe(conn: Any, job: dict[str, Any], row: dict[str, Any]) -> None:
    conn.execute(
        """
        INSERT INTO browser_probes (
            google_result_id,
            page_probe_id,
            browser_probed_at,
            browser_request_url,
            browser_final_url,
            browser_http_status,
            browser_page_title,
            browser_load_success,
            browser_failure_type,
            browser_failure_reason,
            elapsed_seconds,
            dismissed_overlay_count,
            dismissed_overlay_actions,
            signup_navigation_attempted,
            signup_navigation_success,
            signup_navigation_url,
            signup_navigation_text,
            email_input_found,
            email_input_selector,
            email_input_frame_url,
            email_input_score,
            email_input_reason,
            email_input_tag,
            email_input_type,
            email_input_name,
            email_input_id,
            email_input_placeholder,
            email_input_label,
            email_input_visible_text,
            email_input_form_selector,
            email_input_html,
            required_fields,
            submit_control_found,
            submit_selector,
            submit_frame_url,
            submit_score,
            submit_reason,
            submit_tag,
            submit_type,
            submit_text,
            submit_name,
            submit_id,
            submit_form_selector,
            submit_html,
            candidate_email_inputs,
            candidate_submit_controls,
            fill_attempted,
            fill_success,
            fill_error,
            submission_attempted,
            submission_skipped_reason,
            pipeline_mode,
            pipeline_worked
        ) VALUES (
            %(google_result_id)s,
            %(page_probe_id)s,
            %(browser_probed_at)s,
            %(browser_request_url)s,
            %(browser_final_url)s,
            %(browser_http_status)s,
            %(browser_page_title)s,
            %(browser_load_success)s,
            %(browser_failure_type)s,
            %(browser_failure_reason)s,
            %(elapsed_seconds)s,
            %(dismissed_overlay_count)s,
            %(dismissed_overlay_actions)s::jsonb,
            %(signup_navigation_attempted)s,
            %(signup_navigation_success)s,
            %(signup_navigation_url)s,
            %(signup_navigation_text)s,
            %(email_input_found)s,
            %(email_input_selector)s,
            %(email_input_frame_url)s,
            %(email_input_score)s,
            %(email_input_reason)s,
            %(email_input_tag)s,
            %(email_input_type)s,
            %(email_input_name)s,
            %(email_input_id)s,
            %(email_input_placeholder)s,
            %(email_input_label)s,
            %(email_input_visible_text)s,
            %(email_input_form_selector)s,
            %(email_input_html)s,
            %(required_fields)s::jsonb,
            %(submit_control_found)s,
            %(submit_selector)s,
            %(submit_frame_url)s,
            %(submit_score)s,
            %(submit_reason)s,
            %(submit_tag)s,
            %(submit_type)s,
            %(submit_text)s,
            %(submit_name)s,
            %(submit_id)s,
            %(submit_form_selector)s,
            %(submit_html)s,
            %(candidate_email_inputs)s::jsonb,
            %(candidate_submit_controls)s::jsonb,
            %(fill_attempted)s,
            %(fill_success)s,
            %(fill_error)s,
            %(submission_attempted)s,
            %(submission_skipped_reason)s,
            %(pipeline_mode)s,
            %(pipeline_worked)s
        )
        ON CONFLICT (page_probe_id)
        DO UPDATE SET
            browser_probed_at = EXCLUDED.browser_probed_at,
            browser_request_url = EXCLUDED.browser_request_url,
            browser_final_url = EXCLUDED.browser_final_url,
            browser_http_status = EXCLUDED.browser_http_status,
            browser_page_title = EXCLUDED.browser_page_title,
            browser_load_success = EXCLUDED.browser_load_success,
            browser_failure_type = EXCLUDED.browser_failure_type,
            browser_failure_reason = EXCLUDED.browser_failure_reason,
            elapsed_seconds = EXCLUDED.elapsed_seconds,
            dismissed_overlay_count = EXCLUDED.dismissed_overlay_count,
            dismissed_overlay_actions = EXCLUDED.dismissed_overlay_actions,
            signup_navigation_attempted = EXCLUDED.signup_navigation_attempted,
            signup_navigation_success = EXCLUDED.signup_navigation_success,
            signup_navigation_url = EXCLUDED.signup_navigation_url,
            signup_navigation_text = EXCLUDED.signup_navigation_text,
            email_input_found = EXCLUDED.email_input_found,
            email_input_selector = EXCLUDED.email_input_selector,
            email_input_frame_url = EXCLUDED.email_input_frame_url,
            email_input_score = EXCLUDED.email_input_score,
            email_input_reason = EXCLUDED.email_input_reason,
            email_input_tag = EXCLUDED.email_input_tag,
            email_input_type = EXCLUDED.email_input_type,
            email_input_name = EXCLUDED.email_input_name,
            email_input_id = EXCLUDED.email_input_id,
            email_input_placeholder = EXCLUDED.email_input_placeholder,
            email_input_label = EXCLUDED.email_input_label,
            email_input_visible_text = EXCLUDED.email_input_visible_text,
            email_input_form_selector = EXCLUDED.email_input_form_selector,
            email_input_html = EXCLUDED.email_input_html,
            required_fields = EXCLUDED.required_fields,
            submit_control_found = EXCLUDED.submit_control_found,
            submit_selector = EXCLUDED.submit_selector,
            submit_frame_url = EXCLUDED.submit_frame_url,
            submit_score = EXCLUDED.submit_score,
            submit_reason = EXCLUDED.submit_reason,
            submit_tag = EXCLUDED.submit_tag,
            submit_type = EXCLUDED.submit_type,
            submit_text = EXCLUDED.submit_text,
            submit_name = EXCLUDED.submit_name,
            submit_id = EXCLUDED.submit_id,
            submit_form_selector = EXCLUDED.submit_form_selector,
            submit_html = EXCLUDED.submit_html,
            candidate_email_inputs = EXCLUDED.candidate_email_inputs,
            candidate_submit_controls = EXCLUDED.candidate_submit_controls,
            fill_attempted = EXCLUDED.fill_attempted,
            fill_success = EXCLUDED.fill_success,
            fill_error = EXCLUDED.fill_error,
            submission_attempted = EXCLUDED.submission_attempted,
            submission_skipped_reason = EXCLUDED.submission_skipped_reason,
            pipeline_mode = EXCLUDED.pipeline_mode,
            pipeline_worked = EXCLUDED.pipeline_worked,
            updated_at = now()
        """,
        {
            "google_result_id": job["google_result_id"],
            "page_probe_id": job["page_probe_id"],
            "browser_probed_at": row.get("browser_probed_at"),
            "browser_request_url": row.get("browser_request_url") or "",
            "browser_final_url": row.get("browser_final_url") or "",
            "browser_http_status": row.get("browser_http_status") or None,
            "browser_page_title": row.get("browser_page_title") or "",
            "browser_load_success": as_bool(row.get("browser_load_success")),
            "browser_failure_type": row.get("browser_failure_type") or "",
            "browser_failure_reason": row.get("browser_failure_reason") or "",
            "elapsed_seconds": row.get("elapsed_seconds") or None,
            "dismissed_overlay_count": row.get("dismissed_overlay_count") or 0,
            "dismissed_overlay_actions": json.dumps(json_or_empty(row.get("dismissed_overlay_actions"))),
            "signup_navigation_attempted": as_bool(row.get("signup_navigation_attempted")),
            "signup_navigation_success": as_bool(row.get("signup_navigation_success")),
            "signup_navigation_url": row.get("signup_navigation_url") or "",
            "signup_navigation_text": row.get("signup_navigation_text") or "",
            "email_input_found": as_bool(row.get("email_input_found")),
            "email_input_selector": row.get("email_input_selector") or "",
            "email_input_frame_url": row.get("email_input_frame_url") or "",
            "email_input_score": row.get("email_input_score") or None,
            "email_input_reason": row.get("email_input_reason") or "",
            "email_input_tag": row.get("email_input_tag") or "",
            "email_input_type": row.get("email_input_type") or "",
            "email_input_name": row.get("email_input_name") or "",
            "email_input_id": row.get("email_input_id") or "",
            "email_input_placeholder": row.get("email_input_placeholder") or "",
            "email_input_label": row.get("email_input_label") or "",
            "email_input_visible_text": row.get("email_input_visible_text") or "",
            "email_input_form_selector": row.get("email_input_form_selector") or "",
            "email_input_html": row.get("email_input_html") or "",
            "required_fields": json.dumps(json_or_empty(row.get("required_fields"))),
            "submit_control_found": as_bool(row.get("submit_control_found")),
            "submit_selector": row.get("submit_selector") or "",
            "submit_frame_url": row.get("submit_frame_url") or "",
            "submit_score": row.get("submit_score") or None,
            "submit_reason": row.get("submit_reason") or "",
            "submit_tag": row.get("submit_tag") or "",
            "submit_type": row.get("submit_type") or "",
            "submit_text": row.get("submit_text") or "",
            "submit_name": row.get("submit_name") or "",
            "submit_id": row.get("submit_id") or "",
            "submit_form_selector": row.get("submit_form_selector") or "",
            "submit_html": row.get("submit_html") or "",
            "candidate_email_inputs": json.dumps(json_or_empty(row.get("candidate_email_inputs"))),
            "candidate_submit_controls": json.dumps(json_or_empty(row.get("candidate_submit_controls"))),
            "fill_attempted": as_bool(row.get("fill_attempted")),
            "fill_success": as_bool(row.get("fill_success")),
            "fill_error": row.get("fill_error") or "",
            "submission_attempted": False,
            "submission_skipped_reason": row.get("submission_skipped_reason") or "Submission is intentionally disabled.",
            "pipeline_mode": row.get("pipeline_mode") or "probe_only",
            "pipeline_worked": as_bool(row.get("pipeline_worked")),
        },
    )


def run_browser_db_probe(
    conn: Any,
    *,
    limit: int,
    fill_email_locally: bool,
    test_email: str,
    timeout: int,
    action_timeout: int,
    settle_ms: int,
    log_level: str,
    discovery_run_id: int | None = None,
) -> dict[str, Any]:
    import argparse
    import logging
    from collections import Counter

    from collector import browser_signup_probe
    from playwright.sync_api import sync_playwright

    logging.getLogger("browser_signup_probe").setLevel(getattr(logging, log_level.upper(), logging.INFO))
    jobs = build_jobs(conn, limit, discovery_run_id)
    if not jobs:
        return {"scheduled": 0, "pipeline_worked": 0, "pipeline_failed": 0}

    args = argparse.Namespace(
        timeout=timeout,
        action_timeout=action_timeout,
        settle_ms=settle_ms,
        dismiss_overlay_clicks=2,
        follow_signup_links=True,
        max_candidates_saved=10,
        fill_email_locally=fill_email_locally,
    )
    counts: Counter[str] = Counter()
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(headless=True)
        context = browser.new_context(
            user_agent=browser_signup_probe.DEFAULT_USER_AGENT,
            viewport={"width": 1365, "height": 900},
            java_script_enabled=True,
        )
        context.set_default_timeout(action_timeout * 1000)
        try:
            for job in jobs:
                row = browser_signup_probe.probe_job(context, job, args, test_email)
                insert_browser_probe(conn, job, row)
                counts[str(row.get("pipeline_worked") or "false")] += 1
        finally:
            conn.commit()
            context.close()
            browser.close()

    return {
        "scheduled": len(jobs),
        "pipeline_worked": counts.get("true", 0),
        "pipeline_failed": counts.get("false", 0),
    }
