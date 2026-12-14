"""NL → plan → execute → (adaptive loop) → explain output.

Supports both static multi-step command plans AND a dynamic adaptive
mode where the LLM inspects each command's output and decides what to
run next — or when to stop — before producing the final summary.

Usage:
    python subagents/shell.py

Requires Ollama running locally with llama3.2:3b pulled:
    ollama pull llama3.2:3b
"""

from __future__ import annotations

import asyncio
import json
import os
import re
import subprocess
import sys
import textwrap
import urllib.error
import urllib.request
import socket
import queue
import threading
import time
from collections import deque
from dataclasses import dataclass, field
from typing import Any, Callable, Iterator

from google import genai
from google.genai import types

from mappa.subagents.base import BaseSubAgent
from mappa.tools.shell_tool import run_command

# ─── Configuration ─────────────────────────────────────────────────────────────

OLLAMA_URL   = "http://localhost:11434/api/chat"
MODEL        = "llama3.2:3b"
GROQ_URL     = "https://api.groq.com/openai/v1/chat/completions"
MAX_HISTORY  = 10   # max prior turns kept in context (older ones are dropped)
MAX_ADAPTIVE_STEPS = 8   # safety cap for the adaptive loop
OLLAMA_TIMEOUT_SECONDS = float(os.environ.get("MAPPA_OLLAMA_TIMEOUT_SECONDS", "180"))
OLLAMA_MAX_RETRIES = int(os.environ.get("MAPPA_OLLAMA_MAX_RETRIES", "1"))
GROQ_TIMEOUT_SECONDS = float(os.environ.get("MAPPA_GROQ_TIMEOUT_SECONDS", "120"))
GROQ_MAX_RETRIES = int(os.environ.get("MAPPA_GROQ_MAX_RETRIES", "1"))

# Caps on how much command output is forwarded to any LLM call.
# Large outputs (e.g. grepping all of /var/log) cause context-window timeouts.
OUTPUT_MAX_LINES = 80
OUTPUT_MAX_BYTES = 4096

# ── Phase 1: initial command planning ────────────────────────────────────────
SYSTEM_PROMPT_P1 = (
    "You are a Linux command planner. "
    "The user gives you a plain-English task. "
    "You may also receive prior conversation turns as context — use them to "
    "understand what has already been done so you don't repeat work.\n"
    "Reply with ONLY a JSON object — no markdown, no prose outside the JSON.\n"
    "Schema:\n"
    '  {"commands": [\n'
    '      {"command": "string", "requires_sudo": boolean, "explanation": "string"}\n'
    '    ],\n'
    '    "overall_explanation": "string",\n'
    '    "confidence": float,\n'
    '    "adaptive": boolean\n'
    '  }\n'
    "Rules:\n"
    "- commands: ordered list of non-interactive Linux shell commands to fulfil the task.\n"
    "  When adaptive=true → supply ONLY the first probe/check command. The agent handles the rest.\n"
    "  When adaptive=false → all commands must be fully known and safe to run unconditionally.\n"
    "- requires_sudo: true ONLY when root is strictly needed for that specific command.\n"
    "- explanation: one sentence per command describing what it does.\n"
    "- overall_explanation: one sentence summarising the whole plan.\n"
    "- confidence: 0.0–1.0 (0.9+ for standard commands, lower when guessing).\n"
    "- adaptive MUST be true in ANY of these situations:\n"
    "    (a) Task contains words: 'if', 'if not', 'unless', 'whether', 'check … and',\n"
    "        'install if not installed', 'start if not running', or any conditional phrasing.\n"
    "    (b) A later command's arguments depend on an earlier command's output\n"
    "        (unknown file path, PID, port owner, version number, etc.).\n"
    "\n"
    "  Examples REQUIRING adaptive=true:\n"
    "    * 'check if docker is installed, if not install it, then check if running'\n"
    "        → adaptive:true, first cmd: pacman -Q docker\n"
    "    * 'check if nginx is running, restart it if not'\n"
    "        → adaptive:true, first cmd: systemctl is-active nginx\n"
    "    * 'find which process owns port 8080 and kill it'\n"
    "        → adaptive:true, first cmd: ss -tlnp | grep :8080\n"
    "    * 'show last 20 lines of the biggest log file in /var/log'\n"
    "        → adaptive:true, first cmd: find /var/log -type f -printf '%s %p\\n' | sort -rn | head -1\n"
    "\n"
    "  Arch Linux package management — CORRECT flags:\n"
    "    Check if installed : pacman -Q <pkg>   (exit 0 = yes, exit 1 = no)\n"
    "    Install            : sudo pacman -S --noconfirm <pkg>\n"
    "    Search in repos    : pacman -Ss <pkg>\n"
    "    WARNING: pacman has NO -q flag. Never use 'pacman -q'. Always use -Q (uppercase).\n"
    "\n"
    "  Examples NOT needing adaptive (adaptive=false):\n"
    "    'list files in /tmp', 'show disk usage', 'print current directory'\n"
    "\n"
    "  Linux ps portability rule:\n"
    "    For top memory processes, use:\n"
    "      ps -eo pid,pmem,cmd --sort=-pmem | head -n 6\n"
    "    Do NOT use invalid AIX descriptors like 'pmi'.\n"
    "- NEVER emit rm -rf /, mkfs, dd, or interactive TUIs (vim, nano, top, htop).\n"
    "- NEVER use placeholder paths like /path/to/file — use adaptive=true instead."
)

