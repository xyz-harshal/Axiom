"""
tui/alert_pane.py — Security alerts feed.

Shows intrusion signals, process anomalies, and file changes.
Newest events appear at bottom (tail -f style).
"""

from __future__ import annotations

import time
from typing import Any

from rich.text import Text
from textual.widget import Widget
from textual.widgets import RichLog, Static

from mappa.kernel.events import Event, EventKind
from mappa.tui.theme import (
    ACCENT_RED, ACCENT_AMBER, ACCENT_GREEN, ACCENT_CYAN, ACCENT_VIOLET,
    TEXT_PRIMARY, TEXT_SECONDARY, TEXT_DIM, BORDER_DIM,
    SYNTAX_USER, SYNTAX_TIME,
)


_SEVERITY_COLOR = {
    "critical": ACCENT_RED,
    "high":     ACCENT_RED,
    "warn":     ACCENT_AMBER,
    "info":     TEXT_SECONDARY,
}

_RISK_LABELS = {
    "critical": ("CRITICAL", ACCENT_RED),
    "high":     ("HIGH",     ACCENT_RED),
    "warn":     ("MEDIUM",   ACCENT_AMBER),
    "info":     ("LOW",      ACCENT_GREEN),
}


class AlertPane(Widget):
    """Security alert feed — tail-style, newest at bottom."""

    DEFAULT_CSS = f"""
    AlertPane {{
        height: 100%;
        width: 100%;
        background: transparent;
        border: none;
        padding: 0 1;
        margin: 0;
        overflow-y: auto;
    }}
    AlertPane > Static {{
        height: 1;
        width: 100%;
    }}
    AlertPane > #alert-log {{
        height: 1fr;
        width: 100%;
    }}
    """

    def __init__(self, **kwargs: Any) -> None:
        super().__init__(**kwargs)
        self._alert_count = 0
        self._pinned_summary: dict | None = None

    def compose(self):
        yield Static("", id="pinned-summary")
        yield RichLog(id="alert-log", highlight=False, markup=False, wrap=True)

    def on_mount(self) -> None:
        self._log = self.query_one("#alert-log", RichLog)
        self._summary_static = self.query_one("#pinned-summary", Static)
        self._render_empty()

    def _render_empty(self) -> None:
        self._summary_static.update(
            Text("──── SECURITY ALERTS ─────────────────────────────────", style=TEXT_SECONDARY)
        )
        self._log.write(
            Text.assemble(
                ("\n        .  .  .\n", TEXT_DIM),
                ("     .           .\n", TEXT_DIM),
                ("   .    ╔═════╗    .\n", TEXT_DIM),
                ("  .     ║ ALL ║     .\n", TEXT_DIM),
                ("  .     ║CLEAR║     .\n", TEXT_DIM),
                ("   .    ╚═════╝    .\n", TEXT_DIM),
                ("     .           .\n", TEXT_DIM),
                ("        .  .  .\n\n", TEXT_DIM),
                ("    no intrusion signals detected\n", TEXT_DIM),
                ("      system has been quiet\n", TEXT_DIM),
            )
        )

    def add_event(self, event: Event) -> None:
        """Add a security event to the feed."""
        self._alert_count += 1
        payload = event.payload
        severity = event.severity
        kind = event.kind
        color = _SEVERITY_COLOR.get(severity, TEXT_SECONDARY)
        risk_label, risk_color = _RISK_LABELS.get(severity, ("LOW", ACCENT_GREEN))

        ts = time.strftime("%H:%M:%S", time.localtime(event.timestamp))

        if kind == EventKind.INTRUSION_SIGNAL:
            self._render_intrusion(payload, ts, color, risk_label, risk_color)
        elif kind == EventKind.PROCESS_ANOMALY:
            self._render_process_anomaly(payload, ts, color, risk_label, risk_color)
        elif kind == EventKind.FILE_CHANGED:
            self._render_file_change(payload, ts, color, risk_label, risk_color)
        else:
            self._render_generic(payload, ts, color, risk_label, risk_color)

        # Update header count
        self._summary_static.update(
            Text.assemble(
                ("──── SECURITY ALERTS ", TEXT_SECONDARY),
                (f"[{self._alert_count}]", f"bold {ACCENT_RED}"),
                (" ──────────────────────────────────", TEXT_SECONDARY),
            )
        )

    def _render_intrusion(self, p: dict, ts: str, color: str, rl: str, rc: str) -> None:
        etype = p.get("event_type", "event")
        user = p.get("user", "?")
        ip = p.get("ip", "")
        count = p.get("count", "")

        t = Text()
        t.append(f"  [{ts}] ", style=SYNTAX_TIME)
        t.append(f"[{rl}] ", style=f"bold {rc}")
        t.append(f"{etype.replace('_', ' ').upper()} ", style=f"bold {color}")
        t.append(f"user=", style=TEXT_DIM)
        t.append(f"{user} ", style=SYNTAX_USER)
        if ip:
            t.append(f"from=", style=TEXT_DIM)
            t.append(f"{ip}", style=color)
        if count:
            t.append(f" ({count}x)", style=f"bold {color}")
        self._log.write(t)

    def _render_process_anomaly(self, p: dict, ts: str, color: str, rl: str, rc: str) -> None:
        pid = p.get("pid", "?")
        name = p.get("name", "?")
        flags = p.get("flags", [])
        t = Text()
        t.append(f"  [{ts}] ", style=SYNTAX_TIME)
        t.append(f"[{rl}] ", style=f"bold {rc}")
        t.append("SUSPICIOUS PROCESS ", style=f"bold {color}")
        t.append(f"{name}", style=color)
        t.append(f" (pid={pid})", style=TEXT_DIM)
        self._log.write(t)
        for flag in flags:
            self._log.write(Text(f"     {flag}", style=TEXT_SECONDARY))

    def _render_file_change(self, p: dict, ts: str, color: str, rl: str, rc: str) -> None:
        path = p.get("path", "?")
        t = Text()
        t.append(f"  [{ts}] ", style=SYNTAX_TIME)
        t.append(f"[{rl}] ", style=f"bold {rc}")
        t.append("FILE MODIFIED ", style=f"bold {color}")
        t.append(f"{path}", style=color)
        self._log.write(t)

    def _render_generic(self, p: dict, ts: str, color: str, rl: str, rc: str) -> None:
        msg = p.get("message", str(p))
        t = Text()
        t.append(f"  [{ts}] ", style=SYNTAX_TIME)
        t.append(f"[{rl}] ", style=f"bold {rc}")
        t.append(msg[:80], style=color)
        self._log.write(t)
