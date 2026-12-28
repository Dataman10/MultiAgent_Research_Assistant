"""Takes jobs from the Redis stream and runs the research pipeline."""
import asyncio
import base64
import logging
from datetime import datetime, timezone

import boto3
from botocore.config import Config as BotoConfig
from redis.exceptions import ResponseError

from app.agents.graph import ResearchState
from app.progress import report_stage, set_reporter
from app.runtime import state
from app.services.evaluation import evaluate_report
from app.services.guardrails import validate_output
from app.services.output import generate_json_report, generate_pdf
from app.storage.cache import cache_get, cache_set
from app.storage.memory import ltm_diff, ltm_search, ltm_search_related, ltm_store, session_add, session_get
from app.storage.queue import ack_job, ensure_group, heartbeat, next_job, set_progress, set_result

logger = logging.getLogger(__name__)

_eval_slots = asyncio.Semaphore(2)


async def worker_loop():
    slots = asyncio.Semaphore(state.config.worker_concurrency)
    group_ready = False
    while True:
        await slots.acquire()  # only take a job when there is room to run it
        job = None
        try:
            if not group_ready:
                await ensure_group(state.redis, state.config)
                group_ready = True
            job = await next_job(state.redis, state.config)
        except ResponseError as exc:
            group_ready = "NOGROUP" not in str(exc)
            logger.exception("Could not read from the job stream")
            await asyncio.sleep(1)
        except Exception:
            logger.exception("Could not read from the job stream")
            await asyncio.sleep(1)
        if job is None:
            slots.release()
            continue
        state.spawn(_process_job(job), state.jobs).add_done_callback(lambda _: slots.release())


async def _keep_alive(msg_id: str) -> None:
    while True:
        await asyncio.sleep(state.config.job_claim_idle_ms / 3000)
        try:
            await heartbeat(state.redis, state.config, msg_id)
        except Exception:
            logger.warning("Job heartbeat failed", exc_info=True)


async def publish_metrics() -> None:
    """Reports how busy this task's job slots are. Averaged across tasks it drives autoscaling:
    CPU stays low while jobs wait on the LLM, so CPU alone never scales a backlog."""
    client = boto3.client("cloudwatch", region_name=state.config.aws_region,
                          config=BotoConfig(connect_timeout=5, read_timeout=10, retries={"max_attempts": 2}))
    while True:
        await asyncio.sleep(state.config.metrics_interval)
        busy = min(len(state.jobs) / state.config.worker_concurrency * 100, 100.0)
        try:
            await asyncio.to_thread(
                client.put_metric_data,
                Namespace=state.config.metrics_namespace,
                MetricData=[{
                    "MetricName": "WorkerUtilization",
                    "Dimensions": [{"Name": "Service", "Value": state.config.metrics_service}],
                    "Value": busy,
                    "Unit": "Percent",
                }],
            )
        except Exception:
            logger.warning("Could not publish worker metrics", exc_info=True)


async def _evaluate_in_background(job_id: str, topic: str, report: str) -> None:
    async with _eval_slots:
        await evaluate_report(state.config, job_id, topic, report)


async def _build_report(data: dict) -> str | None:
    """Returns the report, or None if the output guardrail blocked it."""
    topic, session_id = data["topic"], data["session_id"]

    # Reused reports are not stored again, so LTM_DAYS can actually expire them.
    await report_stage("recall")
    cached = await cache_get(state.redis, state.config, topic)
    if cached:
        logger.info("Cache hit")
        return cached
    ltm_hit = await ltm_search(state.config, topic)
    if ltm_hit:
        logger.info("LTM hit")
        return ltm_hit["report"]

    logger.info("Running multi-agent pipeline")
    research = ResearchState(
        topic=topic,
        session_id=session_id,
        session_history=await session_get(state.redis, session_id),
        ltm_context=await ltm_search_related(state.config, topic) or "",
        search_results=[],
        summaries=[],
        report="",
        verified=False,
        feedback="",
        error="",
        iterations=0,
    )
    report = (await state.graph.ainvoke(research))["report"]
    await report_stage("guard")
    ok, _ = await validate_output(state.config, report)
    if not ok:
        return None
    await cache_set(state.redis, state.config, topic, report)
    await ltm_store(state.config, topic, report, data["job_id"])
    return report


async def _run_job(data: dict) -> dict:
    job_id, topic = data["job_id"], data["topic"]
    report = await _build_report(data)
    if report is None:
        return {"status": "blocked", "error": "Output blocked by safety guardrail."}

    await session_add(state.redis, state.config, data["session_id"], "assistant",
                      report[:state.config.session_content_truncate])
    result: dict = {"status": "done", "topic": topic, "report": report,
                    "diff": await ltm_diff(state.config, topic)}

    output_format = data.get("output_format", "text")
    if output_format == "pdf":
        pdf = await asyncio.to_thread(generate_pdf, topic, report)
        result["pdf_base64"] = base64.b64encode(pdf).decode()
    elif output_format == "json":
        result["structured"] = generate_json_report(topic, report, job_id, datetime.now(timezone.utc))

    state.spawn(_evaluate_in_background(job_id, topic, report))
    return result


async def _process_job(job: dict):
    data, msg_id = job["data"], job["msg_id"]
    job_id = data.get("job_id", msg_id)
    # Each job runs in its own task, so this reporter is private to it.
    set_reporter(lambda progress: set_progress(state.redis, state.config, job_id, progress))
    pulse = asyncio.create_task(_keep_alive(msg_id))
    try:
        if job["deliveries"] > state.config.job_max_deliveries:
            result = {"status": "error", "error": "Job failed repeatedly."}
        else:
            try:
                logger.info(f"Starting job {job_id}")
                result = await _run_job(data)
            except Exception:
                logger.exception(f"Job {job_id} failed")
                result = {"status": "error", "error": "Internal error while generating the report."}
        # Acknowledge only after the result is saved. A cancelled or crashed job is retried.
        await set_result(state.redis, state.config, job_id, result)
        await ack_job(state.redis, state.config, msg_id)
    finally:
        pulse.cancel()
