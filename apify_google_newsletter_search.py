#!/usr/bin/env python3
"""Collect Google SERP results from Apify in resumable CSV batches."""

from __future__ import annotations

import argparse
import logging
import csv
import datetime as dt
import json
import os
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from collections import Counter
from pathlib import Path
from typing import Any


APIFY_API_BASE = "https://api.apify.com/v2"
DEFAULT_ACTOR_ID = "apify/google-search-scraper"
DEFAULT_QUERIES = [
    '"daily newsletter" sign up',
    '"email" "daily" newsletter sign up',
    '"daily" "email" sign up registration',
]
EXPANSION_TOPICS = [
    "news",
    "business",
    "finance",
    "marketing",
    "technology",
    "tech",
    "science",
    "health",
    "politics",
    "policy",
    "sports",
    "culture",
    "media",
    "startup",
    "AI",
    "travel",
    "food",
    "local",
    "education",
    "real estate",
    "legal",
    "retail",
    "entertainment",
    "climate",
    "energy",
]
EXPANSION_PATTERNS = [
    '"daily {topic} newsletter" sign up',
    '"daily {topic}" newsletter subscribe',
    '"{topic} daily email" newsletter',
]
EXPANSION_QUERIES = [
    '"daily newsletter" subscribe',
    '"daily newsletter" signup',
    '"daily email newsletter" subscribe',
    '"daily email" newsletter signup',
    '"daily digest" newsletter sign up',
    '"daily digest" subscribe',
    '"email digest" daily subscribe',
    '"morning newsletter" sign up',
    '"morning email" newsletter subscribe',
    '"daily briefing" newsletter sign up',
    '"daily briefing" subscribe email',
    '"daily news" newsletter sign up',
    '"newsletter" "daily email" "subscribe"',
    '"daily updates" newsletter sign up',
    '"daily updates" email subscribe',
    '"daily alerts" newsletter sign up',
    '"daily report" newsletter subscribe',
    '"daily roundup" email newsletter',
    '"daily summary" email newsletter',
]
MAINSTREAM_SITE_EXCLUSIONS = [
    "reddit.com",
    "youtube.com",
    "facebook.com",
    "instagram.com",
    "tiktok.com",
    "x.com",
    "twitter.com",
    "linkedin.com",
    "pinterest.com",
    "wikipedia.org",
    "google.com",
    "medium.com",
    "substack.com",
    "nytimes.com",
    "washingtonpost.com",
    "wsj.com",
    "bloomberg.com",
    "reuters.com",
    "apnews.com",
    "cnn.com",
    "bbc.com",
    "bbc.co.uk",
    "theguardian.com",
    "foxnews.com",
    "nbcnews.com",
    "cbsnews.com",
    "abcnews.go.com",
    "usatoday.com",
    "npr.org",
    "politico.com",
    "axios.com",
    "forbes.com",
    "businessinsider.com",
    "time.com",
    "newsweek.com",
    "theatlantic.com",
    "newyorker.com",
    "economist.com",
    "ft.com",
    "marketwatch.com",
    "cnbc.com",
    "yahoo.com",
    "msn.com",
    "wired.com",
    "techcrunch.com",
    "theverge.com",
    "vox.com",
    "buzzfeed.com",
    "huffpost.com",
    "people.com",
]
MAINSTREAM_EXCLUSION_QUERY = " ".join(f"-site:{site}" for site in MAINSTREAM_SITE_EXCLUSIONS)
LOGGER = logging.getLogger("apify_google_newsletter_search")

RUNNING_STATUSES = {"READY", "RUNNING"}
FAILED_STATUSES = {"FAILED", "TIMED-OUT", "ABORTED"}
CSV_FIELDS = [
    "retrieved_at",
    "batch_index",
    "run_id",
    "dataset_id",
    "query",
    "search_url",
    "search_page",
    "result_type",
    "position",
    "absolute_position",
    "title",
    "url",
    "displayed_url",
    "description",
    "domain",
    "country_code",
    "language_code",
    "results_total",
    "emphasized_keywords",
    "product_info",
    "site_links",
]


class ApifyApiError(RuntimeError):
    """Raised when the Apify HTTP API returns an error response."""

    def __init__(self, message: str, status_code: int | None = None, body: str | None = None):
        super().__init__(message)
        self.status_code = status_code
        self.body = body


