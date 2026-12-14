"""
tui/task_pane.py — Task scheduler panel (P2 — stub visible, functional scaffolding).

Shows AI-decomposed task lists with status dots, dependencies, and a progress bar.
"""

from __future__ import annotations

import time
from dataclasses import dataclass, field
from enum import Enum
from typing import Any

from rich.text import Text
from textual.widget import Widget
from textual.widgets import Static

from mappa.tui.theme import (
    ACCENT_CYAN, ACCENT_GREEN, ACCENT_AMBER, ACCENT_RED,
    TEXT_PRIMARY, TEXT_SECONDARY, TEXT_DIM,
    BORDER_DIM, SYNTAX_TIME,
)


class TaskStatus(str, Enum):
    RUNNING = "running"
    DONE    = "done"
    FAILED  = "failed"
    QUEUED  = "queued"
    PAUSED  = "paused"


STATUS_GLYPH = {
    TaskStatus.RUNNING: ("●", ACCENT_CYAN),
    TaskStatus.DONE:    ("✓", ACCENT_GREEN),
    TaskStatus.FAILED:  ("✗", ACCENT_RED),
    TaskStatus.QUEUED:  ("○", TEXT_SECONDARY),
    TaskStatus.PAUSED:  ("◌", ACCENT_AMBER),
}

STATUS_LABEL_COLOR = {
    TaskStatus.RUNNING: TEXT_PRIMARY,
    TaskStatus.DONE:    TEXT_DIM,
    TaskStatus.FAILED:  ACCENT_RED,
    TaskStatus.QUEUED:  TEXT_SECONDARY,
    TaskStatus.PAUSED:  ACCENT_AMBER,
}


@dataclass
class Task:
    id: str
    description: str
    status: TaskStatus = TaskStatus.QUEUED
    depends_on: str | None = None
    started_at: float | None = None
    ended_at: float | None = None
    error: str | None = None

    @property
    def elapsed(self) -> str:
        if self.started_at is None:
            return ""
        end = self.ended_at or time.time()
        secs = int(end - self.started_at)
        return f"{secs // 3600:01d}:{(secs % 3600) // 60:02d}:{secs % 60:02d}"


class TaskPane(Widget):
    """Task panel — shows AI-decomposed task lists with live status."""

    DEFAULT_CSS = """
    TaskPane {
        height: 100%;
        width: 100%;
        background: transparent;
        border: none;
        padding: 0 1;
        margin: 0;
        overflow-y: auto;
    }
    """

    def __init__(self, **kwargs: Any) -> None:
        super().__init__(**kwargs)
        self._tasks: list[Task] = []
        self._selected: int = 0

    def compose(self):
        yield Static("", id="task-content")

    def on_mount(self) -> None:
        self._content = self.query_one("#task-content", Static)
        self._update_display()

    def set_tasks(self, tasks: list[Task]) -> None:
        self._tasks = tasks
        self._update_display()

    def add_task(self, task: Task) -> None:
        self._tasks.append(task)
        self._update_display()

    def update_task(self, task_id: str, status: TaskStatus, error: str | None = None) -> None:
        for t in self._tasks:
            if t.id == task_id:
                t.status = status
                if status == TaskStatus.RUNNING and t.started_at is None:
                    t.started_at = time.time()
                elif status in (TaskStatus.DONE, TaskStatus.FAILED):
                    t.ended_at = time.time()
                if error:
                    t.error = error
        self._update_display()

    def _update_display(self) -> None:
        self._content.update(self._build())

    def _build(self) -> Text:
        t = Text()

        tasks = self._tasks
        if not tasks:
            t.append("──── TASKS ─────────────────────────────────────────\n\n", style=TEXT_SECONDARY)
            t.append("    ┌──────────────────────────┐\n", style=BORDER_DIM)
            t.append("    │   no tasks in queue      │\n", style=TEXT_DIM)
            t.append("    │                          │\n", style=BORDER_DIM)
            t.append("    │  try:                    │\n", style=TEXT_DIM)
            t.append("    │  > audit SSH and fix     │\n", style=ACCENT_CYAN)
            t.append("    │    weak ciphers          │\n", style=ACCENT_CYAN)
            t.append("    └──────────────────────────┘\n", style=BORDER_DIM)
            return t

        done = sum(1 for x in tasks if x.status == TaskStatus.DONE)
        running = sum(1 for x in tasks if x.status == TaskStatus.RUNNING)
        failed = sum(1 for x in tasks if x.status == TaskStatus.FAILED)
        total = len(tasks)
        pct = done / total if total else 0

        # ── Progress bar ──────────────────────────────────────────────────────
        bar_width = 20
        filled = int(pct * bar_width)
        bar = "█" * filled + "░" * (bar_width - filled)

        t.append("──── TASKS ──────────────────────── ", style=TEXT_SECONDARY)
        t.append(f"{done}/{total} complete", style=TEXT_SECONDARY)
        t.append(" ────\n", style=TEXT_SECONDARY)

        t.append("  [", style=BORDER_DIM)
        t.append(bar, style=ACCENT_CYAN)
        t.append("]  ", style=BORDER_DIM)
        t.append(f"{done} / {total}", style=TEXT_PRIMARY)
        t.append("   · ", style=TEXT_SECONDARY)
        t.append(f"{running} running", style=TEXT_SECONDARY)
        t.append(" · ", style=TEXT_SECONDARY)
        failed_color = ACCENT_RED if failed else TEXT_SECONDARY
        t.append(f"{failed} failed", style=failed_color)
        t.append("\n\n", style=" ")

        # ── Task rows ──────────────────────────────────────────────────────────
        for i, task in enumerate(tasks):
            glyph, glyph_color = STATUS_GLYPH[task.status]
            row_color = STATUS_LABEL_COLOR[task.status]

            t.append(f"  {glyph} ", style=glyph_color)
            t.append(f"{'%-8s' % task.status}  ", style=row_color)

            desc = task.description[:45]
            t.append(f"{desc}", style=row_color)

            # Elapsed / dep info right-aligned (approximate)
            if task.status in (TaskStatus.RUNNING, TaskStatus.DONE):
                t.append(f"  {task.elapsed:>10}", style=SYNTAX_TIME)
            elif task.status == TaskStatus.QUEUED and task.depends_on:
                t.append(f"  dep: {task.depends_on}", style=TEXT_DIM)
            elif task.status == TaskStatus.FAILED and task.error:
                t.append(f"  {task.error[:10]}", style=ACCENT_RED)

            t.append("\n")

            # Dependency link row
            if task.depends_on and task.status in (TaskStatus.QUEUED, TaskStatus.PAUSED):
                t.append(f"    └─(dep)→ {task.depends_on}\n", style=TEXT_DIM)

        t.append("\n  ", style=" ")
        t.append("↑/↓ navigate  Enter detail  Space pause  R retry  D dismiss", style=TEXT_DIM)

        return t
