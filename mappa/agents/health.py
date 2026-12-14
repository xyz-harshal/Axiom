"""
agents/health.py — System health monitor agent.

Polls CPU, memory, disk, and process data via psutil every 5 seconds.
Posts HEALTH_UPDATE events and HEALTH_ANOMALY events when thresholds are crossed.
Writes process nodes to the kernel.
"""

from __future__ import annotations

import asyncio
import time
from collections import deque
from typing import Any

import psutil

from mappa.kernel.context import KernelNode, KernelEdge, get_kernel
from mappa.kernel.events import Event, EventKind, get_bus
from .base import BaseAgent


# Keep 20 data points for sparklines (last 40s at 2s resolution in header)
SPARKLINE_LEN = 20


class HealthAgent(BaseAgent):
    name = "health"
    poll_interval = 5.0

    # Thresholds (overridable)
    cpu_warn = 70.0
    cpu_crit = 90.0
    mem_warn = 75.0
    mem_crit = 90.0
    disk_warn = 80.0

    def __init__(self, **kwargs: Any) -> None:
        super().__init__(**kwargs)
        self.cpu_history: deque[float] = deque(maxlen=SPARKLINE_LEN)
        self.mem_history: deque[float] = deque(maxlen=SPARKLINE_LEN)

        # Current snapshot — read by TUI pane
        self.snapshot: dict[str, Any] = {}

    async def tick(self) -> None:
        cpu = psutil.cpu_percent(interval=None)
        mem = psutil.virtual_memory()
        disk = psutil.disk_usage("/")

        self.cpu_history.append(cpu)
        self.mem_history.append(mem.percent)

        # Top processes by CPU
        procs: list[dict] = []
        for p in psutil.process_iter(["pid", "name", "cpu_percent", "memory_percent", "status", "username"]):
            try:
                info = p.info
                procs.append(info)
            except (psutil.NoSuchProcess, psutil.AccessDenied):
                continue
        procs.sort(key=lambda x: x.get("cpu_percent", 0) or 0, reverse=True)
        top_procs = procs[:15]

        self.snapshot = {
            "cpu_percent": cpu,
            "mem_percent": mem.percent,
            "mem_used_gb": mem.used / 1e9,
            "mem_total_gb": mem.total / 1e9,
            "disk_percent": disk.percent,
            "disk_used_gb": disk.used / 1e9,
            "disk_total_gb": disk.total / 1e9,
            "cpu_history": list(self.cpu_history),
            "mem_history": list(self.mem_history),
            "processes": top_procs,
            "timestamp": time.time(),
        }

        # ── Write top processes to kernel ────────────────────────────────────
        for proc in top_procs[:5]:
            pid = proc.get("pid")
            name = proc.get("name", "unknown")
            if pid is None:
                continue
            node_id = f"process:{name}:{pid}"
            node = await self.kernel.get_node(node_id)
            if node is None:
                node = KernelNode(
                    type="process",
                    name=name,
                    id=node_id,
                    data={
                        "pid": pid,
                        "cpu_percent": proc.get("cpu_percent", 0),
                        "mem_percent": round(proc.get("memory_percent", 0) or 0, 2),
                        "status": proc.get("status", "?"),
                        "user": proc.get("username", "?"),
                    },
                )
                await self.kernel.add_node(node)
                await self.bus.post(Event(
                    kind=EventKind.KERNEL_NODE_ADDED,
                    payload={"node_id": node_id, "label": node.label},
                    source=self.name,
                ))
            else:
                await self.kernel.update_node(node_id, {
                    "cpu_percent": proc.get("cpu_percent", 0),
                    "mem_percent": round(proc.get("memory_percent", 0) or 0, 2),
                    "status": proc.get("status", "?"),
                })

        # ── Post health update event ─────────────────────────────────────────
        await self.bus.post(Event(
            kind=EventKind.HEALTH_UPDATE,
            payload=self.snapshot,
            source=self.name,
        ))

        # ── Anomaly detection ────────────────────────────────────────────────
        severity = "info"
        message = ""

        if cpu >= self.cpu_crit:
            severity = "critical"
            message = f"CPU critical: {cpu:.0f}%"
        elif cpu >= self.cpu_warn:
            severity = "warn"
            message = f"CPU elevated: {cpu:.0f}%"

        if mem.percent >= self.mem_crit:
            severity = "critical"
            message += f" | Memory critical: {mem.percent:.0f}%"
        elif mem.percent >= self.mem_warn:
            if severity == "info":
                severity = "warn"
            message += f" | Memory elevated: {mem.percent:.0f}%"

        if message:
            await self.bus.post(Event(
                kind=EventKind.HEALTH_ANOMALY,
                payload={"message": message, **self.snapshot},
                severity=severity,
                source=self.name,
            ))
