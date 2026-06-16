CREATE TABLE IF NOT EXISTS app_settings (
    key TEXT PRIMARY KEY,
    value TEXT NOT NULL DEFAULT '',
    is_secret BOOLEAN NOT NULL DEFAULT false,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS discovery_runs (
    id BIGSERIAL PRIMARY KEY,
    status TEXT NOT NULL DEFAULT 'queued',
    current_step TEXT NOT NULL DEFAULT 'queued',
    config JSONB NOT NULL DEFAULT '{}'::jsonb,
    apify_actor_input JSONB NOT NULL DEFAULT '{}'::jsonb,
    error_message TEXT NOT NULL DEFAULT '',
    google_requested_runs INTEGER NOT NULL DEFAULT 0,
    google_completed_runs INTEGER NOT NULL DEFAULT 0,
    google_result_count INTEGER NOT NULL DEFAULT 0,
    page_probe_count INTEGER NOT NULL DEFAULT 0,
    page_probe_success_count INTEGER NOT NULL DEFAULT 0,
    page_probe_failure_count INTEGER NOT NULL DEFAULT 0,
    browser_probe_count INTEGER NOT NULL DEFAULT 0,
    browser_pipeline_worked_count INTEGER NOT NULL DEFAULT 0,
    browser_pipeline_failed_count INTEGER NOT NULL DEFAULT 0,
    started_at TIMESTAMPTZ,
    google_started_at TIMESTAMPTZ,
    google_completed_at TIMESTAMPTZ,
    scrapy_started_at TIMESTAMPTZ,
    scrapy_completed_at TIMESTAMPTZ,
    browser_started_at TIMESTAMPTZ,
    browser_completed_at TIMESTAMPTZ,
    completed_at TIMESTAMPTZ,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE INDEX IF NOT EXISTS idx_discovery_runs_status ON discovery_runs (status, id);

CREATE TABLE IF NOT EXISTS discovery_run_events (
    id BIGSERIAL PRIMARY KEY,
    discovery_run_id BIGINT NOT NULL REFERENCES discovery_runs(id) ON DELETE CASCADE,
    step TEXT NOT NULL DEFAULT '',
    level TEXT NOT NULL DEFAULT 'info',
    message TEXT NOT NULL DEFAULT '',
    payload JSONB NOT NULL DEFAULT '{}'::jsonb,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE INDEX IF NOT EXISTS idx_discovery_run_events_run ON discovery_run_events (discovery_run_id, id);

CREATE TABLE IF NOT EXISTS google_results (
    id BIGSERIAL PRIMARY KEY,
    discovery_run_id BIGINT REFERENCES discovery_runs(id) ON DELETE SET NULL,
    source_batch_file TEXT NOT NULL,
    source_batch_index INTEGER NOT NULL,
    source_row_number INTEGER NOT NULL,
    query TEXT NOT NULL DEFAULT '',
    search_url TEXT NOT NULL DEFAULT '',
    search_page INTEGER,
    result_type TEXT NOT NULL DEFAULT '',
    position INTEGER,
    absolute_position INTEGER,
    title TEXT NOT NULL DEFAULT '',
    url TEXT NOT NULL DEFAULT '',
    displayed_url TEXT NOT NULL DEFAULT '',
    description TEXT NOT NULL DEFAULT '',
    retrieved_at TIMESTAMPTZ,
    run_id TEXT NOT NULL DEFAULT '',
    dataset_id TEXT NOT NULL DEFAULT '',
    raw JSONB NOT NULL DEFAULT '{}'::jsonb,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    UNIQUE (source_batch_file, source_row_number)
);

CREATE INDEX IF NOT EXISTS idx_google_results_url ON google_results (url);
CREATE INDEX IF NOT EXISTS idx_google_results_query ON google_results (query);
CREATE INDEX IF NOT EXISTS idx_google_results_discovery_run ON google_results (discovery_run_id);

CREATE TABLE IF NOT EXISTS page_probes (
    id BIGSERIAL PRIMARY KEY,
    google_result_id BIGINT NOT NULL REFERENCES google_results(id) ON DELETE CASCADE,
    probed_at TIMESTAMPTZ,
    request_url TEXT NOT NULL DEFAULT '',
    final_url TEXT NOT NULL DEFAULT '',
    redirect_urls JSONB NOT NULL DEFAULT '[]'::jsonb,
    redirect_reasons JSONB NOT NULL DEFAULT '[]'::jsonb,
    success BOOLEAN NOT NULL DEFAULT false,
    failure_type TEXT NOT NULL DEFAULT '',
    failure_reason TEXT NOT NULL DEFAULT '',
    protection_vendor TEXT NOT NULL DEFAULT '',
    http_status INTEGER,
    content_type TEXT NOT NULL DEFAULT '',
    server TEXT NOT NULL DEFAULT '',
    body_length INTEGER,
    html_length INTEGER,
    response_sha256 TEXT NOT NULL DEFAULT '',
    elapsed_seconds NUMERIC,
    detection_signals JSONB NOT NULL DEFAULT '[]'::jsonb,
    error_type TEXT NOT NULL DEFAULT '',
    error_message TEXT NOT NULL DEFAULT '',
    body_preview TEXT NOT NULL DEFAULT '',
    payload_type TEXT NOT NULL DEFAULT '',
    object_count INTEGER,
    form_count INTEGER,
    control_count INTEGER,
    input_count INTEGER,
    button_count INTEGER,
    select_count INTEGER,
    textarea_count INTEGER,
    signup_link_count INTEGER,
    iframe_count INTEGER,
    page_objects JSONB NOT NULL DEFAULT '[]'::jsonb,
    html TEXT NOT NULL DEFAULT '',
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    UNIQUE (google_result_id)
);

CREATE INDEX IF NOT EXISTS idx_page_probes_success ON page_probes (success);
CREATE INDEX IF NOT EXISTS idx_page_probes_failure_type ON page_probes (failure_type);

CREATE TABLE IF NOT EXISTS browser_probes (
    id BIGSERIAL PRIMARY KEY,
    google_result_id BIGINT NOT NULL REFERENCES google_results(id) ON DELETE CASCADE,
    page_probe_id BIGINT NOT NULL REFERENCES page_probes(id) ON DELETE CASCADE,
    browser_probed_at TIMESTAMPTZ,
    browser_request_url TEXT NOT NULL DEFAULT '',
    browser_final_url TEXT NOT NULL DEFAULT '',
    browser_http_status INTEGER,
    browser_page_title TEXT NOT NULL DEFAULT '',
    browser_load_success BOOLEAN NOT NULL DEFAULT false,
    browser_failure_type TEXT NOT NULL DEFAULT '',
    browser_failure_reason TEXT NOT NULL DEFAULT '',
    elapsed_seconds NUMERIC,
    dismissed_overlay_count INTEGER NOT NULL DEFAULT 0,
    dismissed_overlay_actions JSONB NOT NULL DEFAULT '[]'::jsonb,
    signup_navigation_attempted BOOLEAN NOT NULL DEFAULT false,
    signup_navigation_success BOOLEAN NOT NULL DEFAULT false,
    signup_navigation_url TEXT NOT NULL DEFAULT '',
    signup_navigation_text TEXT NOT NULL DEFAULT '',
    email_input_found BOOLEAN NOT NULL DEFAULT false,
    email_input_selector TEXT NOT NULL DEFAULT '',
    email_input_frame_url TEXT NOT NULL DEFAULT '',
    email_input_score NUMERIC,
    email_input_reason TEXT NOT NULL DEFAULT '',
    email_input_tag TEXT NOT NULL DEFAULT '',
    email_input_type TEXT NOT NULL DEFAULT '',
    email_input_name TEXT NOT NULL DEFAULT '',
    email_input_id TEXT NOT NULL DEFAULT '',
    email_input_placeholder TEXT NOT NULL DEFAULT '',
    email_input_label TEXT NOT NULL DEFAULT '',
    email_input_visible_text TEXT NOT NULL DEFAULT '',
    email_input_form_selector TEXT NOT NULL DEFAULT '',
    email_input_html TEXT NOT NULL DEFAULT '',
    required_fields JSONB NOT NULL DEFAULT '[]'::jsonb,
    submit_control_found BOOLEAN NOT NULL DEFAULT false,
    submit_selector TEXT NOT NULL DEFAULT '',
    submit_frame_url TEXT NOT NULL DEFAULT '',
    submit_score NUMERIC,
    submit_reason TEXT NOT NULL DEFAULT '',
    submit_tag TEXT NOT NULL DEFAULT '',
    submit_type TEXT NOT NULL DEFAULT '',
    submit_text TEXT NOT NULL DEFAULT '',
    submit_name TEXT NOT NULL DEFAULT '',
    submit_id TEXT NOT NULL DEFAULT '',
    submit_form_selector TEXT NOT NULL DEFAULT '',
    submit_html TEXT NOT NULL DEFAULT '',
    candidate_email_inputs JSONB NOT NULL DEFAULT '[]'::jsonb,
    candidate_submit_controls JSONB NOT NULL DEFAULT '[]'::jsonb,
    fill_attempted BOOLEAN NOT NULL DEFAULT false,
    fill_success BOOLEAN NOT NULL DEFAULT false,
    fill_error TEXT NOT NULL DEFAULT '',
    submission_attempted BOOLEAN NOT NULL DEFAULT false,
    submission_skipped_reason TEXT NOT NULL DEFAULT '',
    pipeline_mode TEXT NOT NULL DEFAULT 'probe_only',
    pipeline_worked BOOLEAN NOT NULL DEFAULT false,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    UNIQUE (page_probe_id)
);

CREATE INDEX IF NOT EXISTS idx_browser_probes_pipeline_worked ON browser_probes (pipeline_worked);
CREATE INDEX IF NOT EXISTS idx_browser_probes_email_found ON browser_probes (email_input_found);
CREATE INDEX IF NOT EXISTS idx_browser_probes_submit_found ON browser_probes (submit_control_found);

ALTER TABLE google_results
    ADD COLUMN IF NOT EXISTS discovery_run_id BIGINT REFERENCES discovery_runs(id) ON DELETE SET NULL;

ALTER TABLE browser_probes
    ADD COLUMN IF NOT EXISTS email_input_html TEXT NOT NULL DEFAULT '',
    ADD COLUMN IF NOT EXISTS required_fields JSONB NOT NULL DEFAULT '[]'::jsonb,
    ADD COLUMN IF NOT EXISTS submit_html TEXT NOT NULL DEFAULT '';

CREATE INDEX IF NOT EXISTS idx_google_results_discovery_run ON google_results (discovery_run_id);
