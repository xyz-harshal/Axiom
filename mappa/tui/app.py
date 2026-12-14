"""
tui/app.py — Textual App class: layout, keybindings, async wiring.

Layout:
  Header (1 line)
  ┌─ Sidebar (18) ─┬─ Primary Pane (1fr) ─┬─ Context Pane (28) ─┐
  └────────────────┴──────────────────────┴─────────────────────┘
  REPL bar (collapsible)
  Status bar (1 line)
"""

from __future__ import annotations

import asyncio
import platform
import socket
import time
from collections import Counter
from enum import Enum
from typing import Any

import psutil
from rich.text import Text
from textual.app import App, ComposeResult
from textual.binding import Binding
from textual.containers import Container, Horizontal, Vertical
from textual.reactive import reactive
from textual.widget import Widget
from textual.widgets import Input, RichLog, Static

from mappa.agents.health import HealthAgent
from mappa.agents.intrusion import IntrusionAgent
from mappa.agents.process import ProcessAgent
from mappa.kernel.context import get_kernel
from mappa.kernel.events import Event, EventKind, get_bus
from mappa.kernel.memory import get_memory
from mappa.kernel.router import get_router
from mappa.subagents.shell import ShellSubAgent
from mappa.tui.alert_pane import AlertPane
from mappa.tui.graph_pane import GraphPane
from mappa.tui.health_pane import HealthPane
from mappa.tui.repl import ReplPane
from mappa.tui.task_pane import Task, TaskPane, TaskStatus
from mappa.tui.theme import (
    MAPPA_CSS,
    ACCENT_CYAN, ACCENT_GREEN, ACCENT_AMBER, ACCENT_RED, ACCENT_VIOLET,
    TEXT_PRIMARY, TEXT_SECONDARY, TEXT_DIM,
    BORDER_DIM, BORDER_MID,
    SYNTAX_TIME,
    sparkline, bar_blocks, color_for_cpu, color_for_tokens,
)


# ─── Module definitions ───────────────────────────────────────────────────────

class Module(str, Enum):
    REPL     = "REPL"
    SYSTEM   = "SYSTEM"
    SECURITY = "SECURITY"
    TASKS    = "TASKS"
    GRAPH    = "GRAPH"
    EDITOR   = "EDITOR"


MODULE_ORDER = [
    Module.REPL,
    Module.SYSTEM,
    Module.SECURITY,
    Module.TASKS,
    Module.GRAPH,
    Module.EDITOR,
]

SLASH_COMMANDS = [
    "/commands",
    "/help",
    "/clear",
    "/status",
    "/backend",
    "/backend toggle",
    "/backend gemini",
    "/backend groq",
    "/backend ollama",
    "/backend key <api_key>",
    "/backend key clear",
    "/model",
    "/model show",
    "/model set <name>",
    "/model gemini <name>",
    "/model groq <name>",
    "/model ollama <name>",
    "/run <intent>",
]


# ─── Sidebar widget ───────────────────────────────────────────────────────────

class Sidebar(Widget):
    """Sidebar for module navigation and system stats."""

    def compose(self) -> ComposeResult:
        yield Static("", id="sidebar-content")

    def render_sidebar(
        self,
        active: Module,
        cpu: float,
        mem: float,
        disk: float,
        alert_count: int,
        any_task_running: bool,
        any_task_failed: bool,
    ) -> None:
        t = Text()

        # Logo
        t.append("╔╦╗", style=f"bold {ACCENT_CYAN}")
        t.append("  Mappa\n", style=f"bold {TEXT_PRIMARY}")
        t.append(" ║  ", style=f"bold {ACCENT_CYAN}")
        t.append("map your machine\n", style=TEXT_DIM)
        t.append("═╩═\n\n", style=f"bold {ACCENT_CYAN}")
        t.append("─" * 14 + "\n", style=BORDER_DIM)

        for i, mod in enumerate(MODULE_ORDER, 1):
            is_active = mod == active
            prefix = "▌ " if is_active else "  "
            prefix_style = ACCENT_CYAN if is_active else TEXT_DIM
            label_style = TEXT_PRIMARY if is_active else TEXT_DIM

            t.append(prefix, style=prefix_style)
            t.append(f"Ctrl+{i}", style=TEXT_DIM)
            t.append(f" {mod.value}", style=label_style)

            # Badges
            if mod == Module.SECURITY and alert_count > 0:
                t.append(f" [{alert_count}]", style=f"bold {ACCENT_RED}")
            elif mod == Module.TASKS:
                if any_task_failed:
                    t.append(" [✗]", style=f"bold {ACCENT_RED}")
                elif any_task_running:
                    t.append(" [●]", style=f"bold {ACCENT_CYAN}")

            t.append("\n")

        t.append("─" * 14 + "\n\n", style=BORDER_DIM)

        # Mini resource bars
        cpu_col = color_for_cpu(cpu)
        t.append("CPU  ", style=TEXT_DIM)
        t.append(bar_blocks(cpu, 6), style=cpu_col)
        t.append(f" {cpu:3.0f}%\n", style=cpu_col)

        t.append("MEM  ", style=TEXT_DIM)
        t.append(bar_blocks(mem, 6), style=ACCENT_CYAN)
        t.append(f" {mem:3.0f}%\n", style=ACCENT_CYAN)

        t.append("DSK  ", style=TEXT_DIM)
        dsk_col = ACCENT_AMBER if disk > 80 else ACCENT_GREEN
        t.append(bar_blocks(disk, 6), style=dsk_col)
        t.append(f" {disk:3.0f}%\n\n", style=dsk_col)

        t.append("─" * 16 + "\n", style=BORDER_DIM)
        t.append("  [?] help  [Q] quit", style=TEXT_DIM)

        self.query_one("#sidebar-content", Static).update(t)


