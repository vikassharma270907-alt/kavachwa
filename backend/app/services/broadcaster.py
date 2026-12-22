"""In-memory async SSE broadcaster safe for both async and threadpool callers."""

import asyncio
import json
from typing import Any


class EventBroadcaster:
    """Fan-out pub/sub hub for Server-Sent Events."""

    def __init__(self) -> None:
        self._subscribers: list[tuple[asyncio.AbstractEventLoop, asyncio.Queue[str]]] = []

    def subscribe(self) -> asyncio.Queue[str]:
        """Register a subscriber queue on the active event loop."""
        loop = asyncio.get_running_loop()
        queue: asyncio.Queue[str] = asyncio.Queue(maxsize=100)
        self._subscribers.append((loop, queue))
        return queue

    def unsubscribe(self, queue: asyncio.Queue[str]) -> None:
        """Remove a subscriber queue."""
        self._subscribers = [
            (loop, q) for loop, q in self._subscribers if q is not queue
        ]

    @staticmethod
    def _safe_put(queue: asyncio.Queue[str], message: str) -> None:
        try:
            queue.put_nowait(message)
        except asyncio.QueueFull:
            # Drop oldest item to keep live dashboard responsive
            try:
                queue.get_nowait()
                queue.put_nowait(message)
            except (asyncio.QueueEmpty, asyncio.QueueFull):
                pass

    def publish(self, event_dict: dict[str, Any]) -> None:
        """Broadcast a JSON-serializable event dictionary to all connected clients."""
        payload = json.dumps(event_dict, default=str)
        dead: list[asyncio.Queue[str]] = []
        for loop, queue in list(self._subscribers):
            if loop.is_closed():
                dead.append(queue)
                continue
            try:
                loop.call_soon_threadsafe(self._safe_put, queue, payload)
            except RuntimeError:
                dead.append(queue)
        if dead:
            self._subscribers = [
                (loop, q) for loop, q in self._subscribers if q not in dead
            ]


broadcaster = EventBroadcaster()
