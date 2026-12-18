"""GET /api/events — SSE stream of scan progress and finding updates.

Fan-out pattern: each connection gets its own `asyncio.Queue` (via
`ScanStore.subscribe`), fed by `ScanStore._publish` from the scan loop/run_scan.
Events: `scan_started`, `scan_finished`, `finding_update`.
"""

from __future__ import annotations

from collections.abc import AsyncGenerator
from typing import Any

from sse_starlette.sse import EventSourceResponse

from eksplain.runner import ScanStore


async def _event_generator(store: ScanStore) -> AsyncGenerator[dict[str, Any], None]:
    queue = store.subscribe()
    try:
        while True:
            message = await queue.get()
            yield {"event": message["event"], "data": message["data"]}
    finally:
        store.unsubscribe(queue)


def events_response(store: ScanStore) -> EventSourceResponse:
    return EventSourceResponse(_event_generator(store))
