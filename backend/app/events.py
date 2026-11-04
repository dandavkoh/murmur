"""In-process event broadcaster for SSE (docs/architecture.md §7).

ponytail: single process only (like the whole app, §2.2); a second process needs Redis/pg NOTIFY.
"""

import asyncio
import contextlib
from collections import defaultdict
from collections.abc import Iterator
from typing import Any

QUEUE_SIZE = 100  # a slow subscriber drops its oldest events instead of blocking the worker


class Broadcaster:
    def __init__(self) -> None:
        self._subs: dict[str, set[asyncio.Queue[dict[str, Any]]]] = defaultdict(set)

    @contextlib.contextmanager
    def subscribe(self, meeting_id: str) -> Iterator[asyncio.Queue[dict[str, Any]]]:
        queue: asyncio.Queue[dict[str, Any]] = asyncio.Queue(QUEUE_SIZE)
        self._subs[meeting_id].add(queue)
        try:
            yield queue
        finally:
            self._subs[meeting_id].discard(queue)
            if not self._subs[meeting_id]:
                del self._subs[meeting_id]

    def publish(self, meeting_id: str, event: str, data: dict[str, Any]) -> None:
        for queue in tuple(self._subs.get(meeting_id, ())):
            if queue.full():
                queue.get_nowait()
            queue.put_nowait({"event": event, "data": data})


broadcaster = Broadcaster()