def utc_now() -> str:
    return dt.datetime.now(dt.timezone.utc).replace(microsecond=0).isoformat()


def load_dotenv(path: Path) -> None:
    if not path.exists():
        return

    for raw_line in path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue

        key, value = line.split("=", 1)
        key = key.strip()
        value = value.strip().strip('"').strip("'")
        if key and key not in os.environ:
            os.environ[key] = value


def configure_logging(output_dir: Path, log_level: str, log_file: str | None) -> None:
    level = getattr(logging, log_level.upper(), logging.INFO)
    formatter = logging.Formatter(
        fmt="%(asctime)s %(levelname)s %(message)s",
        datefmt="%Y-%m-%dT%H:%M:%S%z",
    )

    handlers: list[logging.Handler] = []
    console_handler = logging.StreamHandler()
    console_handler.setFormatter(formatter)
    handlers.append(console_handler)

    if log_file:
        log_path = Path(log_file)
        if not log_path.is_absolute():
            log_path = output_dir / log_path
        log_path.parent.mkdir(parents=True, exist_ok=True)
        file_handler = logging.FileHandler(log_path, encoding="utf-8")
        file_handler.setFormatter(formatter)
        handlers.append(file_handler)

    logging.basicConfig(level=level, handlers=handlers, force=True)


def dedupe_preserving_order(values: list[str]) -> list[str]:
    seen: set[str] = set()
    deduped: list[str] = []
    for value in values:
        normalized = " ".join(value.split())
        if not normalized or normalized in seen:
            continue
        seen.add(normalized)
        deduped.append(normalized)
    return deduped


def load_query_file(path: str | None) -> list[str]:
    if not path:
        return []
    query_path = Path(path)
    queries = [
        line.strip()
        for line in query_path.read_text(encoding="utf-8").splitlines()
        if line.strip() and not line.strip().startswith("#")
    ]
    return queries


def append_mainstream_exclusions(query: str) -> str:
    normalized = " ".join(query.split())
    return f"{normalized} {MAINSTREAM_EXCLUSION_QUERY}"


def build_queries(query_mode: str, query_file: str | None) -> list[str]:
    queries = list(DEFAULT_QUERIES)
    if query_mode == "expanded":
        queries.extend(EXPANSION_QUERIES)
        for topic in EXPANSION_TOPICS:
            for pattern in EXPANSION_PATTERNS:
                queries.append(pattern.format(topic=topic))

    queries.extend(load_query_file(query_file))
    return [append_mainstream_exclusions(query) for query in dedupe_preserving_order(queries)]


def actor_id_to_path(actor_id: str) -> str:
    return actor_id.replace("/", "~")


def api_request(
    method: str,
    path: str,
    token: str,
    payload: dict[str, Any] | None = None,
    query: dict[str, Any] | None = None,
    timeout: int = 60,
) -> Any:
    query = query or {}
    encoded_query = urllib.parse.urlencode({k: v for k, v in query.items() if v is not None})
    url = f"{APIFY_API_BASE}{path}"
    if encoded_query:
        url = f"{url}?{encoded_query}"

    body = None
    headers = {
        "Authorization": f"Bearer {token}",
        "Accept": "application/json",
    }
    if payload is not None:
        body = json.dumps(payload).encode("utf-8")
        headers["Content-Type"] = "application/json"

    request = urllib.request.Request(url, data=body, headers=headers, method=method)
    started = time.monotonic()
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            response_body = response.read().decode("utf-8")
            elapsed = time.monotonic() - started
            LOGGER.debug(
                "API %s %s completed with HTTP %s in %.2fs (%s bytes)",
                method,
                path,
                response.status,
                elapsed,
                len(response_body),
            )
    except urllib.error.HTTPError as exc:
        error_body = exc.read().decode("utf-8", errors="replace")
        elapsed = time.monotonic() - started
        LOGGER.error(
            "API %s %s failed with HTTP %s in %.2fs: %s",
            method,
            path,
            exc.code,
            elapsed,
            error_body[:500],
        )
        raise ApifyApiError(
            f"Apify API returned HTTP {exc.code} for {method} {path}",
            status_code=exc.code,
            body=error_body,
        ) from exc
    except urllib.error.URLError as exc:
        elapsed = time.monotonic() - started
        LOGGER.error("API %s %s failed after %.2fs: %s", method, path, elapsed, exc)
        raise ApifyApiError(f"Could not reach Apify API: {exc}") from exc

    if not response_body:
        return None
    return json.loads(response_body)


