"""Shared, pooled TensorZero client."""
import httpx

from app.core.config import Config
from app.llm.retry import with_retry

_client: httpx.AsyncClient | None = None


def _http() -> httpx.AsyncClient:
    global _client
    if _client is None or _client.is_closed:
        _client = httpx.AsyncClient(
            timeout=httpx.Timeout(180, connect=10),
            limits=httpx.Limits(max_connections=50, max_keepalive_connections=20),
        )
    return _client


async def close_llm() -> None:
    if _client is not None:
        await _client.aclose()


def extract_text(body: dict) -> str:
    """Reasoning models can put "thought" blocks before the answer, so keep only the text blocks."""
    text = "".join(b.get("text", "") for b in body.get("content", []) if b.get("type") == "text")
    if not text.strip():
        raise ValueError("The model returned no text")
    return text


async def llm_call(config: Config, function_name: str, message: str) -> str:
    async def once() -> str:
        response = await _http().post(
            f"{config.tensorzero_url}/inference",
            json={
                "function_name": function_name,
                "input": {"messages": [{"role": "user", "content": message}]},
            },
        )
        response.raise_for_status()
        return extract_text(response.json())

    return await with_retry(once, max_retries=config.llm_max_retries, delay=config.llm_retry_delay)
