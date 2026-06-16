#!/usr/bin/env python3
"""Browser-probe successful Scrapy URLs for newsletter signup controls.

This script intentionally does not submit forms on third-party sites. It uses
Playwright to load each successful Scrapy result, find likely email inputs and
signup controls, and record enough selector/debug data to review or improve the
pipeline safely.
"""

from __future__ import annotations

import argparse
import csv
import datetime as dt
import json
import logging
import os
import re
import sys
import time
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

try:
    from playwright.sync_api import (
        Error as PlaywrightError,
        TimeoutError as PlaywrightTimeoutError,
        sync_playwright,
    )
except ImportError as exc:  # pragma: no cover
    PlaywrightError = Exception
    PlaywrightTimeoutError = TimeoutError
    sync_playwright = None
    PLAYWRIGHT_IMPORT_ERROR = exc
else:
    PLAYWRIGHT_IMPORT_ERROR = None


DEFAULT_INPUT_DIR = "data/scrapy_page_probe_batches_v2"
DEFAULT_OUTPUT_DIR = "data/browser_signup_probe_batches"
DEFAULT_USER_AGENT = (
    "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/125.0 Safari/537.36"
)

LOGGER = logging.getLogger("browser_signup_probe")

SOURCE_FIELDS = [
    "source_batch_file",
    "source_batch_index",
    "source_row_number",
    "source_query",
    "source_search_page",
    "source_result_type",
    "source_position",
    "source_absolute_position",
    "source_title",
    "source_url",
    "source_displayed_url",
    "source_description",
    "request_url",
    "final_url",
    "success",
    "failure_type",
    "http_status",
]

OUTPUT_FIELDS = [
    "browser_probed_at",
    *SOURCE_FIELDS,
    "browser_request_url",
    "browser_final_url",
    "browser_http_status",
    "browser_page_title",
    "browser_load_success",
    "browser_failure_type",
    "browser_failure_reason",
    "elapsed_seconds",
    "dismissed_overlay_count",
    "dismissed_overlay_actions",
    "signup_navigation_attempted",
    "signup_navigation_success",
    "signup_navigation_url",
    "signup_navigation_text",
    "email_input_found",
    "email_input_selector",
    "email_input_frame_url",
    "email_input_score",
    "email_input_reason",
    "email_input_tag",
    "email_input_type",
    "email_input_name",
    "email_input_id",
    "email_input_placeholder",
    "email_input_label",
    "email_input_visible_text",
    "email_input_form_selector",
    "email_input_html",
    "required_fields",
    "submit_control_found",
    "submit_selector",
    "submit_frame_url",
    "submit_score",
    "submit_reason",
    "submit_tag",
    "submit_type",
    "submit_text",
    "submit_name",
    "submit_id",
    "submit_form_selector",
    "submit_html",
    "candidate_email_inputs",
    "candidate_submit_controls",
    "fill_attempted",
    "fill_success",
    "fill_error",
    "submission_attempted",
    "submission_skipped_reason",
    "pipeline_mode",
    "pipeline_worked",
]

SIGNUP_LINK_RE = re.compile(
    r"\b(newsletter|subscribe|subscription|sign\s*up|signup|register|join|email\s*alerts?|daily\s*digest|briefing)\b",
    re.I,
)

