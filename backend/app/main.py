"""
FastAPI SSE gateway. `GET /api/worldview/stream` runs the LangGraph pipeline
in a background task and forwards every event a node `emit()`s to the client
as an SSE message, JSON-encoded exactly per ../src/lib/worldview/types.ts.

Run: uvicorn app.main:app --reload --port 8001   (from backend/, venv active)
Point the frontend at it: VITE_WORLDVIEW_STREAM=sse, VITE_WORLDVIEW_API_URL=http://localhost:8001/api/worldview/stream
"""

from __future__ import annotations

import asyncio
import traceback
import uuid

from fastapi import FastAPI, HTTPException, Query
from fastapi.middleware.cors import CORSMiddleware
from sse_starlette.sse import EventSourceResponse

from .config import get_settings
from .dataview.router import router as dataview_router
from .graph.build import counts_from_state, run_pipeline
from .karnataka import persona_payload, persona_regions, persona_variants
from .persona_library_router import router as persona_library_router
from .reasoning_modes import parse_mode, parse_provider
from .run_history import delete_run, get_run, list_runs, save_run
from .schema import DoneEvent, QueryStartedEvent, StreamErrorEvent, WorldviewEvent, event_to_sse_data

settings = get_settings()

app = FastAPI(title="Worldview Explorer — collector-agent backend")
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origins,
    allow_methods=["*"],
    allow_headers=["*"],
)
app.include_router(dataview_router)
app.include_router(persona_library_router)


@app.get("/healthz")
def healthz() -> dict:
    return {
        "ok": True,
        "has_llm": settings.has_llm,
        "has_azure_anthropic": settings.has_azure_anthropic,
        "has_reddit": settings.has_reddit,
        "has_youtube": settings.has_youtube,
        "has_remote_gemma": settings.has_remote_gemma,
    }


@app.get("/api/personas")
def personas() -> list[dict]:
    """Every persona variant (male/female) of every Karnataka region, as built
    from data/personas/*.json -- one entry per (region, variant) pair."""
    return [
        persona_payload(region["id"], variant["id"])
        for region in persona_regions()
        for variant in persona_variants(region["id"])
    ]


@app.get("/api/karnataka/districts")
def karnataka_districts() -> dict:
    """Per-district facts (region, dropout rate, UIDAI/NITI dominant factors)
    for the map's click-through panel. Static data, no LLM."""
    from .district_profiles import NITI_METHOD_NOTES, karnataka_district_profiles

    return {"districts": karnataka_district_profiles(), "methods": NITI_METHOD_NOTES}


@app.get("/api/stunting")
def stunting() -> dict:
    """The stunting topic: NITI's PROVISIONAL prescriptive model for under-5 stunting, district by district
    (see app/stunting.py). Static data, no LLM."""
    from .stunting import model

    return model()


@app.get("/api/stunting/research")
def stunting_research() -> dict:
    """Every district's stunting research file (data/district_research_stunting/, written and page-verified by
    scripts/research_stunting_districts.py), keyed by district id."""
    import glob
    import json
    import os

    from .config import DATA_DIR

    out: dict[str, dict] = {}
    for path in sorted(glob.glob(os.path.join(DATA_DIR, "district_research_stunting", "29-*.json"))):
        with open(path, encoding="utf-8") as fh:
            out[os.path.basename(path)[:-5]] = json.load(fh)
    return out


@app.get("/api/district-mocha")
def district_mocha() -> dict:
    """Background profiles of each Karnataka district from District Mocha (an outside, AI-assisted development
    dashboard; see scripts/import_district_mocha.py), keyed by district id. Context only, not this study's research."""
    import json
    import os

    from .config import DATA_DIR

    with open(os.path.join(DATA_DIR, "district_mocha", "karnataka.json"), encoding="utf-8") as fh:
        return json.load(fh)


@app.get("/api/persona-eval")
def persona_eval_summary() -> dict:
    """The persona-place evaluation (scripts/eval_persona_region_match.py): headline metrics for the baseline and
    current runs, and the earlier TF-IDF evaluation's figures for comparison."""
    from . import persona_eval

    return persona_eval.summary()


@app.get("/api/district-income/research")
def district_income_research() -> dict:
    """Every district's income media research (data/district_research_income/, gathered by research agents and
    page-verified by scripts/verify_income_research.py), keyed by district id."""
    import glob
    import json
    import os

    from .config import DATA_DIR

    out: dict[str, dict] = {}
    for path in sorted(glob.glob(os.path.join(DATA_DIR, "district_research_income", "29-*.json"))):
        with open(path, encoding="utf-8") as fh:
            out[os.path.basename(path)[:-5]] = json.load(fh)
    return out


