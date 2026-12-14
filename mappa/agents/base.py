"""
agents/base.py — Abstract base for all autonomous background agents.
"""

from __future__ import annotations

import asyncio
from abc import ABC, abstractmethod

from mappa.kernel.context import ContextKernel, get_kernel
from mappa.kernel.events import EventBus, get_bus


class BaseAgent(ABC):
    """
    All agents inherit this class.

    Agents are autonomous background loops. They:
    - Poll or watch system data
    - Write findings to the kernel
    - Post events to the bus
    - NEVER call the LLM directly
    """

    name: str = "base"
    poll_interval: float = 5.0

    def __init__(
        self,
        kernel: ContextKernel | None = None,
        bus: EventBus | None = None,
    ) -> None:
        self.kernel = kernel or get_kernel()
        self.bus = bus or get_bus()
        self._task: asyncio.Task | None = None
        self._running = False

    async def start(self) -> None:
        """Start the agent loop as an asyncio Task."""
        self._running = True
        self._task = asyncio.create_task(self._run_loop(), name=f"agent:{self.name}")

    async def stop(self) -> None:
        """Stop the agent loop gracefully."""
        self._running = False
        if self._task:
            self._task.cancel()
            try:
                await self._task
            except asyncio.CancelledError:
                pass

    async def _run_loop(self) -> None:
        """Main poll loop — calls tick() on each interval."""
        while self._running:
            try:
                await self.tick()
            except asyncio.CancelledError:
                break
            except Exception as exc:
                # Agents must not crash the application
                pass
            await asyncio.sleep(self.poll_interval)

    @abstractmethod
    async def tick(self) -> None:
        """
        Called every poll_interval seconds.
        Implement system observation logic here.
        Write results to self.kernel and post events to self.bus.
        """
        ...

    @property
    def is_running(self) -> bool:
        return self._running and (self._task is not None) and not self._task.done()
