import asyncio
from functools import lru_cache

import boto3
from botocore.config import Config as BotoConfig

from app.core.config import Config
from app.llm.retry import with_retry

_CHUNK = 20_000  # keeps long reports within per-request size limits


@lru_cache(maxsize=1)
def _client(region: str):
    return boto3.client(
        "bedrock-runtime",
        region_name=region,
        # Retries are handled by with_retry, so don't multiply them here.
        config=BotoConfig(retries={"total_max_attempts": 1}, max_pool_connections=25,
                          connect_timeout=5, read_timeout=30),
    )


def _apply_guardrail_sync(config: Config, text: str, source: str) -> dict:
    return _client(config.aws_region).apply_guardrail(
        guardrailIdentifier=config.bedrock_guardrail_id,
        guardrailVersion=config.bedrock_guardrail_version,
        source=source,
        content=[{"text": {"text": text}}],
    )


async def _check(config: Config, text: str, source: str) -> bool:
    for start in range(0, len(text), _CHUNK):
        chunk = text[start:start + _CHUNK]
        response = await with_retry(
            lambda: asyncio.to_thread(_apply_guardrail_sync, config, chunk, source),
            max_retries=config.llm_max_retries,
            delay=config.llm_retry_delay,
        )
        if response.get("action") == "GUARDRAIL_INTERVENED":
            return False
    return True


async def validate_input(config: Config, text: str) -> tuple[bool, str]:
    ok = await _check(config, text, "INPUT")
    return ok, "" if ok else "Input blocked by safety guardrail."


async def validate_output(config: Config, text: str) -> tuple[bool, str]:
    ok = await _check(config, text, "OUTPUT")
    return ok, "" if ok else "Output blocked by safety guardrail."
