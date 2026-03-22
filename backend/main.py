"""FastAPI app — Mesa pipeline backend.

Endpoints:
  POST /pipeline/start           — Start a pipeline run; returns SSE stream
  GET  /health                   — Health check

CORS is configured for the Vite dev server (localhost:5173+).

SSE event types emitted by /pipeline/start:
  {"type": "init", "run_id": "..."}          — immediately on start
  {"type": "progress", "step": "...", ...}   — sub-step progress from research queue
  {"type": "state", "data": {...}}           — after each node updates state
  {"type": "done"}                           — pipeline completed successfully
  {"type": "error", "message": "..."}       — on unexpected exceptions
"""

import asyncio
import json
import logging
import uuid
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any

from logging_config import setup_logging

_backend_dir = Path(__file__).resolve().parent
setup_logging()

from dotenv import load_dotenv
from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import StreamingResponse
from pydantic import BaseModel

from agents.agent_0_research.progress import cleanup_queue, get_queue
from agents.agent_voice.models import (
    LeadExtractRequest,
    LeadExtractResponse,
    LeadRecord,
    SetupCheckResponse,
    VoiceSessionRequest,
    VoiceSessionResponse,
    TranscriptMessage,
    TranscriptResponse,
)
from agents.agent_voice.elevenlabs_client import (
    build_agent_prompt,
    check_setup,
    create_agent,
    extract_lead_from_transcript,
    get_conversation_token,
    get_transcript,
    summarize_agent_outputs,
)
from chroma_db import delete_chroma_from_step, get_agent_metadata, get_agent_output
from graph import build_graph, build_graph_from_step
from leads_db import get_leads_for_run, init_leads_table, insert_lead
from run_store import (
    connect,
    delete_run,
    disconnect,
    get_all_runs,
    get_run,
    is_run_history_enabled,
    set_run_status,
    strip_agent_outputs_from_run,
    upsert_run,
)

load_dotenv(_backend_dir / ".env", override=True)
load_dotenv(_backend_dir.parent / ".env", override=True)

logger = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# App-level graph instance (set during startup)
# ---------------------------------------------------------------------------

graph = None  # type: ignore[assignment]


@asynccontextmanager
async def lifespan(app: FastAPI):
    global graph  # noqa: PLW0603
    logger.info("FastAPI startup | Prisma, graph, leads DB")
    await connect()
    graph = build_graph()
    init_leads_table()
    logger.info("FastAPI startup complete")
    yield
    await disconnect()


app = FastAPI(title="Mesa Pipeline API", lifespan=lifespan)


