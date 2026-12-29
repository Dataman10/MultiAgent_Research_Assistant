"""Application entry point: startup, shutdown, middleware and static frontend."""
import asyncio
import logging
import os
from contextlib import asynccontextmanager
from pathlib import Path

logging.basicConfig(
    level=logging.INFO,
    format='{"time":"%(asctime)s","level":"%(levelname)s","logger":"%(name)s","message":"%(message)s"}',
)
logger = logging.getLogger(__name__)

import redis.asyncio as aioredis
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.middleware.gzip import GZipMiddleware
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from app.agents.graph import build_graph
from app.api.routes import router
from app.core.config import Config
from app.core.pool import close_pool, init_pool
from app.llm.client import close_llm
from app.runtime import state
from app.storage.memory import db_migrate
from app.worker import publish_metrics, worker_loop


def _frontend_dir() -> Path:
    """/app/frontend in the container, <repo>/frontend when run from source."""
    if os.environ.get("FRONTEND_DIR"):
        return Path(os.environ["FRONTEND_DIR"])
    here = Path(__file__).resolve()
    inside_image = here.parents[1] / "frontend"
    return inside_image if inside_image.is_dir() else here.parents[2] / "frontend"


FRONTEND = _frontend_dir()


@asynccontextmanager
async def lifespan(app: FastAPI):
    config = state.config = Config()
    state.redis = aioredis.from_url(
    config.redis_url,
    decode_responses=True,
    health_check_interval=30,
    socket_timeout=15,
)
    await init_pool(config)
    await db_migrate(config)
    state.graph = build_graph(config)
    app.state.config = config
    if not config.api_key:
        logger.warning("API_KEY is not set: authentication is disabled")
    worker = asyncio.create_task(worker_loop()) if config.app_role != "api" else None
    metrics = (asyncio.create_task(publish_metrics())
               if worker and config.metrics_namespace else None)
    yield
    if metrics:
        metrics.cancel()
    if worker:
        worker.cancel()
        await asyncio.gather(worker, return_exceptions=True)
    if state.jobs:
        await asyncio.wait(state.jobs, timeout=25)  # let running jobs finish
    leftover = [*state.jobs, *state.background]
    for task in leftover:
        task.cancel()
    await asyncio.gather(*leftover, return_exceptions=True)
    await close_llm()
    await state.redis.aclose()
    await close_pool()


app = FastAPI(title="Research Agent API", lifespan=lifespan)
app.add_middleware(GZipMiddleware, minimum_size=1000)
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["GET", "POST"],
    allow_headers=["*"],
)
app.include_router(router)
app.mount("/static", StaticFiles(directory=FRONTEND), name="static")


@app.get("/")
async def index():
    return FileResponse(FRONTEND / "index.html")