# ─── Header widget ─────────────────────────────────────────────────────────────

class HeaderBar(Widget):
    """Top bar with system info and sparklines."""

    def compose(self) -> ComposeResult:
        yield Static("", id="header-content")

    def update_header(
        self,
        cpu: float,
        mem: float,
        cpu_history: list[float],
        mem_history: list[float],
        model: str,
    ) -> None:
        hostname = socket.gethostname()
        kernel_ver = platform.uname().release[:20]
        uptime_secs = int(time.time() - psutil.boot_time())
        h, rem = divmod(uptime_secs, 3600)
        m, s = divmod(rem, 60)
        uptime = f"{h}h{m:02d}m"
        now = time.strftime("%H:%M:%S")

        cpu_spark = sparkline(cpu_history, 10)
        mem_spark = sparkline(mem_history, 10)
        cpu_col = color_for_cpu(cpu)

        t = Text()
        t.append("╔╦╗ MAPPA  ", style=f"bold {ACCENT_CYAN}")
        t.append(f"{hostname}  ", style=TEXT_SECONDARY)
        t.append(f"kernel {kernel_ver}  ", style=TEXT_DIM)
        t.append(f"up {uptime}  ", style=TEXT_DIM)
        t.append(" │ ", style=BORDER_DIM)
        t.append(f"cpu ", style=TEXT_DIM)
        t.append(cpu_spark, style=cpu_col)
        t.append(f" {cpu:.0f}%  ", style=cpu_col)
        t.append(f"mem ", style=TEXT_DIM)
        t.append(mem_spark, style=ACCENT_CYAN)
        t.append(f" {mem:.0f}%  ", style=ACCENT_CYAN)
        t.append(" │ ", style=BORDER_DIM)
        t.append(f"model:{model}  ", style=TEXT_DIM)
        t.append(f"{now}", style=SYNTAX_TIME)

        self.query_one("#header-content", Static).update(t)


# ─── Status bar ───────────────────────────────────────────────────────────────

class StatusBar(Widget):
    DEFAULT_CSS = f"""
    StatusBar {{
        height: 1;
        background: #0F1217;
        border-top: solid #1E2530;
        padding: 0 1;
    }}
    """

    def compose(self) -> ComposeResult:
        yield Static("", id="status-content")

    def update_status(self, module: Module, agent_states: dict[str, bool]) -> None:
        t = Text()
        t.append(f"  {module.value}  ", style=f"bold {ACCENT_CYAN}")
        t.append("│ ", style=BORDER_DIM)

        # Agent status dots
        agent_names = ["health", "intrusion", "process"]
        for name in agent_names:
            running = agent_states.get(name, False)
            dot_col = ACCENT_GREEN if running else ACCENT_RED
            t.append("● ", style=dot_col)
            t.append(f"{name}  ", style=TEXT_DIM)

        t.append("│ ", style=BORDER_DIM)
        # Context keys for current module
        if module == Module.TASKS:
            t.append("Space pause  R retry  D dismiss  Enter detail", style=TEXT_DIM)
        elif module == Module.GRAPH:
            t.append("F5 refresh  F6 prune  F7 export  Enter detail", style=TEXT_DIM)
        else:
            t.append("/  ask mappa  Ctrl+K clear  Tab cycle panes  ? help  Q quit", style=TEXT_DIM)

        self.query_one("#status-content", Static).update(t)


# ─── Alert notification bar ───────────────────────────────────────────────────

class AlertNotification(Widget):
    """Pop-down notification for system-wide alerts."""

    def compose(self) -> ComposeResult:
        yield Static("", id="alert-notif-content")

    def show_alert(self, message: str) -> None:
        self.display = True
        t = Text()
        t.append("⚑  ", style="bold #0A0C0F")
        t.append(message[:80], style="bold #0A0C0F")
        t.append("    [view] [dismiss]", style="#0A0C0F")
        self.query_one("#alert-notif-content", Static).update(t)
        self.app.set_timer(8.0, self.hide_alert)

    def hide_alert(self) -> None:
        self.display = False


# ─── Splash screen ────────────────────────────────────────────────────────────

LOGO_LINES = [
    "  ███╗   ███╗ █████╗ ██████╗ ██████╗  █████╗  ",
    "  ████╗ ████║██╔══██╗██╔══██╗██╔══██╗██╔══██╗ ",
    "  ██╔████╔██║███████║██████╔╝██████╔╝███████║ ",
    "  ██║╚██╔╝██║██╔══██║██╔═══╝ ██╔═══╝ ██╔══██║ ",
    "  ██║ ╚═╝ ██║██║  ██║██║     ██║     ██║  ██║ ",
    "  ╚═╝     ╚═╝╚═╝  ╚═╝╚═╝     ╚═╝     ╚═╝  ╚═╝ ",
]

SPLASH_LABELS = [
    "initialising context kernel...",
    "mounting system observers...",
    "connecting log watchers...",
    "loading AI interface...",
    "mappa is ready.",
]