app.add_middleware(
    CORSMiddleware,
    allow_origins=[f"http://localhost:{port}" for port in range(5173, 5200)],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


# ---------------------------------------------------------------------------
# Request / response models
# ---------------------------------------------------------------------------


class PipelineStartRequest(BaseModel):
    url: str


class PipelineResumeRequest(BaseModel):
    run_id: str
    from_step: int


class RunListItem(BaseModel):
    run_id: str
    created_at: str
    url: str
    company_name: str | None
    tokens_used: int
    status: str


class RunDetail(BaseModel):
    run_id: str
    created_at: str
    url: str
    company_name: str | None
    tokens_used: int
    status: str
    output: dict[str, Any]


# ---------------------------------------------------------------------------
# SSE helpers
# ---------------------------------------------------------------------------


def sse_event(data: dict) -> str:
    """Format a dict as an SSE data event string."""
    return f"data: {json.dumps(data)}\n\n"


# ---------------------------------------------------------------------------
# Resume: hydrate LangGraph input from Neon JSON (agent_0..agent_{n-1})
# ---------------------------------------------------------------------------

_STATE_OUTPUT_KEYS: list[str] = [
    "research_output",
    "profile_output",
    "audience_output",
    "content_output",
    "sales_output",
    "ads_output",
]


def _initial_state_from_stored_output(
    run_id: str,
    company_url: str,
    output: dict[str, Any],
    from_step: int,
) -> dict[str, Any]:
    """Build MesaState dict for `build_graph_from_step(from_step)`."""
    state: dict[str, Any] = {
        "run_id": run_id,
        "company_url": company_url,
        "current_step": from_step - 1 if from_step > 0 else 0,
    }
    for i in range(from_step):
        agent_key = f"agent_{i}"
        if agent_key not in output:
            raise ValueError(f"Missing {agent_key} in stored output")
        state[_STATE_OUTPUT_KEYS[i]] = output[agent_key]
    return state


# ---------------------------------------------------------------------------
# Shared streaming helper
# ---------------------------------------------------------------------------


async def stream_graph_with_progress(
    run_id: str,
    graph_input: dict,
    config: dict,
    *,
    compiled_graph: Any = None,
):
    """Async generator that multiplexes progress queue events with graph state events.

    Yields SSE-formatted strings for:
      - progress events from asyncio.Queue
      - state events from graph chunks
      - done event when graph completes
      - error event on unexpected exception
    """
    queue = get_queue(run_id)
    results: list[dict] = []
    graph_error: Exception | None = None
    g = compiled_graph if compiled_graph is not None else graph

    async def graph_runner() -> None:
        nonlocal graph_error
        try:
            async for chunk in g.astream(
                graph_input,
                config=config,
                stream_mode="values",
            ):
                if isinstance(chunk, dict):
                    results.append(chunk)
                    safe_dbg = {k: v for k, v in chunk.items() if not k.startswith("__")}
                    logger.info(
                        "graph astream chunk | run_id=%s | state=%s",
                        run_id,
                        json.dumps(safe_dbg, ensure_ascii=False, default=str),
                    )
        except Exception as exc:  # noqa: BLE001
            graph_error = exc
            logger.exception("graph astream error | run_id=%s", run_id)

    task = asyncio.create_task(graph_runner())

    try:
        while not task.done():
            while True:
                try:
                    evt = queue.get_nowait()
                    yield sse_event({"type": "progress", **evt})
                except asyncio.QueueEmpty:
                    break

            while results:
                chunk = results.pop(0)
                safe = {k: v for k, v in chunk.items() if not k.startswith("__")}
                yield sse_event({"type": "state", "data": safe})

            await asyncio.sleep(0.05)

        if graph_error is not None:
            logger.error("pipeline stream abort | run_id=%s | error=%s", run_id, graph_error)
            try:
                await set_run_status(run_id, "failed")
            except Exception:  # noqa: BLE001
                logger.exception("set_run_status failed | run_id=%s", run_id)
            yield sse_event({"type": "error", "message": str(graph_error)})
            return

        # Drain remaining progress events
        while True:
            try:
                evt = queue.get_nowait()
                yield sse_event({"type": "progress", **evt})
            except asyncio.QueueEmpty:
                break

        # Drain remaining state results
        while results:
            chunk = results.pop(0)
            safe = {k: v for k, v in chunk.items() if not k.startswith("__")}
            yield sse_event({"type": "state", "data": safe})

        logger.info("pipeline stream done | run_id=%s", run_id)
        yield sse_event({"type": "done"})

    finally:
        cleanup_queue(run_id)


# ---------------------------------------------------------------------------
# Endpoints
# ---------------------------------------------------------------------------


@app.get("/health")
async def health():
    return {"status": "ok"}


@app.get("/runs", response_model=list[RunListItem])
async def list_runs():
    """List pipeline runs (newest first) for run history."""
    if not is_run_history_enabled():
        raise HTTPException(
            status_code=503,
            detail="Run history unavailable: set DATABASE_URL (Neon Postgres).",
        )
    runs = await get_all_runs()
    return [
        RunListItem(
            run_id=r.runId,
            created_at=r.createdAt.isoformat(),
            url=r.url,
            company_name=r.companyName,
            tokens_used=r.tokensUsed,
            status=r.status,
        )
        for r in runs
    ]


@app.get("/runs/{run_id}", response_model=RunDetail)
async def get_run_detail(run_id: str):
    """Return one run including full JSON output blob."""
    if not is_run_history_enabled():
        raise HTTPException(
            status_code=503,
            detail="Run history unavailable: set DATABASE_URL (Neon Postgres).",
        )
    run = await get_run(run_id)
    if not run:
        raise HTTPException(status_code=404, detail="Run not found")
    out = run.output if isinstance(run.output, dict) else {}
    return RunDetail(
        run_id=run.runId,
        created_at=run.createdAt.isoformat(),
        url=run.url,
        company_name=run.companyName,
        tokens_used=run.tokensUsed,
        status=run.status,
        output=out,
    )


@app.delete("/runs/{run_id}")
async def delete_run_endpoint(run_id: str):
    """Delete a pipeline run permanently."""
    if not is_run_history_enabled():
        raise HTTPException(
            status_code=503,
            detail="Run history unavailable: set DATABASE_URL (Neon Postgres).",
        )
    run = await get_run(run_id)
    if not run:
        raise HTTPException(status_code=404, detail="Run not found")
    await delete_run(run_id)
    return {"deleted": True}


@app.post("/pipeline/start")
async def pipeline_start(payload: PipelineStartRequest):
    """Start a new pipeline run and stream state + progress updates as SSE."""
    run_id = str(uuid.uuid4())
    logger.info("POST /pipeline/start | run_id=%s | url=%s", run_id, payload.url)
    await upsert_run(run_id, payload.url)

    async def event_stream():
        yield sse_event({"type": "init", "run_id": run_id})

        initial_state = {
            "run_id": run_id,
            "company_url": payload.url,
            "current_step": 0,
        }
        config = {"configurable": {"thread_id": run_id}}

        async for event in stream_graph_with_progress(run_id, initial_state, config):
            yield event

    return StreamingResponse(event_stream(), media_type="text/event-stream")


@app.post("/pipeline/resume")
async def pipeline_resume(payload: PipelineResumeRequest):
    """Resume a failed run from `from_step` (0–5). Strips downstream Neon + Chroma, then streams."""
    if not is_run_history_enabled():
        raise HTTPException(
            status_code=503,
            detail="Resume requires run history: set DATABASE_URL (Neon Postgres).",
        )
    if payload.from_step < 0 or payload.from_step > 5:
        raise HTTPException(status_code=400, detail="from_step must be 0–5")

    run = await get_run(payload.run_id)
    if not run:
        raise HTTPException(status_code=404, detail="Run not found")
    if run.status not in ("failed", "running"):
        raise HTTPException(
            status_code=400,
            detail=f"Can only resume failed or stalled runs (current status: {run.status})",
        )

    raw_out: dict[str, Any] = dict(run.output) if isinstance(run.output, dict) else {}
    if payload.from_step > 0:
        for i in range(payload.from_step):
            if f"agent_{i}" not in raw_out:
                raise HTTPException(
                    status_code=400,
                    detail=f"Missing agent_{i} in stored output — cannot resume from step {payload.from_step}",
                )

    try:
        out_clean = await strip_agent_outputs_from_run(payload.run_id, payload.from_step)
        initial_state = _initial_state_from_stored_output(
            payload.run_id,
            run.url,
            out_clean,
            payload.from_step,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    delete_chroma_from_step(payload.run_id, payload.from_step)
    await set_run_status(payload.run_id, "running")

    resume_graph = build_graph_from_step(payload.from_step)
    config = {"configurable": {"thread_id": f"{payload.run_id}_resume_{payload.from_step}"}}

    async def event_stream():
        yield sse_event({"type": "init", "run_id": payload.run_id})
        async for ev in stream_graph_with_progress(
            payload.run_id,
            initial_state,
            config,
            compiled_graph=resume_graph,
        ):
            yield ev

    logger.info(
        "POST /pipeline/resume | run_id=%s | from_step=%s",
        payload.run_id,
        payload.from_step,
    )
    return StreamingResponse(event_stream(), media_type="text/event-stream")


# ---------------------------------------------------------------------------
# Ad image generation (user-triggered, capped at 3 per run)
# ---------------------------------------------------------------------------

_image_counts: dict[str, int] = {}
IMAGE_CAP = 3


class ImageGenRequest(BaseModel):
    prompt: str


@app.post("/ads/{run_id}/generate-image")
async def generate_ad_image_endpoint(run_id: str, body: ImageGenRequest):
    """Generate a single DALL-E 3 image from a user-edited prompt.

    Capped at IMAGE_CAP (3) generations per run_id to control costs.
    """
    count = _image_counts.get(run_id, 0)
    if count >= IMAGE_CAP:
        logger.warning(
            "POST /ads/.../generate-image cap reached | run_id=%s | cap=%s",
            run_id,
            IMAGE_CAP,
        )
        return {"error": f"Image generation limit ({IMAGE_CAP}) reached for this run.", "image_url": None}

    from agents.agent_5_ads.node import generate_ad_image

    logger.info(
        "POST /ads/generate-image | run_id=%s | prompt_chars=%s | prompt=%s",
        run_id,
        len(body.prompt),
        body.prompt,
    )
    image_url = await generate_ad_image(body.prompt)
    if image_url:
        _image_counts[run_id] = count + 1

    remaining = IMAGE_CAP - _image_counts.get(run_id, 0)
    logger.info(
        "POST /ads/generate-image result | run_id=%s | image_url=%s | remaining=%s",
        run_id,
        image_url,
        remaining,
    )
    return {"image_url": image_url, "remaining": remaining}


# ---------------------------------------------------------------------------
# Voice agent endpoints (ElevenLabs Conversational AI — browser WebSocket)
# ---------------------------------------------------------------------------


@app.get("/voice/setup-check", response_model=SetupCheckResponse)
async def voice_setup_check():
    r = check_setup()
    logger.info("GET /voice/setup-check | configured=%s | missing=%s", r.configured, r.missing)
    return r


@app.post("/voice/session", response_model=VoiceSessionResponse)
async def voice_session(req: VoiceSessionRequest):
    logger.info(
        "POST /voice/session | run_id=%s | first_message_chars=%s | script_chars=%s",
        req.run_id,
        len(req.first_message or ""),
        len(req.script_text or ""),
    )
    setup = check_setup()
    if not setup.configured:
        raise HTTPException(
            status_code=503,
            detail={"detail": "ElevenLabs not configured", "missing": setup.missing},
        )

    # Pull all upstream agent outputs from ChromaDB
    import json as _json

    agent_keys = [
        ("research_decision", "Research Dossier"),
        ("profile", "Brand Profile"),
        ("audience", "Audience Segments"),
        ("content", "Content Strategy"),
        ("sales", "Sales Playbook"),
    ]
    agent_outputs: dict[str, str] = {}
    company_name = "our company"

    for db_key, label in agent_keys:
        raw = get_agent_output(req.run_id, db_key)
        if raw:
            agent_outputs[label] = raw
            if db_key == "research_decision":
                # Prefer metadata (always structured) over parsing compacted prose
                meta = get_agent_metadata(req.run_id, db_key)
                if meta and meta.get("company_name"):
                    company_name = meta["company_name"]
                else:
                    try:
                        research_data = _json.loads(raw)
                        company_name = research_data.get("company_name") or research_data.get("name") or "our company"
                    except (ValueError, TypeError):
                        pass

    # Summarize all agent knowledge into a concise brief via gpt-4o-mini
    if agent_outputs:
        knowledge_brief = await summarize_agent_outputs(agent_outputs)
    else:
        knowledge_brief = ""

    agent_prompt = build_agent_prompt(req.script_text, knowledge_brief, company_name)

    try:
        agent_id = await create_agent(agent_prompt, req.first_message)
        token = await get_conversation_token(agent_id)
    except Exception as exc:  # noqa: BLE001
        import httpx as _httpx
        if isinstance(exc, _httpx.HTTPStatusError):
            raise HTTPException(
                status_code=502,
                detail=f"ElevenLabs API error: {exc.response.status_code} {exc.response.text}",
            ) from exc
        raise

    logger.info(
        "POST /voice/session OK | run_id=%s | agent_id=%s | knowledge_brief_chars=%s",
        req.run_id,
        agent_id,
        len(knowledge_brief or ""),
    )
    return VoiceSessionResponse(
        agent_id=agent_id,
        token=token,
    )


@app.get("/voice/transcript/{conversation_id}", response_model=TranscriptResponse)
async def voice_transcript(conversation_id: str):
    raw = await get_transcript(conversation_id)
    logger.info(
        "GET /voice/transcript | conversation_id=%s | raw_keys=%s | raw=%s",
        conversation_id,
        list(raw.keys()) if isinstance(raw, dict) else type(raw).__name__,
        json.dumps(raw, ensure_ascii=False, default=str) if isinstance(raw, dict) else raw,
    )

    raw_messages = raw.get("messages") or []
    messages = []
    for msg in raw_messages:
        role = msg.get("role", "")
        content = msg.get("message") or msg.get("content") or ""
        if role in ("agent", "user") and content:
            messages.append(TranscriptMessage(role=role, content=content))

    status: str
    if messages:
        status = "completed"
    elif raw.get("status") == "unknown":
        status = "unknown"
    else:
        status = "in_progress"

    return TranscriptResponse(
        conversation_id=conversation_id,
        status=status,  # type: ignore[arg-type]
        messages=messages,
    )


@app.post("/voice/leads/extract", response_model=LeadExtractResponse)
async def voice_leads_extract(req: LeadExtractRequest):
    """Extract lead data from a completed conversation and store it."""
    logger.info(
        "POST /voice/leads/extract | run_id=%s | conversation_id=%s",
        req.run_id,
        req.conversation_id,
    )
    raw = await get_transcript(req.conversation_id)
    raw_messages = raw.get("messages") or []

    if not raw_messages:
        logger.warning(
            "POST /voice/leads/extract no transcript | run_id=%s | conversation_id=%s",
            req.run_id,
            req.conversation_id,
        )
        return LeadExtractResponse(success=False, lead=None, message="No transcript available yet")

    # Get company name from research output
    import json as _json
    company_name = "our company"
    meta = get_agent_metadata(req.run_id, "research_decision")
    if meta and meta.get("company_name"):
        company_name = meta["company_name"]
    else:
        research_raw = get_agent_output(req.run_id, "research_decision")
        if research_raw:
            try:
                research_data = _json.loads(research_raw)
                company_name = research_data.get("company_name") or research_data.get("name") or "our company"
            except (ValueError, TypeError):
                pass

    lead_data = await extract_lead_from_transcript(raw_messages, company_name)

    transcript_text = "\n".join(
        f"{m.get('role', 'unknown')}: {m.get('message') or m.get('content', '')}"
        for m in raw_messages
    )

    row_id = insert_lead(
        run_id=req.run_id,
        company_name=company_name,
        conversation_id=req.conversation_id,
        caller_name=lead_data.get("caller_name"),
        email=lead_data.get("email"),
        phone=lead_data.get("phone"),
        callback_time=lead_data.get("callback_time"),
        raw_transcript=transcript_text,
        interested=lead_data.get("interested"),
    )

    lead = LeadRecord(
        id=row_id,
        run_id=req.run_id,
        company_name=company_name,
        caller_name=lead_data.get("caller_name"),
        email=lead_data.get("email"),
        phone=lead_data.get("phone"),
        callback_time=lead_data.get("callback_time"),
        conversation_id=req.conversation_id,
        interested=lead_data.get("interested"),
    )

    logger.info(
        "POST /voice/leads/extract OK | lead=%s",
        json.dumps(lead.model_dump(), ensure_ascii=False, default=str),
    )
    return LeadExtractResponse(success=True, lead=lead, message="Lead extracted successfully")


@app.get("/voice/leads/{run_id}")
async def voice_leads_list(run_id: str):
    """Return all leads captured for a given pipeline run."""
    rows = get_leads_for_run(run_id)
    logger.info("GET /voice/leads | run_id=%s | count=%s", run_id, len(rows))
    return rows
