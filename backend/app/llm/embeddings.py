"""One shared model for cache and memory, run off the event loop."""
import asyncio
from concurrent.futures import ThreadPoolExecutor
from functools import lru_cache

from sentence_transformers import SentenceTransformer

_model = SentenceTransformer("all-MiniLM-L6-v2")
# A single thread avoids concurrent use of the tokenizer and CPU oversubscription.
_executor = ThreadPoolExecutor(max_workers=1, thread_name_prefix="embed")


@lru_cache(maxsize=2048)
def _encode(text: str) -> tuple[float, ...]:
    return tuple(_model.encode(text, normalize_embeddings=True).tolist())


async def embed(text: str) -> list[float]:
    loop = asyncio.get_running_loop()
    return list(await loop.run_in_executor(_executor, _encode, text))
