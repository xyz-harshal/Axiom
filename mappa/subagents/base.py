"""
subagents/base.py — Abstract base for invoked sub-agents.
"""

from __future__ import annotations

from abc import ABC, abstractmethod

from mappa.kernel.context import ContextKernel, get_kernel
from mappa.kernel.events import EventBus, get_bus
from mappa.kernel.router import Router, get_router


class BaseSubAgent(ABC):
    """
    Sub-agents are invoked on demand.

    They conduct multi-step reasoning loops to complete a task.
    They may call tools, but route all LLM calls through the router.
    """

    name: str = "base_subagent"

    def __init__(
        self,
        kernel: ContextKernel | None = None,
        bus: EventBus | None = None,
        router: Router | None = None,
    ) -> None:
        self.kernel = kernel or get_kernel()
        self.bus = bus or get_bus()
        self.router = router or get_router()

    @abstractmethod
    async def run(self, input: str, **kwargs) -> str:
        """
        Execute the sub-agent task.
        Returns a result string (may be shown in REPL or stored in kernel).
        """
        ...
