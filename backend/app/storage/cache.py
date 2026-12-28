import hashlib
import json

import numpy as np
import redis.asyncio as aioredis

from app.core.config import Config
from app.llm.embeddings import embed

_CACHE_PREFIX = "semantic:v2:"
_EMB_PREFIX = "emb:v2:"
_BATCH = 200


def _digest(query: str) -> str:
    return hashlib.sha256(query.strip().lower().encode()).hexdigest()


async def cache_get(redis: aioredis.Redis, config: Config, query: str) -> str | None:
    exact = await redis.get(_CACHE_PREFIX + _digest(query))
    if exact is not None:
        return exact

    query_emb = np.asarray(await embed(query))
    best_score, best_key = config.cache_similarity_threshold, None

    async def score(keys: list[str]) -> None:
        nonlocal best_score, best_key
        pairs = [(k, v) for k, v in zip(keys, await redis.mget(keys)) if v is not None]
        if not pairs:
            return
        # Vectors are normalized, so the dot product is the cosine similarity.
        scores = np.asarray([json.loads(v) for _, v in pairs]) @ query_emb
        i = int(scores.argmax())
        if scores[i] >= best_score:
            best_score, best_key = float(scores[i]), pairs[i][0]

    batch: list[str] = []
    async for key in redis.scan_iter(f"{_EMB_PREFIX}*", count=_BATCH):
        batch.append(key)
        if len(batch) >= _BATCH:
            await score(batch)
            batch = []
    if batch:
        await score(batch)

    if best_key is None:
        return None
    return await redis.get(_CACHE_PREFIX + best_key.removeprefix(_EMB_PREFIX))


async def cache_set(redis: aioredis.Redis, config: Config, query: str, result: str) -> None:
    suffix = _digest(query)
    embedding = json.dumps(await embed(query))
    async with redis.pipeline(transaction=True) as pipe:
        pipe.setex(_CACHE_PREFIX + suffix, config.cache_ttl, result)
        pipe.setex(_EMB_PREFIX + suffix, config.cache_ttl, embedding)
        await pipe.execute()