def google_search_url(query: str, country_code: str, language_code: str, results_per_page: int, start: int) -> str:
    params = {
        "q": query,
        "num": str(results_per_page),
        "hl": language_code,
        "gl": country_code.lower(),
    }
    if start > 0:
        params["start"] = str(start)
    return "https://www.google.com/search?" + urllib.parse.urlencode(params)


def build_actor_input(args: argparse.Namespace, start: int, queries: list[str]) -> dict[str, Any]:
    query_urls = [
        google_search_url(query, args.country_code, args.language_code, args.results_per_page, start)
        for query in queries
    ]

    actor_input: dict[str, Any] = {
        "queries": "\n".join(query_urls),
        "maxPagesPerQuery": args.pages_per_batch,
        "resultsPerPage": args.results_per_page,
        "countryCode": args.country_code,
        "languageCode": args.language_code,
        "searchLanguage": args.search_language,
        "mobileResults": args.mobile_results,
        "includeUnfilteredResults": args.include_unfiltered_results,
        "saveHtml": False,
        "saveHtmlToKeyValueStore": False,
        "disableGoogleSearchResults": False,
        "maximumLeadsEnrichmentRecords": 0,
        "verifyLeadsEnrichmentEmails": False,
        "focusOnPaidAds": False,
        "aiModeSearch": {"enableAiMode": False},
        "geminiSearch": {"enableGemini": False},
        "perplexitySearch": {
            "enablePerplexity": False,
            "returnImages": False,
            "returnRelatedQuestions": False,
        },
        "chatGptSearch": {"enableChatGpt": False},
        "copilotSearch": {"enableCopilot": False},
    }
    return actor_input


def start_run(token: str, actor_id: str, actor_input: dict[str, Any]) -> dict[str, Any]:
    response = api_request("POST", f"/acts/{actor_id_to_path(actor_id)}/runs", token, payload=actor_input)
    return response["data"]


def get_run(token: str, run_id: str) -> dict[str, Any]:
    response = api_request("GET", f"/actor-runs/{run_id}", token)
    return response["data"]


def wait_for_run(token: str, run_id: str, poll_interval: int, max_wait_seconds: int) -> dict[str, Any]:
    started = time.monotonic()
    last_status = None

    while True:
        run = get_run(token, run_id)
        status = run.get("status")

        if status != last_status:
            LOGGER.info("Run %s status: %s", run_id, status)
            last_status = status

        if status == "SUCCEEDED":
            return run
        if status in FAILED_STATUSES:
            raise ApifyApiError(f"Actor run {run_id} ended with status {status}", body=json.dumps(run))
        if status not in RUNNING_STATUSES:
            raise ApifyApiError(f"Actor run {run_id} returned unexpected status {status}", body=json.dumps(run))

        if max_wait_seconds > 0 and time.monotonic() - started > max_wait_seconds:
            raise ApifyApiError(f"Timed out locally while waiting for actor run {run_id}")

        time.sleep(poll_interval)


def get_dataset_items(token: str, dataset_id: str) -> list[dict[str, Any]]:
    response = api_request(
        "GET",
        f"/datasets/{dataset_id}/items",
        token,
        query={"format": "json", "clean": "true"},
        timeout=120,
    )
    if not isinstance(response, list):
        raise ApifyApiError(f"Dataset {dataset_id} did not return a JSON list", body=json.dumps(response))
    return response


def parse_int(value: Any) -> int | None:
    if value is None:
        return None
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


def extract_start_offset(search_url: str, page: int | None, page_stride: int) -> int:
    parsed = urllib.parse.urlparse(search_url or "")
    params = urllib.parse.parse_qs(parsed.query)
    start = parse_int(params.get("start", [None])[0])
    if start is not None:
        return start
    if page and page > 0:
        return (page - 1) * page_stride
    return 0


