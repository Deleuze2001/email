#!/usr/bin/env python3
"""Smoke tests for browser form candidate scoring.

Run with:
    python3 tests/selector_smoke.py
"""

from __future__ import annotations

import sys
from pathlib import Path

from playwright.sync_api import sync_playwright

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from collector.browser_signup_probe import detect_candidates


def assert_true(value: bool, message: str) -> None:
    if not value:
        raise AssertionError(message)


def main() -> int:
    html = """
    <html>
      <body>
        <form id="search">
          <input type="search" name="q" placeholder="Search">
          <button type="submit">Search</button>
        </form>
        <form id="newsletter">
          <label for="email">Email address</label>
          <input id="email" type="email" name="EMAIL" autocomplete="email">
          <input id="zip" name="zip" required placeholder="ZIP code">
          <button type="submit">Subscribe</button>
        </form>
        <button aria-label="Next video">Next</button>
        <button aria-label="Start for Free">Start for Free</button>
      </body>
    </html>
    """
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(headless=True)
        page = browser.new_page()
        page.set_content(html)
        detected = detect_candidates(page)
        browser.close()

    emails = detected["email_inputs"]
    submits = detected["submit_controls"]
    assert_true(bool(emails), "Expected an email input candidate.")
    assert_true(bool(submits), "Expected a submit candidate.")
    assert_true(emails[0]["selector"] == "input#email", f"Unexpected email selector: {emails[0]}")
    assert_true("outerHTML" not in emails[0], "Detector should store raw HTML under the html key.")
    assert_true("input id=\"email\"" in emails[0]["html"], f"Expected raw input HTML: {emails[0]}")
    assert_true(emails[0]["requiredFields"][0]["selector"] == "input#zip", f"Expected required field: {emails[0]}")
    assert_true("Subscribe" in submits[0]["text"], f"Unexpected submit candidate: {submits[0]}")
    assert_true("<button" in submits[0]["html"], f"Expected submit raw HTML: {submits[0]}")
    assert_true(
        not any(candidate["text"] in {"Next", "Start for Free"} for candidate in submits),
        f"Weak navigation/SaaS buttons should not be submit candidates: {submits}",
    )
    print("selector smoke test passed")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
