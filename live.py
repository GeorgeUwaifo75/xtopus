"""Live updates: push new notifications to the user's open pages straight away.

Each open page keeps one Server-Sent Events connection (GET /api/live/stream).
create_notification() calls publish(), which hands the event to every
connection of that user. In-memory, so it needs the app to run as a single
process (one worker), which Xtopus already requires for its data cache.
"""
import asyncio
import json
import logging
import threading
from typing import Dict, Set, Tuple

logger = logging.getLogger(__name__)

_subscribers: Dict[str, Set[Tuple[asyncio.AbstractEventLoop, asyncio.Queue]]] = {}
_lock = threading.Lock()


def subscribe(user_id: str) -> Tuple[asyncio.AbstractEventLoop, asyncio.Queue]:
    entry = (asyncio.get_running_loop(), asyncio.Queue(maxsize=100))
    with _lock:
        _subscribers.setdefault(user_id, set()).add(entry)
    return entry


def unsubscribe(user_id: str, entry) -> None:
    with _lock:
        subs = _subscribers.get(user_id)
        if subs:
            subs.discard(entry)
            if not subs:
                _subscribers.pop(user_id, None)


def _put(queue: asyncio.Queue, event: dict) -> None:
    try:
        queue.put_nowait(event)
    except asyncio.QueueFull:
        pass  # a stalled page: it reloads its data when it reconnects


def publish(user_id: str, event: dict) -> int:
    """Send an event to the user's open pages. Safe to call from any thread."""
    with _lock:
        subs = list(_subscribers.get(user_id, ()))
    for loop, queue in subs:
        try:
            loop.call_soon_threadsafe(_put, queue, event)
        except RuntimeError:
            pass  # loop closed (server shutting down)
    return len(subs)


def connections() -> int:
    with _lock:
        return sum(len(v) for v in _subscribers.values())


async def stream(request, user_id: str):
    """The body of /api/live/stream: events as they happen, a ping every 25 s."""
    entry = subscribe(user_id)
    try:
        yield "retry: 5000\n\n"
        yield "event: hello\ndata: {}\n\n"
        while True:
            if await request.is_disconnected():
                break
            try:
                event = await asyncio.wait_for(entry[1].get(), timeout=25)
                yield f"event: {event.get('event', 'notification')}\ndata: {json.dumps(event)}\n\n"
            except asyncio.TimeoutError:
                yield ": ping\n\n"
    finally:
        unsubscribe(user_id, entry)
