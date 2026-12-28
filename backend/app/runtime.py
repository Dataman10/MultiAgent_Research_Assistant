"""Objects shared by the API and the worker. Filled in at startup."""
import asyncio
import logging

logger = logging.getLogger(__name__)


class Runtime:
    def __init__(self) -> None:
        self.config = None
        self.redis = None
        self.graph = None
        self.jobs: set[asyncio.Task] = set()
        self.background: set[asyncio.Task] = set()  # asyncio only keeps weak references to tasks

    def spawn(self, coro, group: set | None = None) -> asyncio.Task:
        group = self.background if group is None else group
        task = asyncio.create_task(coro)
        group.add(task)

        def done(t: asyncio.Task) -> None:
            group.discard(t)
            if not t.cancelled() and t.exception():
                logger.error("Background task failed", exc_info=t.exception())

        task.add_done_callback(done)
        return task


state = Runtime()
