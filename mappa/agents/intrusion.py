"""
agents/intrusion.py — Intrusion signal monitor.

Tails auth.log and syslog for failed logins, sudo invocations, and
other security-relevant events. Posts INTRUSION_SIGNAL events.
"""

from __future__ import annotations

import asyncio
import os
import re
import time
from collections import defaultdict
from pathlib import Path
from typing import Any

from mappa.kernel.context import KernelNode, KernelEdge
from mappa.kernel.events import Event, EventKind
from .base import BaseAgent


# Patterns to detect in log lines
PATTERNS = [
    (re.compile(r"Failed password for (\S+) from ([\d.]+)"), "failed_login"),
    (re.compile(r"Invalid user (\S+) from ([\d.]+)"),          "invalid_user"),
    (re.compile(r"sudo:\s+(\S+)\s.*COMMAND=(.+)"),             "sudo_command"),
    (re.compile(r"Accepted (?:password|publickey) for (\S+) from ([\d.]+)"), "successful_login"),
    (re.compile(r"useradd.*new user.*name=(\S+)"),             "new_user"),
    (re.compile(r"usermod.*name=(\S+)"),                       "user_modified"),
    (re.compile(r"pam_unix.*authentication failure.*user=(\S+)"), "auth_failure"),
]

LOG_FILES = ["/var/log/auth.log", "/var/log/secure", "/var/log/syslog"]


class IntrusionAgent(BaseAgent):
    name = "intrusion"
    poll_interval = 2.0

    def __init__(self, **kwargs: Any) -> None:
        super().__init__(**kwargs)
        self._file_positions: dict[str, int] = {}
        self._failed_logins: dict[str, list[float]] = defaultdict(list)  # ip → timestamps
        self.recent_events: list[dict] = []  # last 100 parsed events

    def _find_log_files(self) -> list[Path]:
        result = []
        for path in LOG_FILES:
            p = Path(path)
            if p.exists() and os.access(p, os.R_OK):
                result.append(p)
        return result

    async def tick(self) -> None:
        log_files = self._find_log_files()
        if not log_files:
            return

        for log_path in log_files:
            await self._tail_file(log_path)

    async def _tail_file(self, path: Path) -> None:
        try:
            stat = path.stat()
            size = stat.st_size
        except OSError:
            return

        pos = self._file_positions.get(str(path), size)  # start from end on first run
        if pos > size:
            pos = 0  # file was rotated

        if pos == size:
            self._file_positions[str(path)] = pos
            return

        try:
            with open(path, "r", errors="replace") as f:
                f.seek(pos)
                new_lines = f.readlines()
                self._file_positions[str(path)] = f.tell()
        except OSError:
            return

        for line in new_lines:
            line = line.strip()
            if not line:
                continue
            await self._parse_line(line, str(path))

    async def _parse_line(self, line: str, source_file: str) -> None:
        for pattern, event_type in PATTERNS:
            m = pattern.search(line)
            if not m:
                continue

            groups = m.groups()
            payload: dict[str, Any] = {
                "raw": line,
                "event_type": event_type,
                "source_file": source_file,
                "timestamp": time.time(),
            }

            severity = "info"
            if event_type == "failed_login":
                user = groups[0] if groups else "unknown"
                ip = groups[1] if len(groups) > 1 else "unknown"
                payload.update({"user": user, "ip": ip})
                self._failed_logins[ip].append(time.time())
                # Prune old entries (keep last 5 min)
                cutoff = time.time() - 300
                self._failed_logins[ip] = [t for t in self._failed_logins[ip] if t > cutoff]
                count = len(self._failed_logins[ip])
                if count >= 5:
                    severity = "critical"
                    payload["count"] = count
                elif count >= 3:
                    severity = "high"
                    payload["count"] = count
                else:
                    severity = "warn"

            elif event_type == "invalid_user":
                payload.update({"user": groups[0] if groups else "?", "ip": groups[1] if len(groups) > 1 else "?"})
                severity = "warn"

            elif event_type == "sudo_command":
                payload.update({"user": groups[0] if groups else "?", "command": groups[1] if len(groups) > 1 else "?"})
                severity = "info"

            elif event_type in ("new_user", "user_modified"):
                payload.update({"user": groups[0] if groups else "?"})
                severity = "high"

            elif event_type == "auth_failure":
                payload.update({"user": groups[0] if groups else "?"})
                severity = "warn"

            # Write event node to kernel
            event_id = f"event:{event_type}:{int(time.time())}"
            node = KernelNode(
                type="event",
                name=event_type,
                id=event_id,
                data=payload,
                flagged=(severity in ("high", "critical")),
            )
            await self.kernel.add_node(node)
            await self.bus.post(
                Event(
                    kind=EventKind.KERNEL_NODE_ADDED,
                    payload={"node_id": event_id, "label": node.label},
                    source=self.name,
                )
            )

            # Post intrusion signal
            await self.bus.post(
                Event(
                    kind=EventKind.INTRUSION_SIGNAL,
                    payload=payload,
                    severity=severity,
                    source=self.name,
                )
            )

            # Keep rolling event list
            self.recent_events.append(payload)
            if len(self.recent_events) > 100:
                self.recent_events = self.recent_events[-100:]

            break  # Only match first pattern per line