DETECT_SCRIPT = r"""
() => {
  const POSITIVE = ["email", "e-mail", "newsletter", "subscribe", "subscription", "signup", "sign up", "register", "join", "alerts", "digest", "briefing"];
  const SUBMIT_POSITIVE = ["subscribe", "sign up", "signup", "register", "join", "submit", "send"];
  const NEGATIVE = ["search", "login", "log in", "sign in", "password", "username", "donate", "cart", "checkout", "comment", "reply", "honeypot", "ohnohoney"];

  function clean(value) {
    return String(value || "").replace(/\s+/g, " ").trim().slice(0, 500);
  }

  function htmlOf(el) {
    return String(el.outerHTML || "").slice(0, 5000);
  }

  function cssEscape(value) {
    if (window.CSS && CSS.escape) return CSS.escape(value);
    return String(value).replace(/[^a-zA-Z0-9_-]/g, "\\$&");
  }

  function textOf(el) {
    return clean(el.innerText || el.textContent || el.getAttribute("value") || "");
  }

  function attrBlob(el) {
    const attrs = ["type", "name", "id", "class", "placeholder", "autocomplete", "aria-label", "title", "value", "data-testid", "data-test", "role"];
    return attrs.map((name) => el.getAttribute(name) || "").join(" ");
  }

  function labelFor(el) {
    const id = el.getAttribute("id");
    let parts = [];
    if (id) {
      try {
        document.querySelectorAll(`label[for="${cssEscape(id)}"]`).forEach((label) => parts.push(textOf(label)));
      } catch (_err) {}
    }
    const wrapping = el.closest("label");
    if (wrapping) parts.push(textOf(wrapping));
    const aria = el.getAttribute("aria-labelledby");
    if (aria) {
      aria.split(/\s+/).forEach((targetId) => {
        const target = document.getElementById(targetId);
        if (target) parts.push(textOf(target));
      });
    }
    return clean(parts.filter(Boolean).join(" "));
  }

  function visibleTextNear(el) {
    const form = el.closest("form");
    const parent = el.closest("section, article, div, main") || el.parentElement;
    return textOf(form || parent || el).slice(0, 500);
  }

  function isVisible(el) {
    const style = window.getComputedStyle(el);
    const rect = el.getBoundingClientRect();
    return style && style.visibility !== "hidden" && style.display !== "none" && rect.width > 0 && rect.height > 0;
  }

  function isDisabled(el) {
    return Boolean(el.disabled || el.getAttribute("aria-disabled") === "true");
  }

  function selectorFor(el) {
    const tag = el.tagName.toLowerCase();
    const id = el.getAttribute("id");
    if (id) return `${tag}#${cssEscape(id)}`;
    const testId = el.getAttribute("data-testid") || el.getAttribute("data-test");
    if (testId) return `${tag}[data-testid="${cssEscape(testId)}"], ${tag}[data-test="${cssEscape(testId)}"]`;
    const name = el.getAttribute("name");
    const type = el.getAttribute("type");
    if (name && type) return `${tag}[name="${cssEscape(name)}"][type="${cssEscape(type)}"]`;
    if (name) return `${tag}[name="${cssEscape(name)}"]`;
    const aria = el.getAttribute("aria-label");
    if (aria) return `${tag}[aria-label="${cssEscape(aria)}"]`;
    const placeholder = el.getAttribute("placeholder");
    if (placeholder) return `${tag}[placeholder="${cssEscape(placeholder)}"]`;
    const parent = el.parentElement;
    if (!parent) return tag;
    const siblings = Array.from(parent.children).filter((child) => child.tagName === el.tagName);
    const index = siblings.indexOf(el) + 1;
    const parentSelector = parent.id ? `${parent.tagName.toLowerCase()}#${cssEscape(parent.id)}` : parent.tagName.toLowerCase();
    return `${parentSelector} > ${tag}:nth-of-type(${index || 1})`;
  }

  function requiredFieldsIn(form, emailSelector) {
    return Array.from(form.querySelectorAll("input, select, textarea"))
      .map((el) => {
        const selector = selectorFor(el);
        const tag = el.tagName.toLowerCase();
        const type = (el.getAttribute("type") || "").toLowerCase();
        if (selector === emailSelector) return null;
        if (["hidden", "submit", "button", "image"].includes(type)) return null;
        if (!(el.required || el.hasAttribute("required") || el.getAttribute("aria-required") === "true")) return null;
        return {
          selector,
          formSelector: selectorFor(form),
          html: htmlOf(el),
          tag,
          type,
          name: clean(el.getAttribute("name")),
          id: clean(el.getAttribute("id")),
          placeholder: clean(el.getAttribute("placeholder")),
          label: labelFor(el),
          visibleText: visibleTextNear(el),
          visible: isVisible(el),
          required: true
        };
      })
      .filter(Boolean)
      .slice(0, 20);
  }

  function wordsIn(text, words) {
    const lowered = text.toLowerCase();
    return words.filter((word) => lowered.includes(word));
  }

  function scoreEmailInput(el) {
    const tag = el.tagName.toLowerCase();
    if (tag !== "input" && tag !== "textarea") return null;
    const type = (el.getAttribute("type") || "text").toLowerCase();
    if (["hidden", "submit", "button", "image", "checkbox", "radio", "password", "search"].includes(type)) return null;
    if (!isVisible(el) || isDisabled(el)) return null;

    const label = labelFor(el);
    const blob = clean(`${attrBlob(el)} ${label} ${visibleTextNear(el)}`);
    const positives = wordsIn(blob, POSITIVE);
    const negatives = wordsIn(blob, NEGATIVE);
    let score = 0;
    const reasons = [];
    if (type === "email") {
      score += 80;
      reasons.push("type=email");
    }
    if ((el.getAttribute("autocomplete") || "").toLowerCase().includes("email")) {
      score += 45;
      reasons.push("autocomplete=email");
    }
    if (/(^|[-_])email([-_]|$)/i.test(el.getAttribute("name") || "")) {
      score += 40;
      reasons.push("name contains email");
    }
    if (/(^|[-_])email([-_]|$)/i.test(el.getAttribute("id") || "")) {
      score += 35;
      reasons.push("id contains email");
    }
    if ((el.getAttribute("placeholder") || "").toLowerCase().includes("email")) {
      score += 35;
      reasons.push("placeholder contains email");
    }
    if (label.toLowerCase().includes("email")) {
      score += 35;
      reasons.push("label contains email");
    }
    if (positives.length) {
      score += Math.min(30, positives.length * 8);
      reasons.push(`positive terms: ${positives.slice(0, 6).join(", ")}`);
    }
    if (type === "text") {
      score += 8;
      reasons.push("text input");
    }
    if (negatives.length) {
      score -= negatives.length * 15;
      reasons.push(`negative terms: ${negatives.slice(0, 6).join(", ")}`);
    }
    if (score < 35) return null;
    const form = el.closest("form");
    const selector = selectorFor(el);
    return {
      selector,
      formSelector: form ? selectorFor(form) : "",
      html: htmlOf(el),
      requiredFields: form ? requiredFieldsIn(form, selector) : [],
      score,
      reason: reasons.join("; "),
      tag,
      type,
      name: clean(el.getAttribute("name")),
      id: clean(el.getAttribute("id")),
      placeholder: clean(el.getAttribute("placeholder")),
      label,
      visibleText: visibleTextNear(el)
    };
  }

  function scoreSubmitControl(el, preferredFormSelector) {
    const tag = el.tagName.toLowerCase();
    const type = (el.getAttribute("type") || "").toLowerCase();
    const className = el.getAttribute("class") || "";
    const role = el.getAttribute("role") || "";
    if (!["button", "input", "a"].includes(tag) && role !== "button") return null;
    if (tag === "input" && !["submit", "button"].includes(type)) return null;
    if (tag === "a" && role !== "button" && !/\b(btn|button)\b/i.test(className)) return null;
    if (!isVisible(el) || isDisabled(el)) return null;

    const form = el.closest("form");
    const formSelector = form ? selectorFor(form) : "";
    const text = clean(`${textOf(el)} ${attrBlob(el)} ${labelFor(el)}`);
    const positives = wordsIn(text, SUBMIT_POSITIVE);
    const negatives = wordsIn(text, NEGATIVE);
    let score = 0;
    const reasons = [];
    if (tag === "button" || type === "submit") {
      score += 25;
      reasons.push("native submit/button");
    }
    if (positives.length) {
      score += Math.min(90, positives.length * 25);
      reasons.push(`positive terms: ${positives.slice(0, 6).join(", ")}`);
    }
    if (preferredFormSelector && formSelector === preferredFormSelector) {
      score += 40;
      reasons.push("same form as email input");
    }
    if (negatives.length) {
      score -= negatives.length * 30;
      reasons.push(`negative terms: ${negatives.slice(0, 6).join(", ")}`);
    }
    if (score < 45) return null;
    if (!positives.length && !(preferredFormSelector && formSelector === preferredFormSelector)) return null;
    return {
      selector: selectorFor(el),
      formSelector,
      html: htmlOf(el),
      score,
      reason: reasons.join("; "),
      tag,
      type,
      text: textOf(el) || clean(el.getAttribute("value") || el.getAttribute("aria-label") || ""),
      name: clean(el.getAttribute("name")),
      id: clean(el.getAttribute("id"))
    };
  }

  const emailInputs = Array.from(document.querySelectorAll("input, textarea"))
    .map(scoreEmailInput)
    .filter(Boolean)
    .sort((a, b) => b.score - a.score)
    .slice(0, 20);
  const preferredFormSelector = emailInputs[0] ? emailInputs[0].formSelector : "";
  const submitControls = Array.from(document.querySelectorAll("button, input, a, [role='button']"))
    .map((el) => scoreSubmitControl(el, preferredFormSelector))
    .filter(Boolean)
    .sort((a, b) => b.score - a.score)
    .slice(0, 20);
  return { emailInputs, submitControls };
}
"""


