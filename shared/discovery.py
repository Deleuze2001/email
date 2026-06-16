"""Discovery configuration defaults and Apify actor input builders."""

from __future__ import annotations

import urllib.parse
from copy import deepcopy
from typing import Any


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

DEFAULT_DISCOVERY_CONFIG: dict[str, Any] = {
    "actorId": DEFAULT_ACTOR_ID,
    "queryMode": "expanded",
    "searchQueries": DEFAULT_QUERIES,
    "expansionQueries": EXPANSION_QUERIES,
    "expansionTopics": EXPANSION_TOPICS,
    "expansionPatterns": EXPANSION_PATTERNS,
    "excludedMainstreamSites": MAINSTREAM_SITE_EXCLUSIONS,
    "maxGoogleSearchRuns": 0,
    "targetRows": 3000,
    "maxPagesPerQuery": 1,
    "resultsPerPage": 10,
    "pageStride": 10,
    "countryCode": "us",
    "languageCode": "en",
    "searchLanguage": "en",
    "afterDate": "",
    "beforeDate": "",
    "mobileResults": False,
    "includeUnfilteredResults": False,
    "includePaid": False,
    "dedupeMode": "query_url",
    "pollInterval": 10,
    "maxRunWaitSeconds": 3600,
    "pageProbe": {
        "concurrency": 6,
        "timeout": 25,
        "downloadDelay": 0.25,
        "payload": "objects",
        "maxObjects": 250,
        "maxObjectTextChars": 500,
        "logLevel": "INFO",
    },
    "browserProbe": {
        "fillEmailLocally": False,
        "timeout": 25,
        "actionTimeout": 4,
        "settleMs": 700,
        "logLevel": "INFO",
    },
}


def default_config() -> dict[str, Any]:
    return deepcopy(DEFAULT_DISCOVERY_CONFIG)


def lines_to_list(value: Any) -> list[str]:
    if value is None:
        return []
    if isinstance(value, str):
        return [line.strip() for line in value.splitlines() if line.strip()]
    if isinstance(value, list):
        return [str(item).strip() for item in value if str(item).strip()]
    return []


def int_value(value: Any, default: int) -> int:
    try:
        return int(value)
    except (TypeError, ValueError):
        return default


def float_value(value: Any, default: float) -> float:
    try:
        return float(value)
    except (TypeError, ValueError):
        return default


def bool_value(value: Any, default: bool = False) -> bool:
    if isinstance(value, bool):
        return value
    if value is None:
        return default
    return str(value).strip().lower() in {"1", "true", "yes", "on"}


def normalize_config(payload: dict[str, Any] | None) -> dict[str, Any]:
    payload = payload or {}
    cfg = default_config()
    cfg.update({key: value for key, value in payload.items() if key not in {"pageProbe", "browserProbe"}})
    cfg["searchQueries"] = lines_to_list(payload.get("searchQueries", cfg["searchQueries"]))
    cfg["expansionQueries"] = lines_to_list(payload.get("expansionQueries", cfg["expansionQueries"]))
    cfg["expansionTopics"] = lines_to_list(payload.get("expansionTopics", cfg["expansionTopics"]))
    cfg["expansionPatterns"] = lines_to_list(payload.get("expansionPatterns", cfg["expansionPatterns"]))
    cfg["excludedMainstreamSites"] = lines_to_list(
        payload.get("excludedMainstreamSites", cfg["excludedMainstreamSites"])
    )
    cfg["maxGoogleSearchRuns"] = max(0, int_value(payload.get("maxGoogleSearchRuns"), cfg["maxGoogleSearchRuns"]))
    cfg["targetRows"] = max(0, int_value(payload.get("targetRows"), cfg["targetRows"]))
    cfg["maxPagesPerQuery"] = max(1, int_value(payload.get("maxPagesPerQuery"), cfg["maxPagesPerQuery"]))
    cfg["resultsPerPage"] = min(100, max(10, int_value(payload.get("resultsPerPage"), cfg["resultsPerPage"])))
    cfg["pageStride"] = max(1, int_value(payload.get("pageStride"), cfg["pageStride"]))
    cfg["countryCode"] = str(payload.get("countryCode") or cfg["countryCode"]).strip().lower() or "us"
    cfg["languageCode"] = str(payload.get("languageCode") or cfg["languageCode"]).strip().lower() or "en"
    cfg["searchLanguage"] = str(payload.get("searchLanguage") or cfg["searchLanguage"]).strip().lower() or "en"
    cfg["afterDate"] = str(payload.get("afterDate") or "").strip()
    cfg["beforeDate"] = str(payload.get("beforeDate") or "").strip()
    cfg["mobileResults"] = bool_value(payload.get("mobileResults"), cfg["mobileResults"])
    cfg["includeUnfilteredResults"] = bool_value(
        payload.get("includeUnfilteredResults"), cfg["includeUnfilteredResults"]
    )
    cfg["includePaid"] = bool_value(payload.get("includePaid"), cfg["includePaid"])
    if cfg["dedupeMode"] not in {"query_url", "url", "none"}:
        cfg["dedupeMode"] = "query_url"

    page_probe = dict(default_config()["pageProbe"])
    page_probe.update(payload.get("pageProbe") or {})
    page_probe["concurrency"] = max(1, int_value(page_probe.get("concurrency"), 6))
    page_probe["timeout"] = max(1, int_value(page_probe.get("timeout"), 25))
    page_probe["downloadDelay"] = max(0.0, float_value(page_probe.get("downloadDelay"), 0.25))
    page_probe["payload"] = page_probe.get("payload") if page_probe.get("payload") in {"objects", "html", "both"} else "objects"
    page_probe["maxObjects"] = max(1, int_value(page_probe.get("maxObjects"), 250))
    page_probe["maxObjectTextChars"] = max(100, int_value(page_probe.get("maxObjectTextChars"), 500))
    page_probe["logLevel"] = str(page_probe.get("logLevel") or "INFO").upper()
    cfg["pageProbe"] = page_probe

    browser_probe = dict(default_config()["browserProbe"])
    browser_probe.update(payload.get("browserProbe") or {})
    browser_probe["fillEmailLocally"] = bool_value(browser_probe.get("fillEmailLocally"), False)
    browser_probe["timeout"] = max(1, int_value(browser_probe.get("timeout"), 25))
    browser_probe["actionTimeout"] = max(1, int_value(browser_probe.get("actionTimeout"), 4))
    browser_probe["settleMs"] = max(100, int_value(browser_probe.get("settleMs"), 700))
    browser_probe["logLevel"] = str(browser_probe.get("logLevel") or "INFO").upper()
    cfg["browserProbe"] = browser_probe
    return cfg


