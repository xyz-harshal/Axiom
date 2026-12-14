"""
kernel/context.py — Graph-based context kernel.

All agents R/W here. No agent ever holds state locally.
"""

from __future__ import annotations

import asyncio
import time
from dataclasses import dataclass, field
from typing import Any, Optional
import networkx as nx


# ─── Node / Edge primitives ────────────────────────────────────────────────


@dataclass
class KernelNode:
    type: str          # process | file | task | event | config | summary | log | user
    name: str
    id: str            # unique within the kernel
    data: dict[str, Any] = field(default_factory=dict)
    created_at: float = field(default_factory=time.time)
    updated_at: float = field(default_factory=time.time)
    flagged: bool = False
    stale: bool = False

    @property
    def label(self) -> str:
        return f"[{self.type}:{self.name}:{self.id}]"

    def touch(self) -> None:
        self.updated_at = time.time()
        self.stale = False


@dataclass
class KernelEdge:
    source_id: str
    target_id: str
    relation: str      # owns | modified | triggered_by | spawned | accessed | depends_on | related_to
    created_at: float = field(default_factory=time.time)


# ─── Context Kernel ─────────────────────────────────────────────────────────


class ContextKernel:
    """
    Graph-based shared memory for all Mappa components.

    Uses NetworkX DiGraph internally. Provides async-safe accessors
    so agents can read/write from different coroutines without races.
    """

    def __init__(self, max_active: int = 200, stale_age: int = 600) -> None:
        self._graph: nx.DiGraph = nx.DiGraph()
        self._nodes: dict[str, KernelNode] = {}
        self._lock = asyncio.Lock()
        self.max_active = max_active
        self.stale_age = stale_age

        # Conversation memory — list of {"role": "user"|"assistant", "content": str}
        self.conversation: list[dict[str, str]] = []

    # ── Node ops ────────────────────────────────────────────────────────────

    async def add_node(self, node: KernelNode) -> None:
        async with self._lock:
            self._nodes[node.id] = node
            self._graph.add_node(node.id, label=node.label)

    async def get_node(self, node_id: str) -> Optional[KernelNode]:
        async with self._lock:
            return self._nodes.get(node_id)

    async def update_node(self, node_id: str, data: dict[str, Any]) -> bool:
        async with self._lock:
            node = self._nodes.get(node_id)
            if not node:
                return False
            node.data.update(data)
            node.touch()
            return True

    async def flag_node(self, node_id: str) -> None:
        async with self._lock:
            node = self._nodes.get(node_id)
            if node:
                node.flagged = True
                node.touch()

    # ── Edge ops ────────────────────────────────────────────────────────────

    async def add_edge(self, edge: KernelEdge) -> None:
        async with self._lock:
            self._graph.add_edge(
                edge.source_id,
                edge.target_id,
                relation=edge.relation,
                created_at=edge.created_at,
            )

    # ── Query ────────────────────────────────────────────────────────────────

    async def all_nodes(self) -> list[KernelNode]:
        async with self._lock:
            return list(self._nodes.values())

    async def active_nodes(self) -> list[KernelNode]:
        async with self._lock:
            return [n for n in self._nodes.values() if not n.stale]

    async def flagged_nodes(self) -> list[KernelNode]:
        async with self._lock:
            return [n for n in self._nodes.values() if n.flagged]

    async def edges(self) -> list[dict]:
        async with self._lock:
            result = []
            for s, t, data in self._graph.edges(data=True):
                result.append({"source": s, "target": t, **data})
            return result

    async def node_count(self) -> int:
        async with self._lock:
            return len(self._nodes)

    async def edge_count(self) -> int:
        async with self._lock:
            return self._graph.number_of_edges()

    # ── Stale / prune ────────────────────────────────────────────────────────

    async def mark_stale(self) -> int:
        """Mark nodes older than stale_age as stale. Returns count marked."""
        now = time.time()
        count = 0
        async with self._lock:
            for node in self._nodes.values():
                if not node.stale and (now - node.updated_at) > self.stale_age:
                    node.stale = True
                    count += 1
        return count

    async def prune_stale(self) -> int:
        """Remove stale nodes from graph. Returns count removed."""
        async with self._lock:
            stale = [nid for nid, n in self._nodes.items() if n.stale]
            for nid in stale:
                self._graph.remove_node(nid)
                del self._nodes[nid]
            return len(stale)

    # ── Conversation memory ──────────────────────────────────────────────────

    def add_message(self, role: str, content: str) -> None:
        self.conversation.append({"role": role, "content": content})

    def get_history(self, last_n: int = 20) -> list[dict[str, str]]:
        return self.conversation[-last_n:]

    # ── Token estimation ─────────────────────────────────────────────────────

    async def estimate_tokens(self) -> int:
        """Rough token estimate: ~20 tokens per active node + 15 per edge."""
        nodes = await self.active_nodes()
        edges = await self.edges()
        return len(nodes) * 20 + len(edges) * 15

    # ── Context snapshot for LLM ─────────────────────────────────────────────

    async def build_context_snapshot(self, max_nodes: int = 30) -> str:
        """
        Build a compact text snapshot of the most relevant kernel state
        for injecting into an LLM prompt.
        """
        nodes = await self.active_nodes()
        # Sort by updated_at desc — most recently touched first
        nodes.sort(key=lambda n: n.updated_at, reverse=True)
        nodes = nodes[:max_nodes]

        edges_raw = await self.edges()

        lines: list[str] = ["=== SYSTEM CONTEXT (live kernel snapshot) ==="]

        # Active nodes
        for node in nodes:
            flagged = " ⚑FLAGGED" if node.flagged else ""
            data_str = ""
            if node.data:
                data_str = " | " + ", ".join(f"{k}={v}" for k, v in node.data.items())
            lines.append(f"{node.label}{data_str}{flagged}")

        # Relevant edges (only between nodes in our truncated set)
        node_ids = {n.id for n in nodes}
        for e in edges_raw:
            if e["source"] in node_ids and e["target"] in node_ids:
                src = self._nodes.get(e["source"])
                tgt = self._nodes.get(e["target"])
                if src and tgt:
                    lines.append(f"{src.label} -({e['relation']})-> {tgt.label}")

        lines.append("=== END CONTEXT ===")
        return "\n".join(lines)


# ─── Workspace Management ──────────────────────────────────────────────────

_kernels: dict[str, ContextKernel] = {}
_active_workspace: str = "default"


def get_kernel(name: Optional[str] = None) -> ContextKernel:
    """Get a kernel by name. Defaults to the active workspace."""
    global _kernels, _active_workspace
    name = name or _active_workspace
    if name not in _kernels:
        _kernels[name] = ContextKernel()
    return _kernels[name]


def set_active_workspace(name: str) -> None:
    """Set the globally active workspace name."""
    global _active_workspace
    _active_workspace = name
    if name not in _kernels:
        _kernels[name] = ContextKernel()


def get_active_workspace_name() -> str:
    """Get the name of the currently active workspace."""
    return _active_workspace


def list_workspaces() -> list[str]:
    """List all initialized workspace names."""
    return list(_kernels.keys())


def create_workspace(name: str) -> ContextKernel:
    """Explicitly create a new workspace."""
    if name not in _kernels:
        _kernels[name] = ContextKernel()
    return _kernels[name]