def utc_now() -> str:
    return dt.datetime.now(dt.timezone.utc).replace(microsecond=0).isoformat()


def set_large_csv_field_limit() -> None:
    limit = sys.maxsize
    while True:
        try:
            csv.field_size_limit(limit)
            return
        except OverflowError:
            limit //= 10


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
    output_dir.mkdir(parents=True, exist_ok=True)
    level = getattr(logging, log_level.upper(), logging.INFO)
    formatter = logging.Formatter("%(asctime)s %(levelname)s %(message)s", "%Y-%m-%dT%H:%M:%S%z")
    handlers: list[logging.Handler] = []
    console = logging.StreamHandler()
    console.setFormatter(formatter)
    handlers.append(console)
    if log_file:
        log_path = Path(log_file)
        if not log_path.is_absolute():
            log_path = output_dir / log_path
        log_path.parent.mkdir(parents=True, exist_ok=True)
        file_handler = logging.FileHandler(log_path, encoding="utf-8")
        file_handler.setFormatter(formatter)
        handlers.append(file_handler)
    logging.basicConfig(level=level, handlers=handlers, force=True)


def parse_batch_index(path: Path) -> int:
    match = re.search(r"batch_(\d+)\.csv$", path.name)
    if not match:
        raise ValueError(f"Could not parse batch index from {path}")
    return int(match.group(1))


def parse_batch_filter(values: list[str] | None) -> set[int] | None:
    if not values:
        return None
    batch_indexes: set[int] = set()
    for value in values:
        for part in value.split(","):
            part = part.strip()
            if part:
                batch_indexes.add(int(part))
    return batch_indexes


def find_batch_files(input_dir: Path, batch_filter: set[int] | None) -> list[Path]:
    files = sorted(input_dir.glob("batch_*.csv"))
    if batch_filter is None:
        return files
    return [path for path in files if parse_batch_index(path) in batch_filter]


def output_path(output_dir: Path, batch_index: int) -> Path:
    return output_dir / f"batch_{batch_index:06d}.csv"


def meta_path(output_dir: Path, batch_index: int) -> Path:
    return output_dir / f"batch_{batch_index:06d}.meta.json"


def json_cell(value: Any) -> str:
    if value in (None, ""):
        return ""
    return json.dumps(value, ensure_ascii=False, sort_keys=True)


def pick_url(row: dict[str, str], url_column: str) -> str:
    if url_column:
        value = row.get(url_column, "").strip()
        if value:
            return value
    for candidate in ("final_url", "source_url", "request_url"):
        value = row.get(candidate, "").strip()
        if value:
            return value
    return ""


def job_key(row: dict[str, str], url: str, dedupe_mode: str) -> str:
    if dedupe_mode == "none":
        return ""
    if dedupe_mode == "url":
        return url
    return f"{row.get('source_query', '')}\t{url}"


