"""
kernel/memory.py — SQLite persistence across sessions (via aiosqlite).
"""

from __future__ import annotations

import json
import time
from pathlib import Path
from typing import Optional

import aiosqlite


DB_PATH = Path.home() / ".mappa" / "memory.db"


class Memory:
    def __init__(self, db_path: Path = DB_PATH) -> None:
        self.db_path = db_path
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._db: Optional[aiosqlite.Connection] = None

    async def open(self) -> None:
        self._db = await aiosqlite.connect(self.db_path)
        await self._db.execute("""
            CREATE TABLE IF NOT EXISTS conversations (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                session_id TEXT NOT NULL,
                role TEXT NOT NULL,
                content TEXT NOT NULL,
                timestamp REAL NOT NULL
            )
        """)
        await self._db.execute("""
            CREATE TABLE IF NOT EXISTS events (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                session_id TEXT NOT NULL,
                kind TEXT NOT NULL,
                payload TEXT NOT NULL,
                severity TEXT NOT NULL,
                timestamp REAL NOT NULL
            )
        """)
        await self._db.commit()

    async def close(self) -> None:
        if self._db:
            await self._db.close()

    async def save_message(self, session_id: str, role: str, content: str) -> None:
        if not self._db:
            return
        await self._db.execute(
            "INSERT INTO conversations (session_id, role, content, timestamp) VALUES (?, ?, ?, ?)",
            (session_id, role, content, time.time()),
        )
        await self._db.commit()

    async def load_history(self, session_id: str, limit: int = 50) -> list[dict]:
        if not self._db:
            return []
        cursor = await self._db.execute(
            "SELECT role, content FROM conversations WHERE session_id=? ORDER BY timestamp DESC LIMIT ?",
            (session_id, limit),
        )
        rows = await cursor.fetchall()
        return [{"role": r[0], "content": r[1]} for r in reversed(rows)]

    async def save_event(self, session_id: str, kind: str, payload: dict, severity: str) -> None:
        if not self._db:
            return
        await self._db.execute(
            "INSERT INTO events (session_id, kind, payload, severity, timestamp) VALUES (?, ?, ?, ?, ?)",
            (session_id, kind, json.dumps(payload), severity, time.time()),
        )
        await self._db.commit()


# ─── Singleton ────────────────────────────────────────────────────────────────

_memory: Optional[Memory] = None


def get_memory() -> Memory:
    global _memory
    if _memory is None:
        _memory = Memory()
    return _memory