def extract_query(search_query: dict[str, Any], search_url: str) -> str:
    term = search_query.get("term")
    if term:
        return str(term)

    parsed = urllib.parse.urlparse(search_url or "")
    params = urllib.parse.parse_qs(parsed.query)
    q = params.get("q", [""])[0]
    return q


def json_cell(value: Any) -> str:
    if value is None:
        return ""
    if isinstance(value, str):
        return value
    return json.dumps(value, ensure_ascii=False, sort_keys=True)


def flatten_items(
    items: list[dict[str, Any]],
    batch_index: int,
    run: dict[str, Any],
    page_stride: int,
    include_paid: bool,
) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    retrieved_at = utc_now()
    run_id = str(run.get("id", ""))
    dataset_id = str(run.get("defaultDatasetId", ""))

    result_sets = [("organicResults", "organic")]
    if include_paid:
        result_sets.append(("paidResults", "paid"))

    for item in items:
        search_query = item.get("searchQuery") or {}
        if not isinstance(search_query, dict):
            search_query = {}

        search_url = str(search_query.get("url") or item.get("url") or "")
        search_page = parse_int(search_query.get("page"))
        start_offset = extract_start_offset(search_url, search_page, page_stride)
        query = extract_query(search_query, search_url)

        for result_key, result_type in result_sets:
            results = item.get(result_key) or []
            if not isinstance(results, list):
                continue

            for result in results:
                if not isinstance(result, dict):
                    continue

                position = parse_int(result.get("position"))
                absolute_position = start_offset + position if position is not None else ""
                rows.append(
                    {
                        "retrieved_at": retrieved_at,
                        "batch_index": batch_index,
                        "run_id": run_id,
                        "dataset_id": dataset_id,
                        "query": query,
                        "search_url": search_url,
                        "search_page": search_page or "",
                        "result_type": result_type,
                        "position": position or "",
                        "absolute_position": absolute_position,
                        "title": result.get("title") or "",
                        "url": result.get("url") or "",
                        "displayed_url": result.get("displayedUrl") or "",
                        "description": result.get("description") or "",
                        "domain": search_query.get("domain") or "",
                        "country_code": search_query.get("countryCode") or "",
                        "language_code": search_query.get("languageCode") or "",
                        "results_total": item.get("resultsTotal") or "",
                        "emphasized_keywords": json_cell(result.get("emphasizedKeywords")),
                        "product_info": json_cell(result.get("productInfo")),
                        "site_links": json_cell(result.get("siteLinks")),
                    }
                )

    return rows


def normalize_key_part(value: Any) -> str:
    return str(value or "").strip()


def row_dedupe_key(row: dict[str, Any], dedupe_mode: str) -> str:
    url = normalize_key_part(row.get("url"))
    if dedupe_mode == "url":
        return url
    if dedupe_mode == "query_url":
        return f"{normalize_key_part(row.get('query'))}\t{url}"
    return ""


def filter_seen(rows: list[dict[str, Any]], seen_keys: set[str], dedupe_mode: str) -> tuple[list[dict[str, Any]], int]:
    if dedupe_mode == "none":
        return rows, 0

    fresh_rows: list[dict[str, Any]] = []
    duplicate_count = 0
    for row in rows:
        key = row_dedupe_key(row, dedupe_mode)
        if not key or key in seen_keys:
            duplicate_count += 1
            continue
        seen_keys.add(key)
        fresh_rows.append(row)
    return fresh_rows, duplicate_count


def item_start_offsets(items: list[dict[str, Any]], page_stride: int) -> list[int]:
    offsets: list[int] = []
    for item in items:
        search_query = item.get("searchQuery") or {}
        if not isinstance(search_query, dict):
            search_query = {}
        search_url = str(search_query.get("url") or item.get("url") or "")
        search_page = parse_int(search_query.get("page"))
        offsets.append(extract_start_offset(search_url, search_page, page_stride))
    return offsets


def next_start_from_items(items: list[dict[str, Any]], fallback_start: int, page_stride: int) -> int:
    offsets = sorted(set(item_start_offsets(items, page_stride)))
    if not offsets:
        return fallback_start + page_stride
    positive_deltas = [
        current - previous
        for previous, current in zip(offsets, offsets[1:])
        if current > previous
    ]
    inferred_stride = min(positive_deltas) if positive_deltas else page_stride
    return max(offsets) + inferred_stride


