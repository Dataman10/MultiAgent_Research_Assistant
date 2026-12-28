import difflib
import json

import redis.asyncio as aioredis

from app.core.config import Config
from app.llm.embeddings import embed
from app.core.pool import get_pool


async def session_add(redis: aioredis.Redis, config: Config, session_id: str, role: str, content: str) -> None:
    key = f"session:{session_id}"
    async with redis.pipeline(transaction=True) as pipe:
        pipe.rpush(key, json.dumps({"role": role, "content": content}))
        pipe.ltrim(key, -config.session_max_messages, -1)
        pipe.expire(key, config.session_ttl)
        await pipe.execute()


async def session_get(redis: aioredis.Redis, session_id: str) -> list[dict]:
    messages = await redis.lrange(f"session:{session_id}", 0, -1)
    return [json.loads(m) for m in messages]


async def db_migrate(config: Config) -> None:
    async with get_pool().acquire() as conn:
        async with conn.transaction():
            # Stops several instances from migrating at the same time.
            await conn.execute("SELECT pg_advisory_xact_lock(724001)")
            await conn.execute("CREATE EXTENSION IF NOT EXISTS vector")
            await conn.execute("""
                CREATE TABLE IF NOT EXISTS reports (
                    id         TEXT PRIMARY KEY,
                    topic      TEXT NOT NULL,
                    report     TEXT NOT NULL,
                    embedding  vector(384),
                    created_at TIMESTAMP NOT NULL DEFAULT NOW()
                )
            """)
            # HNSW (pgvector 0.5+) works well even when built on an empty table.
            await conn.execute("DROP INDEX IF EXISTS reports_embedding_idx")
            await conn.execute(
                "CREATE INDEX IF NOT EXISTS reports_embedding_hnsw_idx "
                "ON reports USING hnsw (embedding vector_cosine_ops)"
            )
            # Hashed, because long topics can exceed the btree entry size limit.
            await conn.execute("DROP INDEX IF EXISTS reports_topic_idx")
            await conn.execute(
                "CREATE INDEX IF NOT EXISTS reports_topic_hash_idx ON reports (md5(topic), created_at DESC)"
            )
            await conn.execute("CREATE INDEX IF NOT EXISTS reports_created_idx ON reports (created_at DESC)")


async def ltm_store(config: Config, topic: str, report: str, report_id: str) -> None:
    embedding = await embed(topic)
    async with get_pool().acquire() as conn:
        await conn.execute(
            "INSERT INTO reports (id, topic, report, embedding) "
            "VALUES ($1, $2, $3, $4::vector) ON CONFLICT (id) DO NOTHING",
            report_id, topic, report, str(embedding),
        )


async def ltm_search(config: Config, topic: str) -> dict | None:
    embedding = await embed(topic)
    async with get_pool().acquire() as conn:
        row = await conn.fetchrow(
            """
            SELECT id, topic, report, created_at,
                   1 - (embedding <=> $1::vector) AS similarity
            FROM reports
            WHERE created_at > NOW() - make_interval(days => $2)
            ORDER BY embedding <=> $1::vector
            LIMIT 1
            """,
            str(embedding), config.ltm_days,
        )
    return dict(row) if row and row["similarity"] > config.ltm_threshold else None


async def ltm_search_related(config: Config, topic: str) -> str | None:
    """Closest earlier report (including expired exact matches) as writer reference."""
    embedding = await embed(topic)
    async with get_pool().acquire() as conn:
        row = await conn.fetchrow(
            """
            SELECT report, 1 - (embedding <=> $1::vector) AS similarity
            FROM reports
            ORDER BY embedding <=> $1::vector
            LIMIT 1
            """,
            str(embedding),
        )
    return row["report"] if row and row["similarity"] >= 0.5 else None


def diff_reports(rows, limit: int) -> str | None:
    """rows are newest first. Returns None when there is nothing to compare."""
    if len(rows) < 2:
        return None
    lines = list(difflib.unified_diff(
        rows[1]["report"].splitlines(),
        rows[0]["report"].splitlines(),
        fromfile=f"previous ({rows[1]['created_at'].date()})",
        tofile=f"latest ({rows[0]['created_at'].date()})",
        lineterm="",
    ))
    return "\n".join(lines[:limit * 10]) or "No significant changes detected."


async def ltm_diff(config: Config, topic: str) -> str | None:
    async with get_pool().acquire() as conn:
        rows = await conn.fetch(
            "SELECT report, created_at FROM reports WHERE md5(topic) = md5($1) AND topic = $1 ORDER BY created_at DESC LIMIT 2",
            topic,
        )
    return diff_reports(rows, config.ltm_diff_limit)
