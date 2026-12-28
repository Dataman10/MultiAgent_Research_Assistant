import json
import uuid

import redis.asyncio as aioredis
from redis.exceptions import ResponseError

from app.core.config import Config


async def push_job(redis: aioredis.Redis, config: Config, topic: str, session_id: str, output_format: str) -> str:
    job_id = str(uuid.uuid4())
    await redis.xadd(config.stream_key, {
        "job_id": job_id,
        "topic": topic,
        "session_id": session_id,
        "output_format": output_format,
    })
    return job_id


async def get_result(redis: aioredis.Redis, config: Config, job_id: str) -> dict | None:
    data = await redis.get(f"result:{job_id}")
    return json.loads(data) if data else None


async def set_result(redis: aioredis.Redis, config: Config, job_id: str, result: dict) -> None:
    await redis.setex(f"result:{job_id}", config.result_ttl, json.dumps(result))


async def get_progress(redis: aioredis.Redis, job_id: str) -> dict:
    data = await redis.get(f"progress:{job_id}")
    return json.loads(data) if data else {}


async def set_progress(redis: aioredis.Redis, config: Config, job_id: str, progress: dict) -> None:
    await redis.setex(f"progress:{job_id}", config.result_ttl, json.dumps(progress))


async def ensure_group(redis: aioredis.Redis, config: Config) -> None:
    try:
        await redis.xgroup_create(config.stream_key, config.consumer_group, id="0", mkstream=True)
    except ResponseError as exc:
        if "BUSYGROUP" not in str(exc):
            raise


async def _claim_stale(redis: aioredis.Redis, config: Config) -> dict | None:
    """Take over a job whose worker died before acknowledging it (Redis 6.2+)."""
    reply = await redis.xautoclaim(
        config.stream_key, config.consumer_group, config.consumer_name,
        min_idle_time=config.job_claim_idle_ms, start_id="0-0", count=1,
    )
    for msg_id, data in reply[1]:
        if not data:
            continue
        pending = await redis.xpending_range(
            config.stream_key, config.consumer_group, min=msg_id, max=msg_id, count=1
        )
        deliveries = pending[0]["times_delivered"] if pending else 1
        return {"msg_id": msg_id, "data": data, "deliveries": deliveries}
    return None


async def next_job(redis: aioredis.Redis, config: Config) -> dict | None:
    job = await _claim_stale(redis, config)
    if job:
        return job
    messages = await redis.xreadgroup(
        config.consumer_group, config.consumer_name,
        {config.stream_key: ">"}, count=1, block=5000,
    )
    for _, entries in messages or []:
        for msg_id, data in entries:
            return {"msg_id": msg_id, "data": data, "deliveries": 1}
    return None


async def heartbeat(redis: aioredis.Redis, config: Config, msg_id: str) -> None:
    """Resets the idle time so a long-running job isn't claimed by another worker."""
    await redis.xclaim(
        config.stream_key, config.consumer_group, config.consumer_name,
        min_idle_time=0, message_ids=[msg_id], justid=True,
    )


async def ack_job(redis: aioredis.Redis, config: Config, msg_id: str) -> None:
    async with redis.pipeline(transaction=True) as pipe:
        pipe.xack(config.stream_key, config.consumer_group, msg_id)
        pipe.xdel(config.stream_key, msg_id)  # keeps the stream from growing forever
        await pipe.execute()
