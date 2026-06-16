# Newsletter Pipeline

This project discovers likely newsletter/signup pages from preserved Google result batches, probes pages with Scrapy, then uses Playwright to identify email inputs and signup controls.

It intentionally does **not** submit forms on third-party sites. Browser probing is `probe_only`: it records whether a page looks actionable, the selectors found, and why.

## Fedora Silverblue

Use rootless Podman when available:

```sh
podman compose up -d postgres
```

If your Silverblue host does not have the Python tooling you want, use a toolbox and work from this repo directory:

```sh
toolbox create newsletter-pipeline
toolbox enter newsletter-pipeline
python3 -m venv .venv
. .venv/bin/activate
python3 -m pip install -r requirements.txt
python3 -m playwright install chromium
```

This execution environment did not have `podman`, `docker`, `toolbox`, or `psql` installed, so the database container files were added but not launched here.

## Data Preservation

The preserved Apify/Google data is:

```text
data/google_search_batches_v2
```

That folder is intentionally unignored in `.gitignore`. Other generated probe outputs are disposable.

## Database Flow

Create `.env` from `.env.example`, then start Postgres:

```sh
cp .env.example .env
podman compose up -d postgres
```

Initialize schema and import preserved Google CSVs:

```sh
python3 -m newsletter_pipeline.cli init-db
python3 -m newsletter_pipeline.cli import-google-csv --input-dir data/google_search_batches_v2
python3 -m newsletter_pipeline.cli stats
```

Or run the CLI inside the app container:

```sh
podman compose --profile app run --rm app init-db
podman compose --profile app run --rm app import-google-csv --input-dir data/google_search_batches_v2
podman compose --profile app run --rm app stats
```

Run probes in bounded batches:

```sh
python3 -m newsletter_pipeline.cli probe-pages --limit 200
python3 -m newsletter_pipeline.cli probe-browser --limit 100
python3 -m newsletter_pipeline.cli stats
```

Optional local fill, still without submission:

```sh
python3 -m newsletter_pipeline.cli probe-browser --limit 25 --fill-email-locally
```

## Legacy Scripts

The original CSV scripts remain for comparison and fast experimentation:

```sh
python3 scrapy_page_probe.py --input-dir data/google_search_batches_v2 --output-dir data/scrapy_page_probe_batches_v2
python3 browser_signup_probe.py --input-dir data/scrapy_page_probe_batches_v2 --output-dir data/browser_signup_probe_batches
```

The DB-backed commands are the intended production path.
