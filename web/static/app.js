const state = {
  defaults: null,
  currentRunId: null,
  eventSource: null,
  lastEventId: 0,
  previewTimer: null
};

const $ = (id) => document.getElementById(id);

function esc(value) {
  return String(value ?? "")
    .replaceAll("&", "&amp;")
    .replaceAll("<", "&lt;")
    .replaceAll(">", "&gt;")
    .replaceAll("\"", "&quot;")
    .replaceAll("'", "&#039;");
}

function lines(value) {
  if (Array.isArray(value)) return value.join("\n");
  return String(value || "");
}

function listFromTextarea(id) {
  return $(id).value.split(/\n+/).map((line) => line.trim()).filter(Boolean);
}

function intValue(id) {
  const parsed = Number.parseInt($(id).value, 10);
  return Number.isFinite(parsed) ? parsed : 0;
}

function formConfig() {
  return {
    queryMode: "expanded",
    searchQueries: listFromTextarea("searchQueries"),
    expansionQueries: listFromTextarea("expansionQueries"),
    expansionTopics: listFromTextarea("expansionTopics"),
    excludedMainstreamSites: listFromTextarea("excludedMainstreamSites"),
    maxGoogleSearchRuns: intValue("maxGoogleSearchRuns"),
    targetRows: intValue("targetRows"),
    countryCode: $("countryCode").value.trim() || "us",
    languageCode: $("languageCode").value.trim() || "en",
    searchLanguage: $("searchLanguage").value.trim() || "en",
    maxPagesPerQuery: Math.max(1, intValue("maxPagesPerQuery")),
    afterDate: $("afterDate").value,
    beforeDate: $("beforeDate").value
  };
}

async function api(path, options = {}) {
  const response = await fetch(path, {
    headers: {"Content-Type": "application/json"},
    ...options
  });
  const payload = await response.json();
  if (!response.ok) {
    throw new Error(payload.detail || response.statusText);
  }
  return payload;
}

function fillDefaults(defaults) {
  $("searchQueries").value = lines(defaults.searchQueries);
  $("expansionQueries").value = lines(defaults.expansionQueries);
  $("expansionTopics").value = lines(defaults.expansionTopics);
  $("excludedMainstreamSites").value = lines(defaults.excludedMainstreamSites);
  $("maxGoogleSearchRuns").value = defaults.maxGoogleSearchRuns;
  $("targetRows").value = defaults.targetRows;
  $("countryCode").value = defaults.countryCode;
  $("languageCode").value = defaults.languageCode;
  $("searchLanguage").value = defaults.searchLanguage;
  $("maxPagesPerQuery").value = defaults.maxPagesPerQuery;
  $("afterDate").value = defaults.afterDate || "";
  $("beforeDate").value = defaults.beforeDate || "";
  renderPreview(defaults);
}

function renderPreview(payload) {
  $("actorPreview").textContent = JSON.stringify(payload.apifyActorInputPreview || {}, null, 2);
}

async function refreshPreview() {
  try {
    const preview = await api("/api/discovery-runs/preview", {
      method: "POST",
      body: JSON.stringify(formConfig())
    });
    renderPreview(preview);
  } catch (error) {
    $("actorPreview").textContent = JSON.stringify({error: error.message}, null, 2);
  }
}

function schedulePreview() {
  window.clearTimeout(state.previewTimer);
  state.previewTimer = window.setTimeout(refreshPreview, 250);
}

function setKeyBadge(status) {
  const badge = $("keyBadge");
  badge.textContent = status.configured ? `API key ${status.masked}` : "API key missing";
  badge.className = `badge ${status.configured ? "good" : "bad"}`;
}

async function refreshKeyStatus() {
  const status = await api("/api/settings/apify-key");
  setKeyBadge(status);
}

function stepClass(active) {
  return active ? "step active" : "step";
}

function setMeter(id, value, max) {
  const pct = max > 0 ? Math.min(100, Math.round((value / max) * 100)) : 0;
  $(`${id}`).querySelector(".meter span").style.width = `${pct}%`;
}

function renderBars(id, rows) {
  const container = $(id);
  container.innerHTML = "";
  if (!rows || rows.length === 0) {
    container.innerHTML = `<div class="bar-row"><span>none</span><div class="bar-track"><div class="bar-fill" style="width:0%"></div></div><b>0</b></div>`;
    return;
  }
  const max = Math.max(...rows.map((row) => Number(row.count) || 0), 1);
  for (const row of rows) {
    const count = Number(row.count) || 0;
    const width = Math.max(3, Math.round((count / max) * 100));
    const el = document.createElement("div");
    el.className = "bar-row";
    el.innerHTML = `<span title="${esc(row.label)}">${esc(row.label)}</span><div class="bar-track"><div class="bar-fill" style="width:${width}%"></div></div><b>${count}</b>`;
    container.appendChild(el);
  }
}

function renderCountTable(id, rows) {
  const body = $(id);
  body.innerHTML = "";
  if (!rows || rows.length === 0) {
    body.innerHTML = "<tr><td>none</td><td>0</td></tr>";
    return;
  }
  for (const row of rows) {
    const tr = document.createElement("tr");
    tr.innerHTML = `<td>${esc(row.label)}</td><td>${row.count}</td>`;
    body.appendChild(tr);
  }
}

function renderSelectorCounts(breakdown) {
  const emailRows = (breakdown.emailFound || []).map((row) => ({label: `email ${row.label}`, count: row.count}));
  const submitRows = (breakdown.submitFound || []).map((row) => ({label: `submit ${row.label}`, count: row.count}));
  renderCountTable("selectorCounts", [...emailRows, ...submitRows]);
}