def rows_per_query(rows: list[dict[str, Any]]) -> dict[str, int]:
    counts = Counter(str(row.get("query") or "") for row in rows)
    return dict(counts.most_common())


def rows_per_offset(rows: list[dict[str, Any]], page_stride: int) -> dict[str, int]:
    counts: Counter[str] = Counter()
    for row in rows:
        offset = extract_start_offset(
            str(row.get("search_url") or ""),
            parse_int(row.get("search_page")),
            page_stride,
        )
        counts[str(offset)] += 1
    return dict(sorted(counts.items(), key=lambda item: int(item[0])))


def unique_domain_count(rows: list[dict[str, Any]]) -> int:
    domains: set[str] = set()
    for row in rows:
        url = str(row.get("url") or "")
        parsed = urllib.parse.urlparse(url)
        if parsed.netloc:
            domains.add(parsed.netloc.lower())
    return len(domains)


def write_csv(path: Path, rows: list[dict[str, Any]]) -> None:
    with path.open("w", encoding="utf-8", newline="") as file:
        writer = csv.DictWriter(file, fieldnames=CSV_FIELDS, extrasaction="ignore")
        writer.writeheader()
        writer.writerows(rows)


def write_json(path: Path, data: Any) -> None:
    path.write_text(json.dumps(data, indent=2, sort_keys=True), encoding="utf-8")


def default_state() -> dict[str, Any]:
    return {
        "batch_index": 1,
        "next_start": 0,
        "total_rows": 0,
        "seen_keys": [],
        "updated_at": utc_now(),
    }


def load_state(output_dir: Path, fresh: bool) -> dict[str, Any]:
    state_path = output_dir / "state.json"
    if fresh or not state_path.exists():
        return default_state()
    state = json.loads(state_path.read_text(encoding="utf-8"))
    if "seen_keys" not in state and "seen_urls" in state:
        state["seen_keys"] = state.pop("seen_urls")
    return state


def save_state(output_dir: Path, state: dict[str, Any], seen_keys: set[str]) -> None:
    state["seen_keys"] = sorted(seen_keys)
    state["updated_at"] = utc_now()
    write_json(output_dir / "state.json", state)


def write_error(output_dir: Path, batch_index: int, error: Exception, context: dict[str, Any]) -> None:
    error_payload = {
        "batch_index": batch_index,
        "error": str(error),
        "status_code": getattr(error, "status_code", None),
        "body": getattr(error, "body", None),
        "context": context,
        "created_at": utc_now(),
    }
    write_json(output_dir / f"batch_{batch_index:06d}.error.json", error_payload)


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Run Apify's Google Search Results Scraper and save flattened SERP rows in CSV batches."
    )
    parser.add_argument("--env-file", default=".env", help="Path to a .env file containing APIFY_API_TOKEN.")
    parser.add_argument("--output-dir", default="data/google_search_batches", help="Directory for CSV batches.")
    parser.add_argument("--actor-id", default=DEFAULT_ACTOR_ID, help="Apify actor ID to run.")
    parser.add_argument(
        "--query-mode",
        choices=["base", "expanded"],
        default="expanded",
        help="base runs only the required three queries; expanded adds curated related searches for scale.",
    )
    parser.add_argument(
        "--query-file",
        help="Optional newline-delimited query file. Lines are appended to the selected query mode.",
    )
    parser.add_argument(
        "--results-per-page",
        type=int,
        default=10,
        help="Google results requested per page. The current actor commonly returns 10-result SERP pages.",
    )
    parser.add_argument(
        "--page-stride",
        type=int,
        default=10,
        help="Google start offset between returned SERP pages. Keep at 10 unless logs show num=100 is honored.",
    )
    parser.add_argument(
        "--pages-per-batch",
        type=int,
        default=1,
        help="Google pages per query per actor run. Default gives smaller CSVs and safer resumes.",
    )
    parser.add_argument(
        "--target-rows",
        type=int,
        default=3000,
        help="Stop after this many saved rows. Use 0 to continue until an error or no-new-results batch.",
    )
    parser.add_argument("--max-batches", type=int, default=0, help="Optional hard cap on batches. 0 means no cap.")
    parser.add_argument("--country-code", default="us", help="Google country/search domain code.")
    parser.add_argument("--language-code", default="en", help="Google interface language.")
    parser.add_argument("--search-language", default="en", help="Restrict results to this language.")
    parser.add_argument("--mobile-results", action="store_true", help="Request mobile SERP results.")
    parser.add_argument("--include-unfiltered-results", action="store_true", help="Ask Google for unfiltered results.")
    parser.add_argument("--include-paid", action="store_true", help="Also write paidResults rows.")
    parser.add_argument(
        "--dedupe-mode",
        choices=["query_url", "url", "none"],
        default="query_url",
        help="query_url keeps the same URL when it appears for different searches; url keeps only globally unique URLs.",
    )
    parser.add_argument(
        "--allow-duplicates",
        action="store_true",
        help="Deprecated alias for --dedupe-mode none.",
    )
    parser.add_argument("--poll-interval", type=int, default=10, help="Seconds between actor status checks.")
    parser.add_argument(
        "--max-run-wait-seconds",
        type=int,
        default=3600,
        help="Local wait timeout per actor run. 0 means wait forever.",
    )
    parser.add_argument("--log-level", default="INFO", choices=["DEBUG", "INFO", "WARNING", "ERROR"])
    parser.add_argument("--log-file", default="scrape.log", help="Log file path. Relative paths go under output-dir.")
    parser.add_argument("--save-raw-items", action="store_true", help="Save raw Apify dataset items for each batch.")
    parser.add_argument("--fresh", action="store_true", help="Ignore any existing state.json and start from offset 0.")
    parser.add_argument("--dry-run", action="store_true", help="Print the first actor input and exit without calling Apify.")
    return parser.parse_args()