class SplashScreen(Widget):
    """Startup splash screen with logo and progress bar."""

    def compose(self) -> ComposeResult:
        yield Static("", id="splash-logo")
        yield Static("", id="splash-tagline")
        yield Static("", id="splash-bar")
        yield Static("", id="splash-label")

    async def on_mount(self) -> None:
        await self._run_splash_animation()

    async def _run_splash_animation(self) -> None:
        logo_widget = self.query_one("#splash-logo", Static)
        tagline_widget = self.query_one("#splash-tagline", Static)
        bar_widget = self.query_one("#splash-bar", Static)
        label_widget = self.query_one("#splash-label", Static)

        # Render logo line by line
        logo_built = []
        for line in LOGO_LINES:
            logo_built.append(line)
            logo_widget.update(Text("\n".join(logo_built), style=ACCENT_CYAN))
            await asyncio.sleep(0.1)

        await asyncio.sleep(0.3)

        # Tagline
        tagline = "              map your machine · v0.1.0"
        tagline_widget.update(Text(tagline, style=TEXT_DIM))

        await asyncio.sleep(0.3)

        # Progress bar + labels
        bar_len = 28
        for i, splash_label in enumerate(SPLASH_LABELS):
            label_widget.update(Text(f"  {splash_label}", style=TEXT_DIM))
            fill = min(int((i + 1) / len(SPLASH_LABELS) * bar_len), bar_len)
            bar_str = "█" * fill + "░" * (bar_len - fill)
            bar_widget.update(Text(f"  {bar_str}", style=ACCENT_CYAN))
            await asyncio.sleep(0.3)

        await asyncio.sleep(0.2)
        # Signal app to dismiss splash
        if hasattr(self.app, "_dismiss_splash"):
            self.app._dismiss_splash()


# ─── Main App ─────────────────────────────────────────────────────────────────

