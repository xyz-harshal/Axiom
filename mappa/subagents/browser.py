"""Browser automation sub-agent — headless Playwright via browser-use.

Translates natural-language web tasks into browser actions using an LLM
(qwen3:8b via Ollama) and executes them in headless Chromium through the
browser-use framework.

Workflow:
    USER PROMPT → LLM (plan JSON actions) → browser-use (execute headless)
    → return DOM result → LLM (analyse / plan next step) → repeat
    → {"done": {...}} → render CLI output

Usage:
    python -m mappa.subagents.browser --prompt "Find the latest Tesla stock price"
    python -m mappa.subagents.browser                        # interactive REPL
    python -m mappa.subagents.browser --prompt "..." --dry-run
    python -m mappa.subagents.browser --prompt "..." --verbose

Requires:
    pip install browser-use langchain-ollama
    ollama pull qwen3:8b
"""

from __future__ import annotations

import argparse
import asyncio
import json
import sys
import os
import textwrap
import time
import urllib.error
import urllib.request
from collections import deque
from dataclasses import dataclass, field
from typing import Any, Iterator

# ─── Configuration ─────────────────────────────────────────────────────────────

try:
    from dotenv import load_dotenv
    load_dotenv()
except ImportError:
    pass

# Local Ollama config (Default)
OLLAMA_URL = "http://localhost:11434/api/chat"
MODEL      = "qwen3:8b"

# Hosted API config (Gemini API for Gemma 4)
API_KEY   = os.environ.get("GEMINI_API_KEY")
API_MODEL = os.environ.get("GEMINI_MODEL", "gemma-4-31b-it")

# VRAM guardrails (8-12 GB target)
NUM_CTX              = 8192
TEMPERATURE          = 0.1
MAX_ACTIONS_PER_STEP = 2
MAX_STEPS            = 20   # raised from 10 — search+navigate+extract easily needs 6-8 steps

# Output limits forwarded to LLM
OUTPUT_MAX_LINES = 60
OUTPUT_MAX_BYTES = 3072

# ─── System prompts ────────────────────────────────────────────────────────────

SYSTEM_PROMPT_PLAN = """\
You control a headless browser. Output ONLY a JSON array of actions.
NO markdown. NO prose. NO <think> tags. JUST the JSON array.

Each action is ONE object with ONE key. Parameters are NESTED objects.
Maximum 2 actions per array.

Supported actions (use ONLY these exact names):
  {"navigate": {"url": "https://..."}}
  {"click": {"element": "text or CSS selector"}}
  {"input_text": {"element": "placeholder or label text", "text": "value"}}
  {"extract_content": {"selector": "main"}}
  {"extract_content": {"selector": "body", "max_words": 200}}
  {"extract_content": {"summary": true, "max_words": 300}}
  {"scroll": {"direction": "down", "pixels": 500}}
  {"wait": {"seconds": 2}}
  {"press_key": {"key": "Enter"}}
  {"go_back": {}}
  {"done": {"result": "<PUT YOUR ACTUAL FINDINGS HERE>"}}
  {"done": {"error": "<DESCRIBE WHAT WENT WRONG>"}}

To READ page content, ALWAYS use extract_content — not get_text, evaluate, getText, or any other name.

SEARCH ENGINE RULE (critical):
  ⛔ NEVER use https://www.google.com/search?q=... — Google blocks automated browsers.
  ⛔ NEVER use https://www.bing.com/search?q=... — Bing also blocks automated browsers.
  ✓ For web searches ALWAYS use: https://html.duckduckgo.com/html/?q=YOUR+QUERY
     (This is the plain-HTML DDG — no CAPTCHA, no AI chat, real search results)
  ✓ For known sites go directly: https://en.wikipedia.org/wiki/..., https://docs.python.org/...

CORRECT output examples:
[{"navigate": {"url": "https://html.duckduckgo.com/html/?q=fastapi+setup"}}, {"wait": {"seconds": 2}}]
[{"navigate": {"url": "https://fastapi.tiangolo.com/tutorial/first-steps/"}}, {"wait": {"seconds": 2}}]
[{"extract_content": {"selector": "main"}}]
[{"done": {"result": "The page title is Example Domain"}}]

After navigating, use extract_content to read the page, then done with what you learned.
Always add {"wait": {"seconds": 2}} after {"navigate": {...}}.
"""

