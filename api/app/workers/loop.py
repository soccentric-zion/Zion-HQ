import asyncio
import logging
from collections.abc import Awaitable, Callable

logger = logging.getLogger("workers")


async def run_every(interval_s: float, step: Callable[[], Awaitable[object]]) -> None:
    """Run `step` until cancelled, again at once while it reports more work."""
    while True:
        try:
            if await step() is True:
                continue
        except Exception:
            logger.exception("%s failed", step.__qualname__)
        await asyncio.sleep(interval_s)
