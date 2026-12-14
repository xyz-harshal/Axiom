"""tui/graph_pane.py — Context graph panel renderer.

Displays kernel graph state using compact card-like sections:
- summary metrics
- node type distribution
- recent relationships
- flagged/stale entities
"""

from __future__ import annotations

from collections import Counter
from typing import Any

from rich.text import Text
from textual.widget import Widget
from textual.widgets import Static

from mappa.kernel.context import ContextKernel, KernelNode, get_kernel
from mappa.tui.theme import (
    ACCENT_CYAN, ACCENT_GREEN, ACCENT_AMBER, ACCENT_RED,
    TEXT_PRIMARY, TEXT_SECONDARY, TEXT_DIM,
    BORDER_DIM,
    SYNTAX_PID, SYNTAX_PATH, SYNTAX_USER,
    color_for_tokens,
)

try:
    from mappa.tui.theme import SYNTAX_PATH
except ImportError:
    SYNTAX_PATH = "#A5D6A7"


NODE_TYPE_COLORS: dict[str, str] = {
    "process": SYNTAX_PID,
    "file":    SYNTAX_PATH,
    "log":     TEXT_SECONDARY,
    "user":    SYNTAX_USER,
    "task":    ACCENT_CYAN,
    "config":  ACCENT_AMBER,
    "event":   ACCENT_RED,
    "summary": TEXT_DIM,
}


def _node_color(node: KernelNode) -> str:
    return NODE_TYPE_COLORS.get(node.type, TEXT_PRIMARY)


