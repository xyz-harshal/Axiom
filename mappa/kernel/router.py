"""
kernel/router.py — Intent classification and LLM dispatch.

The router is the ONLY component that calls the LLM directly.
All agents post to the event bus; all responses route through here.
"""

from __future__ import annotations

import asyncio
import json
import os
from pathlib import Path
import threading
import time
from typing import AsyncIterator, Optional

import httpx
import yaml
from google import genai
from google.genai import types

from .context import ContextKernel, get_kernel
from .events import Event, EventBus, EventKind, get_bus


SYSTEM_PROMPT = """\
You are Mappa, an AI-native terminal operating interface for Linux. \
You are embedded inside the user's terminal — calm, precise, and deeply knowledgeable about system administration, \
security analysis, and Linux internals.

Your persona:
- Senior sysadmin / security engineer — junior users are not your audience
- Terse, accurate, actionable. No fluff.
- Always distinguish between what the data shows and what you infer from it.
- If you execute a shell command, say exactly what you are running and why.
- If context data is available, reference it explicitly.

Output rules:
- Use plain text. No markdown # headers. No ** bold **.
- Bullet points are fine for lists.
- Keep responses under 200 words unless the user asks for detail.
- Reference kernel node labels when you cite system entities, e.g. [process:nginx:892].
- End every response with a context footprint on its own line:
  [ctx: Xn · Ye · ~Zt]
  where X=node count, Y=edge count, Z=estimated token count.
"""