def build_jobs(
    batch_files: list[Path],
    output_dir: Path,
    url_column: str,
    max_rows: int,
    overwrite: bool,
    include_failed_source: bool,
    dedupe_mode: str,
) -> tuple[list[dict[str, Any]], dict[int, Path], dict[int, int], dict[int, int], dict[int, int], list[Path]]:
    jobs: list[dict[str, Any]] = []
    batch_sources: dict[int, Path] = {}
    expected_counts: dict[int, int] = {}
    input_counts: dict[int, int] = {}
    duplicate_counts: dict[int, int] = {}
    skipped_outputs: list[Path] = []
    seen: set[str] = set()
    remaining = max_rows

    for batch_file in batch_files:
        batch_index = parse_batch_index(batch_file)
        if output_path(output_dir, batch_index).exists() and not overwrite:
            skipped_outputs.append(output_path(output_dir, batch_index))
            continue
        batch_sources[batch_index] = batch_file
        with batch_file.open("r", encoding="utf-8", newline="") as file:
            reader = csv.DictReader(file)
            for source_row_number, source_row in enumerate(reader, start=1):
                input_counts[batch_index] = input_counts.get(batch_index, 0) + 1
                if source_row.get("success") != "true" and not include_failed_source:
                    continue
                url = pick_url(source_row, url_column)
                if not url:
                    continue
                key = job_key(source_row, url, dedupe_mode)
                if key and key in seen:
                    duplicate_counts[batch_index] = duplicate_counts.get(batch_index, 0) + 1
                    continue
                if key:
                    seen.add(key)
                jobs.append(
                    {
                        "source_batch_file": str(batch_file),
                        "source_batch_index": batch_index,
                        "source_row_number": source_row_number,
                        "source_row": source_row,
                        "url": url,
                    }
                )
                expected_counts[batch_index] = expected_counts.get(batch_index, 0) + 1
                if max_rows:
                    remaining -= 1
                    if remaining <= 0:
                        return jobs, batch_sources, expected_counts, input_counts, duplicate_counts, skipped_outputs
    return jobs, batch_sources, expected_counts, input_counts, duplicate_counts, skipped_outputs


def source_columns(job: dict[str, Any]) -> dict[str, Any]:
    source_row = job["source_row"]
    row = {
        "browser_probed_at": utc_now(),
        "source_batch_file": job["source_batch_file"],
        "source_batch_index": job["source_batch_index"],
        "source_row_number": job["source_row_number"],
    }
    for field in SOURCE_FIELDS:
        if field not in row:
            row[field] = source_row.get(field, "")
    return row


def summarize_url(url: str) -> str:
    parsed = urlparse(url)
    return parsed.netloc or url[:80]


def compact_error(error: Exception, limit: int = 500) -> str:
    return re.sub(r"\s+", " ", str(error)).strip()[:limit]


def frame_label(frame: Any) -> str:
    return frame.url or frame.name or "about:blank"


def detect_candidates(page: Any) -> dict[str, list[dict[str, Any]]]:
    email_inputs: list[dict[str, Any]] = []
    submit_controls: list[dict[str, Any]] = []
    for frame in page.frames:
        try:
            detected = frame.evaluate(DETECT_SCRIPT)
        except PlaywrightError as exc:
            LOGGER.debug("Detection failed in frame %s: %s", frame_label(frame), compact_error(exc))
            continue
        for candidate in detected.get("emailInputs", []):
            candidate["frameUrl"] = frame_label(frame)
            candidate["frameName"] = frame.name
            email_inputs.append(candidate)
        for candidate in detected.get("submitControls", []):
            candidate["frameUrl"] = frame_label(frame)
            candidate["frameName"] = frame.name
            submit_controls.append(candidate)
    email_inputs.sort(key=lambda item: item.get("score", 0), reverse=True)
    submit_controls.sort(key=lambda item: item.get("score", 0), reverse=True)
    return {"email_inputs": email_inputs[:30], "submit_controls": submit_controls[:30]}


def best_signup_link(page: Any) -> dict[str, str] | None:
    candidates: list[dict[str, str]] = []
    current_url = page.url.split("#", 1)[0].rstrip("/")
    current_host = urlparse(page.url).netloc.lower()
    for frame in page.frames:
        try:
            links = frame.locator("a[href]").evaluate_all(
                """els => els.slice(0, 1000).map((el) => ({
                    href: el.href,
                    text: (el.innerText || el.textContent || "").replace(/\\s+/g, " ").trim(),
                    aria: el.getAttribute("aria-label") || "",
                    title: el.getAttribute("title") || "",
                    className: el.getAttribute("class") || ""
                }))"""
            )
        except PlaywrightError:
            continue
        for link in links:
            href = str(link.get("href") or "")
            text = str(link.get("text") or link.get("aria") or link.get("title") or "").strip()
            class_name = str(link.get("className") or "")
            if not href or href.split("#", 1)[0].rstrip("/") == current_url:
                continue
            link_host = urlparse(href).netloc.lower()
            same_site = bool(
                current_host
                and link_host
                and (
                    current_host == link_host
                    or current_host.endswith("." + link_host)
                    or link_host.endswith("." + current_host)
                )
            )
            if len(text) > 120:
                continue

            text_blob = " ".join(str(link.get(key, "")) for key in ("text", "aria", "title", "className"))
            href_blob = href.lower()
            blob = f"{href} {text_blob}"
            if not SIGNUP_LINK_RE.search(blob):
                continue
            score = 0
            lowered_text = text_blob.lower()
            lowered_href = href_blob.lower()
            for term in ("subscribe", "signup", "sign-up", "register", "newsletter", "email"):
                if term in lowered_href:
                    score += 3
            for term in ("subscribe", "sign up", "signup", "register", "newsletter", "email"):
                if term in lowered_text:
                    score += 1
            if same_site:
                score += 4
            if re.search(r"\b(btn|button|cta|nav|menu)\b", class_name, re.I):
                score += 1
            strong_text = any(term in lowered_text for term in ("subscribe", "sign up", "signup", "register", "join"))
            if not same_site and not strong_text:
                continue
            if any(
                term in f"{lowered_href} {lowered_text}"
                for term in ("unsubscribe", "privacy", "terms", "login", "sign in", "podcast", "watch?v=", "refresh")
            ):
                score -= 5
            if score < 3:
                continue
            candidates.append(
                {
                    "href": href,
                    "text": text[:250],
                    "score": str(score),
                }
            )
    if not candidates:
        return None
    candidates.sort(key=lambda item: int(item["score"]), reverse=True)
    return candidates[0]