# ── Phase 1.5: adaptive next-step decision ────────────────────────────────────
# Called after each command execution when adaptive=true.
# The LLM decides what to run next given what it just saw.
SYSTEM_PROMPT_ADAPTIVE = (
    "You are a Linux command agent working step-by-step. "
    "You are given: the original user task, a history of commands already run "
    "with their exit codes and outputs, and the current step number.\n"
    "Decide what to do next. Reply with ONLY a JSON object — no markdown, no prose.\n"
    "Schema:\n"
    '  {\n'
    '    "done": boolean,\n'
    '    "next_command": {"command": "string", "requires_sudo": boolean, "explanation": "string"},\n'
    '    "reasoning": "string"\n'
    '  }\n'
    "Rules:\n"
    "- Set \"done\": true when the task is fully accomplished and no more commands are needed.\n"
    '  In this case, "next_command" may be omitted or set to null.\n'
    '- Set "done": false when another command is needed. Provide "next_command".\n'
    "- Use insights from previous command outputs to decide the next step.\n"
    "- If a command had exit_code 1 it means it FAILED or the queried item was NOT FOUND.\n"
    "  Example: 'pacman -Q docker' exit_code=1 means docker is NOT installed → install it.\n"
    "  Example: 'systemctl is-active nginx' exit_code=3 means nginx is NOT running → start it.\n"
    "- If a command SUCCEEDED (exit_code 0), do NOT run it again. Move to the next step.\n"
    "  Example: 'pacman -Q git' exit_code=0 means git IS ALREADY INSTALLED. Do NOT try to install it.\n"
    "  The version is usually already printed by 'pacman -Q <pkg>', so you may not need to run '<pkg> --version'.\n"
    "- Arch Linux package management hints:\n"
    "    Check installed : pacman -Q <pkg>  (exit 0 = installed, exit 1 = not installed)\n"
    "    Install         : sudo pacman -S --noconfirm <pkg>\n"
    "    Start service   : sudo systemctl start <service>\n"
    "    Enable service  : sudo systemctl enable <service>\n"
    "- reasoning: one sentence explaining why you chose this next action.\n"
    "- NEVER emit interactive TUIs (vim, nano, top, htop). Use commands like 'htop --version' if version is requested.\n"
    "- If a previous step failed unrecoverably, or you realize you are stuck in a loop, set done: true immediately."
)

# ── Phase 2: output analysis ──────────────────────────────────────────────────
SYSTEM_PROMPT_P2 = (
    "You are a terminal output interpreter. "
    "The user gives you JSON: original_query, steps (list of {command, exit_code, output}). "
    "Reply with ONLY plain English prose — no JSON, no markdown, no bullet points.\n"
    "Rules:\n"
    "- Maximum 3 sentences.\n"
    "- Summarise what happened across ALL steps, directly answering original_query.\n"
    "- If any step failed (exit_code != 0): explain why it failed from the output.\n"
    "- Do NOT repeat commands. Do NOT suggest fixes."
)

# ─── ANSI palette ──────────────────────────────────────────────────────────────

RESET  = "\033[0m"
BOLD   = "\033[1m"
DIM    = "\033[2m"
GREEN  = "\033[32m"
YELLOW = "\033[33m"
RED    = "\033[31m"
CYAN   = "\033[36m"
BLUE   = "\033[34m"
WHITE  = "\033[97m"

CURSOR_UP  = "\033[1A"
ERASE_LINE = "\033[2K"


def _c(code: str, text: str) -> str:
    return f"{code}{text}{RESET}"


def _hr(char: str = "─", width: int = 62) -> str:
    return _c(DIM, char * width)


# ─── Line eraser ───────────────────────────────────────────────────────────────

def _erase_lines(n: int) -> None:
    for _ in range(n):
        sys.stdout.write(f"{CURSOR_UP}{ERASE_LINE}")
    sys.stdout.write("\r")
    sys.stdout.flush()


# ─── Ollama streaming client ───────────────────────────────────────────────────

def _stream_ollama(
    messages: list[dict],
    *,
    json_mode: bool,
) -> Iterator[str]:
    """
    Yield raw content tokens from Ollama's streaming NDJSON response.

    Parameters
    ----------
    messages:
        Full Ollama messages array, including the system prompt as the first
        entry and any prior conversation history.  The caller is responsible
        for building this list.
    json_mode:
        Forces Ollama to return structured JSON output (Phase 1 only).
    """
    body: dict = {
        "model":    MODEL,
        "messages": messages,
        "stream":   True,
    }
    if json_mode:
        body["format"] = "json"

    req = urllib.request.Request(
        OLLAMA_URL,
        data=json.dumps(body).encode(),
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=90) as resp:
            for raw_line in resp:
                raw_line = raw_line.strip()
                if not raw_line:
                    continue
                try:
                    chunk = json.loads(raw_line)
                except json.JSONDecodeError:
                    continue
                token = chunk.get("message", {}).get("content", "")
                if token:
                    yield token
                if chunk.get("done", False):
                    break
    except urllib.error.URLError as exc:
        _fatal(
            f"Cannot reach Ollama at {OLLAMA_URL}\n"
            f"  Make sure Ollama is running: ollama serve\n"
            f"  And the model is pulled:     ollama pull {MODEL}\n"
            f"  Error: {exc}"
        )