function renderSamples(samples) {
  const body = $("browserSamples");
  body.innerHTML = "";
  if (!samples || samples.length === 0) {
    body.innerHTML = "<tr><td colspan=\"4\">No browser probes yet</td></tr>";
    return;
  }
  for (const sample of samples) {
    const required = Array.isArray(sample.required_fields) ? sample.required_fields.length : 0;
    const tr = document.createElement("tr");
    tr.innerHTML = `
      <td>${esc(sample.browser_final_url || "")}</td>
      <td>${esc(sample.email_input_selector || "")}</td>
      <td>${esc(sample.submit_selector || "")}</td>
      <td>${required}</td>
    `;
    body.appendChild(tr);
  }
}

function renderRun(detail) {
  if (!detail || !detail.run) return;
  const run = detail.run;
  state.currentRunId = run.id;
  $("runTitle").textContent = `Run ${run.id} · ${run.status} · ${run.current_step}`;
  $("googleCount").textContent = run.google_result_count || 0;
  $("scrapyCount").textContent = run.page_probe_count || 0;
  $("browserCount").textContent = run.browser_probe_count || 0;
  $("scrapyStatus").textContent = `${run.page_probe_success_count || 0} ok / ${run.page_probe_failure_count || 0} failed`;
  $("browserStatus").textContent = `${run.browser_pipeline_worked_count || 0} ready / ${run.browser_pipeline_failed_count || 0} incomplete`;
  const target = run.config?.targetRows || 0;
  setMeter("stepGoogle", run.google_result_count || 0, target);
  setMeter("stepScrapy", run.page_probe_count || 0, run.google_result_count || 0);
  setMeter("stepBrowser", run.browser_probe_count || 0, run.page_probe_success_count || 0);
  $("stepGoogle").className = stepClass(["google_search", "scrapy_probe", "browser_probe", "completed"].includes(run.current_step));
  $("stepScrapy").className = stepClass(["scrapy_probe", "browser_probe", "completed"].includes(run.current_step));
  $("stepBrowser").className = stepClass(["browser_probe", "completed"].includes(run.current_step));
  renderBars("pageSuccessChart", detail.pageBreakdown?.success || []);
  renderCountTable("pageFailures", detail.pageBreakdown?.failureTypes || []);
  renderCountTable("pageVendors", detail.pageBreakdown?.protectionVendors || []);
  renderBars("browserPipelineChart", detail.browserBreakdown?.pipelineWorked || []);
  renderSelectorCounts(detail.browserBreakdown || {});
  renderCountTable("browserFailures", detail.browserBreakdown?.failureTypes || []);
  renderSamples(detail.browserSamples || []);
}

function renderEvent(event) {
  const list = $("events");
  if (event.id <= state.lastEventId) return;
  state.lastEventId = event.id;
  const li = document.createElement("li");
  const timestamp = new Date(event.created_at).toLocaleTimeString();
  li.innerHTML = `<time>${esc(timestamp)}</time><span>${esc(event.step)}</span><b>${esc(event.message)}</b>`;
  list.prepend(li);
  while (list.children.length > 80) {
    list.lastElementChild.remove();
  }
}

function connectStream(runId) {
  if (state.eventSource) {
    state.eventSource.close();
  }
  state.eventSource = new EventSource(`/api/discovery-runs/${runId}/stream?after_id=${state.lastEventId}`);
  $("eventStatus").textContent = "live";
  state.eventSource.addEventListener("progress", (message) => {
    renderEvent(JSON.parse(message.data));
  });
  state.eventSource.addEventListener("snapshot", (message) => {
    renderRun(JSON.parse(message.data));
  });
  state.eventSource.onerror = () => {
    $("eventStatus").textContent = "polling";
  };
}

async function refreshLatest() {
  try {
    const detail = await api("/api/discovery-runs/latest");
    if (detail && detail.run) {
      renderRun(detail);
      if (state.currentRunId && !state.eventSource) {
        connectStream(state.currentRunId);
      }
    }
  } catch (error) {
    $("eventStatus").textContent = error.message;
  }
}

async function launchRun() {
  $("launchButton").disabled = true;
  try {
    const payload = await api("/api/discovery-runs", {
      method: "POST",
      body: JSON.stringify(formConfig())
    });
    state.lastEventId = 0;
    state.currentRunId = payload.run.id;
    $("events").innerHTML = "";
    connectStream(payload.run.id);
    await refreshLatest();
  } catch (error) {
    alert(error.message);
  } finally {
    $("launchButton").disabled = false;
  }
}

async function saveApiKey(event) {
  event.preventDefault();
  const token = $("apiKey").value.trim();
  try {
    const status = await api("/api/settings/apify-key", {
      method: "POST",
      body: JSON.stringify({token})
    });
    $("apiKey").value = "";
    setKeyBadge(status);
  } catch (error) {
    alert(error.message);
  }
}

async function boot() {
  state.defaults = await api("/api/defaults");
  fillDefaults(state.defaults);
  await refreshKeyStatus();
  await refreshLatest();
  document.querySelectorAll("input, textarea").forEach((el) => {
    if (el.id !== "apiKey") el.addEventListener("input", schedulePreview);
  });
  $("previewButton").addEventListener("click", refreshPreview);
  $("launchButton").addEventListener("click", launchRun);
  $("apiKeyForm").addEventListener("submit", saveApiKey);
  window.setInterval(refreshLatest, 4000);
}

boot().catch((error) => {
  $("runTitle").textContent = error.message;
});