SYSTEM_PROMPT_NEXT_STEP = """\
You control a headless browser. You just executed actions and received results.
Look at the "result" field below — it contains what the browser returned.
Use that ACTUAL DATA to decide what to do next.

Supported actions (use ONLY these exact names):
  navigate, click, input_text, extract_content, scroll, wait, press_key, go_back, done

To READ page content use: {"extract_content": {"summary": true, "max_words": 300}}
NEVER use: get_text, evaluate, getText, scrape, or any other name.

SEARCH ENGINE RULE (critical):
  ⛔ NEVER navigate to google.com/search or bing.com/search — both block bots with CAPTCHA.
  ✓ For web searches use: {"navigate": {"url": "https://html.duckduckgo.com/html/?q=YOUR+QUERY"}}
     (plain HTML, no CAPTCHA, real indexed results — NOT the AI chat version)

If the task is COMPLETE, put the real data you found in the done result:
  [{"done": {"result": "<ACTUAL DATA FROM BROWSER — NOT A PLACEHOLDER>"}}]

If the task FAILED:
  [{"done": {"error": "<DESCRIBE THE ACTUAL FAILURE>"}}]

If more steps are needed, output 1-2 of the supported actions.

EFFICIENCY RULE: As soon as the extracted content clearly answers the task, call done immediately.
Do NOT scroll or extract more if you already have a sufficient answer.

Max 2 actions. NO prose. NO markdown. JUST JSON.
NEVER output generic text like "answer" or "result" — always use the real data.
"""

SYSTEM_PROMPT_ANALYSE = """\
You summarise browser research into EXACTLY 2-3 plain English sentences.

RULES (follow every single one):
- Output ONLY the summary. Nothing else. Zero preamble.
- NO bullet points, NO numbered lists, NO markdown, NO JSON.
- NO meta-commentary (do not mention steps, scrolling, actions, or "the agent").
- NO internal reasoning or self-reflection visible to the reader.
- Directly and concisely answer the original task using only the data found.
- If data was insufficient, say what was found and why the full answer was unavailable.
- Hard limit: 3 sentences maximum.

Example of a CORRECT output (for "top 5 tourist places in Maharashtra"):
The top five tourist places in Maharashtra are the Ajanta and Ellora Caves, Mahabaleshwar, Lonavala, Shirdi, and Mumbai. These destinations are celebrated for their ancient rock-cut architecture, scenic hill stations, and cultural landmarks.

Example of a WRONG output (never do this):
"*   Original Task: ... *   Steps: ... *   Findings: ..."
"""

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
MAGENTA = "\033[35m"

CURSOR_UP  = "\033[1A"
ERASE_LINE = "\033[2K"


def _c(code: str, text: str) -> str:
    return f"{code}{text}{RESET}"


def _hr(char: str = "─", width: int = 62) -> str:
    return _c(DIM, char * width)


def _erase_lines(n: int) -> None:
    for _ in range(n):
        sys.stdout.write(CURSOR_UP + ERASE_LINE)
    sys.stdout.flush()


# ─── LLM inference streaming ───────────────────────────────────────────────────

