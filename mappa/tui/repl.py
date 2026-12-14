"""
tui/repl.py — AI REPL pane (input + RichLog).

Renders user input, AI streaming responses with the AI speech block,
and command execution frames per the UI.md spec.
"""

from __future__ import annotations

import asyncio
from typing import Any

from rich.text import Text
from textual.app import ComposeResult
from textual.containers import Horizontal
from textual.widget import Widget
from textual.widgets import Input, RichLog, Static

from mappa.tui.theme import (
    ACCENT_CYAN,
    ACCENT_VIOLET,
    ACCENT_AMBER,
    ACCENT_RED,
    TEXT_PRIMARY,
    TEXT_SECONDARY,
    TEXT_DIM,
    BORDER_MID,
    SYNTAX_CMD,
    BG_PANEL,
)


THINKING_FRAMES = ["╔╦╗ ·  ", "╔╦╗  · ", "╔╦╗   ·", "╔╦╗ · · ·"]


class ReplPane(Widget):
    """
    The AI REPL — always-accessible input bar.

    Exposes an on_submit coroutine callback that the app wires to the router.
    """

    DEFAULT_CSS = f"""
    ReplPane {{
        height: 100%;
        width: 100%;
        background: {BG_PANEL};
        border-top: solid {BORDER_MID};
        padding: 0;
        margin: 0;
    }}
    ReplPane > #repl-log {{
        height: 1fr;
        min-height: 4;
        width: 100%;
        background: {BG_PANEL};
        border: none;
        padding: 0 1;
    }}
    ReplPane > #slash-hint {{
        height: 1;
        width: 100%;
        background: {BG_PANEL};
        color: {TEXT_DIM};
        padding: 0 1;
        content-align: left middle;
    }}
    ReplPane > #input-row {{
        height: 3;
        width: 100%;
        layout: horizontal;
        background: {BG_PANEL};
        border-top: solid {BORDER_MID};
        padding: 0 1;
        align: left middle;
    }}
    ReplPane > #input-row > Input {{
        width: 1fr;
        background: {BG_PANEL};
        color: {TEXT_PRIMARY};
        border: none;
        padding: 0 0;
        height: 1;
    }}
    ReplPane > #input-row > #prompt-label {{
        width: 3;
        height: 1;
        color: {ACCENT_CYAN};
        content-align: left middle;
    }}
    ReplPane > #input-row > #thinking-label {{
        width: 22;
        height: 1;
        color: {TEXT_DIM};
        content-align: right middle;
    }}
    """

    def __init__(self, **kwargs: Any) -> None:
        super().__init__(**kwargs)
        self.history: list[str] = []
        self._history_idx: int = -1
        self._slash_commands: list[str] = []
        self._slash_matches: list[str] = []
        self._slash_cycle_idx: int = -1
        self._last_slash_query: str = ""
        self._secret_mode: bool = False
        self._default_placeholder = "ask mappa anything…"
        self._streaming: bool = False
        self._thinking_task: asyncio.Task | None = None
        self._thinking_frame = 0
        self._accumulated: list[str] = []
        self._ai_stream_open: bool = False
        self._line_buffer: str = ""

    def compose(self) -> ComposeResult:
        yield RichLog(id="repl-log", highlight=True, markup=True, wrap=True)
        yield Static("", id="slash-hint")
        with Horizontal(id="input-row"):
            yield Static("> ", id="prompt-label")
            yield Input(placeholder="ask mappa anything…", id="repl-input")
            yield Static("", id="thinking-label")

    def on_mount(self) -> None:
        self._log = self.query_one("#repl-log", RichLog)
        self._input = self.query_one("#repl-input", Input)
        self._slash_hint = self.query_one("#slash-hint", Static)
        self._thinking_label = self.query_one("#thinking-label", Static)

        # Welcome message
        self._log.write(
            Text.assemble(
                (" ╷\n", f"{ACCENT_VIOLET}"),
                (" │  ", f"{ACCENT_VIOLET}"),
                (
                    "Mappa is ready. Ask anything about your system.\n",
                    f"italic {ACCENT_CYAN}",
                ),
                (" ╵", f"{ACCENT_VIOLET}"),
            )
        )

    def on_input_submitted(self, event: Input.Submitted) -> None:
        text = event.value.strip()
        if not text:
            return
        self._input.value = ""
        self._reset_slash_hint()
        if self._secret_mode:
            self._log.write(
                Text.assemble(("> ", ACCENT_CYAN), ("[hidden input]", TEXT_DIM))
            )
        else:
            self.history.append(text)
            self._history_idx = -1
            # Echo user turn
            self._log.write(
                Text.assemble(
                    ("> ", ACCENT_CYAN),
                    (text, TEXT_PRIMARY),
                )
            )
        asyncio.create_task(self._handle_submit(text))

    def on_input_changed(self, event: Input.Changed) -> None:
        if self._streaming or self._secret_mode:
            return
        self._update_slash_hint(event.value)

    def set_slash_commands(self, commands: list[str]) -> None:
        normalized = [c.strip() for c in commands if isinstance(c, str) and c.strip().startswith("/")]
        self._slash_commands = sorted(set(normalized))
        self._reset_slash_hint()

    def _reset_slash_hint(self) -> None:
        self._slash_matches = []
        self._slash_cycle_idx = -1
        self._last_slash_query = ""
        self._slash_hint.update("")

    def _update_slash_hint(self, raw_value: str) -> None:
        query = raw_value.strip()
        if not query.startswith("/"):
            self._reset_slash_hint()
            return

        matches = [cmd for cmd in self._slash_commands if cmd.startswith(query)]
        if not matches:
            self._slash_matches = []
            self._slash_cycle_idx = -1
            self._last_slash_query = query
            self._slash_hint.update(Text.assemble(("no command", ACCENT_AMBER)))
            return

        if query != self._last_slash_query:
            self._slash_cycle_idx = 0
        self._last_slash_query = query
        self._slash_matches = matches

        top = "  ".join(matches[:2])
        if len(matches) > 2:
            top += f"  +{len(matches)-2}"
        self._slash_hint.update(Text.assemble(("tab ", TEXT_DIM), (top, ACCENT_CYAN)))

    def _autocomplete_slash(self, *, cycle: bool) -> bool:
        query = self._input.value.strip()
        if not query.startswith("/"):
            return False

        if query != self._last_slash_query:
            self._update_slash_hint(self._input.value)

        if not self._slash_matches:
            return False

        if cycle and len(self._slash_matches) > 1:
            self._slash_cycle_idx = (self._slash_cycle_idx + 1) % len(self._slash_matches)
        elif self._slash_cycle_idx < 0:
            self._slash_cycle_idx = 0

        chosen = self._slash_matches[self._slash_cycle_idx]
        self._input.value = chosen
        self._input.cursor_position = len(chosen)
        self._update_slash_hint(chosen)
        return True

    def set_secret_mode(self, enabled: bool, placeholder: str | None = None) -> None:
        """Toggle hidden input mode for sensitive values like sudo passwords."""
        self._secret_mode = enabled
        try:
            self._input.password = enabled
        except Exception:
            pass
        if enabled:
            self._input.placeholder = placeholder or "secure input"
        else:
            self._input.placeholder = self._default_placeholder

    async def _handle_submit(self, text: str) -> None:
        """Wire this to the router via the app's submit handler."""
        if hasattr(self.app, "on_repl_submit"):
            await self.app.on_repl_submit(text)

    def start_thinking(self) -> None:
        """Show the AI thinking animation."""
        self.stop_thinking()
        self._streaming = True
        self._thinking_frame = 0
        self._thinking_label.update(
            Text.assemble(("thinking ", TEXT_DIM), (THINKING_FRAMES[0], ACCENT_VIOLET))
        )
        self._thinking_task = asyncio.get_event_loop().create_task(
            self._animate_thinking()
        )

    async def _animate_thinking(self) -> None:
        while self._streaming:
            frame = THINKING_FRAMES[self._thinking_frame % len(THINKING_FRAMES)]
            self._thinking_label.update(
                Text.assemble(("thinking ", TEXT_DIM), (frame, ACCENT_VIOLET))
            )
            self._thinking_frame += 1
            await asyncio.sleep(0.22)

    def stop_thinking(self) -> None:
        self._streaming = False
        if self._thinking_task:
            self._thinking_task.cancel()
            self._thinking_task = None
        self._thinking_label.update("")

    def begin_ai_response(self) -> None:
        """Start an AI speech block."""
        self.stop_thinking()
        if self._ai_stream_open:
            self._log.write(
                "┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄\n", style=f"{ACCENT_VIOLET}50"
            )
        self._log.write("")
        self._log.write(Text(" ╷", style=ACCENT_VIOLET))
        self._accumulated = []
        self._line_buffer = ""
        self._ai_stream_open = True

    def stream_token(self, token: str) -> None:
        """Stream token-by-token output by flushing completed lines."""
        if not self._ai_stream_open:
            self.begin_ai_response()

        self._accumulated.append(token)
        self._line_buffer += token

        while "\n" in self._line_buffer:
            line, self._line_buffer = self._line_buffer.split("\n", 1)
            self._write_ai_line(line)

    def _write_ai_line(self, line: str) -> None:
        if line.startswith("[ctx:") or line.startswith(" [ctx:"):
            self._log.write(Text(f" {line.strip()}", style=TEXT_DIM))
        else:
            self._log.write(
                Text.assemble(
                    (" │  ", ACCENT_VIOLET),
                    (line, f"italic {ACCENT_CYAN}"),
                )
            )

    def finalize_ai_response(self, elapsed: float, tokens: int) -> None:
        """Close a streaming AI response block."""
        if not self._ai_stream_open:
            return

        if self._line_buffer:
            self._write_ai_line(self._line_buffer)
            self._line_buffer = ""

        self._log.write(Text(" ╵", style=ACCENT_VIOLET))
        self._log.write("")
        try:
            from mappa.kernel.context import get_kernel

            k = get_kernel()
            import asyncio

            loop = asyncio.get_event_loop()
            node_count = loop.run_until_complete(k.node_count())
            edge_count = loop.run_until_complete(k.edge_count())
            token_est = loop.run_until_complete(k.estimate_tokens())
        except Exception:
            node_count = 0
            edge_count = 0
            token_est = 0
        ctx_badge = f"[ctx: {node_count}n · {edge_count}e · ~{token_est}t]"
        self._log.write(Text(f"  {ctx_badge}", style=TEXT_DIM))
        tok_badge = f"[{tokens} tok · {elapsed:.1f}s]"
        self._log.write(Text(f"  {tok_badge}", style=TEXT_DIM))
        self._log.write("")

        self._accumulated = []
        self._ai_stream_open = False

    def end_ai_response(self, full_text: str, elapsed: float, tokens: int) -> None:
        """Render and close a non-streaming AI response block."""
        if not self._ai_stream_open:
            self.begin_ai_response()

        self._line_buffer = ""
        self._accumulated = [full_text]
        # Write the full response inside the speech block
        lines = full_text.split("\n")
        for line in lines:
            self._write_ai_line(line)
        self.finalize_ai_response(elapsed, tokens)

    def show_exec_frame(
        self,
        command: str,
        stdout: str,
        stderr: str = "",
        *,
        exit_code: int | None = None,
        timed_out: bool = False,
        requires_sudo_password: bool = False,
    ) -> None:
        """Render a command execution frame per UI.md 11.4."""
        self._log.write(
            Text.assemble(
                ("╭─ ", BORDER_MID),
                ("exec", ACCENT_AMBER),
                (" ─" * 20 + "╮\n", BORDER_MID),
            )
        )
        self._log.write(
            Text.assemble(
                ("│  $ ", BORDER_MID),
                (command, SYNTAX_CMD),
                ("\n", BORDER_MID),
            )
        )
        self._log.write(Text("╰" + "─" * 43 + "╯\n", style=BORDER_MID))
        if stdout:
            self._log.write(
                Text.assemble(
                    ("├── ", BORDER_MID),
                    ("stdout ", TEXT_SECONDARY),
                    ("─" * 32 + "\n", BORDER_MID),
                )
            )
            for line in stdout.splitlines():
                self._log.write(Text(f"│  {line}\n", style=TEXT_SECONDARY))
        if stderr:
            self._log.write(
                Text.assemble(
                    ("├── ", BORDER_MID),
                    ("stderr ", TEXT_SECONDARY),
                    ("─" * 31 + "\n", BORDER_MID),
                )
            )
            for line in stderr.splitlines():
                dim_red = ACCENT_RED + "7"
                self._log.write(Text(f"│  {line}\n", style=dim_red))

        status_parts: list[str] = []
        if exit_code is not None:
            status_parts.append(f"exit={exit_code}")
        if timed_out:
            status_parts.append("timed_out")
        if requires_sudo_password:
            status_parts.append("sudo_password_required")
        if status_parts:
            self._log.write(
                Text.assemble(
                    ("├── ", BORDER_MID),
                    ("status ", TEXT_SECONDARY),
                    ("─" * 31 + "\n", BORDER_MID),
                )
            )
            self._log.write(Text(f"│  {' · '.join(status_parts)}\n", style=TEXT_DIM))

        self._log.write(Text("└" + "─" * 43 + "\n", style=BORDER_MID))
        self._log.write("")

    def show_inline_alert(self, message: str, severity: str = "warn") -> None:
        """Show a one-line alert above input without stealing focus."""
        color = ACCENT_RED if severity in ("critical", "high") else ACCENT_AMBER
        self._log.write(Text(f"⚑  {message}", style=f"bold {color}"))

    def show_todo_plan(self, commands: list[str], adaptive: bool = False) -> None:
        """Render a lightweight TODO block for the current shell execution plan."""
        if not commands:
            return

        mode = "adaptive" if adaptive else "static"
        self._log.write(
            Text.assemble(
                ("╭─ ", BORDER_MID),
                ("todo", ACCENT_VIOLET),
                (f" ({mode}) ", TEXT_DIM),
                ("─" * 32 + "╮", BORDER_MID),
            )
        )

        for idx, command in enumerate(commands, start=1):
            self._log.write(
                Text.assemble(
                    ("│  ", BORDER_MID),
                    (f"[{idx}] ", TEXT_DIM),
                    (command, SYNTAX_CMD),
                )
            )

        self._log.write(Text(f"╰{'─' * 46}╯", style=BORDER_MID))
        self._log.write("")

    def show_model_thinking(self, thoughts: list[str], title: str = "model thinking") -> None:
        """Render model-provided planning/reasoning text when available."""
        cleaned = [t.strip() for t in thoughts if isinstance(t, str) and t.strip()]
        if not cleaned:
            return

        self._log.write(
            Text.assemble(
                ("╭─ ", BORDER_MID),
                (title, ACCENT_VIOLET),
                (" " + "─" * max(1, 43 - len(title)) + "╮", BORDER_MID),
            )
        )

        for thought in cleaned:
            self._log.write(
                Text.assemble(
                    ("│  ", BORDER_MID),
                    (thought[:220], f"italic {ACCENT_CYAN}"),
                )
            )

        self._log.write(Text(f"╰{'─' * 46}╯", style=BORDER_MID))
        self._log.write("")

    def clear(self) -> None:
        self._log.clear()

    def on_key(self, event) -> None:
        """Arrow key history navigation."""
        if event.key == "up":
            if self.history and self._history_idx < len(self.history) - 1:
                self._history_idx += 1
                self._input.value = self.history[-(self._history_idx + 1)]
                self._input.cursor_position = len(self._input.value)
        elif event.key == "down":
            if self._history_idx > 0:
                self._history_idx -= 1
                self._input.value = self.history[-(self._history_idx + 1)]
            else:
                self._history_idx = -1
                self._input.value = ""
        elif event.key == "tab":
            current = self._input.value.strip()
            if current.startswith("/"):
                cycle = current in self._slash_matches
                if self._autocomplete_slash(cycle=cycle):
                    event.stop()