@app.get("/api/district-income")
def district_income() -> dict:
    """The District Income Gap use case: official district income (Economic Survey of Karnataka 2025-26) and
    district poverty (NITI Aayog, National MPI 2023), keyed by district id (see scripts/import_district_income.py)."""
    from .income import data

    return data()


@app.get("/api/karnataka/districts-research")
def karnataka_districts_research() -> dict:
    """Every district's research file, keyed by district id -- embedded into each
    saved run so a reopened run shows the research as it stood when it was saved."""
    import glob
    import json
    import os

    from .config import DATA_DIR

    out: dict[str, dict] = {}
    for path in sorted(glob.glob(os.path.join(DATA_DIR, "district_research", "29-*.json"))):
        with open(path, encoding="utf-8") as fh:
            out[os.path.basename(path)[:-5]] = json.load(fh)
    return out


@app.get("/api/karnataka/districts/{district_id}/research")
def karnataka_district_research(district_id: str) -> dict:
    """The in-depth, media-sourced research file for one district (see
    data/district_research/SCHEMA.md). 404 if none has been written yet."""
    import json
    import os
    import re

    from fastapi import HTTPException

    from .config import DATA_DIR

    if not re.fullmatch(r"29-\d{3}", district_id):
        raise HTTPException(status_code=404, detail="unknown district")
    path = os.path.join(DATA_DIR, "district_research", f"{district_id}.json")
    if not os.path.isfile(path):
        raise HTTPException(status_code=404, detail="no research for this district yet")
    with open(path, encoding="utf-8") as fh:
        return json.load(fh)


@app.get("/api/worldview/stream")
async def stream(
    q: str = Query(..., min_length=1),
    mode: str = Query("medium"),
    provider: str = Query(None),
    deeper: int = Query(0),
):
    query_run_id = f"run_{uuid.uuid4().hex}"
    parsed_mode = parse_mode(mode)
    parsed_provider = parse_provider(provider, default=settings.llm_provider)

    async def event_generator():
        queue: asyncio.Queue[WorldviewEvent | None] = asyncio.Queue()

        async def emit(event: WorldviewEvent) -> None:
            await queue.put(event)

        async def run() -> None:
            try:
                from .connectors.llm import get_llm_client

                llm = get_llm_client(settings, parsed_provider)
                query_type = await llm.classify_query_type(q)
                await emit(
                    QueryStartedEvent(
                        queryRunId=query_run_id,
                        query=q,
                        queryType=query_type,
                        mode=parsed_mode,
                        provider=parsed_provider,
                    )
                )
                final_state = await run_pipeline(
                    query=q,
                    mode=parsed_mode,
                    provider=parsed_provider,
                    query_run_id=query_run_id,
                    query_type=query_type,
                    settings=settings,
                    emit=emit,
                )
                await emit(DoneEvent(queryRunId=query_run_id, counts=counts_from_state(final_state)))
            except Exception as exc:  # noqa: BLE001 — surface any failure as a stream error, never a bare 500
                traceback.print_exc()
                await emit(StreamErrorEvent(queryRunId=query_run_id, message=str(exc), recoverable=False))
            finally:
                await queue.put(None)

        task = asyncio.create_task(run())
        try:
            while True:
                item = await queue.get()
                if item is None:
                    break
                yield {"event": item.type, "data": event_to_sse_data(item)}
        finally:
            task.cancel()

    return EventSourceResponse(event_generator())


@app.post("/api/worldview/runs")
async def create_saved_run(payload: dict) -> dict:
    """Persist a completed run's fully-rendered frontend state, verbatim, so
    it can be reopened later — see run_history.py's module docstring for why
    this endpoint deliberately doesn't validate/transform the payload shape."""
    if not payload.get("id"):
        raise HTTPException(status_code=400, detail="payload.id is required")
    return save_run(payload)


@app.get("/api/worldview/runs")
async def get_saved_runs(limit: int = Query(50, ge=1, le=200)) -> list[dict]:
    return list_runs(limit)


@app.get("/api/worldview/runs/{run_id}")
async def get_saved_run(run_id: str) -> dict:
    run = get_run(run_id)
    if run is None:
        raise HTTPException(status_code=404, detail="run not found")
    return run


@app.delete("/api/worldview/runs/{run_id}")
async def remove_saved_run(run_id: str) -> dict:
    if not delete_run(run_id):
        raise HTTPException(status_code=404, detail="run not found")
    return {"ok": True}