def dedupe_preserving_order(values: list[str]) -> list[str]:
    seen: set[str] = set()
    deduped: list[str] = []
    for value in values:
        normalized = " ".join(str(value).split())
        if not normalized or normalized in seen:
            continue
        seen.add(normalized)
        deduped.append(normalized)
    return deduped


def exclusion_query(sites: list[str]) -> str:
    return " ".join(f"-site:{site}" for site in sites if site)


def append_site_exclusions(query: str, sites: list[str]) -> str:
    normalized = " ".join(query.split())
    exclusions = exclusion_query(sites)
    return f"{normalized} {exclusions}".strip()


def build_search_queries(config: dict[str, Any]) -> list[str]:
    cfg = normalize_config(config)
    queries = list(cfg["searchQueries"])
    if cfg.get("queryMode") == "expanded":
        queries.extend(cfg["expansionQueries"])
        for topic in cfg["expansionTopics"]:
            for pattern in cfg["expansionPatterns"]:
                queries.append(pattern.format(topic=topic))
    deduped = dedupe_preserving_order(queries)
    return [append_site_exclusions(query, cfg["excludedMainstreamSites"]) for query in deduped]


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


def build_apify_actor_input(config: dict[str, Any], start: int = 0) -> dict[str, Any]:
    cfg = normalize_config(config)
    queries = build_search_queries(cfg)
    query_values = queries
    if start > 0:
        query_values = [
            google_search_url(
                query,
                cfg["countryCode"],
                cfg["languageCode"],
                cfg["resultsPerPage"],
                start,
            )
            for query in queries
        ]
    actor_input: dict[str, Any] = {
        "queries": "\n".join(query_values),
        "maxPagesPerQuery": cfg["maxPagesPerQuery"],
        "resultsPerPage": cfg["resultsPerPage"],
        "countryCode": cfg["countryCode"],
        "languageCode": cfg["languageCode"],
        "searchLanguage": cfg["searchLanguage"],
        "mobileResults": cfg["mobileResults"],
        "includeUnfilteredResults": cfg["includeUnfilteredResults"],
        "saveHtml": False,
        "saveHtmlToKeyValueStore": False,
        "disableGoogleSearchResults": False,
        "maximumLeadsEnrichmentRecords": 0,
        "verifyLeadsEnrichmentEmails": False,
        "focusOnPaidAds": False,
        "forceExactMatch": False,
        "includeIcons": False,
        "relatedToSite": "",
        "site": "",
        "wordsInText": [],
        "wordsInTitle": [],
        "wordsInUrl": [],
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
    if cfg["afterDate"]:
        actor_input["afterDate"] = cfg["afterDate"]
    if cfg["beforeDate"]:
        actor_input["beforeDate"] = cfg["beforeDate"]
    return actor_input


def config_for_api(config: dict[str, Any]) -> dict[str, Any]:
    cfg = normalize_config(config)
    cfg["resolvedQueryCount"] = len(build_search_queries(cfg))
    cfg["apifyActorInputPreview"] = build_apify_actor_input(cfg, start=0)
    return cfg
