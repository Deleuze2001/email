"""FastAPI web UI for configuring and monitoring discovery runs."""

from __future__ import annotations

import asyncio
import json
from pathlib import Path
from typing import Any

from fastapi import FastAPI, HTTPException, Request
from fastapi.encoders import jsonable_encoder
from fastapi.responses import FileResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles

from shared.config import settings
from shared.db import connect, init_db
from shared.discovery import config_for_api, default_config, normalize_config
from shared.repository import (
    create_discovery_run,
    discovery_run_detail,
    get_apify_token,
    get_discovery_run,
    latest_discovery_run,
    list_events,
    set_apify_token,
)


APP_DIR = Path(__file__).resolve().parent
STATIC_DIR = APP_DIR / "static"

app = FastAPI(title="Newsletter Discovery")
app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")


def database_url() -> str:
    return settings().database_url


def api_response(payload: Any) -> Any:
    return jsonable_encoder(payload)


@app.on_event("startup")
def startup() -> None:
    init_db(database_url())


@app.get("/")
def index() -> FileResponse:
    return FileResponse(STATIC_DIR / "index.html")


@app.get("/api/defaults")
def defaults() -> Any:
    return api_response(config_for_api(default_config()))


@app.get("/api/settings/apify-key")
def apify_key_status() -> dict[str, Any]:
    with connect(database_url()) as conn:
        token = get_apify_token(conn)
    return {"configured": bool(token), "masked": f"{token[:8]}..." if token else ""}


@app.post("/api/settings/apify-key")
async def save_apify_key(request: Request) -> dict[str, Any]:
    payload = await request.json()
    token = str(payload.get("token") or "").strip()
    if not token:
        raise HTTPException(status_code=400, detail="API key is required.")
    with connect(database_url()) as conn:
        set_apify_token(conn, token)
    return {"configured": True, "masked": f"{token[:8]}..."}


@app.post("/api/discovery-runs/preview")
async def preview_discovery_run(request: Request) -> Any:
    payload = await request.json()
    return api_response(config_for_api(normalize_config(payload)))


@app.post("/api/discovery-runs")
async def launch_discovery_run(request: Request) -> Any:
    payload = await request.json()
    config = normalize_config(payload)
    with connect(database_url()) as conn:
        if not get_apify_token(conn):
            raise HTTPException(status_code=400, detail="Add an Apify API key before launching discovery.")
        run = create_discovery_run(conn, config)
    return api_response({"run": run})


@app.get("/api/discovery-runs/latest")
def latest_run() -> Any:
    with connect(database_url()) as conn:
        run = latest_discovery_run(conn)
        if run is None:
            return {"run": None}
        detail = discovery_run_detail(conn, int(run["id"]))
    return api_response(detail)


@app.get("/api/discovery-runs/{run_id}")
def run_detail(run_id: int) -> Any:
    with connect(database_url()) as conn:
        detail = discovery_run_detail(conn, run_id)
    if detail is None:
        raise HTTPException(status_code=404, detail="Discovery run not found.")
    return api_response(detail)


@app.get("/api/discovery-runs/{run_id}/events")
def run_events(run_id: int, after_id: int = 0) -> Any:
    with connect(database_url()) as conn:
        if get_discovery_run(conn, run_id) is None:
            raise HTTPException(status_code=404, detail="Discovery run not found.")
        events = list_events(conn, run_id, after_id)
    return api_response({"events": events})


@app.get("/api/discovery-runs/{run_id}/stream")
async def run_stream(run_id: int, after_id: int = 0) -> StreamingResponse:
    async def event_generator():
        last_id = after_id
        while True:
            with connect(database_url()) as conn:
                if get_discovery_run(conn, run_id) is None:
                    yield "event: error\ndata: {\"detail\":\"Discovery run not found\"}\n\n"
                    return
                events = list_events(conn, run_id, last_id)
                detail = discovery_run_detail(conn, run_id)
            for event in events:
                last_id = max(last_id, int(event["id"]))
                yield f"event: progress\ndata: {json.dumps(api_response(event))}\n\n"
            if detail is not None:
                run = detail["run"]
                yield f"event: snapshot\ndata: {json.dumps(api_response(detail))}\n\n"
                if run["status"] in {"completed", "failed"}:
                    return
            await asyncio.sleep(1)

    return StreamingResponse(event_generator(), media_type="text/event-stream")
