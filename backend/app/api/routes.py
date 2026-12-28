import asyncio
import uuid

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import Response

from app.api.schemas import BatchEvalRequest, ResearchRequest
from app.core.auth import require_api_key
from app.runtime import state
from app.services.evaluation import evaluate_report, fetch_recent_topics, run_batch_evaluation
from app.services.guardrails import validate_input
from app.services.output import generate_pdf, get_report_diff
from app.storage.memory import session_add, session_get
from app.storage.queue import get_progress, get_result, push_job

router = APIRouter()

# Atomic, so a counter can never be left without an expiry.
_RATE_LIMIT_LUA = """
local n = redis.call('INCR', KEYS[1])
if n == 1 then redis.call('EXPIRE', KEYS[1], ARGV[1]) end
return n
"""

async def _rate_limit(request: Request) -> None:
    key = f"ratelimit:{request.client.host}"
    count = await state.redis.eval(_RATE_LIMIT_LUA, 1, key, state.config.rate_limit_window)
    if count > state.config.rate_limit_requests:
        raise HTTPException(status_code=429, detail="Rate limit exceeded. Try again later.")


@router.get("/health")
async def health():
    try:
        await state.redis.ping()
        redis_ok = True
    except Exception:
        redis_ok = False
    return {
        "status": "ok" if redis_ok else "degraded",
        "redis": "ok" if redis_ok else "error",
    }


@router.post("/research", dependencies=[Depends(require_api_key), Depends(_rate_limit)])
async def start_research(req: ResearchRequest):
    ok, reason = await validate_input(state.config, req.topic)
    if not ok:
        raise HTTPException(status_code=400, detail=reason)
    session_id = req.session_id or str(uuid.uuid4())
    await session_add(state.redis, state.config, session_id, "user", req.topic)
    job_id = await push_job(state.redis, state.config, req.topic, session_id, req.output_format)
    return {"job_id": job_id, "session_id": session_id}


@router.get("/result/{job_id}", dependencies=[Depends(require_api_key)])
async def get_job_result(job_id: str):
    result = await get_result(state.redis, state.config, job_id)
    if result is None:
        return {"status": "pending", **await get_progress(state.redis, job_id)}
    return result


@router.get("/session/{session_id}", dependencies=[Depends(require_api_key)])
async def get_session(session_id: str):
    messages = await session_get(state.redis, session_id)
    return {"session_id": session_id, "messages": messages}


@router.get("/diff/{topic:path}", dependencies=[Depends(require_api_key)])
async def report_diff(topic: str):
    diff = await get_report_diff(state.config, topic)
    return {"topic": topic, "diff": diff or "No previous report found."}


@router.get("/result/{job_id}/pdf", dependencies=[Depends(require_api_key)])
async def download_pdf(job_id: str):
    result = await get_result(state.redis, state.config, job_id)
    if not result or result.get("status") != "done":
        raise HTTPException(status_code=404, detail="Report not ready")
    pdf_bytes = await asyncio.to_thread(generate_pdf, result.get("topic", "Report"), result["report"])
    return Response(
        content=pdf_bytes,
        media_type="application/pdf",
        headers={"Content-Disposition": f"attachment; filename={job_id}.pdf"},
    )


@router.get("/stats", dependencies=[Depends(require_api_key)])
async def stats():
    info = await state.redis.info()
    keys = await state.redis.dbsize()
    queue_depth = await state.redis.xlen(state.config.stream_key)  # waiting + running
    cache_keys = len([k async for k in state.redis.scan_iter("semantic:v2:*", count=500)])
    session_keys = len([k async for k in state.redis.scan_iter("session:*", count=500)])
    return {
        "redis": {
            "total_keys": keys,
            "queue_depth": queue_depth,
            "cache_entries": cache_keys,
            "active_sessions": session_keys,
            "memory_used_mb": round(info["used_memory"] / 1024 / 1024, 2),
            "connected_clients": info["connected_clients"],
            "uptime_hours": round(info["uptime_in_seconds"] / 3600, 1),
        },
        "tensorzero_url": state.config.tensorzero_url,
        "guardrail_id": state.config.bedrock_guardrail_id,
    }


@router.get("/evaluate/{job_id}", dependencies=[Depends(require_api_key)])
async def evaluate_job(job_id: str):
    result = await get_result(state.redis, state.config, job_id)
    if not result or result.get("status") != "done":
        raise HTTPException(status_code=404, detail="Job not done yet")
    scores = await evaluate_report(state.config, job_id, result["topic"], result["report"])
    return {"job_id": job_id, "topic": result["topic"], "scores": scores}


@router.post("/run-evaluation", dependencies=[Depends(require_api_key), Depends(_rate_limit)])
async def trigger_batch_evaluation(req: BatchEvalRequest):
    topics = req.topics if req.topics else await fetch_recent_topics()
    if not topics:
        raise HTTPException(status_code=400, detail="No topics found. Submit at least one research job first.")
    state.spawn(run_batch_evaluation(state.config, state.graph, topics))
    return {"message": "Batch evaluation started in background", "topics": len(topics)}
