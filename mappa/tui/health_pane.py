"""
tui/health_pane.py — Live system health monitor panel.

Shows CPU/mem/disk bars, sparklines, and top processes.
Updated reactively from HEALTH_UPDATE events.
"""

from __future__ import annotations

import time
from typing import Any

from rich.table import Table
from rich.text import Text
from textual.widget import Widget
from textual.widgets import Static

from mappa.tui.theme import (
    ACCENT_CYAN, ACCENT_GREEN, ACCENT_AMBER, ACCENT_RED,
    TEXT_PRIMARY, TEXT_SECONDARY, TEXT_DIM,
    BORDER_DIM, BORDER_MID,
    SYNTAX_PID, SYNTAX_USER,
    sparkline, bar_blocks, color_for_cpu,
)


class HealthPane(Widget):
    """Renders live CPU, memory, disk, and process data."""

    DEFAULT_CSS = f"""
    HealthPane {{
        height: 100%;
        width: 100%;
        background: transparent;
        border: none;
        padding: 0 1;
        margin: 0;
        overflow-y: auto;
    }}
    HealthPane Static {{
        height: auto;
        width: 100%;
    }}
    """

    def __init__(self, **kwargs: Any) -> None:
        super().__init__(**kwargs)
        self._snapshot: dict = {}
        self._ai_summary: str = ""

    def compose(self):
        yield Static("", id="health-content")

    def update_snapshot(self, snapshot: dict) -> None:
        self._snapshot = snapshot
        self._update_display()

    def set_ai_summary(self, summary: str) -> None:
        self._ai_summary = summary
        self._update_display()

    def _update_display(self) -> None:
        s = self._snapshot
        if not s:
            content = Static(
                Text("  no health data yet — agents initialising…", style=TEXT_DIM),
            )
            self.query_one("#health-content", Static).update(self._build_empty())
            return

        self.query_one("#health-content", Static).update(self._build_content(s))

    def _build_empty(self) -> Text:
        return Text("  no health data yet — agents initialising…", style=TEXT_DIM)

    def _build_content(self, s: dict) -> Text:
        t = Text()

        # ── Header ───────────────────────────────────────────────────────────
        t.append("──── SYSTEM HEALTH ", style=TEXT_SECONDARY)
        t.append("─" * 40 + "\n", style=BORDER_DIM)

        cpu = s.get("cpu_percent", 0)
        mem = s.get("mem_percent", 0)
        disk = s.get("disk_percent", 0)

        cpu_col = color_for_cpu(cpu)
        mem_col = ACCENT_CYAN

        # ── Sparklines ───────────────────────────────────────────────────────
        cpu_spark = sparkline(s.get("cpu_history", []))
        mem_spark = sparkline(s.get("mem_history", []))

        t.append(f"\n  cpu  ", style=TEXT_SECONDARY)
        t.append(cpu_spark, style=cpu_col)
        t.append(f"  {cpu:5.1f}%", style=cpu_col)
        t.append(f"   mem  ", style=TEXT_SECONDARY)
        t.append(mem_spark, style=mem_col)
        t.append(f"  {mem:5.1f}%\n\n", style=mem_col)

        # ── Bar gauges ───────────────────────────────────────────────────────
        rows = [
            ("CPU", cpu, s.get("cpu_percent", 0), "%",   cpu_col),
            ("MEM", mem, s.get("mem_used_gb", 0), "GB",  mem_col),
            ("DISK",disk, s.get("disk_used_gb", 0),"GB", ACCENT_AMBER if disk > 80 else ACCENT_GREEN),
        ]
        for label, pct, used, unit, col in rows:
            pad = 4 - len(label)
            t.append(f"  {label}{' ' * pad} ", style=TEXT_SECONDARY)
            t.append(bar_blocks(pct, 16), style=col)
            t.append(f"  {pct:5.1f}%   {used:.1f}{unit}\n", style=col)

        # ── AI summary ───────────────────────────────────────────────────────
        if self._ai_summary:
            t.append("\n┄┄┄┄ mappa says ┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄\n", style=f"dim {ACCENT_VIOLET}")
            t.append(" ╷\n", style=ACCENT_VIOLET)
            for line in self._ai_summary.splitlines():
                t.append(f" │  {line}\n", style=f"italic {ACCENT_CYAN}")
            t.append(" ╵\n", style=ACCENT_VIOLET)

        # ── Process table ────────────────────────────────────────────────────
        t.append("\n──── PROCESSES ", style=TEXT_SECONDARY)
        t.append("─" * 45 + "\n", style=BORDER_DIM)
        t.append(
            f"  {'PID':>7}  {'NAME':<20}  {'CPU %':>6}  {'MEM %':>6}  {'STATUS':<10}  {'USER':<12}\n",
            style=TEXT_DIM,
        )
        t.append("  " + "─" * 70 + "\n", style=BORDER_DIM)

        procs = s.get("processes", [])
        for p in procs[:12]:
            pid = p.get("pid", 0)
            name = (p.get("name", "?") or "?")[:20]
            cpu_p = p.get("cpu_percent", 0) or 0
            mem_p = p.get("memory_percent", 0) or 0
            status = (p.get("status", "?") or "?")[:10]
            user = (p.get("username", "?") or "?")[:12]

            row_style = ACCENT_AMBER if cpu_p > 50 else TEXT_PRIMARY
            t.append(f"  {pid:>7}  ", style=SYNTAX_PID)
            t.append(f"{name:<20}  ", style=row_style)
            t.append(f"{cpu_p:>6.1f}  ", style=color_for_cpu(cpu_p))
            t.append(f"{mem_p:>6.1f}  ", style=ACCENT_CYAN)
            t.append(f"{status:<10}  ", style=TEXT_SECONDARY)
            t.append(f"{user:<12}\n", style=SYNTAX_USER)

        return t


# ─── Imports needed by theme helper ──────────────────────────────────────────
try:
    from mappa.tui.theme import ACCENT_VIOLET
except ImportError:
    ACCENT_VIOLET = "#8B5CF6"
