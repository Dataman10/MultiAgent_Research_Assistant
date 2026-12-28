import asyncio
import logging
import random

import httpx
from botocore.exceptions import ClientError

logger = logging.getLogger(__name__)


def _is_retryable(exc: Exception) -> bool:
    """Don't retry errors that will fail the same way again (bad request, no permission)."""
    if isinstance(exc, httpx.HTTPStatusError):
        status = exc.response.status_code
        return status in (408, 429) or status >= 500
    if isinstance(exc, ClientError):
        status = exc.response.get("ResponseMetadata", {}).get("HTTPStatusCode", 500)
        code = exc.response.get("Error", {}).get("Code", "")
        return "Throttl" in code or status == 429 or status >= 500
    return True


async def with_retry(coro_fn, max_retries: int = 3, delay: float = 1.0, backoff: float = 2.0):
    """Call coro_fn() with jittered exponential backoff. Raises the last error."""
    attempts = max(1, max_retries)
    for attempt in range(1, attempts + 1):
        try:
            return await coro_fn()
        except Exception as exc:
            if attempt == attempts or not _is_retryable(exc):
                raise
            wait = delay * backoff ** (attempt - 1) * random.uniform(0.8, 1.2)
            logger.warning(f"Attempt {attempt}/{attempts} failed: {exc}. Retrying in {wait:.1f}s")
            await asyncio.sleep(wait)
