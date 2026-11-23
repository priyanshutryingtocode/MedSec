"""Small process-local pub/sub broker for dashboard server-sent events."""

from __future__ import annotations

import asyncio
from collections.abc import AsyncIterator


class EventBroker:
    """Fan out appointment updates to all connected dashboard clients."""

    def __init__(self) -> None:
        self._subscribers: set[asyncio.Queue[dict]] = set()

    async def publish(self, event_type: str, data: dict) -> None:
        """Send one named event to every active subscriber."""
        event = {"type": event_type, "data": data}
        for queue in tuple(self._subscribers):
            await queue.put(event)

    async def subscribe(self) -> AsyncIterator[dict | None]:
        """Yield events, with periodic ``None`` values for SSE heartbeats."""
        queue: asyncio.Queue[dict] = asyncio.Queue()
        self._subscribers.add(queue)
        try:
            while True:
                try:
                    yield await asyncio.wait_for(queue.get(), timeout=15)
                except TimeoutError:
                    yield None
        finally:
            self._subscribers.discard(queue)
