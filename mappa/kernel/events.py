"""
kernel/events.py — Async event bus.

Agents post events here. The TUI subscribes to receive them.
The router may also read events to trigger AI summaries.
"""

from __future__ import annotations

import asyncio
from dataclasses import dataclass, field
from enum import Enum
from typing import Any, Callable, Coroutine
import time


class EventKind(str, Enum):
    # Health events
    HEALTH_UPDATE = "health.update"
    HEALTH_ANOMALY = "health.anomaly"

    # Security events
    INTRUSION_SIGNAL = "intrusion.signal"
    PROCESS_ANOMALY = "process.anomaly"
    FILE_CHANGED = "file.changed"
    PRIV_ESCALATION = "privilege.escalation"

    # Task events
    TASK_CREATED = "task.created"
    TASK_UPDATED = "task.updated"
    TASK_FAILED = "task.failed"
    TASK_DONE = "task.done"

    # Kernel events
    KERNEL_NODE_ADDED = "kernel.node.added"
    KERNEL_NODE_FLAGGED = "kernel.node.flagged"
    KERNEL_PRUNED = "kernel.pruned"

    # AI events
    AI_RESPONSE_START = "ai.response.start"
    AI_TOKEN = "ai.token"
    AI_RESPONSE_END = "ai.response.end"
    AI_ERROR = "ai.error"


Severity = str  # "info" | "warn" | "high" | "critical"


@dataclass
class Event:
    kind: EventKind
    payload: dict[str, Any] = field(default_factory=dict)
    severity: Severity = "info"
    timestamp: float = field(default_factory=time.time)
    source: str = "system"  # agent name that posted this


# ─── Event Bus ───────────────────────────────────────────────────────────────

Handler = Callable[[Event], Coroutine]


class EventBus:
    def __init__(self) -> None:
        self._subscribers: dict[EventKind | str, list[asyncio.Queue]] = {}
        self._global_queues: list[asyncio.Queue] = []

    def subscribe(self, *kinds: EventKind) -> asyncio.Queue:
        """
        Subscribe to specific event kinds. Returns a Queue.
        Caller should drain the queue in their event loop.
        """
        q: asyncio.Queue = asyncio.Queue()
        for kind in kinds:
            self._subscribers.setdefault(kind, []).append(q)
        return q

    def subscribe_all(self) -> asyncio.Queue:
        """Subscribe to every event kind."""
        q: asyncio.Queue = asyncio.Queue()
        self._global_queues.append(q)
        return q

    async def post(self, event: Event) -> None:
        """Post an event to all relevant subscribers."""
        # Kind-specific subscribers
        for q in self._subscribers.get(event.kind, []):
            await q.put(event)
        # Global subscribers
        for q in self._global_queues:
            await q.put(event)

    def post_sync(self, event: Event) -> None:
        """Post from sync context (creates task on running loop)."""
        try:
            loop = asyncio.get_running_loop()
            loop.create_task(self.post(event))
        except RuntimeError:
            pass  # No running loop — drop silently during startup


# ─── Singleton ───────────────────────────────────────────────────────────────

_bus: EventBus | None = None


def get_bus() -> EventBus:
    global _bus
    if _bus is None:
        _bus = EventBus()
    return _bus