def validate_args(args: argparse.Namespace) -> None:
    if args.results_per_page < 10 or args.results_per_page > 100:
        raise SystemExit("--results-per-page must be between 10 and 100.")
    if args.page_stride < 1:
        raise SystemExit("--page-stride must be at least 1.")
    if args.pages_per_batch < 1:
        raise SystemExit("--pages-per-batch must be at least 1.")
    if args.poll_interval < 1:
        raise SystemExit("--poll-interval must be at least 1.")


def main() -> int:
    args = parse_args()
    validate_args(args)
    load_dotenv(Path(args.env_file))

    output_dir = Path(args.output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)
    configure_logging(output_dir, args.log_level, args.log_file)

    if args.allow_duplicates:
        args.dedupe_mode = "none"

    queries = build_queries(args.query_mode, args.query_file)

    state = load_state(output_dir, args.fresh)
    seen_keys = set(state.get("seen_keys") or [])

    actor_input = build_actor_input(args, int(state["next_start"]), queries)
    if args.dry_run:
        print(json.dumps(actor_input, indent=2, sort_keys=True))
        LOGGER.info(
            "Dry run generated %s queries with %s pages per batch.",
            len(queries),
            args.pages_per_batch,
        )
        return 0

    token = os.environ.get("APIFY_API_TOKEN")
    if not token:
        LOGGER.error("Missing APIFY_API_TOKEN. Add it to .env or export it in your shell.")
        return 2

    LOGGER.info(
        "Starting Apify Google SERP batches "
        "(query_mode=%s, queries=%s, results_per_page=%s, page_stride=%s, "
        "pages_per_batch=%s, dedupe_mode=%s, target_rows=%s).",
        args.query_mode,
        len(queries),
        args.results_per_page,
        args.page_stride,
        args.pages_per_batch,
        args.dedupe_mode,
        args.target_rows,
    )
    LOGGER.info("Output directory: %s", output_dir)
    LOGGER.debug("Queries: %s", queries)

    while True:
        batch_index = int(state["batch_index"])
        next_start = int(state["next_start"])

        if args.max_batches and batch_index > args.max_batches:
            LOGGER.info("Reached --max-batches=%s.", args.max_batches)
            break

        if args.target_rows and int(state["total_rows"]) >= args.target_rows:
            LOGGER.info("Reached --target-rows=%s.", args.target_rows)
            break

        actor_input = build_actor_input(args, next_start, queries)
        context = {"next_start": next_start, "actor_input": actor_input}
        batch_started = time.monotonic()
        metrics: dict[str, Any] = {
            "batch_index": batch_index,
            "requested_start": next_start,
            "query_count": len(queries),
            "pages_per_batch": args.pages_per_batch,
        }

        try:
            LOGGER.info("Starting batch %06d at Google start offset %s.", batch_index, next_start)
            run_start = time.monotonic()
            run = start_run(token, args.actor_id, actor_input)
            run_id = str(run["id"])
            LOGGER.info("Started actor run %s for batch %06d.", run_id, batch_index)
            run = wait_for_run(token, run_id, args.poll_interval, args.max_run_wait_seconds)
            metrics["actor_run_seconds"] = round(time.monotonic() - run_start, 3)
            dataset_id = str(run["defaultDatasetId"])
            dataset_start = time.monotonic()
            items = get_dataset_items(token, dataset_id)
            metrics["dataset_download_seconds"] = round(time.monotonic() - dataset_start, 3)
            raw_rows = flatten_items(items, batch_index, run, args.page_stride, args.include_paid)
            rows, duplicate_count = filter_seen(raw_rows, seen_keys, args.dedupe_mode)
            returned_offsets = sorted(set(item_start_offsets(items, args.page_stride)))
            calculated_next_start = next_start_from_items(items, next_start, args.page_stride)
            metrics.update(
                {
                    "dataset_item_count": len(items),
                    "raw_row_count": len(raw_rows),
                    "saved_row_count": len(rows),
                    "duplicate_row_count": duplicate_count,
                    "returned_start_offsets": returned_offsets,
                    "calculated_next_start": calculated_next_start,
                    "rows_per_offset": rows_per_offset(raw_rows, args.page_stride),
                    "saved_rows_per_query_top_25": dict(list(rows_per_query(rows).items())[:25]),
                    "unique_saved_domains": unique_domain_count(rows),
                    "run_stats": run.get("stats") or {},
                }
            )
        except Exception as exc:
            write_error(output_dir, batch_index, exc, context)
            save_state(output_dir, state, seen_keys)
            LOGGER.exception("Stopped on error in batch %06d: %s", batch_index, exc)
            LOGGER.error("Error details saved to %s", output_dir / f"batch_{batch_index:06d}.error.json")
            return 1

        LOGGER.info(
            "Batch %06d metrics: raw_rows=%s, saved_rows=%s, duplicates=%s, "
            "dataset_items=%s, offsets=%s, unique_domains=%s, next_start=%s.",
            batch_index,
            metrics["raw_row_count"],
            metrics["saved_row_count"],
            metrics["duplicate_row_count"],
            metrics["dataset_item_count"],
            metrics["returned_start_offsets"],
            metrics["unique_saved_domains"],
            metrics["calculated_next_start"],
        )

        if not raw_rows:
            LOGGER.info("No raw rows were returned; stopping cleanly before spending on more empty batches.")
            save_state(output_dir, state, seen_keys)
            break

        csv_path = output_dir / f"batch_{batch_index:06d}.csv"
        meta_path = output_dir / f"batch_{batch_index:06d}.meta.json"
        if rows:
            write_start = time.monotonic()
            write_csv(csv_path, rows)
            metrics["csv_write_seconds"] = round(time.monotonic() - write_start, 3)
        else:
            LOGGER.warning("Batch %06d had raw rows but no new rows after dedupe; no CSV written.", batch_index)
            metrics["csv_write_seconds"] = 0

        if args.save_raw_items:
            write_json(output_dir / f"batch_{batch_index:06d}.items.json", items)

        metrics["total_batch_seconds"] = round(time.monotonic() - batch_started, 3)
        write_json(
            meta_path,
            {
                "batch_index": batch_index,
                "created_at": utc_now(),
                "row_count": len(rows),
                "run_id": run.get("id"),
                "dataset_id": run.get("defaultDatasetId"),
                "actor_input": actor_input,
                "metrics": metrics,
            },
        )

        state["batch_index"] = batch_index + 1
        state["next_start"] = metrics["calculated_next_start"]
        state["total_rows"] = int(state["total_rows"]) + len(rows)
        save_state(output_dir, state, seen_keys)

        if rows:
            LOGGER.info("Saved %s rows to %s. Total saved: %s.", len(rows), csv_path, state["total_rows"])
        LOGGER.debug("Batch %06d full metrics: %s", batch_index, json.dumps(metrics, sort_keys=True))

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