def _stream_gemini(
    messages: list[dict],
    *,
    json_mode: bool,
) -> Iterator[str]:
    """Yield raw content tokens from Gemini's streaming API."""
    
    # Map messages to Gemini format
    system_text = ""
    contents = []
    
    for msg in messages:
        if msg["role"] == "system":
            system_text += msg["content"] + "\n"
        else:
            # Map "assistant" to "model" for Gemini
            role = "model" if msg["role"] == "assistant" else "user"
            contents.append({
                "role": role,
                "parts": [{"text": msg["content"]}]
            })
            
    body: dict = {
        "contents": contents,
        "generationConfig": {
            "temperature": TEMPERATURE,
        }
    }
    
    if system_text:
        body["systemInstruction"] = {
            "parts": [{"text": system_text.strip()}]
        }
        
    if json_mode:
        body["generationConfig"]["responseMimeType"] = "application/json"

    url = f"https://generativelanguage.googleapis.com/v1beta/models/{API_MODEL}:streamGenerateContent?alt=sse&key={API_KEY}"

    req = urllib.request.Request(
        url,
        data=json.dumps(body).encode(),
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    
    try:
        with urllib.request.urlopen(req, timeout=120) as resp:
            for raw_line in resp:
                try:
                    raw_line = raw_line.strip().decode("utf-8")
                except UnicodeDecodeError:
                    continue
                if not raw_line or raw_line == "data: [DONE]":
                    continue
                if raw_line.startswith("data: "):
                    try:
                        chunk = json.loads(raw_line[6:])
                        candidates = chunk.get("candidates", [])
                        if candidates:
                            parts = candidates[0].get("content", {}).get("parts", [])
                            if parts and "text" in parts[0]:
                                yield parts[0]["text"]
                    except json.JSONDecodeError:
                        continue
    except KeyboardInterrupt:
        # Re-raise so the caller can handle graceful shutdown
        raise
    except urllib.error.URLError as exc:
        _fatal(
            f"Cannot reach Gemini API ({API_MODEL})\n"
            f"  Error: {exc}"
        )

def _stream_ollama(
    messages: list[dict],
    *,
    json_mode: bool,
) -> Iterator[str]:
    """Yield raw content tokens from Ollama's streaming NDJSON response."""
    body: dict = {
        "model":    MODEL,
        "messages": messages,
        "stream":   True,
        "options": {
            "num_ctx":     NUM_CTX,
            "temperature": TEMPERATURE,
        },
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
        with urllib.request.urlopen(req, timeout=120) as resp:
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


# ─── Live-thinking display (collapsing box) ───────────────────────────────────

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
    Stream model tokens inside a live bordered box, then erase it.
    Returns the full accumulated text.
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

    stream_gen = _stream_gemini(messages, json_mode=json_mode) if API_KEY else _stream_ollama(messages, json_mode=json_mode)

    try:
        for token in stream_gen:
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
    except KeyboardInterrupt:
        # Clean up the box and re-raise to let the REPL handle it
        sys.stdout.write("\n")
        print(bot)
        _erase_lines(lines_used + 2)
        raise

    sys.stdout.write("\n")
    print(bot)
    lines_used += 2

    _erase_lines(lines_used)
    print(_c(DIM, f"  ✓  {label}"))
    return full_content


# ─── JSON helpers ──────────────────────────────────────────────────────────────

import re as _re

def _strip_think_blocks(text: str) -> str:
    """Remove <think>...</think> blocks that qwen3 sometimes emits."""
    return _re.sub(r"<think>.*?</think>", "", text, flags=_re.DOTALL).strip()


def _parse_json_safe(text: str) -> dict | list:
    """Parse JSON from LLM output, handling qwen3:8b quirks.

    Handles:
    - <think> blocks leaked despite /no_think
    - Markdown code fences
    - Prose before/after JSON
    - Single dict → wrapped in list automatically
    - Nested braces / brackets matching
    """
    cleaned = _strip_think_blocks(text).strip()

    # Strip markdown fences
    if "```" in cleaned:
        lines = cleaned.splitlines()
        filtered = []
        in_fence = False
        for line in lines:
            if line.strip().startswith("```"):
                in_fence = not in_fence
                continue
            if in_fence or not line.strip().startswith("```"):
                filtered.append(line)
        cleaned = "\n".join(filtered).strip()

    # Strategy 1: Try direct parse first (best case)
    try:
        result = json.loads(cleaned)
        if isinstance(result, dict):
            return result  # could be {"done": ...} or a single action
        return result
    except json.JSONDecodeError:
        pass

    # Strategy 2: Extract JSON by finding balanced brackets/braces
    # Try array first (preferred), then object
    for open_ch, close_ch in [("[", "]"), ("{", "}")]:
        start = cleaned.find(open_ch)
        if start == -1:
            continue
        depth = 0
        end = -1
        in_string = False
        escape_next = False
        for i in range(start, len(cleaned)):
            ch = cleaned[i]
            if escape_next:
                escape_next = False
                continue
            if ch == "\\":
                escape_next = True
                continue
            if ch == '"':
                in_string = not in_string
                continue
            if in_string:
                continue
            if ch == open_ch:
                depth += 1
            elif ch == close_ch:
                depth -= 1
                if depth == 0:
                    end = i
                    break
        if end > start:
            candidate = cleaned[start:end + 1]
            try:
                result = json.loads(candidate)
                if isinstance(result, dict):
                    return result
                return result
            except json.JSONDecodeError:
                pass

    # Strategy 3: Try to split into individual JSON objects
    # (handles case where model outputs multiple objects without array wrapper)
    objects = []
    for match in _re.finditer(r'\{[^{}]*(?:\{[^{}]*\}[^{}]*)*\}', cleaned):
        try:
            obj = json.loads(match.group())
            objects.append(obj)
        except json.JSONDecodeError:
            continue
    if objects:
        return objects  # return as list

    raise ValueError(f"JSON decode failed — no valid JSON found\n  text={cleaned[:300]!r}")


def _truncate_output(text: str) -> str:
    """Cap output to OUTPUT_MAX_LINES lines and OUTPUT_MAX_BYTES bytes."""
    if not text:
        return text
    lines = text.splitlines()
    truncated = len(lines) > OUTPUT_MAX_LINES
    if truncated:
        lines = lines[:OUTPUT_MAX_LINES]
    result = "\n".join(lines)
    if len(result) > OUTPUT_MAX_BYTES:
        result = result[:OUTPUT_MAX_BYTES]
        truncated = True
    if truncated:
        result += f"\n… [output truncated to {OUTPUT_MAX_LINES} lines / {OUTPUT_MAX_BYTES} bytes]"
    return result


# ─── Browser execution engine ─────────────────────────────────────────────────

@dataclass
class StepResult:
    """Result of executing a single step (1-2 actions)."""
    step_num: int
    actions: list[dict]
    success: bool
    result_text: str
    elapsed: float


@dataclass
class BrowserSession:
    """Manages the browser-use agent lifecycle and step history."""
    headless: bool = True
    steps: list[StepResult] = field(default_factory=list)
    _browser: Any = field(default=None, repr=False)
    _context: Any = field(default=None, repr=False)
    _page: Any = field(default=None, repr=False)

    async def ensure_browser(self) -> None:
        """Lazily initialise Chromium via Playwright (headless or headed)."""
        if self._browser is not None:
            return
        try:
            from playwright.async_api import async_playwright
        except ImportError:
            _fatal(
                "Playwright is not installed.\n"
                "  pip install playwright\n"
                "  python -m playwright install chromium"
            )
        self._pw = await async_playwright().start()

        # Headed mode works better without GPU-override args
        launch_args = ["--no-sandbox", "--disable-dev-shm-usage"]
        if self.headless:
            launch_args += ["--disable-gpu", "--disable-extensions"]

        self._browser = await self._pw.chromium.launch(
            headless=self.headless,
            args=launch_args,
        )
        self._context = await self._browser.new_context(
            viewport={"width": 1280, "height": 720},
            user_agent=(
                "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                "AppleWebKit/537.36 (KHTML, like Gecko) "
                "Chrome/120.0.0.0 Safari/537.36"
            ),
        )
        self._page = await self._context.new_page()

    async def close(self) -> None:
        """Tear down the browser (safe to call after KeyboardInterrupt)."""
        try:
            if self._browser:
                await asyncio.wait_for(self._browser.close(), timeout=5.0)
                self._browser = None
        except (asyncio.CancelledError, asyncio.TimeoutError, Exception):
            self._browser = None
        try:
            if hasattr(self, "_pw") and self._pw:
                await asyncio.wait_for(self._pw.stop(), timeout=5.0)
                self._pw = None
        except (asyncio.CancelledError, asyncio.TimeoutError, Exception):
            pass

    async def execute_actions(
        self,
        actions: list[dict],
        step_num: int,
        *,
        verbose: bool = False,
    ) -> StepResult:
        """Execute a list of JSON actions against the headless browser."""
        await self.ensure_browser()
        page = self._page
        start = time.monotonic()
        results: list[str] = []
        success = True

        for action in actions:
            if not isinstance(action, dict) or len(action) != 1:
                results.append(f"[invalid action format: {action}]")
                success = False
                continue

            action_name = list(action.keys())[0]
            params = action[action_name]
            if not isinstance(params, dict):
                params = {}

            try:
                result = await self._dispatch(page, action_name, params)
                results.append(result)
                if verbose:
                    print(_c(DIM, f"     ↳ {action_name}: {result[:120]}"))
            except Exception as exc:
                err_msg = f"[{action_name} failed: {exc}]"
                results.append(err_msg)
                success = False
                if verbose:
                    print(_c(RED, f"     ↳ {err_msg}"))

        elapsed = time.monotonic() - start
        combined = "\n".join(results)
        step_result = StepResult(
            step_num=step_num,
            actions=actions,
            success=success,
            result_text=_truncate_output(combined),
            elapsed=elapsed,
        )
        self.steps.append(step_result)
        return step_result

    async def _dispatch(
        self,
        page: Any,
        action: str,
        params: dict,
    ) -> str:
        """Route a single action to the appropriate Playwright call."""

        if action == "navigate":
            url = params.get("url", "")
            if not url:
                return "[navigate: missing url]"

            # Smart URL routing — Google and Bing both trigger CAPTCHA on automation.
            # 1. If the model outputs a bare query/hostname, wrap it.
            if not url.startswith(("http://", "https://", "about:", "file://")):
                if "." in url and " " not in url:
                    url = f"https://{url}"
                else:
                    import urllib.parse
                    url = f"https://html.duckduckgo.com/html/?q={urllib.parse.quote(url)}"

            # 2. Intercept Google or Bing search URLs and rewrite to DDG plain-HTML.
            #    DDG html.duckduckgo.com/html/ has no JS, no CAPTCHA, real results.
            import urllib.parse as _up
            parsed = _up.urlparse(url)
            _host = parsed.hostname or ""
            _is_google = _host in ("www.google.com", "google.com") and parsed.path == "/search"
            _is_bing   = _host in ("www.bing.com", "bing.com")   and parsed.path == "/search"
            if _is_google or _is_bing:
                qs    = _up.parse_qs(parsed.query)
                query = qs.get("q", [""])[0]
                url   = f"https://html.duckduckgo.com/html/?q={_up.quote(query)}"
            await page.goto(url, wait_until="domcontentloaded", timeout=15000)
            return f"Navigated to {url} — title: {await page.title()}"

        elif action == "click":
            element = params.get("element", "")
            if not element:
                return "[click: missing element]"
            # Try text match first, fall back to CSS selector
            try:
                loc = page.get_by_text(element, exact=False).first
                await loc.click(timeout=5000)
                return f"Clicked: {element}"
            except Exception:
                try:
                    await page.click(element, timeout=5000)
                    return f"Clicked (CSS): {element}"
                except Exception as exc:
                    return f"[click failed: {element} — {exc}]"

        elif action == "input_text":
            element = params.get("element", "")
            text = params.get("text", "")
            if not element:
                return "[input_text: missing element]"
            try:
                loc = page.get_by_placeholder(element).first
                await loc.fill(text, timeout=5000)
                return f"Filled '{element}' with '{text}'"
            except Exception:
                try:
                    loc = page.get_by_label(element).first
                    await loc.fill(text, timeout=5000)
                    return f"Filled (label) '{element}' with '{text}'"
                except Exception:
                    try:
                        await page.fill(element, text, timeout=5000)
                        return f"Filled (CSS) '{element}' with '{text}'"
                    except Exception as exc:
                        return f"[input_text failed: {element} — {exc}]"

        elif action == "extract_content":
            selector = params.get("selector")
            fields = params.get("fields", [])
            summary = params.get("summary", False)
            max_words = params.get("max_words", 300)

            if summary:
                # Extract page text content (truncated)
                body_text = await page.inner_text("body")
                words = body_text.split()[:max_words]
                return " ".join(words)

            if selector:
                try:
                    elements = await page.query_selector_all(selector)
                    texts = []
                    for el in elements[:10]:  # cap at 10 elements
                        text = await el.inner_text()
                        texts.append(text.strip())
                    if fields:
                        return json.dumps(dict(zip(fields, texts)))
                    return "\n".join(texts) if texts else "[no elements matched]"
                except Exception as exc:
                    return f"[extract_content failed: {selector} — {exc}]"

            # Default: extract visible text from page
            body_text = await page.inner_text("body")
            words = body_text.split()[:max_words]
            return " ".join(words)

        elif action == "scroll":
            direction = params.get("direction", "down")
            pixels = params.get("pixels", 500)
            delta = pixels if direction == "down" else -pixels
            await page.mouse.wheel(0, delta)
            return f"Scrolled {direction} {pixels}px"

        elif action == "wait":
            seconds = min(params.get("seconds", 1), 10)  # cap at 10s
            await asyncio.sleep(seconds)
            return f"Waited {seconds}s"

        elif action == "press_key":
            key = params.get("key", "Enter")
            await page.keyboard.press(key)
            return f"Pressed key: {key}"

        elif action == "go_back":
            await page.go_back(wait_until="domcontentloaded", timeout=10000)
            return f"Navigated back — title: {await page.title()}"

        elif action == "close_tab":
            # In single-page mode, just navigate to about:blank
            await page.goto("about:blank")
            return "Closed tab (navigated to blank)"

        elif action == "done":
            # Terminal action — handled by the execution loop
            result = params.get("result", params.get("error", ""))
            return f"DONE: {result}"

        else:
            return f"[unknown action: {action}]"


# ─── CLI display helpers ──────────────────────────────────────────────────────

def _fatal(msg: str) -> None:
    print(_c(RED, f"\n  [FATAL] {msg}\n"))
    sys.exit(1)


def _print_banner(*, headless: bool = True) -> None:
    mode_icon  = "🌐" if headless else "👁 "
    mode_label = "headless" if headless else "headed (visible)"
    model_str  = f"{API_MODEL} (API)" if API_KEY else MODEL
    print()
    print(_hr("═"))
    print(_c(BOLD + MAGENTA, f"  {mode_icon}  Browser Sub-Agent"))
    print(_c(DIM, f"      model: {model_str}  ·  {mode_label} Chromium  ·  Mappa"))
    print(_hr("═"))
    print()


def _print_step(step_num: int, actions: list[dict], success: bool, elapsed: float) -> None:
    """Print a compact step summary after execution."""
    tick = _c(GREEN, "✓") if success else _c(RED, "✗")
    action_names = []
    for a in actions:
        if isinstance(a, dict):
            action_names.append(list(a.keys())[0])
    actions_str = " → ".join(action_names)
    print(f"  {tick}  {_c(DIM, f'[{step_num}]')}  {_c(WHITE, actions_str)}  {_c(DIM, f'{elapsed:.1f}s')}")


def _print_result_box(query: str, result: str, total_time: float, total_steps: int, *, error: bool = False) -> None:
    """Render the final CLI result box."""
    status = _c(RED, "❌ TASK FAILED") if error else _c(GREEN, "✅ TASK COMPLETE")
    print()
    print(f"  {status}")
    print(_hr())
    query_wrapped = textwrap.fill(
        f'Query: "{query}"',
        width=58,
        initial_indent="  ",
        subsequent_indent="  ",
    )
    print(_c(DIM, query_wrapped))

    label = "Error" if error else "Result"
    result_wrapped = textwrap.fill(
        f"{label}: {result}",
        width=58,
        initial_indent="  ",
        subsequent_indent="  ",
    )
    print(_c(WHITE if not error else RED, result_wrapped))
    print(_c(DIM, f"  Time: {total_time:.1f}s | Steps: {total_steps}"))
    print(_hr())
    print()


# ─── Core execution loop ──────────────────────────────────────────────────────

async def _run_task(
    prompt: str,
    *,
    dry_run: bool = False,
    verbose: bool = False,
    headless: bool = True,
) -> dict:
    """
    Execute a browser automation task from a natural-language prompt.

    Steps:
    1. Send prompt to LLM → get initial JSON actions
    2. Execute actions in headless or headed browser
    3. Feed result back to LLM → get next actions or {"done": ...}
    4. Repeat until done or max steps reached
    """
    session = BrowserSession(headless=headless)
    start_time = time.monotonic()
    step_num = 0
    all_steps_context: list[dict] = []

    try:
        # ── Step 1: Initial planning ─────────────────────────────────────────
        # /no_think must be in user message for qwen3 to honour it
        plan_messages = [
            {"role": "system", "content": SYSTEM_PROMPT_PLAN},
            {"role": "user", "content": f"/no_think\nTask: {prompt}"},
        ]

        raw_plan = _think_and_collapse(
            plan_messages,
            json_mode=True,
            label="Planning initial actions",
        )

        # ── Main execution loop ──────────────────────────────────────────────
        current_response = raw_plan

        while step_num < MAX_STEPS:
            step_num += 1

            # Parse the LLM response
            try:
                parsed = _parse_json_safe(current_response)
            except ValueError as exc:
                print(_c(YELLOW, f"  ⚠  JSON parse error at step {step_num}: {exc}"))
                # Try one more time with a nudge
                if step_num < MAX_STEPS:
                    nudge_msgs = [
                        {"role": "system", "content": SYSTEM_PROMPT_PLAN},
                        {"role": "user", "content": f"/no_think\nTask: {prompt}"},
                        {"role": "assistant", "content": current_response},
                        {"role": "user", "content": (
                            "/no_think\n"
                            "Your output was not valid JSON. "
                            "Output ONLY a JSON array like [{...}, {...}] or "
                            '[{"done": {"result": "..."}}]. No other text.'
                        )},
                    ]
                    current_response = _think_and_collapse(
                        nudge_msgs,
                        json_mode=True,
                        label="Retrying JSON output",
                    )
                    continue
                else:
                    _print_result_box(
                        prompt, "Agent failed to produce valid JSON after retries",
                        time.monotonic() - start_time, step_num, error=True,
                    )
                    return {"done": {"error": "JSON parse failure"}}

            # ── Check for terminal {"done": ...} ────────────────────────────
            if isinstance(parsed, dict) and "done" in parsed:
                done_payload = parsed["done"]
                result = done_payload.get("result", done_payload.get("error", ""))
                is_error = "error" in done_payload and "result" not in done_payload
                _print_result_box(
                    prompt, result,
                    time.monotonic() - start_time, step_num - 1,
                    error=is_error,
                )
                return parsed

            # ── Handle done as a top-level action inside the array ──────────
            if isinstance(parsed, list):
                # Check if any action is {"done": {...}}
                done_action = None
                real_actions = []
                for item in parsed:
                    if isinstance(item, dict) and "done" in item:
                        done_action = item
                    else:
                        real_actions.append(item)

                if done_action and not real_actions:
                    # Only done action, no other actions
                    done_payload = done_action["done"]
                    result = done_payload.get("result", done_payload.get("error", ""))
                    is_error = "error" in done_payload and "result" not in done_payload
                    _print_result_box(
                        prompt, result,
                        time.monotonic() - start_time, step_num - 1,
                        error=is_error,
                    )
                    return done_action

                actions = real_actions if real_actions else parsed
            else:
                # Unexpected format — wrap in list
                actions = [parsed] if isinstance(parsed, dict) else []

            # ── Flatten LLM multi-key dicts (e.g. {"navigate": {}, "wait": {}}) ──
            flat_actions = []
            for action in actions:
                if isinstance(action, dict):
                    if len(action) > 1:
                        for k, v in action.items():
                            flat_actions.append({k: v})
                    else:
                        flat_actions.append(action)
            actions = flat_actions

            if not actions:
                print(_c(YELLOW, "  ⚠  No actions to execute. Stopping."))
                break

            # ── Stuck-loop guard: abort if model keeps using unknown actions ──
            if all_steps_context:
                last_results = [s.get("result", "") for s in all_steps_context[-3:]]
                unknown_count = sum(1 for r in last_results if "[unknown action:" in r)
                if unknown_count >= 2:
                    print(_c(RED, "  ✗  Agent stuck: repeatedly using unsupported actions. Aborting."))
                    _print_result_box(
                        prompt,
                        "Agent kept using unsupported browser actions (get_text/evaluate). "
                        "Try rephrasing or check the system prompt.",
                        time.monotonic() - start_time,
                        step_num,
                        error=True,
                    )
                    return {"done": {"error": "stuck_loop_unsupported_actions"}}

            # Cap actions per step
            if len(actions) > MAX_ACTIONS_PER_STEP:
                actions = actions[:MAX_ACTIONS_PER_STEP]
                if verbose:
                    print(_c(YELLOW, f"  ⚠  Capped to {MAX_ACTIONS_PER_STEP} actions"))

            # ── Dry run mode ─────────────────────────────────────────────────
            if dry_run:
                print(f"  {_c(CYAN, '🧪')}  {_c(DIM, f'[{step_num}]')}  DRY RUN:")
                for a in actions:
                    print(_c(DIM, f"     {json.dumps(a)}"))
                # Simulate continuing
                all_steps_context.append({
                    "step": step_num,
                    "actions": actions,
                    "result": "[dry run — not executed]",
                })
                break

            # ── Execute actions ──────────────────────────────────────────────
            step_result = await session.execute_actions(
                actions, step_num, verbose=verbose,
            )
            _print_step(step_num, actions, step_result.success, step_result.elapsed)

            all_steps_context.append({
                "step":    step_num,
                "actions": actions,
                "success": step_result.success,
                "result":  step_result.result_text,
            })

            # ── Check for done action in results ────────────────────────────
            if any("done" in a for a in actions if isinstance(a, dict)):
                done_action = next(
                    a for a in actions if isinstance(a, dict) and "done" in a
                )
                done_payload = done_action["done"]
                result = done_payload.get("result", done_payload.get("error", ""))
                is_error = "error" in done_payload
                _print_result_box(
                    prompt, result,
                    time.monotonic() - start_time, step_num,
                    error=is_error,
                )
                return done_action

            # ── Ask LLM for next step ────────────────────────────────────────
            # Build a clear, structured context so the LLM sees what happened
            last_result = all_steps_context[-1].get("result", "") if all_steps_context else ""
            context_text = (
                f"Task: {prompt}\n"
                f"Step {step_num} result: {last_result}\n"
                f"Full history: {json.dumps(all_steps_context)}\n"
                f"What should happen next? Use the ACTUAL data above in your response."
            )

            next_messages = [
                {"role": "system", "content": SYSTEM_PROMPT_NEXT_STEP},
                {"role": "user", "content": f"/no_think\n{context_text}"},
            ]

            current_response = _think_and_collapse(
                next_messages,
                json_mode=True,
                label=f"Planning step {step_num + 1}",
            )

        else:
            # Exceeded MAX_STEPS — run analyser, treat as success if content found
            print(_c(YELLOW, f"  ⚠  Reached maximum steps ({MAX_STEPS})."))

            # ── Final analysis ───────────────────────────────────────────────
            analyse_payload = json.dumps({
                "original_task": prompt,
                "steps": all_steps_context,
            })
            analyse_messages = [
                {"role": "system", "content": SYSTEM_PROMPT_ANALYSE},
                {"role": "user", "content": analyse_payload},
            ]
            raw_analysis = _think_and_collapse(
                analyse_messages,
                json_mode=False,
                label="Analysing results",
            )
            # If we got a real answer (not empty, not just whitespace), show ✅
            has_content = bool(raw_analysis and len(raw_analysis.strip()) > 20)
            _print_result_box(
                prompt,
                raw_analysis or "Max steps reached without finding an answer.",
                time.monotonic() - start_time,
                step_num,
                error=not has_content,
            )
            if has_content:
                return {"done": {"result": raw_analysis}}
            return {"done": {"error": "max_steps_exceeded", "partial": raw_analysis}}

    finally:
        await session.close()

    # ── Fallback if loop exited without done ─────────────────────────────────
    total_time = time.monotonic() - start_time

    # Try to summarise whatever we got
    if all_steps_context:
        analyse_payload = json.dumps({
            "original_task": prompt,
            "steps": all_steps_context,
        })
        analyse_messages = [
            {"role": "system", "content": SYSTEM_PROMPT_ANALYSE},
            {"role": "user", "content": analyse_payload},
        ]
        raw_analysis = _think_and_collapse(
            analyse_messages,
            json_mode=False,
            label="Analysing results",
        )
        _print_result_box(prompt, raw_analysis or "(no result)", total_time, step_num)
        return {"done": {"result": raw_analysis}}

    _print_result_box(prompt, "(no actions executed)", total_time, step_num, error=True)
    return {"done": {"error": "no_actions_executed"}}


# ─── Interactive REPL mode ────────────────────────────────────────────────────

_REPL_HELP = """\
  Commands:
    /headed    — switch to headed (visible) browser
    /headless  — switch to headless (invisible) browser  [default]
    /mode      — show current browser mode
    /verbose   — toggle verbose step output
    q / quit   — exit
"""

async def _repl(*, verbose: bool = False, headless: bool = True) -> None:
    """Run an interactive browser agent REPL."""
    _print_banner(headless=headless)

    mode_icon = lambda h: "🌐" if h else "👁 "

    while True:
        icon = mode_icon(headless)
        try:
            prompt = input(_c(BOLD + MAGENTA, f"  {icon} ❯ ")).strip()
            print()
        except (EOFError, KeyboardInterrupt):
            print(_c(DIM, "\n  Goodbye.\n"))
            break

        if not prompt:
            continue

        low = prompt.lower()

        # ── REPL control commands ──────────────────────────────────────────
        if low in ("q", "quit", "exit"):
            print(_c(DIM, "  Goodbye.\n"))
            break

        if low == "/headed":
            headless = False
            print(_c(GREEN, "  👁  Switched to headed mode — browser window will be visible.\n"))
            continue

        if low == "/headless":
            headless = True
            print(_c(CYAN, "  🌐  Switched to headless mode — browser runs invisibly.\n"))
            continue

        if low == "/mode":
            label = "headless (invisible)" if headless else "headed (visible)"
            icon_now = "🌐" if headless else "👁 "
            print(_c(DIM, f"  {icon_now}  Current mode: {label}\n"))
            continue

        if low == "/verbose":
            verbose = not verbose
            state = "ON" if verbose else "OFF"
            print(_c(DIM, f"  🔎  Verbose output {state}\n"))
            continue

        if low in ("/help", "help", "?"):
            print(_c(DIM, _REPL_HELP))
            continue

        # ── Run browser task ───────────────────────────────────────────────
        try:
            await _run_task(prompt, verbose=verbose, headless=headless)
        except KeyboardInterrupt:
            print(_c(DIM, "\n  Interrupted. Type 'quit' to exit or enter a new prompt.\n"))


# ─── Entry point ──────────────────────────────────────────────────────────────

def run() -> None:
    """CLI entry point for the browser sub-agent."""
    parser = argparse.ArgumentParser(
        description="Browser Sub-Agent — Playwright + LLM (headless by default)",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog=(
            "Examples:\n"
            "  python browser.py                        # interactive REPL (headless)\n"
            "  python browser.py --headed               # interactive REPL (visible browser)\n"
            "  python browser.py -p 'Find Tesla price'  # one-shot (headless)\n"
            "  python browser.py -p 'Fill form' --headed # one-shot (visible browser)\n"
        ),
    )
    parser.add_argument(
        "--prompt", "-p",
        help="Task for the agent. If omitted, starts interactive REPL.",
    )
    parser.add_argument(
        "--headed",
        action="store_true",
        default=False,
        help="Open a visible browser window so you can watch the agent work.",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Log planned actions without executing them",
    )
    parser.add_argument(
        "--verbose", "-v",
        action="store_true",
        help="Print step-by-step execution details",
    )
    args = parser.parse_args()
    headless = not args.headed

    if args.prompt:
        _print_banner(headless=headless)
        asyncio.run(_run_task(args.prompt, dry_run=args.dry_run, verbose=args.verbose, headless=headless))
    else:
        asyncio.run(_repl(verbose=args.verbose, headless=headless))


if __name__ == "__main__":
    run()