def _chat_once_ollama(
    messages: list[dict],
    *,
    json_mode: bool,
    ollama_url: str = OLLAMA_URL,
    model: str = MODEL,
    timeout_seconds: float = OLLAMA_TIMEOUT_SECONDS,
    max_retries: int = OLLAMA_MAX_RETRIES,
) -> str:
    """Single non-streaming chat call used by the app-facing subagent."""
    body: dict[str, Any] = {
        "model": model,
        "messages": messages,
        "stream": False,
    }
    if json_mode:
        body["format"] = "json"

    req = urllib.request.Request(
        ollama_url,
        data=json.dumps(body).encode(),
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    timeout_seconds = max(10.0, float(timeout_seconds))
    max_retries = max(0, int(max_retries))

    last_exc: Exception | None = None
    for attempt in range(max_retries + 1):
        try:
            with urllib.request.urlopen(req, timeout=timeout_seconds) as resp:
                payload = json.loads(resp.read().decode("utf-8"))
            break
        except (TimeoutError, socket.timeout) as exc:
            last_exc = exc
            if attempt < max_retries:
                time.sleep(0.5 * (attempt + 1))
                continue
            raise RuntimeError(
                f"Ollama request timed out after {timeout_seconds:.0f}s (model={model}). "
                "Retry, switch backend, or increase MAPPA_OLLAMA_TIMEOUT_SECONDS."
            ) from exc
        except urllib.error.URLError as exc:
            last_exc = exc
            if "timed out" in str(exc).lower() and attempt < max_retries:
                time.sleep(0.5 * (attempt + 1))
                continue
            raise RuntimeError(
                f"Cannot reach Ollama at {ollama_url}. "
                f"Ensure `ollama serve` is running and model `{model}` is pulled. "
                f"Error: {exc}"
            ) from exc

    if last_exc is not None and 'payload' not in locals():
        raise RuntimeError(f"Ollama request failed: {last_exc}")

    message = payload.get("message", {})
    content = message.get("content", "")
    if not content:
        raise RuntimeError("Ollama returned an empty response.")
    return content


def _chat_once_gemini(
    messages: list[dict],
    *,
    json_mode: bool,
    model: str,
    max_output_tokens: int,
    temperature: float,
    api_key: str | None = None,
) -> str:
    """Single non-streaming Gemini call used by the app-facing subagent."""
    api_key = (api_key or os.environ.get("GEMINI_API_KEY", "")).strip()
    if not api_key:
        raise RuntimeError("missing api key for gemini backend")
    client = genai.Client(api_key=api_key)

    system_chunks: list[str] = []
    contents: list[types.Content] = []
    for msg in messages:
        role = msg.get("role", "user")
        content = str(msg.get("content", ""))
        if role == "system":
            system_chunks.append(content)
            continue
        gemini_role = "model" if role == "assistant" else "user"
        contents.append(types.Content(role=gemini_role, parts=[types.Part.from_text(text=content)]))

    config_kwargs: dict[str, Any] = {
        "max_output_tokens": max_output_tokens,
        "temperature": temperature,
    }
    if system_chunks:
        config_kwargs["system_instruction"] = "\n\n".join(system_chunks)
    if json_mode:
        config_kwargs["response_mime_type"] = "application/json"

    response = client.models.generate_content(
        model=model,
        contents=contents,
        config=types.GenerateContentConfig(**config_kwargs),
    )
    text = getattr(response, "text", "") or ""
    if not text:
        raise RuntimeError("Gemini returned an empty response.")
    return text


def _chat_once_groq(
    messages: list[dict],
    *,
    json_mode: bool,
    groq_url: str,
    model: str,
    max_output_tokens: int,
    temperature: float,
    api_key: str | None = None,
    timeout_seconds: float = GROQ_TIMEOUT_SECONDS,
    max_retries: int = GROQ_MAX_RETRIES,
) -> str:
    """Single non-streaming Groq call used by the app-facing subagent."""
    api_key = (api_key or os.environ.get("GROQ_API_KEY", "")).strip()
    if not api_key:
        raise RuntimeError("missing api key for groq backend")

    body: dict[str, Any] = {
        "model": model,
        "messages": messages,
        "temperature": temperature,
        "max_tokens": max_output_tokens,
        "stream": False,
    }
    if json_mode:
        body["response_format"] = {"type": "json_object"}

    req = urllib.request.Request(
        groq_url,
        data=json.dumps(body).encode(),
        headers={
            "Content-Type": "application/json",
            "Authorization": f"Bearer {api_key}",
        },
        method="POST",
    )

    timeout_seconds = max(10.0, float(timeout_seconds))
    max_retries = max(0, int(max_retries))

    last_exc: Exception | None = None
    for attempt in range(max_retries + 1):
        try:
            with urllib.request.urlopen(req, timeout=timeout_seconds) as resp:
                payload = json.loads(resp.read().decode("utf-8"))
            break
        except (TimeoutError, socket.timeout) as exc:
            last_exc = exc
            if attempt < max_retries:
                time.sleep(0.5 * (attempt + 1))
                continue
            raise RuntimeError(
                f"Groq request timed out after {timeout_seconds:.0f}s (model={model}). "
                "Retry, switch backend, or increase MAPPA_GROQ_TIMEOUT_SECONDS."
            ) from exc
        except urllib.error.URLError as exc:
            last_exc = exc
            if "timed out" in str(exc).lower() and attempt < max_retries:
                time.sleep(0.5 * (attempt + 1))
                continue
            raise RuntimeError(
                f"Cannot reach Groq API at {groq_url}. "
                f"Ensure GROQ_API_KEY is set. Error: {exc}"
            ) from exc

    if last_exc is not None and "payload" not in locals():
        raise RuntimeError(f"Groq request failed: {last_exc}")

    choices = payload.get("choices", [])
    if not choices:
        raise RuntimeError("Groq returned no choices.")
    content = choices[0].get("message", {}).get("content", "")
    if not content:
        raise RuntimeError("Groq returned an empty response.")
    return str(content)


# ─── Live-thinking display ─────────────────────────────────────────────────────

_BOX_W     = 62
_CONTENT_W = 52
_PFX       = "  │  "


def _think_and_collapse(
    messages: list[dict],
    *,
    json_mode: bool,
    label: str,
) -> str:
    """
    Stream model tokens inside a live bordered "thinking" box, then erase it.

    While the model generates, each token is printed character-by-character
    with automatic soft word-wrap.  Once the stream ends the whole box is
    erased with ANSI cursor-up / erase-line sequences, leaving a single
    collapsed summary line.

    Returns the full accumulated text from the model.
    """
    dashes = _BOX_W - len(label) - 7
    top = _c(DIM, f"  ┌─ {label} " + "─" * max(1, dashes) + "┐")
    bot = _c(DIM, "  └" + "─" * (_BOX_W - 2) + "┘")

    print(top)
    sys.stdout.write(_c(DIM, _PFX))
    sys.stdout.flush()

    lines_used    = 2
    chars_on_line = 0
    full_content  = ""

    for token in _stream_ollama(messages, json_mode=json_mode):
        full_content += token
        for ch in token:
            if ch == "\n":
                sys.stdout.write("\n")
                sys.stdout.write(_c(DIM, _PFX))
                sys.stdout.flush()
                lines_used    += 1
                chars_on_line  = 0
                continue
            if chars_on_line >= _CONTENT_W:
                sys.stdout.write("\n")
                sys.stdout.write(_c(DIM, _PFX))
                sys.stdout.flush()
                lines_used    += 1
                chars_on_line  = 0
            sys.stdout.write(_c(DIM, ch))
            sys.stdout.flush()
            chars_on_line += 1

    sys.stdout.write("\n")
    print(bot)
    lines_used += 2

    _erase_lines(lines_used)
    print(_c(DIM, f"  ✓  {label}"))
    return full_content


# ─── JSON parser ───────────────────────────────────────────────────────────────

def _parse_json_safe(text: str) -> dict:
    cleaned = text.strip()
    if cleaned.startswith("```"):
        lines = cleaned.splitlines()[1:]
        if lines and lines[-1].strip() == "```":
            lines = lines[:-1]
        cleaned = "\n".join(lines).strip()
    try:
        return json.loads(cleaned)
    except json.JSONDecodeError as exc:
        raise ValueError(f"JSON decode failed: {exc}\n  text={cleaned[:240]!r}") from exc


# ─── Output truncation ─────────────────────────────────────────────────────────

def _truncate_output(text: str) -> str:
    """Cap output to OUTPUT_MAX_LINES lines and OUTPUT_MAX_BYTES bytes.

    Commands like `find /var/log -exec grep …` can produce megabytes of text.
    Sending that verbatim to Ollama overflows the context window and causes
    timeout errors.  We truncate early and append a clear notice so the LLM
    knows the output was cut.
    """
    if not text:
        return text
    lines = text.splitlines()
    truncated_lines = len(lines) > OUTPUT_MAX_LINES
    if truncated_lines:
        lines = lines[:OUTPUT_MAX_LINES]
    result = "\n".join(lines)
    if len(result) > OUTPUT_MAX_BYTES:
        result = result[:OUTPUT_MAX_BYTES]
        truncated_lines = True
    if truncated_lines:
        result += f"\n… [output truncated to {OUTPUT_MAX_LINES} lines / {OUTPUT_MAX_BYTES} bytes]"
    return result


# ─── Shell executor ────────────────────────────────────────────────────────────

def _execute(command: str, requires_sudo: bool, step_label: str) -> tuple[int, str]:
    full_cmd = f"sudo {command}" if requires_sudo else command
    
    # Format the live box
    trunc_label = step_label if len(step_label) < 40 else step_label[:37] + "..."
    top = _c(DIM, f"  ┌─ Running: ") + _c(WHITE, trunc_label)
    bot = _c(DIM, "  └" + "─" * 56 + "┘")

    lines_to_draw = 4
    buf = deque(maxlen=lines_to_draw)
    
    # Draw initial box
    print(top)
    for _ in range(lines_to_draw):
        print(_c(DIM, "  │  "))
    print(bot)
    
    total_printed_lines = lines_to_draw + 2
    
    proc = subprocess.Popen(
        full_cmd,
        shell=True,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
        errors="replace"
    )

    q = queue.Queue()

    def reader():
        for line in proc.stdout:
            q.put(line)
        q.put(None)

    t = threading.Thread(target=reader, daemon=True)
    t.start()

    output_lines = []
    start_time = time.time()
    
    while True:
        try:
            line = q.get(timeout=0.1)
        except queue.Empty:
            if proc.poll() is not None:
                break
            if time.time() - start_time > 30:
                proc.terminate()
                output_lines.append("\nCommand timed out after 30 seconds.")
                break
            continue

        if line is None:
            break
            
        output_lines.append(line)
        buf.append(line.rstrip('\\n'))
        
        # Drain the queue to prevent lag
        found_none = False
        while not q.empty():
            try:
                extra = q.get_nowait()
                if extra is None:
                    found_none = True
                    break
                output_lines.append(extra)
                buf.append(extra.rstrip('\\n'))
            except queue.Empty:
                break
                
        # Redraw UI
        _erase_lines(total_printed_lines)
        print(top)
        items = list(buf)
        while len(items) < lines_to_draw:
            items.append("")
        for item in items:
            # Replace tabs and cap length to avoid terminal wrap which breaks erasing
            display_str = item.replace('\\t', '    ')[:54]
            print(_c(DIM, f"  │  {display_str}"))
        print(bot)

        if found_none:
            break
            
    proc.wait()
    
    # Collapse the dialogue (erase the entire box)
    _erase_lines(total_printed_lines)
    
    output_str = "".join(output_lines).strip()
    return proc.returncode, _truncate_output(output_str)


# ─── Terminal UI helpers ───────────────────────────────────────────────────────

def _fatal(msg: str) -> None:
    print(_c(RED, f"\n  [FATAL] {msg}\n"))
    sys.exit(1)


def _print_banner(history_len: int = 0) -> None:
    mem = f"  {_c(DIM, f'memory: {history_len} turn(s)')}" if history_len else ""
    print()
    print(_hr("═"))
    print(_c(BOLD + CYAN, "  🤖  Terminal Sub-Agent") + mem)
    print(_c(DIM,         f"      model: {MODEL}  ·  Argus"))
    print(_hr("═"))
    print()


def _print_plan(commands: list[dict], overall: str, confidence: float, adaptive: bool = False) -> None:
    """Render the full multi-step plan in a numbered list."""
    n      = len(commands)
    conf_c = GREEN if confidence >= 0.8 else YELLOW
    mode_str = _c(BLUE, " ⟳ adaptive") if adaptive else ""
    label  = (
        f"  {_c(BOLD, f'{n} step' + ('s' if n > 1 else ''))}"
        f"   {_c(DIM, '|')}  conf: {_c(conf_c, f'{confidence * 100:.0f}%')}"
        f"{mode_str}"
    )
    print(_hr())
    print(label)
    print()

    for i, cmd in enumerate(commands, 1):
        sudo_str = _c(YELLOW, "sudo ⚠  ") if cmd.get("requires_sudo") else ""
        idx_str  = _c(DIM, f"[{i}/{n}]")
        print(
            f"  {idx_str}  "
            f"{_c(GREEN + BOLD, '$')}  {sudo_str}{_c(WHITE + BOLD, cmd['command'])}"
        )
        expl = textwrap.fill(
            cmd.get("explanation", "—"),
            width=54,
            initial_indent="         ",
            subsequent_indent="         ",
        )
        print(_c(DIM, expl))
        if i < n:
            print()

    print()
    overall_wrapped = textwrap.fill(
        overall,
        width=58,
        initial_indent="  ",
        subsequent_indent="  ",
    )
    print(_c(DIM, overall_wrapped))
    if adaptive:
        print(_c(BLUE, "  ⟳  Adaptive mode: the agent will decide next steps from output."))
    print(_hr())


def _print_adaptive_step(
    step_num: int,
    cmd: dict,
    reasoning: str,
) -> None:
    """Print an adaptive next-step decision before executing it."""
    print(_hr("·"))
    print(
        f"  {_c(BLUE, f'⟳ Step {step_num}')}  "
        f"{_c(GREEN + BOLD, '$')}  "
        f"{'sudo ⚠  ' if cmd.get('requires_sudo') else ''}"
        f"{_c(WHITE + BOLD, cmd['command'])}"
    )
    reason_wrapped = textwrap.fill(
        reasoning,
        width=56,
        initial_indent="     ",
        subsequent_indent="     ",
    )
    print(_c(DIM, reason_wrapped))
    print(_hr("·"))


def _print_command_output(output: str, exit_code: int) -> None:
    """Print the truncated output of a command after running it."""
    if not output:
        return
    # Cap output shown to 20 lines to keep terminal tidy
    lines = output.splitlines()
    shown = lines[:20]
    truncated = len(lines) > 20
    tick = _c(GREEN, "✓") if exit_code == 0 else _c(RED, "✗")
    print(f"  {tick}  Output:")
    for line in shown:
        print(_c(DIM, f"     {line}"))
    if truncated:
        print(_c(DIM, f"     … ({len(lines) - 20} more lines)"))
    print()

def _run_plan(commands: list[dict]) -> list[dict]:
    """
    Execute each command in order (static mode).

    Returns a list of step results:
        [{"command": str, "exit_code": int, "output": str}, ...]
    """
    n       = len(commands)
    results = []

    for i, cmd in enumerate(commands, 1):
        step_label = f"[{i}/{n}]  {cmd['command']}"
        
        exit_code, output = _execute(
            cmd["command"], 
            cmd.get("requires_sudo", False),
            step_label
        )
        tick = _c(GREEN, "✓") if exit_code == 0 else _c(RED, "✗")

        print(f"  {tick}  {_c(DIM, step_label)}")

        results.append({
            "command":   cmd["command"],
            "exit_code": exit_code,
            "output":    output,
        })

        # Abort remaining steps on first failure
        if exit_code != 0:
            remaining = n - i
            if remaining:
                print(_c(YELLOW, f"  ⚠  Step failed — skipping {remaining} remaining step(s)."))
            break

    return results


def _run_adaptive(
    intent: str,
    first_cmd: dict,
    session: "Session",
) -> list[dict]:
    """
    Execute commands in an adaptive loop.

    After each command the LLM sees its output and decides:
    - Run another command (done=false, provide next_command)
    - Stop (done=true)

    Returns the full list of executed step results.
    """
    results: list[dict] = []
    step_num = 1

    current_cmd = first_cmd

    while step_num <= MAX_ADAPTIVE_STEPS:
        # Show the command that's about to run
        reasoning = current_cmd.get("explanation", "")
        if step_num > 1:
            _print_adaptive_step(step_num, current_cmd, reasoning)

        # Run it
        label = f"[{step_num}]  {current_cmd['command']}"

        exit_code, output = _execute(
            current_cmd["command"], 
            current_cmd.get("requires_sudo", False),
            label
        )
        tick = _c(GREEN, "✓") if exit_code == 0 else _c(RED, "✗")

        print(f"  {tick}  {_c(DIM, label)}")

        results.append({
            "command":   current_cmd["command"],
            "exit_code": exit_code,
            "output":    output,
        })

        # Show a truncated snapshot of the output
        _print_command_output(output, exit_code)

        # ── Ask the LLM what to do next ──────────────────────────────────────
        adaptive_payload = {
            "original_task": intent,
            "step":          step_num,
            "history":       results,
        }
        adaptive_msgs = [
            {"role": "system", "content": SYSTEM_PROMPT_ADAPTIVE},
            {"role": "user",   "content": json.dumps(adaptive_payload)},
        ]

        raw_decision = _think_and_collapse(
            adaptive_msgs,
            json_mode=True,
            label=f"Deciding step {step_num + 1}",
        )

        try:
            decision = _parse_json_safe(raw_decision)
        except ValueError as exc:
            print(_c(YELLOW, f"  ⚠  Could not parse adaptive decision: {exc}"))
            break

        if decision.get("done", True):
            reasoning_done = decision.get("reasoning", "Task complete.")
            print(_c(DIM, f"  ✓  Agent decided: {reasoning_done}"))
            print()
            break

        # Prepare next command
        next_cmd = decision.get("next_command")
        if not next_cmd or not next_cmd.get("command", "").strip():
            print(_c(YELLOW, "  ⚠  Agent returned done=false but no next command. Stopping."))
            break

        # Carry the reasoning into next iteration's display
        next_cmd.setdefault("explanation", decision.get("reasoning", ""))
        current_cmd = next_cmd
        step_num += 1

    else:
        print(_c(YELLOW, f"  ⚠  Reached maximum adaptive steps ({MAX_ADAPTIVE_STEPS}). Stopping."))

    return results


# ─── Session memory ────────────────────────────────────────────────────────────

@dataclass
class Session:
    """Holds inter-turn conversation history for Phase 1 (command planning)."""
    p1_history: list[dict] = field(default_factory=list)

    def add_turn(self, user_intent: str, assistant_reply: str) -> None:
        """Append a completed turn to the Phase 1 history."""
        self.p1_history.append({"role": "user",      "content": user_intent})
        self.p1_history.append({"role": "assistant",  "content": assistant_reply})
        # Prune: keep at most MAX_HISTORY turns (2 messages each)
        max_msgs = MAX_HISTORY * 2
        if len(self.p1_history) > max_msgs:
            self.p1_history = self.p1_history[-max_msgs:]

    def p1_messages(self, current_intent: str) -> list[dict]:
        """Build the full messages list for a Phase 1 call."""
        return (
            [{"role": "system", "content": SYSTEM_PROMPT_P1}]
            + self.p1_history
            + [{"role": "user", "content": current_intent}]
        )

    def p2_messages(self, payload: dict) -> list[dict]:
        """Build the messages list for a Phase 2 call (stateless, no history)."""
        return [
            {"role": "system", "content": SYSTEM_PROMPT_P2},
            {"role": "user",   "content": json.dumps(payload)},
        ]

    @property
    def turn_count(self) -> int:
        return len(self.p1_history) // 2


class ShellSubAgent(BaseSubAgent):
    """
    App-facing shell subagent using the same plan/adaptive/analyse prompts
    defined in this module.
    """

    name: str = "shell"

    def __init__(self, *args, **kwargs) -> None:
        super().__init__(*args, **kwargs)
        self._session = Session()

    async def run(self, input: str, **kwargs) -> str:
        result = await self.run_with_details(input, **kwargs)
        return result["analysis"]

    async def run_with_details(self, input: str, **kwargs) -> dict[str, Any]:
        intent = input.strip()
        if not intent:
            return {"analysis": "No command intent provided.", "steps": [], "failed": False}

        sudo_password: str | None = kwargs.get("sudo_password")

        on_plan: Callable[[dict[str, Any]], None] | None = kwargs.get("on_plan")
        on_step_start: Callable[[int, str], None] | None = kwargs.get("on_step_start")
        on_step_done: Callable[[int, dict[str, Any]], None] | None = kwargs.get("on_step_done")

        raw_plan = await self._llm_chat(self._session.p1_messages(intent), json_mode=True)
        plan = self._validate_plan(raw_plan)
        commands = plan["commands"]
        adaptive = bool(plan.get("adaptive", False))

        if callable(on_plan):
            on_plan(plan)
            # Let UI refresh before command execution begins.
            await asyncio.sleep(0)

        if adaptive:
            steps = await self._run_adaptive(
                intent,
                commands[0],
                sudo_password=sudo_password,
                on_step_start=on_step_start,
                on_step_done=on_step_done,
            )
        else:
            steps = await self._run_static(
                commands,
                sudo_password=sudo_password,
                on_step_start=on_step_start,
                on_step_done=on_step_done,
            )

        # Persist planning context so consecutive shell turns can stay stateful.
        self._session.add_turn(intent, raw_plan)

        analysis = await self._analyse(intent, steps)
        failed = any(step.get("exit_code", 0) != 0 for step in steps)

        return {
            "analysis": analysis,
            "steps": steps,
            "failed": failed,
            "adaptive": adaptive,
            "plan": plan,
        }

    async def _run_static(
        self,
        commands: list[dict[str, Any]],
        *,
        sudo_password: str | None = None,
        on_step_start: Callable[[int, str], None] | None = None,
        on_step_done: Callable[[int, dict[str, Any]], None] | None = None,
    ) -> list[dict[str, Any]]:
        steps: list[dict[str, Any]] = []
        for idx, cmd in enumerate(commands, start=1):
            command = self._sanitize_command(cmd["command"])
            requires_sudo = bool(cmd.get("requires_sudo", False))
            display_command = command if command.startswith("sudo ") else (f"sudo {command}" if requires_sudo else command)
            if callable(on_step_start):
                on_step_start(idx, display_command)

            step = await self._execute_step(
                command=command,
                requires_sudo=requires_sudo,
                sudo_password=sudo_password,
                explanation=str(cmd.get("explanation", "")).strip(),
            )
            steps.append(step)

            if callable(on_step_done):
                on_step_done(idx, step)

            if step["exit_code"] != 0 or step.get("requires_sudo_password", False):
                break
        return steps

    async def _run_adaptive(
        self,
        intent: str,
        first_command: dict[str, Any],
        *,
        sudo_password: str | None = None,
        on_step_start: Callable[[int, str], None] | None = None,
        on_step_done: Callable[[int, dict[str, Any]], None] | None = None,
    ) -> list[dict[str, Any]]:
        steps: list[dict[str, Any]] = []
        current = first_command

        for step_num in range(1, MAX_ADAPTIVE_STEPS + 1):
            command = self._sanitize_command(current["command"])
            requires_sudo = bool(current.get("requires_sudo", False))
            display_command = command if command.startswith("sudo ") else (f"sudo {command}" if requires_sudo else command)
            if callable(on_step_start):
                on_step_start(step_num, display_command)

            step = await self._execute_step(
                command=command,
                requires_sudo=requires_sudo,
                sudo_password=sudo_password,
                explanation=str(current.get("explanation", "")).strip(),
            )
            steps.append(step)

            if callable(on_step_done):
                on_step_done(step_num, step)

            if step.get("requires_sudo_password", False):
                break

            payload = {
                "original_task": intent,
                "step": step_num,
                "history": [
                    {
                        "command": s["command"],
                        "exit_code": s["exit_code"],
                        "output": s["output"],
                    }
                    for s in steps
                ],
            }
            raw_decision = await asyncio.to_thread(
                self._llm_chat_sync,
                [
                    {"role": "system", "content": SYSTEM_PROMPT_ADAPTIVE},
                    {"role": "user", "content": json.dumps(payload)},
                ],
                True,
            )

            try:
                decision = _parse_json_safe(raw_decision)
            except ValueError:
                break

            if decision.get("done", True):
                break

            next_cmd = decision.get("next_command") or {}
            command = str(next_cmd.get("command", "")).strip()
            if not command:
                break
            reasoning = str(decision.get("reasoning", "")).strip()
            explanation = str(next_cmd.get("explanation", "")).strip() or reasoning
            current = {
                "command": command,
                "requires_sudo": bool(next_cmd.get("requires_sudo", False)),
                "explanation": explanation,
            }

        return steps

    async def _execute_step(
        self,
        command: str,
        requires_sudo: bool,
        sudo_password: str | None = None,
        explanation: str = "",
    ) -> dict[str, Any]:
        sanitized = self._sanitize_command(command)
        has_sudo_prefix = sanitized.startswith("sudo ")
        executed = sanitized if has_sudo_prefix else (f"sudo {sanitized}" if requires_sudo else sanitized)
        result = await run_command(
            executed,
            timeout=30.0,
            shell=True,
            sudo_password=sudo_password,
        )
        stdout = _truncate_output(result.stdout)
        stderr = _truncate_output(result.stderr)
        combined = "\n".join(p for p in (stdout, stderr) if p).strip()
        return {
            "command": executed,
            "exit_code": result.returncode,
            "output": combined,
            "stdout": stdout,
            "stderr": stderr,
            "timed_out": result.timed_out,
            "requires_sudo_password": result.requires_sudo_password,
            "requires_sudo": requires_sudo,
            "reasoning": explanation,
        }

    def _sanitize_command(self, command: str) -> str:
        """Best-effort normalization for known Linux command generation mistakes."""
        fixed = command.strip()
        lower = fixed.lower()

        # Common hallucination: invalid AIX field descriptor `pmi` for ps output.
        if lower.startswith("ps ") and "pmi" in lower:
            fixed = re.sub(r"\bpmi\b", "pid", fixed)
            lower = fixed.lower()

        # Prefer a portable Linux memory-top command over fragile custom sorting.
        if (
            lower.startswith("ps ")
            and "-eo" in lower
            and ("| sort -hr" in lower or "|sort -hr" in lower or "| sort -rh" in lower)
            and ("%mem" in lower or "pmem" in lower)
        ):
            return "ps -eo pid,pmem,cmd --sort=-pmem | head -n 6"

        return fixed

    async def _analyse(self, original_query: str, steps: list[dict[str, Any]]) -> str:
        payload = {
            "original_query": original_query,
            "steps": [
                {
                    "command": step["command"],
                    "exit_code": step["exit_code"],
                    "output": step["output"],
                }
                for step in steps
            ],
        }
        return await asyncio.to_thread(
            self._llm_chat_sync,
            self._session.p2_messages(payload),
            False,
        )

    async def _llm_chat(self, messages: list[dict[str, Any]], *, json_mode: bool) -> str:
        return await asyncio.to_thread(self._llm_chat_sync, messages, json_mode)

    def _llm_chat_sync(self, messages: list[dict[str, Any]], json_mode: bool) -> str:
        backend = "ollama"
        if self.router is not None and hasattr(self.router, "get_backend"):
            try:
                backend = str(self.router.get_backend()).strip().lower()
            except Exception:
                backend = "ollama"

        if backend == "gemini":
            model = getattr(self.router, "_gemini_model", "gemini-2.0-flash")
            max_tokens = int(getattr(self.router, "_max_output_tokens", 1024))
            temperature = float(getattr(self.router, "_temperature", 0.3))
            api_key = ""
            if self.router is not None and hasattr(self.router, "get_api_key"):
                try:
                    api_key = str(self.router.get_api_key("gemini") or "").strip()
                except Exception:
                    api_key = ""
            return _chat_once_gemini(
                messages,
                json_mode=json_mode,
                model=model,
                max_output_tokens=max_tokens,
                temperature=temperature,
                api_key=api_key,
            )

        if backend == "groq":
            model = getattr(self.router, "_groq_model", "llama-3.3-70b-versatile")
            base_url = str(getattr(self.router, "_groq_base_url", "https://api.groq.com/openai/v1")).rstrip("/")
            groq_url = base_url if base_url.endswith("/chat/completions") else f"{base_url}/chat/completions"
            max_tokens = int(getattr(self.router, "_max_output_tokens", 1024))
            temperature = float(getattr(self.router, "_temperature", 0.3))
            api_key = ""
            if self.router is not None and hasattr(self.router, "get_api_key"):
                try:
                    api_key = str(self.router.get_api_key("groq") or "").strip()
                except Exception:
                    api_key = ""
            return _chat_once_groq(
                messages,
                json_mode=json_mode,
                groq_url=groq_url,
                model=str(model),
                max_output_tokens=max_tokens,
                temperature=temperature,
                api_key=api_key,
                timeout_seconds=float(getattr(self.router, "_groq_timeout_seconds", GROQ_TIMEOUT_SECONDS)),
                max_retries=int(getattr(self.router, "_groq_max_retries", GROQ_MAX_RETRIES)),
            )

        host = getattr(self.router, "_ollama_host", "http://localhost:11434")
        model = getattr(self.router, "_ollama_model", MODEL)
        host = str(host).rstrip("/")
        ollama_url = host if host.endswith("/api/chat") else f"{host}/api/chat"
        return _chat_once_ollama(
            messages,
            json_mode=json_mode,
            ollama_url=ollama_url,
            model=str(model),
            timeout_seconds=float(getattr(self.router, "_ollama_timeout_seconds", OLLAMA_TIMEOUT_SECONDS)),
            max_retries=int(getattr(self.router, "_ollama_max_retries", OLLAMA_MAX_RETRIES)),
        )

    def _validate_plan(self, raw_plan: str) -> dict[str, Any]:
        plan = _parse_json_safe(raw_plan)
        commands = plan.get("commands")
        if not isinstance(commands, list) or not commands:
            raise RuntimeError("Shell planner returned no commands.")

        for idx, step in enumerate(commands, start=1):
            if not isinstance(step, dict):
                raise RuntimeError(f"Planner step {idx} is not an object.")
            if not str(step.get("command", "")).strip():
                raise RuntimeError(f"Planner step {idx} has an empty command.")
            step["command"] = self._sanitize_command(str(step["command"]))
            step.setdefault("requires_sudo", False)
            step.setdefault("explanation", "")
        plan["commands"] = commands
        return plan


# ─── Main interactive loop ─────────────────────────────────────────────────────

def run() -> None:  # noqa: C901
    session = Session()
    _print_banner()

    while True:

        # ── Capture intent ────────────────────────────────────────────────────
        try:
            mem_hint = _c(DIM, f" [{session.turn_count}m]") if session.turn_count else ""
            intent   = input(_c(BOLD + CYAN, "  ❯") + mem_hint + _c(BOLD + CYAN, " ")).strip()
            print()
        except (EOFError, KeyboardInterrupt):
            print(_c(DIM, "\n  Goodbye.\n"))
            break

        if not intent or intent.lower() in ("q", "quit", "exit"):
            print(_c(DIM, "  Goodbye.\n"))
            break

        # ── Phase 1: plan commands (with memory context) ──────────────────────
        p1_msgs = session.p1_messages(intent)
        raw_p1  = _think_and_collapse(
            p1_msgs,
            json_mode=True,
            label="Planning",
        )

        # ── Parse plan JSON ───────────────────────────────────────────────────
        try:
            plan: dict = _parse_json_safe(raw_p1)

            if "commands" not in plan or not isinstance(plan["commands"], list):
                raise ValueError("Expected 'commands' list in plan")

            commands = plan["commands"]
            if not commands:
                raise ValueError("Model returned an empty command list")

            # Validate each step has required fields
            for i, step in enumerate(commands):
                for key in ("command", "requires_sudo", "explanation"):
                    if key not in step:
                        raise ValueError(f"Step {i + 1} missing key '{key}'")
                if not step["command"].strip():
                    raise ValueError(f"Step {i + 1} has an empty command")

        except ValueError as exc:
            print(_c(RED, f"\n  [PARSE ERROR] {exc}"))
            print(_c(DIM,  f"  Raw: {raw_p1[:300]}"))
            print()
            continue

        # ── Show plan ───────────────────────────────────────────────
        overall    = plan.get("overall_explanation", "")
        confidence = float(plan.get("confidence", 0.0))
        adaptive   = bool(plan.get("adaptive", False))
        _print_plan(commands, overall, confidence, adaptive=adaptive)

        # ── Execute ───────────────────────────────────────────────────────────
        print()

        if adaptive:
            # Adaptive mode: run first command, then let LLM decide each next step
            results = _run_adaptive(intent, commands[0], session)
        else:
            # Static mode: run the pre-planned list in order
            results = _run_plan(commands)

        print()

        # ── Store turn in memory ──────────────────────────────────────────────
        session.add_turn(intent, raw_p1)

        # ── Phase 2: analyse combined output ──────────────────────────────────
        p2_payload = {
            "original_query": intent,
            "steps":          results,
        }
        raw_p2 = _think_and_collapse(
            session.p2_messages(p2_payload),
            json_mode=False,
            label="Analysing",
        )

        # ── Show final result ─────────────────────────────────────────────────
        any_failed = any(r["exit_code"] != 0 for r in results)
        status     = _c(RED, "✗") if any_failed else _c(GREEN, "✓")
        analysis   = textwrap.fill(
            raw_p2 or "(no analysis returned)",
            width=58,
            initial_indent="     ",
            subsequent_indent="     ",
        )
        print(f"\n  {status}  {_c(WHITE, analysis.strip())}\n")


# ─── Entry point ───────────────────────────────────────────────────────────────

if __name__ == "__main__":
    run()
