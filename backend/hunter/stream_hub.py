"""Shared BingX WebSocket fan-out for identical public subscriptions."""
from __future__ import annotations

import asyncio
import logging
from dataclasses import dataclass, field

from .bingx_stream import BingXMarketStream

logger = logging.getLogger(__name__)
_STREAM_CLOSED = None


@dataclass
class _StreamGroup:
    market_type: str
    channels: tuple[str, ...]
    subscribers: set[asyncio.Queue] = field(default_factory=set)
    task: asyncio.Task | None = None


class BingXStreamHub:
    """Share one upstream connection between clients with identical subscriptions.

    Each downstream client gets a bounded queue. If a slow client falls behind,
    the oldest queued update is discarded to prevent unbounded memory growth.
    A None queue item signals that the upstream stream ended unexpectedly.
    """

    def __init__(self, queue_size: int = 256) -> None:
        self.queue_size = max(1, int(queue_size))
        self._groups: dict[tuple[str, tuple[str, ...]], _StreamGroup] = {}
        self._lock = asyncio.Lock()

    async def subscribe(self, market_type: str, channels: list[str] | tuple[str, ...]):
        normalised = tuple(sorted(set(channels)))
        if market_type not in ("spot", "swap") or not normalised:
            raise ValueError("invalid BingX subscription")
        key = (market_type, normalised)
        queue: asyncio.Queue = asyncio.Queue(maxsize=self.queue_size)
        async with self._lock:
            group = self._groups.get(key)
            if group is None:
                group = _StreamGroup(market_type, normalised)
                self._groups[key] = group
                group.task = asyncio.create_task(self._pump(key, group))
            group.subscribers.add(queue)
        return key, queue

    async def unsubscribe(self, subscription, queue: asyncio.Queue) -> None:
        async with self._lock:
            group = self._groups.get(subscription)
            if group is None:
                return
            group.subscribers.discard(queue)
            if group.subscribers:
                return
            self._groups.pop(subscription, None)
            if group.task and not group.task.done():
                group.task.cancel()

    async def _pump(self, key, group: _StreamGroup) -> None:
        try:
            stream = BingXMarketStream(group.market_type, group.channels)
            async for event in stream.messages():
                for queue in tuple(group.subscribers):
                    if queue.full():
                        try:
                            queue.get_nowait()
                        except asyncio.QueueEmpty:
                            pass
                    try:
                        queue.put_nowait(event)
                    except asyncio.QueueFull:
                        pass
        except asyncio.CancelledError:
            raise
        except Exception as exc:
            logger.warning("Shared BingX stream failed: %s", type(exc).__name__)
        finally:
            # Notify clients so they can close/reconnect instead of waiting forever.
            for queue in tuple(group.subscribers):
                if queue.full():
                    try:
                        queue.get_nowait()
                    except asyncio.QueueEmpty:
                        pass
                try:
                    queue.put_nowait(_STREAM_CLOSED)
                except asyncio.QueueFull:
                    pass
            # Do not remove a replacement group created after this task was cancelled.
            async with self._lock:
                if self._groups.get(key) is group:
                    self._groups.pop(key, None)

    @property
    def active_groups(self) -> int:
        return len(self._groups)

    @property
    def active_subscribers(self) -> int:
        return sum(len(group.subscribers) for group in self._groups.values())