def dismiss_overlays(page: Any, max_clicks: int) -> list[str]:
    actions: list[str] = []
    if max_clicks <= 0:
        return actions
    labels = ["Accept all", "Accept", "I agree", "Agree", "Allow all", "Got it", "No thanks", "Not now", "Close"]
    for label in labels:
        if len(actions) >= max_clicks:
            break
        try:
            locator = page.get_by_role("button", name=re.compile(rf"^\s*{re.escape(label)}\s*$", re.I))
            for index in range(min(locator.count(), 2)):
                if len(actions) >= max_clicks:
                    break
                button = locator.nth(index)
                if not button.is_visible(timeout=500):
                    continue
                button.click(timeout=1000)
                actions.append(label)
                page.wait_for_timeout(250)
        except PlaywrightError:
            continue
    return actions


def click_signup_reveal_control(page: Any, settle_ms: int) -> str:
    """Click a non-form signup/newsletter control that may reveal a modal."""
    patterns = [
        r"newsletter",
        r"subscribe",
        r"sign\s*up",
        r"signup",
        r"register",
        r"email alerts?",
    ]
    for pattern in patterns:
        name = re.compile(pattern, re.I)
        for locator in (page.get_by_role("button", name=name), page.get_by_role("link", name=name)):
            try:
                count = min(locator.count(), 5)
            except PlaywrightError:
                continue
            for index in range(count):
                try:
                    candidate = locator.nth(index)
                    if not candidate.is_visible(timeout=500):
                        continue
                    candidate.evaluate(
                        """
                        el => {
                          if (el.closest('form')) throw new Error('inside form');
                        }
                        """
                    )
                    text = candidate.inner_text(timeout=500).strip()
                    candidate.click(timeout=1500)
                    page.wait_for_timeout(max(500, settle_ms))
                    return text or pattern
                except PlaywrightError:
                    continue
    return ""


def encourage_lazy_signup_render(page: Any, settle_ms: int) -> None:
    try:
        page.evaluate(
            """
            () => {
              const root = document.scrollingElement || document.documentElement || document.body;
              if (root) window.scrollTo(0, root.scrollHeight || 0);
            }
            """
        )
        page.wait_for_timeout(max(250, min(settle_ms, 1000)))
        page.evaluate("window.scrollTo(0, 0)")
        page.wait_for_timeout(250)
    except PlaywrightError as exc:
        LOGGER.debug("Lazy-render scroll failed: %s", compact_error(exc))


def fill_email_if_requested(page: Any, candidate: dict[str, Any], email: str, timeout_ms: int) -> tuple[bool, str]:
    if not email:
        return False, "TEST_EMAIL is not set."
    selector = str(candidate.get("selector") or "")
    frame_url = str(candidate.get("frameUrl") or "")
    if not selector:
        return False, "No selector available."
    for frame in page.frames:
        if frame_label(frame) != frame_url:
            continue
        try:
            frame.locator(selector).first.fill(email, timeout=timeout_ms)
            return True, ""
        except PlaywrightError as exc:
            return False, compact_error(exc)
    return False, f"Frame not found: {frame_url}"


def empty_result(job: dict[str, Any], url: str) -> dict[str, Any]:
    row = source_columns(job)
    row.update(
        {
            "browser_request_url": url,
            "browser_final_url": "",
            "browser_http_status": "",
            "browser_page_title": "",
            "browser_load_success": "false",
            "browser_failure_type": "",
            "browser_failure_reason": "",
            "elapsed_seconds": "",
            "dismissed_overlay_count": 0,
            "dismissed_overlay_actions": "",
            "signup_navigation_attempted": "false",
            "signup_navigation_success": "false",
            "signup_navigation_url": "",
            "signup_navigation_text": "",
            "email_input_found": "false",
            "email_input_selector": "",
            "email_input_frame_url": "",
            "email_input_score": "",
            "email_input_reason": "",
            "email_input_tag": "",
            "email_input_type": "",
            "email_input_name": "",
            "email_input_id": "",
            "email_input_placeholder": "",
            "email_input_label": "",
            "email_input_visible_text": "",
            "email_input_form_selector": "",
            "email_input_html": "",
            "required_fields": "",
            "submit_control_found": "false",
            "submit_selector": "",
            "submit_frame_url": "",
            "submit_score": "",
            "submit_reason": "",
            "submit_tag": "",
            "submit_type": "",
            "submit_text": "",
            "submit_name": "",
            "submit_id": "",
            "submit_form_selector": "",
            "submit_html": "",
            "candidate_email_inputs": "",
            "candidate_submit_controls": "",
            "fill_attempted": "false",
            "fill_success": "false",
            "fill_error": "",
            "submission_attempted": "false",
            "submission_skipped_reason": "Submission is intentionally disabled for third-party sites.",
            "pipeline_mode": "probe_only",
            "pipeline_worked": "false",
        }
    )
    return row


