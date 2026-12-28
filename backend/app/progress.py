"""Lets pipeline steps report where a job is, without passing a callback through every layer."""
import logging
from contextvars import ContextVar
from typing import Awaitable, Callable

logger = logging.getLogger(__name__)

Reporter = Callable[[dict], Awaitable[None]]
_reporter: ContextVar[Reporter | None] = ContextVar("progress_reporter", default=None)


def set_reporter(reporter: Reporter | None) -> None:
    _reporter.set(reporter)


async def report_stage(stage: str, **extra) -> None:
    reporter = _reporter.get()
    if reporter is None:
        return
    try:
        await reporter({"stage": stage, **extra})
    except Exception:  # progress is cosmetic and must never fail a job
        logger.warning("Could not save job progress", exc_info=True)
