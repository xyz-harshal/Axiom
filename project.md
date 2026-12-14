# Mappa — Project Document

> *"Your machine knows everything about itself. Mappa is the interface that finally lets you ask it."*

---

## Table of Contents

1. [Project Overview](#1-project-overview)
2. [Problem Statement](#2-problem-statement)
3. [Solution Statement](#3-solution-statement)
4. [Target User](#4-target-user)
5. [Competitive Landscape](#5-competitive-landscape)
6. [Architecture Overview](#6-architecture-overview)
7. [Folder Structure](#7-folder-structure)
8. [Agent / Sub-agent / Tool Classification](#8-agent--sub-agent--tool-classification)
9. [Feature List with Priorities](#9-feature-list-with-priorities)
10. [Context Graph / Context Kernel (P1)](#10-context-graph--context-kernel-p1)
11. [TODO / Task Scheduler (P2)](#11-todo--task-scheduler-p2)
12. [TUI Design Guidelines](#12-tui-design-guidelines)
13. [Tech Stack](#13-tech-stack)
14. [Build Order](#14-build-order)
15. [Demo Script](#15-demo-script)
16. [Hackathon Positioning](#16-hackathon-positioning)

---

## 1. Project Overview

**Name:** Mappa
**Platform:** Linux (primary), macOS (roadmap), WSL2 (supported)
**Interface:** CLI / TUI built with Python + Textual
**AI Backend:** Multi-backend — Ollama (local), Mappa Cloud API, or user-supplied API key
**Category:** AI Track — Agent-based system

Mappa is an AI-native terminal operating interface for Linux. It replaces the fragmented, multi-tool system management workflow with a single persistent TUI that holds a live, graph-based model of the machine and lets users operate it in natural language — without leaving the keyboard.

Every component — health monitoring, security surveillance, task scheduling, documentation, shell execution — shares a single context kernel. The AI reasoning layer sits above all tools and agents, meaning the system can answer questions no individual tool could: "why is my machine slow right now?" or "is this process related to that failed login attempt 10 minutes ago?"

---

## 2. Problem Statement

Developers and sysadmins managing Linux machines spend disproportionate time doing mechanical, high-cognitive-load work — correlating logs, parsing process output, writing cron syntax, hunting config errors, and manually cross-referencing security events — because every system tool operates in isolation with no shared intelligence layer connecting them. There is no native way to ask your own machine a question and get a reasoned, context-aware answer. The result is a slow, reactive debugging loop that punishes the very users who need their environment to work most reliably.

This problem is growing more urgent in 2026. Linux desktop market share has grown over 70% in three years, reaching 4.7% globally by 2025, and 2026 is poised to be a turning point for Linux desktop deployments, driven by the end of Windows 10 support, improved hardware compatibility, and growing enterprise adoption. With Windows 10's extended security updates expiring in October 2026, another wave of users will face the same upgrade-or-switch decision — many of them landing on Linux for the first time, with little familiarity with terminal tooling, system administration, or security best practices.

Mappa addresses both populations at once: the experienced developer who wants a faster, AI-native way to operate their machine, and the wave of new Linux users who need an intelligent interface that lowers the barrier to system management entirely. By replacing the fragmented, multi-tool debugging loop with a single AI-native terminal interface that holds a live model of the system — its processes, logs, tasks, config, and security state — Mappa makes Linux more powerful for experts and more accessible for everyone arriving in 2026.

---

## 3. Solution Statement

Mappa replaces the reactive, multi-tool system management loop with a single AI-native terminal interface that:

- Holds a **live, graph-based model** of the machine (processes, logs, tasks, configs, security events) in a shared context kernel
- Lets users **operate the system in natural language** without leaving the keyboard
- Runs **autonomous background agents** that watch for anomalies, threats, and failures — and surface them proactively, not reactively
- **Routes every query** through an AI layer that understands system state, so answers are contextual, not generic
- Serves both **expert users** (faster, more powerful CLI) and **new Linux users** (lower barrier to system understanding)

The key architectural insight: the system already knows everything. Mappa is the reasoning layer that connects it.

---

## 4. Target User

**Primary:** Solo developers, indie hackers, and sysadmins managing personal or small-team Linux infrastructure — people without a platform team or observability stack to lean on.

**Secondary:** New Linux users migrating from Windows in 2026 who need an accessible but powerful system management interface.

**Psychographic:** Lives in the terminal. Finds GUI AI tools slow and context-switching painful. Wants AI *inside* their workflow, not a browser tab they alt-tab to. Values transparency — wants to see what the system is doing, not just receive answers.

---

## 5. Competitive Landscape

### OpenClaw
The most relevant comparison. OpenClaw is a personal AI assistant that connects through messaging apps (WhatsApp, Telegram, Slack) and executes tasks on your machine. It is chat-first, general-purpose, and horizontally broad.

**How Mappa differs:**
- OpenClaw's TUI is a monitoring dashboard bolted on top of a chat product. Mappa's TUI *is* the product.
- OpenClaw has no intrusion monitoring, no process anomaly detection, no privilege escalation detection. Mappa's background agents fill exactly that gap.
- OpenClaw routes messages through isolated agent sessions. Mappa's context kernel gives every tool a live, unified model of the machine.
- OpenClaw is Node.js. Mappa is Python + Textual — purpose-built for the terminal-native developer.

**Positioning:** "OpenClaw is your AI assistant. Mappa is your AI sysadmin. One lives in your phone. The other lives in your machine — watching it, protecting it, and letting you operate it without leaving the keyboard."

### btop / htop
System monitors with no AI layer. Mappa is what they would be if they could reason about what they're showing.

### Claude Code
Coding-focused terminal agent. No system health, security monitoring, or sysadmin capabilities.

---

## 6. Architecture Overview

```
┌─────────────────────────────────────────────┐
│              TUI Layer (Textual)             │
│  REPL · Health · Tasks · Alerts · Config     │
└────────────────────┬────────────────────────┘
                     │
┌────────────────────▼────────────────────────┐
│           Context Kernel (Graph)             │
│  nodes: processes, files, tasks, logs        │
│  edges: owns, modified, triggered_by         │
│  shared session memory — all agents R/W here │
└──────┬─────────────┬────────────────┬────────┘
       │             │                │
┌──────▼──────┐ ┌────▼─────┐ ┌───────▼───────┐
│ AI Router   │ │ Agents   │ │  Sub-agents   │
│ (Claude API)│ │(bg loops)│ │ (on-demand)   │
│ intent class│ │health    │ │ shell         │
│ → dispatch  │ │intrusion │ │ task          │
└──────┬──────┘ │process   │ │ doc           │
       │        │filewatcher│ │ browser       │
       │        │privilege │ └───────┬───────┘
       │        └──────────┘         │
┌──────▼─────────────────────────────▼───────┐
│                   Tools                     │
│  shell · port · config · search · fetch     │
└─────────────────────────────────────────────┘
```

### The Three-Tier Rule

| Tier | Definition | Examples |
|---|---|---|
| **Agent** | Autonomous, always-running background loop. Has a goal. Acts without being invoked. | health, intrusion, process, filewatcher, privilege |
| **Sub-agent** | Invoked on demand. Multi-step reasoning loop to complete a task. | shell, task, doc, browser |
| **Tool** | Single-shot. Called by an agent or sub-agent. Returns a value. No autonomous reasoning. | shell_tool, port_tool, config_tool, fetch_tool |

### The Kernel Rule

Agents **never call the LLM directly**. They post events to `kernel/events.py`. The router owns all LLM calls. Each agent's job is to gather system data and write it to the kernel — the AI layer sits above all of them.

All state lives in `kernel/context.py`. Nothing is stored locally inside agents.

---

## 7. Folder Structure

```
mappa/
├── main.py                    # entry point — boots Textual app + kernel
├── pyproject.toml
├── .env                       # API keys, model config
│
├── kernel/
│   ├── context.py             # graph-based session state (nodes + edges)
│   ├── router.py              # intent classification → agent/tool dispatch
│   ├── memory.py              # SQLite persistence across sessions
│   └── events.py             # async event bus (agents post alerts here)
│
├── tui/
│   ├── app.py                 # Textual App class, layout, keybindings
│   ├── repl.py                # main REPL pane (Input + RichLog)
│   ├── health_pane.py         # live CPU/mem/disk panel
│   ├── task_pane.py           # task scheduler panel (P2)
│   ├── graph_pane.py          # context graph ASCII viewer (P1)
│   ├── alert_pane.py          # security alerts feed
│   ├── status_bar.py          # bottom bar: model, latency, agent status
│   └── theme.py               # colour tokens, Textual CSS vars
│
├── agents/                    # autonomous background loops
│   ├── base.py                # abstract Agent class
│   ├── health.py              # psutil polling + AI anomaly summary
│   ├── intrusion.py           # tails auth.log + syslog, threat correlation
│   ├── process.py             # typosquat detection, parent-child anomalies
│   ├── filewatcher.py         # watchdog on /etc/passwd, authorized_keys
│   ├── privilege.py           # sudo/su monitor, escalation detection
│   └── network.py             # /proc/net/tcp + reverse DNS (P3)
│
├── subagents/                 # invoked on demand, multi-step reasoning
│   ├── base.py                # abstract SubAgent class
│   ├── shell.py               # NL → command → execute → explain output
│   ├── task.py                # NL scheduling → APScheduler + cron
│   ├── doc.py                 # reads files, generates docs/runbooks
│   ├── browser.py             # search → fetch → extract → summarise
│   └── ssh_audit.py           # key audit, weak algo detection (P3)
│
├── tools/                     # single-shot, return a value
│   ├── shell_tool.py          # subprocess/pty execution
│   ├── port_tool.py           # reads /proc/net/tcp
│   ├── config_tool.py         # YAML/TOML read/write/validate
│   ├── search_tool.py         # DuckDuckGo/Brave API call
│   ├── fetch_tool.py          # httpx + BeautifulSoup page fetch
│   └── voice_tool.py          # Whisper input + TTS output (P3)
│
├── voice/                     # push-to-talk layer (P3)
│   ├── listener.py            # sounddevice + Whisper transcription
│   └── speaker.py             # TTS playback
│
└── config/
    ├── settings.yaml          # user preferences, watched paths, model choice
    └── watchlist.yaml         # paths monitored by filewatcher agent
```

---

## 8. Agent / Sub-agent / Tool Classification

### Agents (autonomous, always running)

| Agent | Watches | Posts to kernel when |
|---|---|---|
| `health` | psutil metrics every 5s | CPU/mem/disk exceeds threshold |
| `intrusion` | `/var/log/auth.log`, `/var/log/syslog` | Failed logins, sudo abuse, new users detected |
| `process` | Running process tree | Typosquatted binary, unusual parent-child relationship |
| `filewatcher` | `/etc/passwd`, `/etc/sudoers`, `~/.ssh/authorized_keys` | Unexpected file modification |
| `privilege` | sudo/su invocations in real time | Unusual user, odd hours, out-of-scope commands |
| `network` *(P3)* | `/proc/net/tcp` + reverse DNS | Unknown outbound destination detected |

### Sub-agents (invoked, multi-step)

| Sub-agent | Triggered by | Steps |
|---|---|---|
| `shell` | Natural language command intent | Classify → generate command → execute via `shell_tool` → explain output |
| `task` | Scheduling or task decomposition intent | Parse NL → decompose into subtasks → assign priorities → schedule via APScheduler |
| `doc` | Documentation request | Read relevant files from kernel → build context → generate doc/runbook |
| `browser` | Search or lookup intent | `search_tool` → `fetch_tool` → extract → summarise → write to kernel |
| `ssh_audit` *(P3)* | Explicit audit command | Read `~/.ssh/` → classify key types → flag weak algos → report |

### Tools (single-shot)

| Tool | Does |
|---|---|
| `shell_tool` | Executes command via subprocess/pty, returns stdout/stderr |
| `port_tool` | Reads `/proc/net/tcp`, returns open port → process map |
| `config_tool` | Reads or writes YAML/TOML, returns parsed content or write confirmation |
| `search_tool` | Queries DuckDuckGo or Brave Search API, returns top results |
| `fetch_tool` | Fetches URL via httpx + BeautifulSoup, returns cleaned text |
| `voice_tool` *(P3)* | Records via sounddevice, transcribes via Whisper, returns text |

---

## 9. Feature List with Priorities

### P1 — Must build (hackathon submission)

| Feature | Category | AI role |
|---|---|---|
| AI REPL with context memory | Core | LLM interprets NL, maintains session history in graph |
| Context graph / context kernel | Core | Graph-based shared state — see Section 10 |
| Shell agent | System | Generates + explains shell commands |
| System health monitor | System | AI surfaces anomalies from psutil data |
| Intrusion signal monitor | Security | AI correlates auth.log events into threat summaries |
| Suspicious process detector | Security | AI flags anomalous process tree entries |

### P2 — Should build

| Feature | Category | AI role |
|---|---|---|
| TODO / task scheduler | Core | NL decomposition into subtasks — see Section 11 |
| Port & socket auditor | Security | AI flags unexpected open ports |
| File integrity watcher | Security | AI contextualises unexpected file changes |
| Config editor + validator | System | AI suggests fixes, validates syntax |
| Doc generator | System | AI reads project context, writes runbooks/READMEs |
| Privilege escalation detector | Security | AI flags anomalous sudo/su patterns |
| Browser sub-agent | Research | Multi-step search → fetch → summarise pipeline |

### P3 — Roadmap

| Feature | Notes |
|---|---|
| Voice I/O | Whisper + TTS — demo wow factor |
| Outbound connection analyser | `/proc/net/tcp` + reverse DNS + AI flagging |
| SSH key auditor | Weak key types, stale entries, misconfigured authorized_keys |
| Plugin system | User-defined tool agents as Python modules |
| Rootkit heuristics | Hidden processes, kernel module anomalies, /proc inconsistencies |

---

## 10. Context Graph / Context Kernel (P1)

### What it is

A structured, graph-based memory layer that replaces linear prompt dumping with a directed network of system entities and their relationships.

### What it does

- Maintains shared session state across the entire AI OS: process trees, logs, configs, tasks, and conversation history
- Stores state as **nodes** (entities) + **edges** (relationships: `owns`, `modified`, `triggered_by`, `spawned`, `accessed`)
- Extracts only the **relevant subgraph** for each query instead of feeding full history to the LLM
- Compresses stale entries, applies temporal relevance decay, and caps active node count to prevent token bloat
- Cuts LLM context usage by 60–80% while preserving causal system awareness

### Node types

| Node type | Example |
|---|---|
| `process` | `[process:nginx:892]` |
| `file` | `[file:/var/log/access.log]` |
| `task` | `[task:backup_job:cron]` |
| `event` | `[event:failed_login:09:02]` |
| `config` | `[config:/etc/ssh/sshd_config]` |
| `summary` | `[summary:network]` *(compressed stale node)* |

### Edge types

`owns` · `modified` · `triggered_by` · `spawned` · `accessed` · `depends_on` · `related_to`

### Example graph fragment

```
[process:nginx:892] ─(owns)──────→ [file:/var/log/access.log]
[process:nginx:892] ─(spawned)───→ [process:nginx:worker:901]
[event:failed_login:09:02] ─(triggered_by)→ [process:sshd:445]
[task:audit_ssh] ─(depends_on)──→ [config:/etc/ssh/sshd_config]
```

### TUI panel — Context/Graph Panel

```
CONTEXT GRAPH                        [18n · 42e · ~380t]
─────────────────────────────────────────────────────────
[process:nginx:892] ─(owns)→ [file:/var/log/access.log]
  └─(spawned)→ [process:nginx:worker:901]
[event:failed_login:09:02] ─(triggered_by)→ [process:sshd:445]
[summary:network]                           (compressed · 8 nodes)
─────────────────────────────────────────────────────────
F5 refresh  F6 prune  F7 export
```

- Live metrics: node count, edge count, estimated token usage
- Stale/compressed nodes appear dimmed
- REPL shows context footprint per response inline: `[ctx: 18n, 380t]`

---

## 11. TODO / Task Scheduler (P2)

### What it is

An AI-driven task decomposition and execution engine that converts natural language requests into structured, trackable to-do lists with dependency mapping and background execution.

### What it does

- Parses prompts like `"run backup every night at 2am"` or `"audit SSH and fix weak ciphers"`
- Breaks them into **atomic subtasks**, sets priorities, and maps dependencies
- Assigns each task to the appropriate sub-agent (shell, scheduler, security, browser, etc.)
- Executes tasks **concurrently in the background**, handles failures/retries, persists schedules via APScheduler + cron
- **Dynamically adapts** the plan mid-execution if new dependencies or issues are discovered
- Writes all task state to the context kernel so other agents can reference it

### Example decomposition

Input: `"audit SSH and fix weak ciphers"`

```
[1] ● shell_tool: read /etc/ssh/sshd_config          (running)
[2] ○ ssh_audit: classify cipher algorithms          (waiting on 1)
  └─(dep)→ task_1
[3] ○ browser: search recommended SSH cipher config  (waiting on 2)
  └─(dep)→ task_2
[4] ○ config_tool: apply updated cipher list         (waiting on 3)
  └─(dep)→ task_3
[5] ○ shell_tool: restart sshd service               (waiting on 4)
  └─(dep)→ task_4
```

### TUI panel — Task Panel

```
TASKS                              [████░░░░] 3/7 tasks
─────────────────────────────────────────────────────────
● running   [1] read /etc/ssh/sshd_config         0:04s
✓ done      [2] classify cipher algorithms        0:12s
✓ done      [3] search recommended config         1:03s
○ pending   [4] apply updated cipher list
  └─(dep)→ task_3
○ pending   [5] restart sshd service
  └─(dep)→ task_4
✗ failed    [6] backup /home/user                 retry? (R)
─────────────────────────────────────────────────────────
↑/↓ navigate  Enter details  Space pause/cancel  R retry
```

- Each row: status dot · task description · elapsed time
- Dependency links shown as `└─(dep)→ task_id`
- Top progress bar updates in real time
- Rows slide in/out as the AI adds or resolves tasks

---

## 12. TUI Design Guidelines

All TUI design specifications — layout, colour semantics, typography, log line format, output formatting rules, keybindings, and alert behaviour — are documented in full in **[`UI.md`](./UI.md)**.

Refer to `UI.md` as the single source of truth for anything related to how Mappa looks and behaves on screen. This file should be kept in sync with `UI.md` at all times. Do not duplicate UI specifications here.

---

## 13. Tech Stack

| Layer | Technology | Purpose |
|---|---|---|
| TUI framework | Textual (Python) | Layout, panes, keybindings, async rendering |
| AI backend | Ollama / Mappa Cloud / User API | Intent classification, tool dispatch, NL generation |
| Context kernel | Python dataclasses + NetworkX | Graph-based session state |
| Persistence | SQLite (via `aiosqlite`) | Cross-session memory |
| System metrics | psutil | CPU, memory, disk, process tree |
| Log tailing | `watchdog` + `asyncio` | Real-time file watching |
| Task scheduling | APScheduler | Cron + interval jobs |
| Web fetching | httpx + BeautifulSoup4 | Browser sub-agent fetch layer |
| Voice input | sounddevice + OpenAI Whisper | Push-to-talk (P3) |
| Voice output | pyttsx3 or edge-tts | TTS playback (P3) |
| Config files | PyYAML + tomllib | Settings and watchlist |
| Process execution | subprocess + ptyprocess | Shell command execution with PTY support |

### AI backend modes

Mappa supports three backend modes, selectable in `config/settings.yaml` or on first run:

| Mode | How it works | Best for |
|---|---|---|
| **Ollama (local)** | Runs a model locally via Ollama. Zero data leaves the machine. Requires sufficient RAM (≥8GB for a usable model). | Privacy-first users, air-gapped machines, offline use |
| **Mappa Cloud API** | Uses an API key provisioned by the Mappa team. Hosted on a managed inference endpoint. No setup required. | Hackathon demos, teams without their own API access |
| **User API key** | User supplies their own key (Google Gemini, OpenAI, Groq, etc.). Pointed at any compatible endpoint. | Power users, teams with existing API contracts |

The router abstracts over all three modes — agents and sub-agents never know which backend is active. Switching modes requires only a settings change and a restart.

Recommended default for hackathon demo: **Mappa Cloud API** (fastest setup, consistent latency). Recommended default for production: **Ollama** (privacy) or **user API key** (flexibility).

### Why Python, not Rust

Mappa's bottleneck is never CPU — it is I/O-bound at every layer (LLM API latency, log file reads, psutil polling). Rust would add toolchain complexity and build friction with zero perceptible performance gain. A Rust note is appropriate on the roadmap slide for performance-critical hot paths post-launch.

---

## 14. Build Order

### Phase 1 — Core (hours 0–10)

1. `kernel/context.py` — graph state dataclass + NetworkX wrapper
2. `kernel/router.py` — basic intent classification, LLM call, tool dispatch
3. `tui/app.py` + `tui/repl.py` — working Textual app with REPL input
4. `tools/shell_tool.py` — subprocess execution
5. `subagents/shell.py` — NL → command → explain loop
6. End of Phase 1: working AI shell you can demo

### Phase 2 — Health + Security (hours 10–18)

7. `agents/health.py` — psutil polling + AI anomaly summary
8. `tui/health_pane.py` + `tui/alert_pane.py` — sidebar panels
9. `agents/intrusion.py` — auth.log tailer + threat correlation
10. `agents/process.py` — typosquat + parent-child detection
11. `kernel/events.py` — async event bus connecting agents to TUI
12. End of Phase 2: live system + security monitoring visible in sidebar

### Phase 3 — Tasks + Browser (hours 18–24)

13. `subagents/task.py` + `tui/task_pane.py` — NL task decomposition panel
14. `tools/search_tool.py` + `tools/fetch_tool.py` + `subagents/browser.py`
15. `agents/filewatcher.py` + `agents/privilege.py`
16. `tui/graph_pane.py` — context graph ASCII viewer
17. End of Phase 3: full feature set, ready for demo

### Phase 4 — Polish (if time permits)

18. Voice I/O (`voice/listener.py`, `voice/speaker.py`)
19. Config editor pane
20. Doc generator sub-agent

---

## 15. Demo Script

**Opening line (30 seconds):**
> "Developers spend hours a day asking their machine questions it already knows the answer to — but can't tell them. Mappa is the interface that closes that gap."

**Demo flow (90 seconds):**

1. Show idle Mappa — sidebar live with health metrics and agents running
2. Type: `what's using my CPU?` — watch Mappa correlate process to scheduled task
3. Type: `check open ports` — watch Mappa flag an unexpected port, link it to a process
4. Show intrusion alert arriving in sidebar automatically (pre-seeded failed logins)
5. Type: `audit SSH and fix weak ciphers` — watch task panel decompose into subtasks in real time
6. Show context graph panel — `[ctx: 18n, 380t]` footer proving efficiency
7. (If voice built): speak a command out loud — terminal responds

**Closing line:**
> "Because Mappa already holds your process tree, your logs, your open ports, and your config in one place — security analysis isn't a separate tool. It's just a question you ask."

---

## 16. Hackathon Positioning

### AI track compliance

| Requirement | How Mappa satisfies it |
|---|---|
| AI must be core, not superficial | AI router is the only path from input to output — no AI = no product |
| Agent-based system | 6 autonomous background agents + 4 invoked sub-agents |
| Clear pipeline | User input → router → context graph → agent/tool → AI response → TUI |
| Solves a real problem | System management fragmentation, growing Linux user base, security blind spots |

### One-line pitch per audience

- **Technical judge:** "It's btop if btop could reason about what it's showing you."
- **Non-technical judge:** "Ask your computer why it's slow. Get a real answer."
- **Security-focused judge:** "Six background agents watch your machine 24/7 and surface threats in plain English."

## 17. MCP Server Integration

### What it is

Mappa supports the Model Context Protocol (MCP) as its native extensibility layer. Rather than building a bespoke plugin API, Mappa adopts MCP — the open, Linux Foundation-governed standard for connecting AI agents to external tools and data sources. Any MCP-compatible server can be connected to Mappa by adding a single config block, instantly making its tools available to the router, agents, and sub-agents.

This turns Mappa's plugin story from "write a Python module to our spec" into "paste a config block and restart" — a significantly lower barrier for users, and a compelling differentiator over tools with closed plugin ecosystems.

### Why MCP fits Mappa specifically

Mappa's context kernel already holds a unified model of the machine. MCP extends that model outward — to the user's repositories, cloud databases, running containers, error trackers, and the web. Every MCP tool that gets connected becomes callable from the REPL and dispatchable by the router, exactly like an internal tool. The user never needs to know the difference.

The architectural fit is clean: MCP tools are single-shot and return structured data, which maps directly onto Mappa's tool tier. MCP servers plug in below the router — they do not bypass the context kernel or the agent event bus.

### Priority

**P3 — Roadmap.** Do not build MCP integration during the hackathon. The internal tool layer (`tools/`) must be solid first. MCP becomes the extensibility story post-launch, once the core product is stable.

The exception: `firecrawl` or `exa` can replace the hand-rolled `search_tool` + `fetch_tool` in P2 if the browser sub-agent needs more robustness than a raw `httpx` call provides.

### How it works

Users declare MCP servers in `config/mcp_servers.yaml`. Mappa connects to each on boot via the MCP Python SDK (`mcp` on PyPI), registers their exposed tools into the router's tool registry, and makes them available for dispatch. The router treats MCP tools identically to internal tools — the same intent classification, the same context kernel read/write, the same response formatting.

```yaml
# config/mcp_servers.yaml
servers:
  - name: firecrawl
    command: npx
    args: ["-y", "firecrawl-mcp"]
    env:
      FIRECRAWL_API_KEY: "${FIRECRAWL_KEY}"

  - name: github
    command: npx
    args: ["-y", "@modelcontextprotocol/server-github"]
    env:
      GITHUB_PERSONAL_ACCESS_TOKEN: "${GITHUB_TOKEN}"

  - name: docker
    command: npx
    args: ["-y", "@modelcontextprotocol/server-docker"]
```

### Curated server list

The following servers are pre-vetted for Mappa's use case. All are production-grade and actively maintained.

#### Tier 1 — Directly useful, integrate early (P2/P3)

| Server | Package | What it adds to Mappa |
|---|---|---|
| **Firecrawl** | `firecrawl-mcp` | Replaces `search_tool` + `fetch_tool`. Scrapes any URL into clean LLM-ready markdown. Powers the browser sub-agent. |
| **GitHub** | `@modelcontextprotocol/server-github` | Query repos, commits, PRs, and issues from the REPL. Essential for dev machine users. |
| **Exa** | `exa-mcp-server` | Semantic web search returning structured JSON. Alternative to Firecrawl for search-only use cases. |
| **Docker** | `@modelcontextprotocol/server-docker` | Inspect running containers, generate Dockerfiles, manage images — all from the REPL. Natural extension of the shell agent. |
| **Filesystem** | `@modelcontextprotocol/server-filesystem` | Standardises file read/write across doc and config agents. Official MCP reference server. |

#### Tier 2 — Strong additions post-launch

| Server | Package | What it adds to Mappa |
|---|---|---|
| **Sentry** | `@modelcontextprotocol/server-sentry` | Pulls live error events when a process crashes. Pairs with the intrusion and process agents. |
| **PostgreSQL** | `@modelcontextprotocol/server-postgres` | Query local databases from the REPL in natural language. Schema inspection + SELECT execution. |
| **SQLite** | `@modelcontextprotocol/server-sqlite` | Same as PostgreSQL for local SQLite databases. Zero setup. |

#### Tier 3 — Optional / user preference

| Server | What it adds |
|---|---|
| **Slack** | Post critical security alerts to a Slack channel automatically |
| **Notion** | Write generated runbooks and docs directly to the user's Notion workspace |
| **Supabase / Neon** | Cloud database access alongside local machine management |

### Security considerations

MCP servers run as child processes with access to the tools they expose. Apply the principle of least privilege:

- Grant write access only after observing how the router uses the server in read-only mode first
- Use dedicated API keys scoped to minimum required permissions — never reuse production credentials
- Local stdio servers (the default) communicate over process pipes and do not expose network ports
- Remote HTTP/SSE servers must use TLS — never connect to an unencrypted remote MCP endpoint
- Audit every community server before connecting — prefer official vendor-maintained servers over weekend projects
- Log all MCP tool invocations to the kernel event bus so the intrusion agent can monitor for anomalous tool calls

### Folder additions for MCP support

```
mappa/
├── config/
│   └── mcp_servers.yaml        ← user-declared server list
└── kernel/
    └── mcp_registry.py         ← connects to servers on boot, registers tools into router
```

`mcp_registry.py` is the only new file required. It reads `mcp_servers.yaml`, spawns each server process via the MCP Python SDK, and populates `router.py`'s tool registry with the exposed tool definitions. From that point, the router handles dispatch transparently.

---

*Document version: 1.0 — compiled from full design session*
*Project name: Mappa*
*Stack: Python · Textual · Claude API · Linux*

