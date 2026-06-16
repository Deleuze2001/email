# Newsletter Discovery

This repo is now organized around a web-launched discovery phase:

1. Google search through Apify into `google_results`
2. Scrapy accessibility/protection probes into `page_probes`
3. Playwright selector probes into `browser_probes`

The browser probe remains `probe_only`. It records selectors, candidate controls, raw HTML for the selected email input and subscribe button, required fields in the selected form, and failure/debug details. It does not submit third-party forms.

## Containers

```sh
podman compose up -d postgres web collector
```

Open the UI at:

```text
http://localhost:8000
```

The compose stack has three app targets:

- `shared/`: shared DB/config/discovery code
- `web/`: FastAPI app and static UI
- `collector/`: Apify, Scrapy, Playwright, import, CLI, and worker code

The UI stores the Apify API key in Postgres, so `.env` no longer needs `APIFY_API_TOKEN`. The environment variable still works as a fallback for CLI or non-UI use.

## Phase 1 UI

The first screen is the discovery control surface. It can configure:

- excluded mainstream websites
- expansion topics
- search queries
- Google run cap and target rows
- location, search language, and interface language
- before and after dates
- Apify API key

The form generates the Apify REST body preview before launch. Launching creates a queued `discovery_runs` row; the collector executes Google, Scrapy, and browser steps while the UI streams progress, tables, and CSS/JS charts.

## Database

Initialize or update schema:

```sh
python3 -m collector.cli init-db
```

The main tables are:

- `discovery_runs` and `discovery_run_events`
- `google_results`
- `page_probes`
- `browser_probes`
- `app_settings`

Preserved CSV data can still be imported:

```sh
python3 -m collector.cli import-google-csv --input-dir data/google_search_batches_v2
python3 -m collector.cli stats
```

Legacy bounded probes still work:

```sh
python3 -m collector.cli probe-pages --limit 200
python3 -m collector.cli probe-browser --limit 100
```

## Legacy CSV Scripts

The original CSV scripts remain for comparison:

```sh
python3 -m collector.scrapy_page_probe --input-dir data/google_search_batches_v2 --output-dir data/scrapy_page_probe_batches_v2
python3 -m collector.browser_signup_probe --input-dir data/scrapy_page_probe_batches_v2 --output-dir data/browser_signup_probe_batches
```