def probe_job(context: Any, job: dict[str, Any], args: argparse.Namespace, test_email: str) -> dict[str, Any]:
    url = job["url"]
    started = time.monotonic()
    page = context.new_page()
    row = empty_result(job, url)
    response = None
    try:
        LOGGER.info("Browser probing %s", summarize_url(url))
        response = page.goto(url, wait_until="domcontentloaded", timeout=args.timeout * 1000)
        page.wait_for_timeout(args.settle_ms)
        dismissed = dismiss_overlays(page, args.dismiss_overlay_clicks)
        if dismissed:
            page.wait_for_timeout(args.settle_ms)
        encourage_lazy_signup_render(page, args.settle_ms)
        detected = detect_candidates(page)
        reveal_text = ""

        if not detected["email_inputs"]:
            reveal_text = click_signup_reveal_control(page, args.settle_ms)
            if reveal_text:
                detected = detect_candidates(page)

        signup_link = None
        navigation_attempted = False
        navigation_success = False
        if args.follow_signup_links and (not detected["email_inputs"] or not detected["submit_controls"]):
            signup_link = best_signup_link(page)
            if signup_link:
                navigation_attempted = True
                LOGGER.debug("Following signup link %s -> %s", signup_link["text"], signup_link["href"])
                try:
                    response = page.goto(signup_link["href"], wait_until="domcontentloaded", timeout=args.timeout * 1000)
                    page.wait_for_timeout(args.settle_ms)
                    dismissed.extend(dismiss_overlays(page, args.dismiss_overlay_clicks))
                    encourage_lazy_signup_render(page, args.settle_ms)
                    detected = detect_candidates(page)
                    if not detected["email_inputs"]:
                        reveal_text = click_signup_reveal_control(page, args.settle_ms)
                        if reveal_text:
                            detected = detect_candidates(page)
                    navigation_success = True
                except PlaywrightError as exc:
                    row["browser_failure_type"] = "signup_navigation_failed"
                    row["browser_failure_reason"] = compact_error(exc)
        email_candidate = detected["email_inputs"][0] if detected["email_inputs"] else {}
        submit_candidate = detected["submit_controls"][0] if detected["submit_controls"] else {}
        fill_attempted = False
        fill_success = False
        fill_error = ""
        if args.fill_email_locally and email_candidate:
            fill_attempted = True
            fill_success, fill_error = fill_email_if_requested(page, email_candidate, test_email, args.action_timeout * 1000)
        load_success = row["browser_failure_type"] == ""
        pipeline_worked = bool(load_success and email_candidate and submit_candidate)
        if args.fill_email_locally:
            pipeline_worked = bool(pipeline_worked and fill_success)
        row.update(
            {
                "browser_final_url": page.url,
                "browser_http_status": response.status if response is not None else "",
                "browser_page_title": page.title()[:500],
                "browser_load_success": str(load_success).lower(),
                "elapsed_seconds": f"{time.monotonic() - started:.3f}",
                "dismissed_overlay_count": len(dismissed),
                "dismissed_overlay_actions": json_cell(dismissed + ([f"revealed:{reveal_text}"] if reveal_text else [])),
                "signup_navigation_attempted": str(navigation_attempted).lower(),
                "signup_navigation_success": str(navigation_success).lower(),
                "signup_navigation_url": signup_link.get("href", "") if signup_link else "",
                "signup_navigation_text": signup_link.get("text", "") if signup_link else "",
                "email_input_found": str(bool(email_candidate)).lower(),
                "email_input_selector": email_candidate.get("selector", ""),
                "email_input_frame_url": email_candidate.get("frameUrl", ""),
                "email_input_score": email_candidate.get("score", ""),
                "email_input_reason": email_candidate.get("reason", ""),
                "email_input_tag": email_candidate.get("tag", ""),
                "email_input_type": email_candidate.get("type", ""),
                "email_input_name": email_candidate.get("name", ""),
                "email_input_id": email_candidate.get("id", ""),
                "email_input_placeholder": email_candidate.get("placeholder", ""),
                "email_input_label": email_candidate.get("label", ""),
                "email_input_visible_text": email_candidate.get("visibleText", ""),
                "email_input_form_selector": email_candidate.get("formSelector", ""),
                "email_input_html": email_candidate.get("html", ""),
                "required_fields": json_cell(email_candidate.get("requiredFields", [])),
                "submit_control_found": str(bool(submit_candidate)).lower(),
                "submit_selector": submit_candidate.get("selector", ""),
                "submit_frame_url": submit_candidate.get("frameUrl", ""),
                "submit_score": submit_candidate.get("score", ""),
                "submit_reason": submit_candidate.get("reason", ""),
                "submit_tag": submit_candidate.get("tag", ""),
                "submit_type": submit_candidate.get("type", ""),
                "submit_text": submit_candidate.get("text", ""),
                "submit_name": submit_candidate.get("name", ""),
                "submit_id": submit_candidate.get("id", ""),
                "submit_form_selector": submit_candidate.get("formSelector", ""),
                "submit_html": submit_candidate.get("html", ""),
                "candidate_email_inputs": json_cell(detected["email_inputs"][: args.max_candidates_saved]),
                "candidate_submit_controls": json_cell(detected["submit_controls"][: args.max_candidates_saved]),
                "fill_attempted": str(fill_attempted).lower(),
                "fill_success": str(fill_success).lower(),
                "fill_error": fill_error,
                "pipeline_worked": str(pipeline_worked).lower(),
            }
        )
        return row
    except PlaywrightTimeoutError as exc:
        row.update(
            {
                "browser_final_url": page.url,
                "browser_load_success": "false",
                "browser_failure_type": "timeout",
                "browser_failure_reason": compact_error(exc),
                "elapsed_seconds": f"{time.monotonic() - started:.3f}",
            }
        )
        return row
    except PlaywrightError as exc:
        row.update(
            {
                "browser_final_url": page.url,
                "browser_load_success": "false",
                "browser_failure_type": "browser_error",
                "browser_failure_reason": compact_error(exc),
                "elapsed_seconds": f"{time.monotonic() - started:.3f}",
            }
        )
        return row
    finally:
        page.close()


