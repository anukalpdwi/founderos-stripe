"""
FounderOS Event Bus — Lightweight in-process pub-sub broker.

Agents publish lifecycle events (e.g., "draft_edited", "campaign_launched",
"meeting_booked"). Subscribers (learning engine, CRM, dashboard, etc.)
process them asynchronously.

This is intentionally simple: an in-process asyncio event bus.
If FounderOS ever moves to microservices, this interface stays the same
but the backend swaps to Redis Streams / NATS / etc.
"""
import asyncio
import logging
from collections import defaultdict
from datetime import datetime
from typing import Any, Callable, Coroutine, Dict, List, Optional

logger = logging.getLogger("founderos.event_bus")


# ---------------------------------------------------------------------------
# Event payload
# ---------------------------------------------------------------------------

class FounderOSEvent:
    """A single event flowing through the Event Bus."""

    __slots__ = ("event_type", "user_id", "payload", "timestamp", "source")

    def __init__(
        self,
        event_type: str,
        user_id: str,
        payload: Optional[Dict[str, Any]] = None,
        source: str = "system",
    ):
        self.event_type = event_type
        self.user_id = user_id
        self.payload = payload or {}
        self.timestamp = datetime.now()
        self.source = source

    def __repr__(self) -> str:
        return f"<Event {self.event_type} user={self.user_id[:8]}... src={self.source}>"


# Type alias for subscriber callbacks
Subscriber = Callable[[FounderOSEvent], Coroutine[Any, Any, None]]


# ---------------------------------------------------------------------------
# Event Bus singleton
# ---------------------------------------------------------------------------

class EventBus:
    """
    In-process async pub-sub broker.

    Usage:
        bus = get_event_bus()
        bus.subscribe("draft_edited", my_handler)
        await bus.publish(FounderOSEvent("draft_edited", user_id, {...}))
    """

    def __init__(self) -> None:
        self._subscribers: Dict[str, List[Subscriber]] = defaultdict(list)
        self._global_subscribers: List[Subscriber] = []

    # -- subscribe ----------------------------------------------------------

    def subscribe(self, event_type: str, handler: Subscriber) -> None:
        """Subscribe to a specific event type."""
        self._subscribers[event_type].append(handler)
        logger.debug(f"📡 Subscribed {handler.__name__} to '{event_type}'")

    def subscribe_all(self, handler: Subscriber) -> None:
        """Subscribe to ALL events (useful for logging / observation)."""
        self._global_subscribers.append(handler)
        logger.debug(f"📡 Subscribed {handler.__name__} to ALL events")

    # -- publish ------------------------------------------------------------

    async def publish(self, event: FounderOSEvent) -> None:
        """Publish an event to all matching subscribers (fire-and-forget)."""
        logger.info(f"📢 Event published: {event}")
        handlers = list(self._subscribers.get(event.event_type, []))
        handlers.extend(self._global_subscribers)

        for handler in handlers:
            try:
                await handler(event)
            except Exception:
                logger.exception(
                    f"❌ Subscriber {handler.__name__} failed on {event.event_type}"
                )

    # -- utility ------------------------------------------------------------

    def clear(self) -> None:
        """Remove all subscriptions (useful for tests)."""
        self._subscribers.clear()
        self._global_subscribers.clear()


# ---------------------------------------------------------------------------
# Module-level singleton
# ---------------------------------------------------------------------------

_bus: Optional[EventBus] = None


def get_event_bus() -> EventBus:
    """Return the global Event Bus singleton."""
    global _bus
    if _bus is None:
        _bus = EventBus()
    return _bus
