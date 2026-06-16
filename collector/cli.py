"""Command line interface for the DB-backed newsletter pipeline."""

from __future__ import annotations

import argparse
import json
from pathlib import Path

from .imports import import_google_csv_dir
from shared.config import settings
from shared.db import connect, fetch_one, init_db


DEFAULT_USER_AGENT = (
    "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/125.0 Safari/537.36"
)


def cmd_init_db(args: argparse.Namespace) -> int:
    cfg = settings(args.env_file)
    init_db(cfg.database_url)
    print("Database schema is ready.")
    return 0


def cmd_import_google(args: argparse.Namespace) -> int:
    cfg = settings(args.env_file)
    with connect(cfg.database_url) as conn:
        total = import_google_csv_dir(conn, Path(args.input_dir))
    print(f"Imported or updated {total} Google result rows.")
    return 0


def cmd_probe_pages(args: argparse.Namespace) -> int:
    from .page_probe_db import run_scrapy_db_probe

    cfg = settings(args.env_file)
    with connect(cfg.database_url) as conn:
        summary = run_scrapy_db_probe(
            conn,
            limit=args.limit,
            concurrency=args.concurrency,
            timeout=args.timeout,
            download_delay=args.download_delay,
            payload=args.payload,
            max_objects=args.max_objects,
            max_object_text_chars=args.max_object_text_chars,
            log_level=args.log_level,
            user_agent=args.user_agent,
        )
    print(json.dumps(summary, indent=2, sort_keys=True))
    return 0


def cmd_probe_browser(args: argparse.Namespace) -> int:
    from .browser_probe_db import run_browser_db_probe

    cfg = settings(args.env_file)
    with connect(cfg.database_url) as conn:
        summary = run_browser_db_probe(
            conn,
            limit=args.limit,
            fill_email_locally=args.fill_email_locally,
            test_email=cfg.test_email,
            timeout=args.timeout,
            action_timeout=args.action_timeout,
            settle_ms=args.settle_ms,
            log_level=args.log_level,
        )
    print(json.dumps(summary, indent=2, sort_keys=True))
    return 0


def cmd_stats(args: argparse.Namespace) -> int:
    cfg = settings(args.env_file)
    with connect(cfg.database_url) as conn:
        row = fetch_one(
            conn,
            """
            SELECT
                (SELECT count(*) FROM discovery_runs) AS discovery_runs,
                (SELECT count(*) FROM google_results) AS google_results,
                (SELECT count(*) FROM page_probes) AS page_probes,
                (SELECT count(*) FROM page_probes WHERE success = true) AS page_successes,
                (SELECT count(*) FROM browser_probes) AS browser_probes,
                (SELECT count(*) FROM browser_probes WHERE pipeline_worked = true) AS browser_pipeline_worked
            """,
        )
    print(json.dumps(row or {}, indent=2, sort_keys=True, default=str))
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Newsletter signup discovery pipeline.")
    parser.add_argument("--env-file", default=".env")
    subparsers = parser.add_subparsers(dest="command", required=True)

    init_parser = subparsers.add_parser("init-db", help="Create or update database schema.")
    init_parser.set_defaults(func=cmd_init_db)

    import_parser = subparsers.add_parser("import-google-csv", help="Import preserved Google CSV batches.")
    import_parser.add_argument("--input-dir", default="data/google_search_batches_v2")
    import_parser.set_defaults(func=cmd_import_google)

    page_parser = subparsers.add_parser("probe-pages", help="Run DB-backed Scrapy page probes.")
    page_parser.add_argument("--limit", type=int, default=100)
    page_parser.add_argument("--concurrency", type=int, default=6)
    page_parser.add_argument("--timeout", type=int, default=25)
    page_parser.add_argument("--download-delay", type=float, default=0.25)
    page_parser.add_argument("--payload", choices=("objects", "html", "both"), default="objects")
    page_parser.add_argument("--max-objects", type=int, default=250)
    page_parser.add_argument("--max-object-text-chars", type=int, default=500)
    page_parser.add_argument("--log-level", default="INFO")
    page_parser.add_argument("--user-agent", default=DEFAULT_USER_AGENT)
    page_parser.set_defaults(func=cmd_probe_pages)

    browser_parser = subparsers.add_parser("probe-browser", help="Run DB-backed Playwright form probes.")
    browser_parser.add_argument("--limit", type=int, default=50)
    browser_parser.add_argument("--fill-email-locally", action="store_true")
    browser_parser.add_argument("--timeout", type=int, default=25)
    browser_parser.add_argument("--action-timeout", type=int, default=4)
    browser_parser.add_argument("--settle-ms", type=int, default=700)
    browser_parser.add_argument("--log-level", default="INFO")
    browser_parser.set_defaults(func=cmd_probe_browser)

    stats_parser = subparsers.add_parser("stats", help="Print pipeline counts.")
    stats_parser.set_defaults(func=cmd_stats)
    return parser


def main() -> int:
    parser = build_parser()
    args = parser.parse_args()
    return int(args.func(args))


if __name__ == "__main__":
    raise SystemExit(main())
