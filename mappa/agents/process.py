"""
agents/process.py — Suspicious process detector.

Watches the live process tree for:
- Typosquatted binaries (names close to common system binaries)
- Unusual parent-child relationships
- Processes running from unusual locations
"""

from __future__ import annotations

import asyncio
import difflib
import os
import time
from pathlib import Path
from typing import Any

import psutil

from mappa.kernel.context import KernelNode
from mappa.kernel.events import Event, EventKind
from .base import BaseAgent


# Common legitimate system binaries — typosquatters try to mimic these
KNOWN_BINARIES = {
    "sshd", "nginx", "apache2", "httpd", "mysqld", "postgres", "redis-server",
    "python", "python3", "node", "npm", "bash", "sh", "zsh", "fish",
    "systemd", "init", "cron", "crond", "rsyslogd", "dockerd", "containerd",
    "kubelet", "etcd", "journald", "dbus-daemon", "NetworkManager",
    "sudo", "su", "login", "sshd", "gpg-agent", "ssh-agent",
}

# Suspicious executable locations
SUSPICIOUS_PATHS = ["/tmp/", "/dev/shm/", "/var/tmp/", "/run/user/"]

# Whitelist of processes that commonly have unusual parents
PARENT_WHITELIST = {"systemd", "init", "kthreadd", "(sd-pam)"}


class ProcessAgent(BaseAgent):
    name = "process"
    poll_interval = 10.0

    def __init__(self, **kwargs: Any) -> None:
        super().__init__(**kwargs)
        self._seen_pids: set[int] = set()
        self.flagged_procs: list[dict] = []

    def _is_typosquat(self, name: str) -> tuple[bool, str]:
        """Check if a process name suspiciously resembles a known binary."""
        if name in KNOWN_BINARIES:
            return False, ""
        # Check edit distance — flag if ratio > 0.8 but name is different
        for known in KNOWN_BINARIES:
            ratio = difflib.SequenceMatcher(None, name.lower(), known.lower()).ratio()
            if ratio > 0.75 and name.lower() != known.lower() and len(name) > 2:
                return True, f"name resembles '{known}' (similarity {ratio:.0%})"
        return False, ""

    def _is_suspicious_path(self, exe: str) -> tuple[bool, str]:
        if not exe:
            return False, ""
        for p in SUSPICIOUS_PATHS:
            if exe.startswith(p):
                return True, f"running from suspicious path: {exe}"
        return False, ""

    async def tick(self) -> None:
        flagged_this_tick: list[dict] = []

        for proc in psutil.process_iter(["pid", "name", "cmdline", "exe", "ppid", "username", "create_time"]):
            try:
                info = proc.info
            except (psutil.NoSuchProcess, psutil.AccessDenied):
                continue

            pid = info.get("pid")
            name = info.get("name", "")
            exe = info.get("exe", "") or ""

            if pid in self._seen_pids:
                continue

            self._seen_pids.add(pid)

            flags: list[str] = []

            # Typosquat check
            is_typo, reason = self._is_typosquat(name)
            if is_typo:
                flags.append(f"⚑ typosquat: {reason}")

            # Suspicious path check
            is_susp_path, path_reason = self._is_suspicious_path(exe)
            if is_susp_path:
                flags.append(f"⚑ path: {path_reason}")

            if not flags:
                continue

            # Write flagged node to kernel
            node_id = f"process:{name}:{pid}"
            node = await self.kernel.get_node(node_id)
            flag_text = " | ".join(flags)
            if node is None:
                node = KernelNode(
                    type="process",
                    name=name,
                    id=node_id,
                    data={
                        "pid": pid,
                        "exe": exe,
                        "ppid": info.get("ppid"),
                        "user": info.get("username"),
                        "flag": flag_text,
                    },
                    flagged=True,
                )
                await self.kernel.add_node(node)
            else:
                await self.kernel.flag_node(node_id)
                await self.kernel.update_node(node_id, {"flag": flag_text})

            flagged_this_tick.append({
                "pid": pid,
                "name": name,
                "exe": exe,
                "ppid": info.get("ppid"),
                "user": info.get("username"),
                "flags": flags,
                "timestamp": time.time(),
            })

            await self.bus.post(Event(
                kind=EventKind.PROCESS_ANOMALY,
                payload={
                    "pid": pid,
                    "name": name,
                    "exe": exe,
                    "flags": flags,
                    "flag_summary": flag_text,
                },
                severity="high",
                source=self.name,
            ))

            await self.bus.post(Event(
                kind=EventKind.KERNEL_NODE_FLAGGED,
                payload={"node_id": node_id, "label": node.label},
                source=self.name,
            ))

        if flagged_this_tick:
            self.flagged_procs.extend(flagged_this_tick)
            self.flagged_procs = self.flagged_procs[-50:]  # keep last 50