class BatchWriters:
    def __init__(
        self,
        output_dir: Path,
        batch_sources: dict[int, Path],
        input_counts: dict[int, int],
        expected_counts: dict[int, int],
        duplicate_counts: dict[int, int],
        overwrite: bool,
    ) -> None:
        self.output_dir = output_dir
        self.batch_sources = batch_sources
        self.input_counts = input_counts
        self.expected_counts = expected_counts
        self.duplicate_counts = duplicate_counts
        self.overwrite = overwrite
        self.files: dict[int, Any] = {}
        self.writers: dict[int, csv.DictWriter[str]] = {}
        self.row_counts: Counter[int] = Counter()
        self.pipeline_counts: dict[int, Counter[str]] = defaultdict(Counter)
        self.failure_counts: dict[int, Counter[str]] = defaultdict(Counter)
        self.email_counts: dict[int, Counter[str]] = defaultdict(Counter)
        self.submit_counts: dict[int, Counter[str]] = defaultdict(Counter)
        self.started_at = utc_now()

    def writer_for(self, batch_index: int) -> csv.DictWriter[str]:
        if batch_index in self.writers:
            return self.writers[batch_index]
        path = output_path(self.output_dir, batch_index)
        if path.exists() and not self.overwrite:
            raise RuntimeError(f"{path} already exists; pass --overwrite to replace it.")
        file = path.open("w", encoding="utf-8", newline="")
        writer: csv.DictWriter[str] = csv.DictWriter(file, fieldnames=OUTPUT_FIELDS, extrasaction="ignore")
        writer.writeheader()
        self.files[batch_index] = file
        self.writers[batch_index] = writer
        return writer

    def record(self, row: dict[str, Any]) -> None:
        batch_index = int(row["source_batch_index"])
        writer = self.writer_for(batch_index)
        writer.writerow(row)
        self.row_counts[batch_index] += 1
        self.pipeline_counts[batch_index][str(row.get("pipeline_worked", ""))] += 1
        self.email_counts[batch_index][str(row.get("email_input_found", ""))] += 1
        self.submit_counts[batch_index][str(row.get("submit_control_found", ""))] += 1
        failure = str(row.get("browser_failure_type") or "")
        if failure:
            self.failure_counts[batch_index][failure] += 1

    def close(self) -> None:
        for file in self.files.values():
            file.close()
        for batch_index in sorted(self.batch_sources):
            if batch_index not in self.writers:
                self.writer_for(batch_index)
                self.files[batch_index].close()
            meta = {
                "batch_index": batch_index,
                "created_at": self.started_at,
                "source_batch_file": str(self.batch_sources[batch_index]),
                "input_rows": self.input_counts.get(batch_index, 0),
                "scheduled_rows": self.expected_counts.get(batch_index, 0),
                "skipped_duplicate_rows": self.duplicate_counts.get(batch_index, 0),
                "recorded_rows": self.row_counts.get(batch_index, 0),
                "pipeline_worked_counts": dict(sorted(self.pipeline_counts[batch_index].items())),
                "email_input_found_counts": dict(sorted(self.email_counts[batch_index].items())),
                "submit_control_found_counts": dict(sorted(self.submit_counts[batch_index].items())),
                "browser_failure_counts": dict(sorted(self.failure_counts[batch_index].items())),
                "mode": "probe_only",
            }
            meta_path(self.output_dir, batch_index).write_text(json.dumps(meta, indent=2, sort_keys=True), encoding="utf-8")


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Use Playwright to probe successful Scrapy pages for signup controls.")
    parser.add_argument("--env-file", default=".env", help="Optional .env path. TEST_EMAIL is used only with --fill-email-locally.")
    parser.add_argument("--input-dir", default=DEFAULT_INPUT_DIR, help="Directory containing Scrapy batch_*.csv files.")
    parser.add_argument("--output-dir", default=DEFAULT_OUTPUT_DIR, help="Directory for browser probe batch CSVs.")
    parser.add_argument("--batch", action="append", help="Only run selected batch index(es), e.g. --batch 1 or --batch 1,2.")
    parser.add_argument("--url-column", default="final_url", help="Input URL column. Falls back to source_url/request_url.")
    parser.add_argument("--max-rows", type=int, default=0, help="Optional total row cap for tests. 0 means no cap.")
    parser.add_argument("--overwrite", action="store_true", help="Replace existing output batch CSVs.")
    parser.add_argument("--include-failed-source", action="store_true", help="Also schedule failed Scrapy rows.")
    parser.add_argument("--dedupe-mode", choices=("query_url", "url", "none"), default="url", help="Dedupe scheduled browser visits.")
    parser.add_argument("--headful", action="store_true", help="Run browser headed for manual debugging.")
    parser.add_argument("--timeout", type=int, default=25, help="Page load timeout in seconds.")
    parser.add_argument("--action-timeout", type=int, default=4, help="Selector action timeout in seconds.")
    parser.add_argument("--settle-ms", type=int, default=1500, help="Milliseconds to wait after page load/navigation.")
    parser.add_argument("--concurrency", type=int, default=1, help="Reserved for future use; currently probes sequentially.")
    parser.add_argument("--follow-signup-links", action=argparse.BooleanOptionalAction, default=True)
    parser.add_argument("--dismiss-overlay-clicks", type=int, default=2, help="Max safe overlay/cookie dismissal clicks per page.")
    parser.add_argument("--max-candidates-saved", type=int, default=10, help="Candidates saved in CSV debug columns.")
    parser.add_argument("--fill-email-locally", action="store_true", help="Fill detected email field with TEST_EMAIL but do not submit.")
    parser.add_argument("--user-agent", default=DEFAULT_USER_AGENT, help="Browser User-Agent.")
    parser.add_argument("--log-level", default="INFO", help="Log level.")
    parser.add_argument("--log-file", default="browser_signup_probe.log", help="Log filename inside output-dir.")
    parser.add_argument("--dry-run", action="store_true", help="Print planned batches and exit.")
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    set_large_csv_field_limit()
    load_dotenv(Path(args.env_file))
    output_dir = Path(args.output_dir)
    configure_logging(output_dir, args.log_level, args.log_file)
    if PLAYWRIGHT_IMPORT_ERROR is not None or sync_playwright is None:
        LOGGER.error("Playwright is not installed: %s", PLAYWRIGHT_IMPORT_ERROR)
        return 2
    if args.concurrency != 1:
        LOGGER.warning("Browser probe currently runs sequentially; ignoring --concurrency=%s.", args.concurrency)

    batch_files = find_batch_files(Path(args.input_dir), parse_batch_filter(args.batch))
    jobs, batch_sources, expected_counts, input_counts, duplicate_counts, skipped_outputs = build_jobs(
        batch_files=batch_files,
        output_dir=output_dir,
        url_column=args.url_column,
        max_rows=args.max_rows,
        overwrite=args.overwrite,
        include_failed_source=args.include_failed_source,
        dedupe_mode=args.dedupe_mode,
    )
    if skipped_outputs:
        LOGGER.warning("Skipping %s existing output batch files; pass --overwrite to replace.", len(skipped_outputs))
    LOGGER.info("Prepared %s browser probe jobs across %s batch files from %s.", len(jobs), len(batch_sources), args.input_dir)
    if args.dry_run:
        print(
            json.dumps(
                {
                    "jobs": len(jobs),
                    "batch_sources": {str(k): str(v) for k, v in batch_sources.items()},
                    "expected_counts": expected_counts,
                    "input_counts": input_counts,
                    "duplicate_counts": duplicate_counts,
                    "skipped_outputs": [str(path) for path in skipped_outputs],
                },
                indent=2,
                sort_keys=True,
            )
        )
        return 0
    if not jobs:
        LOGGER.info("No jobs to run.")
        return 0

    test_email = os.environ.get("TEST_EMAIL", "")
    if args.fill_email_locally and not test_email:
        LOGGER.error("--fill-email-locally requires TEST_EMAIL in %s or the environment.", args.env_file)
        return 2

    writers = BatchWriters(output_dir, batch_sources, input_counts, expected_counts, duplicate_counts, args.overwrite)
    started = time.monotonic()
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(headless=not args.headful)
        context = browser.new_context(user_agent=args.user_agent, viewport={"width": 1365, "height": 900}, java_script_enabled=True)
        context.set_default_timeout(args.action_timeout * 1000)
        try:
            for index, job in enumerate(jobs, start=1):
                LOGGER.info("Job %s/%s: %s", index, len(jobs), job["url"])
                row = probe_job(context, job, args, test_email)
                writers.record(row)
                LOGGER.info(
                    "Result: pipeline_worked=%s email=%s submit=%s failure=%s elapsed=%s",
                    row.get("pipeline_worked"),
                    row.get("email_input_found"),
                    row.get("submit_control_found"),
                    row.get("browser_failure_type"),
                    row.get("elapsed_seconds"),
                )
        finally:
            writers.close()
            context.close()
            browser.close()
    LOGGER.info("Finished %s jobs in %.2fs.", len(jobs), time.monotonic() - started)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