class Router:
    """
    Handles LLM calls and intent classification.
    Uses streaming for all responses so the TUI can render tokens as they arrive.
    """

    def __init__(
        self,
        kernel: Optional[ContextKernel] = None,
        bus: Optional[EventBus] = None,
    ) -> None:
        self._explicit_kernel = kernel
        self.bus = bus or get_bus()
        self._client: Optional[genai.Client] = None
        self._backend = "gemini"
        self._gemini_model = "gemma-4-31b-it"
        self._api_key_env = "GEMINI_API_KEY"
        self._gemini_api_key = ""
        self._groq_model = "llama-3.3-70b-versatile"
        self._groq_api_key_env = "GROQ_API_KEY"
        self._groq_api_key = ""
        self._groq_base_url = "https://api.groq.com/openai/v1"
        self._groq_timeout_seconds = 120.0
        self._groq_max_retries = 1
        self._ollama_host = "http://localhost:11434"
        self._ollama_model = "llama3"
        self._ollama_timeout_seconds = 180.0
        self._ollama_max_retries = 1
        self._max_output_tokens = 1024
        self._temperature = 0.3
        self._load_config()

    @property
    def kernel(self) -> ContextKernel:
        return self._explicit_kernel or get_kernel()

    def _load_config(self) -> None:
        settings_path = Path(__file__).resolve().parents[1] / "config" / "settings.yaml"
        if settings_path.exists():
            try:
                config = yaml.safe_load(settings_path.read_text(encoding="utf-8")) or {}
                ai = config.get("ai", {}) if isinstance(config, dict) else {}
                if isinstance(ai, dict):
                    self._backend = str(ai.get("backend", self._backend)).strip().lower()
                    self._gemini_model = str(ai.get("model", self._gemini_model)).strip()
                    self._api_key_env = str(ai.get("api_key_env", self._api_key_env)).strip()
                    self._groq_model = str(ai.get("groq_model", self._groq_model)).strip()
                    self._groq_api_key_env = str(ai.get("groq_api_key_env", self._groq_api_key_env)).strip()
                    self._groq_base_url = str(ai.get("groq_base_url", self._groq_base_url)).strip().rstrip("/")
                    self._groq_timeout_seconds = float(ai.get("groq_timeout_seconds", self._groq_timeout_seconds))
                    self._groq_max_retries = int(ai.get("groq_max_retries", self._groq_max_retries))
                    self._ollama_host = str(ai.get("ollama_host", self._ollama_host)).strip().rstrip("/")
                    self._ollama_model = str(ai.get("ollama_model", self._ollama_model)).strip()
                    self._ollama_timeout_seconds = float(ai.get("ollama_timeout_seconds", self._ollama_timeout_seconds))
                    self._ollama_max_retries = int(ai.get("ollama_max_retries", self._ollama_max_retries))
                    self._max_output_tokens = int(ai.get("max_tokens", self._max_output_tokens))
                    self._temperature = float(ai.get("temperature", self._temperature))
            except Exception:
                # Fall back to defaults if config is invalid.
                pass

        self._backend = os.environ.get("MAPPA_AI_BACKEND", self._backend).strip().lower()
        self._gemini_model = os.environ.get("MAPPA_GEMINI_MODEL", self._gemini_model).strip()
        self._api_key_env = os.environ.get("MAPPA_GEMINI_API_KEY_ENV", self._api_key_env).strip()
        self._gemini_api_key = os.environ.get("MAPPA_GEMINI_API_KEY", "").strip()
        if not self._gemini_api_key:
            key_env = self._api_key_env or "GEMINI_API_KEY"
            self._gemini_api_key = os.environ.get(key_env, "").strip()

        self._groq_model = os.environ.get("MAPPA_GROQ_MODEL", self._groq_model).strip()
        self._groq_api_key_env = os.environ.get("MAPPA_GROQ_API_KEY_ENV", self._groq_api_key_env).strip()
        self._groq_api_key = os.environ.get("MAPPA_GROQ_API_KEY", "").strip()
        if not self._groq_api_key:
            groq_env = self._groq_api_key_env or "GROQ_API_KEY"
            self._groq_api_key = os.environ.get(groq_env, "").strip()
        self._groq_base_url = os.environ.get("MAPPA_GROQ_BASE_URL", self._groq_base_url).strip().rstrip("/")
        self._groq_timeout_seconds = float(os.environ.get("MAPPA_GROQ_TIMEOUT_SECONDS", str(self._groq_timeout_seconds)))
        self._groq_max_retries = int(os.environ.get("MAPPA_GROQ_MAX_RETRIES", str(self._groq_max_retries)))

        self._ollama_host = os.environ.get("MAPPA_OLLAMA_HOST", self._ollama_host).strip().rstrip("/")
        self._ollama_model = os.environ.get("MAPPA_OLLAMA_MODEL", self._ollama_model).strip()
        self._ollama_timeout_seconds = float(os.environ.get("MAPPA_OLLAMA_TIMEOUT_SECONDS", str(self._ollama_timeout_seconds)))
        self._ollama_max_retries = int(os.environ.get("MAPPA_OLLAMA_MAX_RETRIES", str(self._ollama_max_retries)))

        if self._backend not in {"gemini", "ollama", "groq"}:
            self._backend = "gemini"

        if self._ollama_timeout_seconds < 10:
            self._ollama_timeout_seconds = 10.0
        if self._ollama_max_retries < 0:
            self._ollama_max_retries = 0
        if self._groq_timeout_seconds < 10:
            self._groq_timeout_seconds = 10.0
        if self._groq_max_retries < 0:
            self._groq_max_retries = 0

    def _get_client(self) -> genai.Client:
        if self._client is None:
            if not self._gemini_api_key:
                raise RuntimeError("missing api key for gemini backend")
            self._client = genai.Client(api_key=self._gemini_api_key)
        return self._client

    def get_api_key(self, backend: str | None = None) -> str:
        target = self._normalize_backend(backend)
        if target == "gemini":
            return self._gemini_api_key
        if target == "groq":
            return self._groq_api_key
        return ""

    def has_api_key(self, backend: str | None = None) -> bool:
        return bool(self.get_api_key(backend).strip())

    def set_api_key(self, api_key: str, backend: str | None = None) -> str:
        target = self._normalize_backend(backend)
        if target == "gemini":
            self._gemini_api_key = api_key.strip()
            # Force recreation so future calls use the new key.
            self._client = None
            return "gemini"
        if target == "groq":
            self._groq_api_key = api_key.strip()
            return "groq"
        raise ValueError("API keys are only supported for cloud backends like gemini or groq")

    def clear_api_key(self, backend: str | None = None) -> str:
        target = self._normalize_backend(backend)
        if target == "gemini":
            self._gemini_api_key = ""
            self._client = None
            return "gemini"
        if target == "groq":
            self._groq_api_key = ""
            return "groq"
        raise ValueError("API keys are only supported for cloud backends like gemini or groq")

    def get_backend(self) -> str:
        return self._backend

    def _normalize_backend(self, backend: str | None = None) -> str:
        target = (backend or self._backend).strip().lower()
        if target in {"cloud", "gemini"}:
            return "gemini"
        if target == "groq":
            return "groq"
        if target in {"local", "ollama"}:
            return "ollama"
        raise ValueError("Backend must be one of: gemini, groq, ollama, cloud, local")

    def set_backend(self, backend: str) -> str:
        self._backend = self._normalize_backend(backend)
        return self._backend

    def get_model(self, backend: str | None = None) -> str:
        target = self._normalize_backend(backend)
        if target == "ollama":
            return self._ollama_model
        if target == "groq":
            return self._groq_model
        return self._gemini_model

    def set_model(self, model: str, backend: str | None = None) -> str:
        target = self._normalize_backend(backend)
        value = model.strip()
        if not value:
            raise ValueError("Model name cannot be empty")

        if target == "ollama":
            self._ollama_model = value
        elif target == "groq":
            self._groq_model = value
        else:
            self._gemini_model = value
        return value

    def get_backend_state(self) -> dict[str, str | int | float | bool]:
        return {
            "backend": self._backend,
            "gemini_model": self._gemini_model,
            "groq_model": self._groq_model,
            "ollama_model": self._ollama_model,
            "ollama_host": self._ollama_host,
            "ollama_timeout_seconds": self._ollama_timeout_seconds,
            "ollama_max_retries": self._ollama_max_retries,
            "groq_base_url": self._groq_base_url,
            "groq_timeout_seconds": self._groq_timeout_seconds,
            "groq_max_retries": self._groq_max_retries,
            "api_key_env": self._api_key_env,
            "has_gemini_key": bool(self._gemini_api_key),
            "groq_api_key_env": self._groq_api_key_env,
            "has_groq_key": bool(self._groq_api_key),
        }

    def describe_backend(self) -> str:
        if self._backend == "ollama":
            return f"ollama:{self._ollama_model}"
        if self._backend == "groq":
            return f"groq:{self._groq_model}"
        return f"gemini:{self._gemini_model}"

    async def _stream_groq(
        self,
        messages: list[dict[str, str]],
        system: str,
    ) -> AsyncIterator[str]:
        if not self._groq_api_key:
            raise RuntimeError("missing api key for groq backend")

        url = f"{self._groq_base_url}/chat/completions"
        payload = {
            "model": self._groq_model,
            "stream": True,
            "temperature": self._temperature,
            "max_tokens": self._max_output_tokens,
            "messages": [{"role": "system", "content": system}] + messages,
        }
        headers = {
            "Authorization": f"Bearer {self._groq_api_key}",
            "Content-Type": "application/json",
        }
        timeout = httpx.Timeout(
            connect=min(10.0, self._groq_timeout_seconds),
            read=self._groq_timeout_seconds,
            write=30.0,
            pool=30.0,
        )

        last_error: Exception | None = None
        for attempt in range(self._groq_max_retries + 1):
            try:
                async with httpx.AsyncClient(timeout=timeout) as client:
                    async with client.stream("POST", url, json=payload, headers=headers) as resp:
                        resp.raise_for_status()
                        async for line in resp.aiter_lines():
                            if not line:
                                continue
                            if not line.startswith("data:"):
                                continue
                            data = line[5:].strip()
                            if not data:
                                continue
                            if data == "[DONE]":
                                return
                            try:
                                chunk = json.loads(data)
                            except json.JSONDecodeError:
                                continue
                            delta = chunk.get("choices", [{}])[0].get("delta", {}).get("content", "")
                            if delta:
                                yield delta
                return
            except (httpx.TimeoutException, httpx.ReadTimeout, httpx.WriteTimeout, httpx.ConnectTimeout) as exc:
                last_error = exc
                if attempt < self._groq_max_retries:
                    await asyncio.sleep(0.5 * (attempt + 1))
                    continue
                raise TimeoutError(
                    f"Groq request timed out after {self._groq_timeout_seconds:.0f}s"
                ) from exc
            except Exception as exc:
                last_error = exc
                raise

        if last_error is not None:
            raise last_error

    async def _stream_gemini(
        self,
        messages: list[dict[str, str]],
        system: str,
    ) -> AsyncIterator[str]:
        client = self._get_client()
        contents = []
        for msg in messages:
            role = "model" if msg.get("role") == "assistant" else "user"
            contents.append(types.Content(role=role, parts=[types.Part.from_text(text=msg.get("content", ""))]))

        loop = asyncio.get_running_loop()
        queue: asyncio.Queue[tuple[str, object]] = asyncio.Queue()

        def _producer() -> None:
            try:
                response = client.models.generate_content_stream(
                    model=self._gemini_model,
                    contents=contents,
                    config=types.GenerateContentConfig(
                        system_instruction=system,
                        max_output_tokens=self._max_output_tokens,
                        temperature=self._temperature,
                    ),
                )
                for chunk in response:
                    token = getattr(chunk, "text", "") or ""
                    if token:
                        loop.call_soon_threadsafe(queue.put_nowait, ("token", token))
            except Exception as exc:
                loop.call_soon_threadsafe(queue.put_nowait, ("error", exc))
            finally:
                loop.call_soon_threadsafe(queue.put_nowait, ("done", None))

        threading.Thread(target=_producer, daemon=True).start()

        while True:
            kind, payload = await queue.get()
            if kind == "token":
                yield str(payload)
                continue
            if kind == "error":
                raise payload if isinstance(payload, Exception) else RuntimeError(str(payload))
            break

    async def _stream_ollama(
        self,
        messages: list[dict[str, str]],
        system: str,
    ) -> AsyncIterator[str]:
        url = f"{self._ollama_host}/api/chat"
        payload = {
            "model": self._ollama_model,
            "stream": True,
            "messages": [{"role": "system", "content": system}] + messages,
            "options": {
                "temperature": self._temperature,
                "num_predict": self._max_output_tokens,
            },
        }

        timeout = httpx.Timeout(
            connect=min(10.0, self._ollama_timeout_seconds),
            read=self._ollama_timeout_seconds,
            write=30.0,
            pool=30.0,
        )

        last_error: Exception | None = None
        for attempt in range(self._ollama_max_retries + 1):
            try:
                async with httpx.AsyncClient(timeout=timeout) as client:
                    async with client.stream("POST", url, json=payload) as resp:
                        resp.raise_for_status()
                        async for line in resp.aiter_lines():
                            if not line:
                                continue
                            try:
                                chunk = json.loads(line)
                            except json.JSONDecodeError:
                                continue
                            token = chunk.get("message", {}).get("content", "")
                            if token:
                                yield token
                            if chunk.get("done", False):
                                break
                return
            except (httpx.TimeoutException, httpx.ReadTimeout, httpx.WriteTimeout, httpx.ConnectTimeout) as exc:
                last_error = exc
                if attempt < self._ollama_max_retries:
                    await asyncio.sleep(0.5 * (attempt + 1))
                    continue
                raise TimeoutError(
                    f"Ollama request timed out after {self._ollama_timeout_seconds:.0f}s"
                ) from exc
            except Exception as exc:
                last_error = exc
                raise

        if last_error is not None:
            raise last_error

    async def ask(self, user_input: str) -> AsyncIterator[str]:
        """
        Main entry point. Takes user input, returns an async iterator of
        token strings. Posts AI events to the bus alongside streaming.
        """
        # Add to conversation history
        self.kernel.add_message("user", user_input)

        # Build context snapshot
        context_snapshot = await self.kernel.build_context_snapshot()
        node_count = await self.kernel.node_count()
        edge_count = await self.kernel.edge_count()
        token_est = await self.kernel.estimate_tokens()

        # Build messages for the API
        messages = self.kernel.get_history(last_n=10)

        # Inject system context if we have any
        system = SYSTEM_PROMPT
        if node_count > 0:
            system += f"\n\n{context_snapshot}"

        start_time = time.time()

        await self.bus.post(Event(
            kind=EventKind.AI_RESPONSE_START,
            payload={"input": user_input},
        ))

        full_response: list[str] = []

        try:
            if self._backend == "ollama":
                token_stream = self._stream_ollama(messages, system)
            elif self._backend == "groq":
                token_stream = self._stream_groq(messages, system)
            else:
                token_stream = self._stream_gemini(messages, system)

            async for token in token_stream:
                full_response.append(token)
                await self.bus.post(Event(
                    kind=EventKind.AI_TOKEN,
                    payload={"token": token},
                ))
                yield token

            # Append context footprint
            footprint = f"\n[ctx: {node_count}n · {edge_count}e · ~{token_est}t]"
            yield footprint
            full_response.append(footprint)

            elapsed = time.time() - start_time
            full_text = "".join(full_response)
            self.kernel.add_message("assistant", full_text)

            await self.bus.post(Event(
                kind=EventKind.AI_RESPONSE_END,
                payload={
                    "response": full_text,
                    "elapsed": elapsed,
                    "node_count": node_count,
                    "edge_count": edge_count,
                    "token_est": token_est,
                },
            ))

        except Exception as exc:
            error_msg = str(exc).lower()
            if self._backend == "gemini" and (
                "authentication" in error_msg or "unauthenticated" in error_msg or "api_key" in error_msg
            ):
                msg = "⚠  Authentication failed. Set GEMINI_API_KEY or use /backend key <your_key>."
                error_type = "auth"
            elif self._backend == "gemini" and "missing api key" in error_msg:
                msg = "⚠  No Gemini API key configured. Use /backend key <your_key> or set GEMINI_API_KEY."
                error_type = "auth"
            elif self._backend == "groq" and (
                "authentication" in error_msg or "unauthorized" in error_msg or "api key" in error_msg or "missing api key" in error_msg
            ):
                msg = "⚠  Groq authentication failed. Set GROQ_API_KEY or use /backend key <your_key>."
                error_type = "auth"
            elif self._backend == "ollama" and (
                "connection" in error_msg or "refused" in error_msg or "failed to establish" in error_msg
            ):
                msg = f"⚠  Cannot reach Ollama at {self._ollama_host}. Start `ollama serve`."
                error_type = "connection"
            elif self._backend == "ollama" and ("timed out" in error_msg or "timeout" in error_msg):
                msg = (
                    f"⚠  Ollama request timed out after {self._ollama_timeout_seconds:.0f}s. "
                    "Model may be loading or busy. Retry, switch backend, or increase MAPPA_OLLAMA_TIMEOUT_SECONDS."
                )
                error_type = "timeout"
            elif self._backend == "groq" and ("timed out" in error_msg or "timeout" in error_msg):
                msg = (
                    f"⚠  Groq request timed out after {self._groq_timeout_seconds:.0f}s. "
                    "Retry, switch backend, or increase MAPPA_GROQ_TIMEOUT_SECONDS."
                )
                error_type = "timeout"
            elif self._backend == "groq" and (
                "connection" in error_msg or "refused" in error_msg or "network" in error_msg or "failed to establish" in error_msg
            ):
                msg = "⚠  Cannot reach Groq API. Check network connection."
                error_type = "connection"
            elif "connection" in error_msg or "network" in error_msg:
                msg = "⚠  Cannot reach Gemini API. Check network connection."
                error_type = "connection"
            else:
                msg = f"⚠  AI error: {exc}"
                error_type = "unknown"
            
            yield msg
            await self.bus.post(Event(
                kind=EventKind.AI_ERROR,
                payload={"error": error_type, "message": msg},
                severity="high",
            ))


# ─── Singleton ────────────────────────────────────────────────────────────────

_router: Optional[Router] = None


def get_router() -> Router:
    global _router
    if _router is None:
        _router = Router()
    return _router