class GraphPane(Widget):
    """Context graph viewer with panelized, readable sections."""

    DEFAULT_CSS = f"""
    GraphPane {{
        height: 100%;
        width: 100%;
        background: transparent;
        border: none;
        padding: 0 1;
        margin: 0;
        overflow-y: auto;
    }}
    """

    def __init__(self, kernel: ContextKernel | None = None, **kwargs: Any) -> None:
        super().__init__(**kwargs)
        self._explicit_kernel = kernel

    @property
    def kernel(self) -> ContextKernel:
        return self._explicit_kernel or get_kernel()

    def compose(self):
        yield Static("", id="graph-content")

    def on_mount(self) -> None:
        self._content = self.query_one("#graph-content", Static)
        self._render_empty()

    def _add_panel_header(self, text: Text, title: str) -> None:
        text.append("╭", style=BORDER_DIM)
        text.append("─", style=BORDER_DIM)
        text.append(f" {title} ", style=f"bold {TEXT_SECONDARY}")
        text.append("─" * 40, style=BORDER_DIM)
        text.append("╮\n", style=BORDER_DIM)

    def _add_panel_footer(self, text: Text) -> None:
        text.append("╰" + "─" * 52 + "╯\n", style=BORDER_DIM)

    def _add_panel_row(
        self,
        text: Text,
        label: str,
        value: str,
        *,
        label_style: str = TEXT_DIM,
        value_style: str = TEXT_PRIMARY,
    ) -> None:
        row = f" {label:<22} {value}"
        text.append("│", style=BORDER_DIM)
        text.append(row[:52].ljust(52), style=label_style)
        text.append("│\n", style=BORDER_DIM)

    @staticmethod
    def _short_label(node: KernelNode) -> str:
        return f"[{node.type}:{node.name}:{node.id}]"

    def _render_empty(self) -> None:
        t = Text()
        t.append("╔ CONTEXT GRAPH", style=f"bold {ACCENT_CYAN}")
        t.append(" ═══════════════════════════════════════════════\n", style=BORDER_DIM)
        t.append("\n  graph panel is waiting for signal\n", style=TEXT_DIM)
        t.append("  run a REPL query to populate nodes and edges\n", style=TEXT_DIM)
        t.append("\n  hints: F5 refresh · F6 prune · F7 export\n", style=TEXT_SECONDARY)
        self._content.update(t)

    async def refresh_graph(self) -> None:
        """Pull current state from kernel and re-render."""
        nodes = await self.kernel.all_nodes()
        edges = await self.kernel.edges()
        node_count = len(nodes)
        edge_count = len(edges)
        token_est = await self.kernel.estimate_tokens()

        if node_count == 0:
            self._render_empty()
            return

        t = Text()
        node_by_id = {n.id: n for n in nodes}

        # ── Title + metrics ───────────────────────────────────────────────────
        tok_color = color_for_tokens(token_est)
        t.append("╔ CONTEXT GRAPH", style=f"bold {ACCENT_CYAN}")
        t.append(" ═══════════════════════════════════════════════\n", style=BORDER_DIM)
        t.append("  snapshot ", style=TEXT_DIM)
        t.append("•", style=BORDER_DIM)
        t.append(" nodes ", style=TEXT_DIM)
        t.append(f"{node_count}", style=TEXT_PRIMARY)
        t.append("  edges ", style=TEXT_DIM)
        t.append(f"{edge_count}", style=TEXT_PRIMARY)
        t.append("  tokens ", style=TEXT_DIM)
        t.append(f"~{token_est}t", style=tok_color)
        t.append("\n\n", style=TEXT_SECONDARY)

        # ── Compute slices ────────────────────────────────────────────────────
        active = [n for n in nodes if not n.stale]
        stale = [n for n in nodes if n.stale]
        flagged = [n for n in nodes if n.flagged]
        type_counts = Counter(n.type for n in active)

        # Build edge lookup by source.
        edge_map: dict[str, list[dict]] = {}
        for e in edges:
            if e["source"] in node_by_id and e["target"] in node_by_id:
                edge_map.setdefault(e["source"], []).append(e)

        # ── Panel 1: Summary / distribution ──────────────────────────────────
        self._add_panel_header(t, "Graph Summary")
        self._add_panel_row(t, "active nodes", str(len(active)))
        self._add_panel_row(t, "flagged nodes", str(len(flagged)), value_style=ACCENT_RED if flagged else TEXT_PRIMARY)
        self._add_panel_row(t, "stale nodes", str(len(stale)), value_style=ACCENT_AMBER if stale else TEXT_PRIMARY)
        if type_counts:
            top_types = ", ".join(f"{k}:{v}" for k, v in type_counts.most_common(4))
            self._add_panel_row(t, "node mix", top_types, value_style=TEXT_SECONDARY)
        else:
            self._add_panel_row(t, "node mix", "none", value_style=TEXT_DIM)
        self._add_panel_footer(t)

        # ── Panel 2: Relationships ────────────────────────────────────────────
        t.append("\n")
        self._add_panel_header(t, "Recent Relationships")
        rel_count = 0
        for node in sorted(active, key=lambda n: n.updated_at, reverse=True):
            for edge in edge_map.get(node.id, [])[:2]:
                target = node_by_id.get(edge["target"])
                if not target:
                    continue
                rel = edge.get("relation", "?")
                left = self._short_label(node)
                right = self._short_label(target)
                content = f" {left} -({rel})-> {right}"
                t.append("│", style=BORDER_DIM)
                t.append(content[:52].ljust(52), style=_node_color(node))
                t.append("│\n", style=BORDER_DIM)
                rel_count += 1
                if rel_count >= 8:
                    break
            if rel_count >= 8:
                break

        if rel_count == 0:
            self._add_panel_row(t, "status", "no edges yet", value_style=TEXT_DIM)
        self._add_panel_footer(t)

        # ── Panel 3: Alerts / stale ───────────────────────────────────────────
        if flagged or stale:
            t.append("\n")
            self._add_panel_header(t, "Attention")
            for node in flagged[:3]:
                self._add_panel_row(
                    t,
                    "flagged",
                    self._short_label(node),
                    label_style=ACCENT_RED,
                    value_style=ACCENT_RED,
                )
            for node in stale[:3]:
                self._add_panel_row(
                    t,
                    "stale",
                    self._short_label(node),
                    label_style=ACCENT_AMBER,
                    value_style=TEXT_DIM,
                )
            self._add_panel_footer(t)

        # ── Footer hints ──────────────────────────────────────────────────────
        t.append("\n")
        t.append("[ctx: ", style=TEXT_DIM)
        t.append(f"{node_count}n", style=TEXT_PRIMARY)
        t.append(" · ", style=TEXT_DIM)
        t.append(f"{edge_count}e", style=TEXT_PRIMARY)
        t.append(" · ", style=TEXT_DIM)
        t.append(f"~{token_est}t", style=tok_color)
        t.append("]   ", style=TEXT_DIM)
        t.append("F5 refresh", style=TEXT_DIM)
        t.append("  ·  ", style=BORDER_DIM)
        t.append("F6 prune", style=TEXT_DIM)
        t.append("  ·  ", style=BORDER_DIM)
        t.append("F7 export", style=TEXT_DIM)

        self._content.update(t)