class MappaApp(App):
    CSS = MAPPA_CSS
    CSS_PATH = None  # Only use inline CSS, no external file

    BINDINGS = [
        Binding("ctrl+1", "switch_module('REPL')",     "REPL",     show=False),
        Binding("ctrl+2", "switch_module('SYSTEM')",   "SYSTEM",   show=False),
        Binding("ctrl+3", "switch_module('SECURITY')", "SECURITY", show=False),
        Binding("ctrl+4", "switch_module('TASKS')",    "TASKS",    show=False),
        Binding("ctrl+5", "switch_module('GRAPH')",    "GRAPH",    show=False),
        Binding("ctrl+6", "switch_module('EDITOR')",   "EDITOR",   show=False),
        Binding("ctrl+r", "focus_repl",   "Focus REPL", show=False),
        Binding("ctrl+k", "clear_repl",   "Clear REPL", show=False),
        Binding("f5",     "refresh_graph","Refresh graph", show=False),
        Binding("f6",     "prune_graph",  "Prune nodes",   show=False),
        Binding("q",      "quit_app",     "Quit",          show=False),
        Binding("?",      "help_overlay", "Help",          show=False),
    ]

    def __init__(self, **kwargs: Any) -> None:
        super().__init__(**kwargs)
        self.kernel = get_kernel()
        self.bus = get_bus()
        self.router = get_router()
        self.memory = get_memory()

        # Agents
        self.health_agent = HealthAgent(kernel=self.kernel, bus=self.bus)
        self.intrusion_agent = IntrusionAgent(kernel=self.kernel, bus=self.bus)
        self.process_agent = ProcessAgent(kernel=self.kernel, bus=self.bus)
        self.shell_subagent = ShellSubAgent(kernel=self.kernel, bus=self.bus, router=self.router)

        # State
        self._active_module = Module.REPL
        self._alert_count = 0
        self._cpu = 0.0
        self._mem = 0.0
        self._disk = 0.0
        self._cpu_history: list[float] = []
        self._mem_history: list[float] = []
        self._splash_done = False
        self._event_task: asyncio.Task | None = None
        self._header_task: asyncio.Task | None = None
        self._context_task: asyncio.Task | None = None
        self._pending_secret_input: asyncio.Future[str] | None = None

    def compose(self) -> ComposeResult:
        yield SplashScreen(id="splash")

    def _dismiss_splash(self) -> None:
        """Called by splash screen when animation completes."""
        self._splash_done = True
        self.set_timer(0.05, self._build_main_layout)

    async def _build_main_layout(self) -> None:
        """Replace splash with full layout."""
        splash = self.query_one("#splash", SplashScreen)
        await splash.remove()

        # Build layout
        await self.mount(HeaderBar(id="header-bar"))
        await self.mount(AlertNotification(id="alert-notification"))

        # Main content area
        main = Horizontal(id="main-content")
        main.styles.border = None
        await self.mount(main)

        sidebar = Sidebar(id="sidebar")
        await main.mount(sidebar)

        primary = Container(id="primary-pane")
        primary.styles.border = None
        await main.mount(primary)

        context_pane = Container(id="context-pane-container")
        context_pane.styles.border = None
        await main.mount(context_pane)

        # Mount panes (REPL always present; others swapped)
        repl = ReplPane(id="repl-pane")
        await primary.mount(repl)
        repl.set_slash_commands(SLASH_COMMANDS)

        # Health pane (for SYSTEM module)
        health = HealthPane(id="health-pane")
        health.display = False
        await primary.mount(health)

        # Alert pane (for SECURITY module)
        alert = AlertPane(id="alert-pane")
        alert.display = False
        await primary.mount(alert)

        # Task pane
        task = TaskPane(id="task-pane")
        task.display = False
        await primary.mount(task)

        # Graph pane
        graph = GraphPane(kernel=self.kernel, id="graph-pane")
        graph.display = False
        await primary.mount(graph)

        # Context detail pane
        ctx_detail = Static(
            Text("  Select a row to see details.", style=TEXT_DIM),
            id="context-detail",
        )
        await context_pane.mount(ctx_detail)

        # Status bar
        await self.mount(StatusBar(id="status-bar"))

        # Start agents and event listeners
        await self._start_agents()
        self._event_task = asyncio.create_task(self._event_loop())
        self._header_task = asyncio.create_task(self._header_loop())
        self._context_task = asyncio.create_task(self._context_loop())

        # Initial sidebar render
        self._update_sidebar()
        self._update_status()
        await self._update_context_memory_panel()

        # Finalize
        self.set_timer(0.1, self.action_focus_repl)

    async def _start_agents(self) -> None:
        await self.memory.open()
        await self.health_agent.start()
        await self.intrusion_agent.start()
        await self.process_agent.start()

    async def _event_loop(self) -> None:
        """Drain the global event bus and dispatch to TUI components."""
        q = self.bus.subscribe_all()
        while True:
            try:
                event: Event = await asyncio.wait_for(q.get(), timeout=1.0)
                await self._dispatch_event(event)
            except asyncio.TimeoutError:
                continue
            except asyncio.CancelledError:
                break
            except Exception:
                pass

    async def _dispatch_event(self, event: Event) -> None:
        kind = event.kind

        if kind == EventKind.HEALTH_UPDATE:
            s = event.payload
            self._cpu = s.get("cpu_percent", 0)
            self._mem = s.get("mem_percent", 0)
            self._disk = s.get("disk_percent", 0)
            self._cpu_history = s.get("cpu_history", [])
            self._mem_history = s.get("mem_history", [])
            self._update_sidebar()
            # Update health pane if visible
            try:
                hp = self.query_one("#health-pane", HealthPane)
                if hp.display:
                    hp.update_snapshot(s)
            except Exception:
                pass

        elif kind in (EventKind.INTRUSION_SIGNAL, EventKind.PROCESS_ANOMALY, EventKind.FILE_CHANGED):
            self._alert_count += 1
            self._update_sidebar()
            # Feed to alert pane
            try:
                ap = self.query_one("#alert-pane", AlertPane)
                ap.add_event(event)
            except Exception:
                pass
            # Show notification bar
            try:
                notif = self.query_one("#alert-notification", AlertNotification)
                severity = event.severity
                msg = event.payload.get("message", f"{kind.value}: {event.payload.get('event_type', '')}")
                if severity in ("critical", "high"):
                    notif.show_alert(f"[{severity.upper()}] {msg}")
            except Exception:
                pass

        elif kind == EventKind.KERNEL_NODE_ADDED:
            # Refresh graph if visible
            try:
                gp = self.query_one("#graph-pane", GraphPane)
                if gp.display:
                    await gp.refresh_graph()
            except Exception:
                pass

    async def _header_loop(self) -> None:
        """Update header bar every 2 seconds."""
        while True:
            try:
                hb = self.query_one("#header-bar", HeaderBar)
                hb.update_header(
                    self._cpu, self._mem,
                    self._cpu_history, self._mem_history,
                    self.router.describe_backend(),
                )
            except Exception:
                pass
            await asyncio.sleep(2.0)

    async def _context_loop(self) -> None:
        """Refresh the context memory pane with plain-language summaries."""
        while True:
            try:
                await self._update_context_memory_panel()
            except asyncio.CancelledError:
                break
            except Exception:
                pass
            await asyncio.sleep(2.5)

    def _describe_node(self, node) -> str:
        base = f"{node.type}: {node.name}"
        if node.type == "process":
            base = f"process seen: {node.name}"
        elif node.type == "file":
            base = f"file touched: {node.name}"
        elif node.type == "event":
            base = f"event: {node.name}"
        elif node.type == "task":
            base = f"task: {node.name}"
        elif node.type == "user":
            base = f"user activity: {node.name}"
        elif node.type == "config":
            base = f"config seen: {node.name}"
        elif node.type == "log":
            base = f"log signal: {node.name}"

        if node.flagged:
            base += " [alert]"
        elif node.stale:
            base += " [older]"
        return base

    async def _update_context_memory_panel(self) -> None:
        try:
            panel = self.query_one("#context-detail", Static)
        except Exception:
            return

        nodes = await self.kernel.all_nodes()
        edges = await self.kernel.edges()
        token_est = await self.kernel.estimate_tokens()
        history = self.kernel.get_history(last_n=6)

        active_nodes = [n for n in nodes if not n.stale]
        flagged_nodes = [n for n in nodes if n.flagged]
        stale_nodes = [n for n in nodes if n.stale]
        relation_counts = Counter(str(e.get("relation", "related_to")) for e in edges)
        recent_nodes = sorted(nodes, key=lambda n: n.updated_at, reverse=True)[:5]

        t = Text()
        t.append(" WHAT MAPPA REMEMBERS\n", style=f"bold {ACCENT_CYAN}")
        t.append(" ───────────────────────────\n", style=BORDER_DIM)

        if not nodes:
            t.append("\n", style=TEXT_DIM)
            t.append(" No memory yet.\n", style=TEXT_DIM)
            t.append(" Ask a question or run a check,\n", style=TEXT_DIM)
            t.append(" then this panel will explain\n", style=TEXT_DIM)
            t.append(" what Mappa learned.\n", style=TEXT_DIM)
            panel.update(t)
            return

        t.append(" Summary\n", style=TEXT_SECONDARY)
        t.append(f" • Active facts: {len(active_nodes)}\n", style=TEXT_PRIMARY)
        t.append(f" • Connections: {len(edges)}\n", style=TEXT_PRIMARY)
        t.append(f" • Memory load: ~{token_est} tokens\n", style=color_for_tokens(token_est))

        t.append("\n Attention\n", style=TEXT_SECONDARY)
        if flagged_nodes:
            t.append(f" • Alerts in memory: {len(flagged_nodes)}\n", style=ACCENT_RED)
            for node in flagged_nodes[:2]:
                t.append(f"   - {node.name[:23]}\n", style=ACCENT_RED)
        else:
            t.append(" • No active alerts\n", style=ACCENT_GREEN)
        if stale_nodes:
            t.append(f" • Older facts: {len(stale_nodes)}\n", style=ACCENT_AMBER)

        t.append("\n Recent memory\n", style=TEXT_SECONDARY)
        for node in recent_nodes:
            t.append(f" • {self._describe_node(node)[:28]}\n", style=TEXT_DIM if node.stale else TEXT_PRIMARY)

        t.append("\n Relationships\n", style=TEXT_SECONDARY)
        if relation_counts:
            for rel, count in relation_counts.most_common(2):
                t.append(f" • {rel}: {count}\n", style=TEXT_DIM)
        else:
            t.append(" • No links yet\n", style=TEXT_DIM)

        t.append("\n Last interaction\n", style=TEXT_SECONDARY)
        last_user = next((m.get("content", "") for m in reversed(history) if m.get("role") == "user"), "")
        if last_user:
            t.append(f" • You asked: {last_user[:24]}\n", style=TEXT_PRIMARY)
        else:
            t.append(" • No user prompts yet\n", style=TEXT_DIM)

        t.append("\n Tip\n", style=TEXT_SECONDARY)
        t.append(" • Press Ctrl+5 for graph view\n", style=TEXT_DIM)
        t.append("   with full technical detail.\n", style=TEXT_DIM)

        panel.update(t)

    # ── REPL handler ────────────────────────────────────────────────────────

    def _show_command_reference(self, repl: ReplPane) -> None:
        repl._log.write(Text("", style=TEXT_DIM))
        repl._log.write(Text("┌─ slash commands ───────────────────────────────", style=BORDER_DIM))

        rows = [
            ("/commands", "show this command list"),
            ("/help", "show this command list"),
            ("/clear", "clear REPL output"),
            ("/status", "show backend + model config"),
            ("/run <intent>", "run shell planner + TODO + task updates"),
            ("/backend", "show backend + key state"),
            ("/backend gemini|groq|ollama|toggle", "switch AI backend"),
            ("/backend key <api_key>", "set key for active cloud backend"),
            ("/backend key clear", "clear key for active cloud backend"),
            ("/model", "show active model config"),
            ("/model set <name>", "set model for active backend"),
            ("/model gemini <name>", "set Gemini model"),
            ("/model groq <name>", "set Groq model"),
            ("/model ollama <name>", "set Ollama model"),
        ]

        for cmd, desc in rows:
            repl._log.write(
                Text.assemble(
                    ("│ ", BORDER_DIM),
                    (f"{cmd:<30}", ACCENT_CYAN),
                    (desc, TEXT_DIM),
                )
            )

        repl._log.write(Text("└────────────────────────────────────────────────", style=BORDER_DIM))
        repl._log.write(Text("", style=TEXT_DIM))

    def _show_status(self, repl: ReplPane) -> None:
        state = self.router.get_backend_state()
        repl._log.write(Text("", style=TEXT_DIM))
        repl._log.write(Text("┌─ runtime status ───────────────────────────────", style=BORDER_DIM))
        repl._log.write(
            Text.assemble(
                ("│ backend: ", TEXT_DIM),
                (str(state["backend"]), ACCENT_CYAN),
                ("  model: ", TEXT_DIM),
                (self.router.get_model(), ACCENT_CYAN),
            )
        )
        repl._log.write(
            Text.assemble(
                ("│ gemini model: ", TEXT_DIM),
                (str(state["gemini_model"]), TEXT_SECONDARY),
            )
        )
        repl._log.write(
            Text.assemble(
                ("│ groq model: ", TEXT_DIM),
                (str(state["groq_model"]), TEXT_SECONDARY),
            )
        )
        repl._log.write(
            Text.assemble(
                ("│ ollama model: ", TEXT_DIM),
                (str(state["ollama_model"]), TEXT_SECONDARY),
                ("  host: ", TEXT_DIM),
                (str(state["ollama_host"]), TEXT_SECONDARY),
            )
        )
        repl._log.write(
            Text.assemble(
                ("│ gemini key: ", TEXT_DIM),
                ("set" if bool(state["has_gemini_key"]) else "not set", ACCENT_GREEN if bool(state["has_gemini_key"]) else ACCENT_AMBER),
                ("  env: ", TEXT_DIM),
                (str(state["api_key_env"]), TEXT_SECONDARY),
            )
        )
        repl._log.write(
            Text.assemble(
                ("│ groq key: ", TEXT_DIM),
                ("set" if bool(state["has_groq_key"]) else "not set", ACCENT_GREEN if bool(state["has_groq_key"]) else ACCENT_AMBER),
                ("  env: ", TEXT_DIM),
                (str(state["groq_api_key_env"]), TEXT_SECONDARY),
            )
        )
        repl._log.write(Text("└────────────────────────────────────────────────", style=BORDER_DIM))
        repl._log.write(Text("", style=TEXT_DIM))

    async def _handle_model_command(self, text: str, repl: ReplPane) -> bool:
        parts = text.strip().split()
        if not parts or parts[0] != "/model":
            return False

        if len(parts) == 1 or parts[1].lower() in {"show", "status"}:
            self._show_status(repl)
            return True

        try:
            if parts[1].lower() == "set":
                if len(parts) < 3:
                    repl.show_inline_alert("usage: /model set <name>", "warn")
                    return True
                model_name = text.split(" ", 2)[2].strip()
                backend = self.router.get_backend()
                self.router.set_model(model_name, backend=backend)
                repl.show_inline_alert(f"{backend} model set to {model_name}", "info")
                return True

            target = parts[1].lower()
            if target in {"gemini", "groq", "ollama", "cloud", "local"}:
                if len(parts) < 3:
                    repl.show_inline_alert("usage: /model gemini <name> | /model groq <name> | /model ollama <name>", "warn")
                    return True
                model_name = text.split(" ", 2)[2].strip()
                if target in {"gemini", "cloud"}:
                    backend = "gemini"
                elif target == "groq":
                    backend = "groq"
                else:
                    backend = "ollama"
                self.router.set_model(model_name, backend=backend)
                repl.show_inline_alert(f"{backend} model set to {model_name}", "info")
                return True

            model_name = text.split(" ", 1)[1].strip()
            if not model_name:
                repl.show_inline_alert("usage: /model set <name>", "warn")
                return True
            backend = self.router.get_backend()
            self.router.set_model(model_name, backend=backend)
            repl.show_inline_alert(f"{backend} model set to {model_name}", "info")
            return True
        except Exception as exc:
            repl.show_inline_alert(str(exc), "warn")
            return True

    async def _handle_slash_command(self, text: str, repl: ReplPane) -> bool:
        cleaned = text.strip()
        if not cleaned.startswith("/"):
            return False

        if cleaned in {"/commands", "/help", "/?"}:
            self._show_command_reference(repl)
            return True

        if cleaned == "/status":
            self._show_status(repl)
            return True

        if cleaned == "/clear":
            self.action_clear_repl()
            return True

        if cleaned.startswith("/run"):
            parts = cleaned.split(" ", 1)
            if len(parts) < 2 or not parts[1].strip():
                repl.show_inline_alert("usage: /run <intent>", "warn")
                return True
            await self._handle_shell_intent(parts[1].strip(), repl)
            return True

        if await self._handle_backend_command(cleaned, repl):
            return True

        if await self._handle_model_command(cleaned, repl):
            return True

        repl.show_inline_alert("unknown slash command. use /commands", "warn")
        return True

    def _looks_like_shell_intent(self, text: str) -> bool:
        content = text.strip()
        if not content:
            return False

        if content.startswith("!"):
            return True

        lowered = content.lower()
        shell_markers = (" | ", " && ", " || ", "sudo ", "$()", "`", ";")
        if any(marker in content for marker in shell_markers):
            return True

        shell_starts = (
            "run ", "check ", "list ", "show ", "find ", "search ",
            "audit ", "scan ", "restart ", "start ", "stop ", "kill ",
            "tail ", "grep ", "install ", "uninstall ", "update ",
            "fix ", "diagnose ", "inspect ", "monitor ", "clean ",
            "remove ", "create ", "delete ", "chmod ", "chown ",
            "cat ", "ls ", "ps ", "df ", "du ", "ss ", "netstat ",
            "systemctl ", "journalctl ", "apt ", "dnf ", "pacman ",
            "pip ", "npm ", "docker ", "kubectl ",
        )
        return lowered.startswith(shell_starts)

    def _sync_plan_to_task_pane(self, plan: dict[str, Any]) -> None:
        try:
            tp = self.query_one("#task-pane", TaskPane)
        except Exception:
            return

        commands = plan.get("commands", []) if isinstance(plan, dict) else []
        tasks: list[Task] = []
        for idx, step in enumerate(commands, start=1):
            command = ""
            explanation = ""
            if isinstance(step, dict):
                command = str(step.get("command", "")).strip()
                explanation = str(step.get("explanation", "")).strip()
            desc = explanation or command or f"step {idx}"
            depends_on = f"step-{idx-1}" if idx > 1 else None
            tasks.append(
                Task(
                    id=f"step-{idx}",
                    description=desc[:64],
                    status=TaskStatus.QUEUED,
                    depends_on=depends_on,
                )
            )

        tp.set_tasks(tasks)
        self._update_sidebar()

    def _ensure_task_row(self, step_idx: int, command: str) -> str:
        task_id = f"step-{step_idx}"
        try:
            tp = self.query_one("#task-pane", TaskPane)
            if all(t.id != task_id for t in tp._tasks):
                tp.add_task(Task(id=task_id, description=command[:64], status=TaskStatus.QUEUED))
        except Exception:
            pass
        return task_id

    async def _handle_shell_intent(self, text: str, repl: ReplPane) -> None:
        intent = text.strip()
        if intent.startswith("!"):
            intent = intent[1:].strip()
        if not intent:
            repl.show_inline_alert("no shell intent provided", "warn")
            return

        repl.start_thinking()
        start = time.time()

        def on_plan(plan: dict[str, Any]) -> None:
            commands: list[str] = []
            thoughts: list[str] = []

            overall = str(plan.get("overall_explanation", "")).strip()
            if overall:
                thoughts.append(f"plan: {overall}")

            for step in plan.get("commands", []):
                if isinstance(step, dict):
                    command = str(step.get("command", "")).strip()
                    explanation = str(step.get("explanation", "")).strip()
                    if command:
                        commands.append(command)
                    if explanation:
                        thoughts.append(explanation)
            repl.stop_thinking()
            repl.show_todo_plan(commands, adaptive=bool(plan.get("adaptive", False)))
            repl.show_model_thinking(thoughts, title="model thinking")
            self._sync_plan_to_task_pane(plan)

        def on_step_start(idx: int, command: str) -> None:
            task_id = self._ensure_task_row(idx, command)
            try:
                tp = self.query_one("#task-pane", TaskPane)
                tp.update_task(task_id, TaskStatus.RUNNING)
            except Exception:
                pass
            self._update_sidebar()

        def on_step_done(idx: int, step: dict[str, Any]) -> None:
            task_id = self._ensure_task_row(idx, str(step.get("command", "")).strip() or f"step {idx}")
            failed = bool(step.get("exit_code", 0) != 0)
            timed_out = bool(step.get("timed_out", False))
            sudo_required = bool(step.get("requires_sudo_password", False))
            status = TaskStatus.FAILED if (failed or timed_out or sudo_required) else TaskStatus.DONE

            try:
                tp = self.query_one("#task-pane", TaskPane)
                error = None
                if status == TaskStatus.FAILED:
                    if sudo_required:
                        error = "sudo password required"
                    elif timed_out:
                        error = "timed out"
                    else:
                        error = f"exit={step.get('exit_code', -1)}"
                tp.update_task(task_id, status, error=error)
            except Exception:
                pass

            repl.show_exec_frame(
                command=str(step.get("command", "")),
                stdout=str(step.get("stdout", "")),
                stderr=str(step.get("stderr", "")),
                exit_code=int(step.get("exit_code", -1)),
                timed_out=timed_out,
                requires_sudo_password=sudo_required,
            )
            self._update_sidebar()

        async def _run_shell_once(sudo_password: str | None = None) -> dict[str, Any]:
            return await self.shell_subagent.run_with_details(
                intent,
                sudo_password=sudo_password,
                on_plan=on_plan,
                on_step_start=on_step_start,
                on_step_done=on_step_done,
            )

        try:
            details = await _run_shell_once()
        except Exception as exc:
            repl.stop_thinking()
            repl.show_inline_alert(str(exc), "warn")
            return

        needs_sudo_password = any(bool(step.get("requires_sudo_password", False)) for step in details.get("steps", []))
        if needs_sudo_password:
            password = await self._prompt_secret_input(
                repl,
                placeholder="enter sudo password",
                hint="sudo password required - enter password and press Enter",
            )
            if not password:
                repl.stop_thinking()
                repl.show_inline_alert("sudo password entry cancelled", "warn")
                return

            repl.show_inline_alert("retrying with sudo password", "info")
            repl.start_thinking()
            try:
                details = await _run_shell_once(password)
            except Exception as exc:
                repl.stop_thinking()
                repl.show_inline_alert(str(exc), "warn")
                return

        repl.stop_thinking()
        analysis = str(details.get("analysis", "")).strip() or "No analysis returned."
        elapsed = time.time() - start

        execution_thoughts: list[str] = []
        for step in details.get("steps", []):
            if isinstance(step, dict):
                reasoning = str(step.get("reasoning", "")).strip()
                if reasoning:
                    execution_thoughts.append(reasoning)

        if execution_thoughts:
            repl.show_model_thinking(execution_thoughts, title="model thinking (execution)")

        repl.begin_ai_response()
        repl.end_ai_response(analysis, elapsed, max(1, len(analysis.split())))

        if bool(details.get("failed", False)):
            repl.show_inline_alert("one or more shell steps failed", "warn")

    async def _prompt_secret_input(self, repl: ReplPane, *, placeholder: str, hint: str) -> str:
        if self._pending_secret_input and not self._pending_secret_input.done():
            return ""

        loop = asyncio.get_running_loop()
        fut: asyncio.Future[str] = loop.create_future()
        self._pending_secret_input = fut
        repl.set_secret_mode(True, placeholder=placeholder)
        repl.show_inline_alert(hint, "warn")

        try:
            value = await fut
            return value.strip()
        finally:
            repl.set_secret_mode(False)
            self._pending_secret_input = None

    async def _handle_backend_command(self, text: str, repl: ReplPane) -> bool:
        parts = text.strip().split()
        if not parts or parts[0] != "/backend":
            return False

        if len(parts) == 1:
            self._show_status(repl)
            return True

        subcmd = parts[1].lower()
        if subcmd == "toggle":
            current = self.router.get_backend()
            if current == "gemini":
                target = "groq"
            elif current == "groq":
                target = "ollama"
            else:
                target = "gemini"
            new_backend = self.router.set_backend(target)
            repl.show_inline_alert(f"backend switched to {new_backend}", "info")
            return True

        if subcmd in {"gemini", "groq", "ollama", "cloud", "local"}:
            new_backend = self.router.set_backend(subcmd)
            repl.show_inline_alert(f"backend switched to {new_backend}", "info")
            return True

        if subcmd == "key":
            target_backend = self.router.get_backend()
            if len(parts) >= 3 and parts[2].lower() == "clear":
                try:
                    cleared = self.router.clear_api_key(target_backend)
                    repl.show_inline_alert(f"{cleared} api key cleared", "info")
                except Exception as exc:
                    repl.show_inline_alert(str(exc), "warn")
                return True

            key_value = ""
            if len(parts) >= 4 and parts[2].lower() == "set":
                key_value = text.split(" ", 3)[3].strip()
            elif len(parts) >= 3:
                key_value = text.split(" ", 2)[2].strip()

            if not key_value:
                repl.show_inline_alert("usage: /backend key <api_key> | /backend key clear", "warn")
                return True

            try:
                updated = self.router.set_api_key(key_value, backend=target_backend)
                repl.show_inline_alert(f"{updated} api key updated for this session", "info")
            except Exception as exc:
                repl.show_inline_alert(str(exc), "warn")
            return True

        repl.show_inline_alert(
            "usage: /backend [gemini|groq|ollama|toggle] | /backend key <api_key> | /backend key clear",
            "warn",
        )
        return True

    async def on_repl_submit(self, text: str) -> None:
        """Called when user submits a REPL command."""
        try:
            repl = self.query_one("#repl-pane", ReplPane)
        except Exception:
            return

        if self._pending_secret_input and not self._pending_secret_input.done():
            self._pending_secret_input.set_result(text)
            return

        if await self._handle_slash_command(text, repl):
            return

        if self._looks_like_shell_intent(text):
            await self._handle_shell_intent(text, repl)
            return

        repl.start_thinking()
        full_response: list[str] = []
        start = time.time()
        token_count = 0

        try:
            async for token in self.router.ask(text):
                full_response.append(token)
                token_count += 1
        except Exception as exc:
            repl.stop_thinking()
            repl.show_inline_alert(str(exc), "warn")
            return

        repl.stop_thinking()
        elapsed = time.time() - start
        full_text = "".join(full_response)
        repl.begin_ai_response()
        repl.end_ai_response(full_text, elapsed, token_count * 4)  # rough tok est

        # Refresh graph pane after any REPL interaction
        try:
            gp = self.query_one("#graph-pane", GraphPane)
            if gp.display:
                await gp.refresh_graph()
        except Exception:
            pass

    # ── Module switching ──────────────────────────────────────────────────────

    def action_switch_module(self, module_name: str) -> None:
        try:
            module = Module(module_name)
        except ValueError:
            return
        self._active_module = module
        self._show_module(module)

    def _show_module(self, module: Module) -> None:
        """Show the correct primary pane for the given module."""
        pane_map = {
            Module.REPL:     "#repl-pane",
            Module.SYSTEM:   "#health-pane",
            Module.SECURITY: "#alert-pane",
            Module.TASKS:    "#task-pane",
            Module.GRAPH:    "#graph-pane",
            Module.EDITOR:   None,  # Coming soon
        }
        for m, selector in pane_map.items():
            if selector:
                try:
                    w = self.query_one(selector)
                    w.display = (m == module)
                except Exception:
                    pass

        self._update_sidebar()
        self._update_status()

        # Special actions on switch
        if module == Module.GRAPH:
            gp = self.query_one("#graph-pane", GraphPane)
            self.set_timer(0.05, gp.refresh_graph)
        elif module == Module.REPL:
            self.set_timer(0.05, self.action_focus_repl)

    # ── Sidebar / status ──────────────────────────────────────────────────────

    def _update_sidebar(self) -> None:
        try:
            sb = self.query_one("#sidebar", Sidebar)
            any_running = any(
                t.status == TaskStatus.RUNNING
                for t in self._get_tasks()
            )
            any_failed = any(
                t.status == TaskStatus.FAILED
                for t in self._get_tasks()
            )
            sb.render_sidebar(
                self._active_module,
                self._cpu, self._mem, self._disk,
                self._alert_count,
                any_running, any_failed,
            )
        except Exception:
            pass

    def _update_status(self) -> None:
        try:
            sb = self.query_one("#status-bar", StatusBar)
            agent_states = {
                "health":    self.health_agent.is_running,
                "intrusion": self.intrusion_agent.is_running,
                "process":   self.process_agent.is_running,
            }
            sb.update_status(self._active_module, agent_states)
        except Exception:
            pass

    def _get_tasks(self) -> list[Task]:
        try:
            tp = self.query_one("#task-pane", TaskPane)
            return tp._tasks
        except Exception:
            return []

    # ── Actions ───────────────────────────────────────────────────────────────

    def action_focus_repl(self) -> None:
        try:
            inp = self.query_one("#repl-input", Input)
            inp.focus()
        except Exception:
            pass

    def action_clear_repl(self) -> None:
        try:
            repl = self.query_one("#repl-pane", ReplPane)
            repl.clear()
        except Exception:
            pass

    async def action_refresh_graph(self) -> None:
        try:
            gp = self.query_one("#graph-pane", GraphPane)
            await gp.refresh_graph()
        except Exception:
            pass

    async def action_prune_graph(self) -> None:
        count = await self.kernel.prune_stale()
        try:
            repl = self.query_one("#repl-pane", ReplPane)
            repl.show_inline_alert(f"Pruned {count} stale nodes from context kernel.", "info")
        except Exception:
            pass
        await self.action_refresh_graph()

    def action_quit_app(self) -> None:
        self.exit()

    def action_help_overlay(self) -> None:
        # Show help in REPL
        try:
            repl = self.query_one("#repl-pane", ReplPane)
            repl._log.write(Text.assemble(
                ("┌──────────────── mappa · keybindings ────────────────┐\n", "#2D3748"),
                ("│  Ctrl+1 REPL   Ctrl+2 System  Ctrl+3 Security       │\n", "#8899AA"),
                ("│  Ctrl+4 Tasks  Ctrl+5 Graph   Ctrl+6 Editor         │\n", "#8899AA"),
                ("│  /  ask mappa   Ctrl+K clear   Tab cycle panes       │\n", "#8899AA"),
                ("│  Space pause    R retry         D dismiss            │\n", "#8899AA"),
                ("│  F5 refresh    F6 prune         F7 export JSON       │\n", "#8899AA"),
                ("│             press ? or Esc to close                  │\n", "#8899AA"),
                ("└─────────────────────────────────────────────────────┘\n", "#2D3748"),
            ))
        except Exception:
            pass

    async def on_unmount(self) -> None:
        await self.health_agent.stop()
        await self.intrusion_agent.stop()
        await self.process_agent.stop()
        if self._event_task:
            self._event_task.cancel()
        if self._header_task:
            self._header_task.cancel()
        if self._context_task:
            self._context_task.cancel()
        await self.memory.close()
