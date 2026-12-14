# Mappa — TUI Design Guidelines
> For KJSSE GajShield Hack X · Built with Textual (Python)

---

## 0. Brand Identity — The Mappa Logo

**Name rationale:** *Mappa* is Latin for "map" — the tool that maps your entire system into a single intelligent surface. A mappa was the cloth dropped by a Roman emperor to start a race. You drop Mappa, the machine starts making sense.

### Primary ASCII Logo (splash screen & about pane)

```
                                          .  .
  ███╗   ███╗ █████╗ ██████╗ ██████╗  █████╗
  ████╗ ████║██╔══██╗██╔══██╗██╔══██╗██╔══██╗
  ██╔████╔██║███████║██████╔╝██████╔╝███████║
  ██║╚██╔╝██║██╔══██║██╔═══╝ ██╔═══╝ ██╔══██║
  ██║ ╚═╝ ██║██║  ██║██║     ██║     ██║  ██║
  ╚═╝     ╚═╝╚═╝  ╚═╝╚═╝     ╚═╝     ╚═╝  ╚═╝
              map your machine · v0.1.0
```

Render the wordmark in `[$accent-cyan]` and the tagline in `[$text-dim]`.

### Compact Logo (header bar — always visible)

```
  ╔╦╗  Mappa
   ║   map your machine
  ═╩═
```

The `╔╦╗ / ║ / ═╩═` sigil is Mappa's mark — it evokes a node-and-network topology glyph. Render the sigil in `[$accent-cyan]`, the name in `[bold $text-primary]`, the tagline in `[$text-dim]`. Use the compact form wherever horizontal space is scarce.

### Favicon / Icon (16×8 terminal cells — used in tab title and notifications)

```
  ╔╦╗ MAPPA
```

### Startup Splash (full-screen, shown for 1.8 seconds on launch)

```
┌──────────────────────────────────────────────────────────────────────┐
│                                                                      │
│                                                                      │
│            ███╗   ███╗ █████╗ ██████╗ ██████╗  █████╗               │
│            ████╗ ████║██╔══██╗██╔══██╗██╔══██╗██╔══██╗              │
│            ██╔████╔██║███████║██████╔╝██████╔╝███████║              │
│            ██║╚██╔╝██║██╔══██║██╔═══╝ ██╔═══╝ ██╔══██║              │
│            ██║ ╚═╝ ██║██║  ██║██║     ██║     ██║  ██║              │
│            ╚═╝     ╚═╝╚═╝  ╚═╝╚═╝     ╚═╝     ╚═╝  ╚═╝              │
│                                                                      │
│                      map your machine                                │
│                                                                      │
│                  ░░░░░░░░░░░░░░░░░░░░░░░░░░░░                        │
│                  initialising context kernel...                      │
│                                                                      │
└──────────────────────────────────────────────────────────────────────┘
```

The progress bar `░░░░░` fills left-to-right with `█` characters over 1.5 seconds before the main layout appears. The loading label cycles through:

```
initialising context kernel...
mounting system observers...
connecting log watchers...
loading AI interface...
mappa is ready.
```

Each label is shown for ~300 ms. Final label `mappa is ready.` stays visible for 200 ms before the splash dissolves.

---

## 1. Design Philosophy

**One sentence:** *A terminal that thinks like a security analyst and speaks like a senior engineer.*

Mappa is not a dashboard bolted onto a shell. It is the shell reimagined — every pane is alive, every output is interpreted, and every interaction feels like pair-programming with someone who has read every log your machine has ever produced.

The aesthetic direction is **industrial-intelligence**: the raw density of a real terminal combined with the calm authority of a well-designed cockpit. Think: Bloomberg Terminal meets a classified ops room. Dark, precise, information-rich, but never cluttered.

The interface must communicate two things simultaneously:
- *I am in control of this machine.*
- *The machine is watching out for me.*

---

## 2. Colour Palette

All colours are defined as Textual CSS variables. Never hardcode hex values in widget code.

```
$bg-base:       #0A0C0F   /* deep charcoal-black — primary background */
$bg-panel:      #0F1217   /* slightly lighter for pane surfaces */
$bg-raised:     #161B22   /* cards, input fields, modals */
$bg-overlay:    #1C2333   /* hover states, selected rows */

$border-dim:    #1E2530   /* default border — barely visible */
$border-mid:    #2D3748   /* active pane border */
$border-hi:     #3A4A5C   /* focused element border */

$accent-cyan:   #00D4FF   /* primary brand accent — AI responses, active state */
$accent-green:  #00FF88   /* success, healthy system state, P2 completed */
$accent-amber:  #FFB020   /* warnings, P2 features, elevated risk */
$accent-red:    #FF4560   /* critical alerts, P1 urgent, intrusion signals */
$accent-violet: #8B5CF6   /* AI-originated content badge, LLM tags */

$text-primary:  #E2E8F0   /* main readable text */
$text-secondary:#8899AA   /* metadata, sub-labels, timestamps */
$text-dim:      #4A5568   /* disabled, placeholder, inactive */
$text-inverse:  #0A0C0F   /* text on bright accent backgrounds */

$syntax-cmd:    #79C0FF   /* shell commands in REPL */
$syntax-path:   #A5D6A7   /* file paths */
$syntax-pid:    #FFD54F   /* process IDs */
$syntax-user:   #CE93D8   /* usernames */
$syntax-time:   #80DEEA   /* timestamps */
```

**Accent usage rules:**
- Cyan is the AI's voice. Every LLM-generated response is visually distinguished in cyan.
- Green means the system is healthy and the AI found nothing alarming.
- Amber demands attention. It is not red — do not overuse red.
- Red is reserved for definite threat signals and critical failures only. One red element on screen carries weight; ten red elements mean nothing.
- Violet marks AI metadata: confidence indicators, token counts, model tags.

---

## 3. Typography

Textual renders in the terminal's font. Compensate by being deliberate about weight through Unicode characters and ASCII art — not colour alone.

**Typographic hierarchy (Textual markup):**

| Level | Usage | Style |
|---|---|---|
| H1 — Screen title | App header | `[bold $accent-cyan]` ALL CAPS, spaced |
| H2 — Pane header | Section labels | `[bold $text-primary]` + `─` border line |
| H3 — Group label | Card/widget groups | `[$text-secondary]` + `·` bullet prefix |
| Body | Primary content | `[$text-primary]` 1.0 line height |
| Caption | Timestamps, PIDs, metadata | `[$text-secondary]` dim |
| Code / command | Shell output, paths | `[$syntax-cmd]` monospace |
| AI response | LLM narrative output | `[italic $accent-cyan]` |
| Alert | Security signal headline | `[bold $accent-red]` |

**Rules:**
- Every section header ends with a thin `─────` rule spanning the pane width.
- Timestamps are always right-aligned in their column and displayed in `[$syntax-time]`.
- Never use `[bold]` text in running body copy — reserve it for labels, headers, and alerts only.
- AI-narrated summaries must visually differ from raw system output. Use the `│` left-border indent in Textual to create an AI speech block.

---

## 4. Layout Architecture

The interface is divided into a **persistent shell** (always visible) and **context panes** (which shift based on active module).

```
┌──────────────────────────────────────────────────────────────────────┐
│  HEADER BAR  — hostname · kernel · uptime · AI model indicator · time│
├──────────────────┬───────────────────────┬───────────────────────────┤
│                  │                       │                           │
│  NAVIGATION      │   PRIMARY PANE        │   CONTEXT / DETAIL        │
│  SIDEBAR         │   (60% width)         │   PANE (25% width)        │
│  (15% width)     │                       │                           │
│                  │                       │                           │
│  Module list     │  Active module        │  AI narrative output      │
│  with status     │  content renders      │  related to primary       │
│  indicators      │  here                 │  pane selection           │
│                  │                       │                           │
├──────────────────┴───────────────────────┴───────────────────────────┤
│  AI REPL  — always-accessible input bar at bottom (collapsible)      │
│  > _                                              [tokens] [latency] │
└──────────────────────────────────────────────────────────────────────┘
```

**Layout rules:**
- The REPL bar must never disappear entirely. Collapsed state shows a single `>` prompt line. Expanded state shows last 10 turns.
- The sidebar uses icons (Unicode glyphs) + short labels. Active module highlights in `[$accent-cyan]` with a `▌` left bar.
- Primary pane scrolls independently. Context pane updates reactively when a row is selected in the primary pane.
- No modal dialogs. All confirmations appear inline as a highlighted prompt row within the REPL bar.
- The header bar is 1 line tall. It does not scroll. CPU and memory sparklines live here as `▁▂▃▄▅▆▇█` mini-graphs.

---

## 5. Navigation & Sidebar

```
▌ MAPPA
─────────────────
▌ REPL          ← active state
  SYSTEM        ← inactive
  SECURITY  [2] ← alert badge
  TASKS     [●] ← running indicator
  GRAPH
  EDITOR
─────────────────
  CPU  ████░░  42%
  MEM  ██████  71%
  DSK  ███░░░  38%
─────────────────
  [?] help  [Q] quit
```

**Sidebar rules:**
- Module names in ALL CAPS, dim weight when inactive, full `$text-primary` when active.
- A single `▌` left-bar glyph marks the active module — do not use background fills or boxes.
- Mini resource bars use block characters `█` / `░` not progress widget components.
- Alert badges appear as `[3]` to the right of the module name in `$accent-red` — only when there are unread alerts in that module.
- The TASKS module shows a `[●]` indicator in `[$accent-cyan]` when any task is currently running. If a task fails, this switches to `[✗]` in `[$accent-red]` until acknowledged.

---

## 6. Module-Specific Design

### 6.1 AI REPL
- Input line prefix: `[$accent-cyan]> ` — always visible.
- User turns: `[$text-primary]` left-aligned.
- AI turns: indented by 2 spaces, prefixed with a `│` glyph in `[$accent-violet]`, body text in `[italic $accent-cyan]`.
- Command execution blocks: rendered inside a bordered box using `╭─ cmd ─╮` / `╰────────╯` in `[$border-mid]`, output in `[$syntax-cmd]`.
- If the AI executes a shell command on behalf of the user, it must display the exact command before running it with a `[EXEC]` tag in `[$accent-amber]`.
- Streaming tokens render character-by-character with a blinking `▋` cursor.

### 6.2 System Health Monitor
- Data rows: process name, PID, CPU%, MEM%, status.
- Columns are fixed-width, right-aligned for numeric values.
- Rows that the AI has flagged as anomalous render their entire line in `[$accent-amber]` with an `⚠` glyph prefix.
- Top of pane: AI one-line summary in the cyan speech block style. Updates every 30 seconds unless a new anomaly is detected.
- Sparkline history for CPU / memory occupies a 6-row section pinned to the top of the pane.

### 6.3 Intrusion Signal Monitor
- Log stream scrolls from bottom (newest last), same as `tail -f`.
- Normal log entries: `[$text-secondary]`.
- Flagged entries: full row in `[$accent-amber]` (suspicious) or `[$accent-red]` (confirmed threat pattern).
- AI correlation summary appears as a pinned panel at the top of the pane — a bordered box showing: event count, correlated pattern description, risk level, recommended action.
- Risk levels use strict vocabulary: `LOW · MEDIUM · HIGH · CRITICAL` — map to green, amber, red, and blinking red respectively.
- Failed login entries highlight the username in `[$syntax-user]` and source IP in `[$accent-amber]`.

### 6.4 Suspicious Process Detector
- Process tree rendered with ASCII connectors: `├──` `└──` `│`.
- Flagged processes render their row in a `[$accent-red]` box outline, not just coloured text, so they stand out from scroll.
- AI explanation of why a process is suspicious renders inline below the flagged row, indented, in the cyan speech block style.
- Columns: PID · NAME · PARENT · USER · LISTEN PORTS · AI FLAG REASON.

### 6.5 Task Panel (TODO / AI Task Scheduler)

The Task Panel is Mappa's execution layer — it shows the user *what the system is doing* at any given moment. It must feel like a live ops board, not a static list.

**Full pane layout:**

```
  ──── TASKS ─────────────────────────────── 3/7 complete ────
  [████████░░░░░░░░░░░░]  3 / 7   · 2 running · 0 failed

  ● running  audit SSH configuration                   0:00:14
    └─(dep)→ fix weak ciphers                          waiting
  ✓ done     scan open ports                           0:00:08
  ✓ done     read /etc/ssh/sshd_config                 0:00:02
  ● running  check authorized_keys for all users       0:00:06
  ○ queued   disable password authentication           dep: T03
  ○ queued   restart sshd service                      dep: T05
  ✗ failed   fetch CVE list from NVD API               timeout
```

**Column spec (fixed-width, left-to-right):**
- Col 1 (3 chars): Status glyph — `●` running, `✓` done, `✗` failed, `○` queued, `◌` paused
- Col 2 (8 chars): Status label — `running`, `done`, `failed`, `queued`, `paused`
- Col 3 (flexible): Task description in `[$text-primary]`; dependency row indented with `└─(dep)→ task_id` in `[$text-dim]`
- Col 4 (right-aligned, 9 chars): Elapsed time for running/done tasks in `[$syntax-time]`; `dep: T##` for blocked tasks in `[$text-dim]`

**Colour rules per row:**
| State | Row colour |
|---|---|
| `running` | `[$text-primary]` + `[$accent-cyan]` glyph, pulsing |
| `done` | `[$text-dim]` — recedes once complete |
| `failed` | Full row in `[$accent-red]` |
| `queued` | `[$text-secondary]` |
| `paused` | `[$accent-amber]` |
| `dep` link line | `[$text-dim]` always |

**Top progress bar:**
- Always pinned to top of pane, 2 lines: the bar itself and a summary stat line.
- Bar format: `[████████░░░░░░░░░░░░]` — filled with `█` in `[$accent-cyan]`, empty with `░` in `[$border-dim]`.
- Stat line: `3 / 7  · 2 running · 0 failed` — counts in `[$text-primary]`, labels in `[$text-secondary]`.
- If any task has failed: failed count renders in `[$accent-red]`.

**AI task decomposition block:**
When a new natural language prompt is parsed into tasks, show a brief AI speech block at the top before rows populate:
```
 ╷
 │  Breaking "audit SSH and fix weak ciphers" into 7 tasks.
 │  Estimated total time: ~2 min. Starting with read + scan
 │  in parallel.
 ╵
```
This block dismisses automatically once the first task row appears.

**Keyboard controls (Task Panel specific):**
| Key | Action |
|---|---|
| `↑` / `↓` | Navigate rows |
| `Enter` | Expand task detail in context pane (full stdout, AI notes, timing) |
| `Space` | Pause / resume selected running task |
| `X` / `Ctrl+C` | Cancel selected task |
| `R` | Retry selected failed task |
| `D` | Dismiss completed tasks (archive them, clear visual) |

**Empty state:**
```
    ┌──────────────────────────┐
    │   no tasks in queue      │
    │                          │
    │  try:                    │
    │  > audit SSH and fix     │
    │    weak ciphers          │
    └──────────────────────────┘
```

---

### 6.6 Context Graph Panel

The Context Graph Panel is Mappa's memory layer — it shows the user *what the system knows* at any given moment. It must feel like a live intelligence map, not a log dump.

**Full pane layout:**

```
  ──── CONTEXT GRAPH ──────────────── 18 nodes · 24 edges · ~380t ────

  ACTIVE NODES
  ─────────────────────────────────────────────────────────
  [process:nginx:892]     ─(owns)→    [file:/var/log/access.log]
  [process:sshd:441]      ─(owns)→    [log:auth.log:line:4821]
  [task:T03]              ─(triggers)→[process:sshd:441]
  [user:root]             ─(modified)→[file:/etc/sudoers]  ⚑ flagged
  [config:sshd_config]    ─(related)→ [task:T01]

  COMPRESSED  (stale · click F6 to prune)
  ─────────────────────────────────────────────────────────
  [summary:network]       6 nodes merged · last active 4m ago
  [summary:disk-scan]     3 nodes merged · last active 11m ago

  ──── REPL CONTEXT FOOTPRINT  [ctx: 18n · 24e · ~380t] ────────────
```

**Node rendering rules:**
- Node format: `[type:name:id]` — always in square brackets.
- Node type prefixes and their colours:
  | Prefix | Colour |
  |---|---|
  | `process:` | `[$syntax-pid]` (amber-yellow) |
  | `file:` | `[$syntax-path]` (soft green) |
  | `log:` | `[$text-secondary]` |
  | `user:` | `[$syntax-user]` (purple) |
  | `task:` | `[$accent-cyan]` |
  | `config:` | `[$accent-amber]` |
  | `summary:` | `[$text-dim]` + italic (stale/compressed) |

- Edge labels appear between nodes: `─(owns)→`, `─(triggers)→`, `─(modified)→`, `─(related)→`, `─(triggered_by)→`. Edge text in `[$text-dim]`, arrows in `[$border-mid]`.
- Flagged nodes (security-relevant) append `⚑ flagged` in `[$accent-red]` after the edge.

**Metrics bar (always pinned to top of pane):**
```
  18 nodes · 24 edges · ~380t
```
- Numbers in `[$text-primary]`, labels in `[$text-secondary]`.
- Token count (`~380t`) renders in `[$accent-green]` when below 500t, `[$accent-amber]` 500–800t, `[$accent-red]` above 800t. This makes LLM efficiency viscerally visible.

**Compressed / stale section:**
- Always rendered below a `COMPRESSED` divider in `[$text-dim]`.
- Stale summary nodes are dim and italic. They show merged count and last-active timestamp.
- This section is visually separated so users understand it is read-only historical context, not live state.

**REPL context footprint (always visible in REPL bar):**
Every AI response in the REPL appends a small badge at the end of the response:
```
  [ctx: 18n · 24e · ~380t]
```
In `[$text-dim]`. This badge makes the context kernel's efficiency tangible to the user and to judges without requiring them to switch panes.

**Keyboard controls (Context Graph specific):**
| Key | Action |
|---|---|
| `↑` / `↓` | Navigate nodes |
| `Enter` | Expand node detail in context pane (full entity data) |
| `F5` | Refresh subgraph (re-extract relevant nodes for last query) |
| `F6` | Prune stale nodes (run temporal relevance decay now) |
| `F7` | Export current graph state to `~/.mappa/context_debug.json` |

**Empty state:**
```
      ┌─────────────────────────────┐
      │  context kernel is empty    │
      │                             │
      │  start a REPL session to    │
      │  begin building the graph   │
      └─────────────────────────────┘
```

---

### 6.7 Config Editor
- Split view: raw YAML/TOML on the left, AI suggestions panel on the right.
- Validation errors underlined in `[$accent-red]` with the AI error explanation in a tooltip-style inline block below the offending line.
- AI suggestions appear as `[suggestion]` prefixed lines in `[$accent-violet]`.

---

## 7. The AI Speech Block

Every time the AI produces a narrative response (not raw output), it must use a consistent visual container:

```
 ╷
 │  The 3 failed SSH logins from 192.168.1.47 between 02:14
 │  and 02:19 follow a credential stuffing pattern. The
 │  source has not been seen before. Recommend: block via
 │  ufw and review authorized_keys for that user.
 ╵
```

- Left border `│` in `[$accent-violet]`.
- Body text in `[italic $accent-cyan]`.
- A `╷` cap at top and `╵` cap at bottom — 1 line each.
- This block never exceeds 5 lines without a `[expand]` prompt.

---

## 8. Status & Alert System

**Status indicators (inline glyphs):**

| Glyph | Colour | Meaning |
|---|---|---|
| `●` | `$accent-green` | Healthy / OK |
| `◐` | `$accent-amber` | Degraded / Warning |
| `●` | `$accent-red` | Critical / Threat |
| `○` | `$text-dim` | Inactive / Not monitored |
| `◉` | `$accent-cyan` | AI is processing |
| `⚑` | `$accent-red` | Security flag |
| `⚠` | `$accent-amber` | Anomaly detected |
| `✓` | `$accent-green` | Task completed |
| `✗` | `$accent-red` | Task failed |
| `◌` | `$accent-amber` | Task paused |
| `○` | `$text-secondary` | Task queued |

**Alert notification flow:**
1. Alert fires → sidebar badge increments in `$accent-red`.
2. If REPL is focused, a single-line inline notification appears above the input: `⚑ [SECURITY] Intrusion signal — 3 failed logins from new IP` in `$accent-red`.
3. Alert does not steal focus. The user can `Tab` to the alert pane or dismiss with `Esc`.
4. Never use system bell. Never flash the screen. Alerts are visible and calm, not panicked.

---

## 9. Keybinding System

All keybindings follow a single mental model: **Ctrl for navigation, / for AI, letters for actions.**

| Key | Action |
|---|---|
| `Ctrl+1–6` | Jump to module by number |
| `Ctrl+R` | Focus REPL input |
| `Ctrl+K` | Clear REPL |
| `/` | Open AI quick-ask (prefills REPL) |
| `Tab` | Cycle focus between panes |
| `?` | Show contextual help overlay |
| `Q` | Quit with confirmation |
| `Enter` (on a row) | Expand detail in context pane |
| `X` (on a flagged item) | Dismiss / acknowledge alert |
| `Space` (Task Panel) | Pause / resume selected task |
| `R` (Task Panel) | Retry failed task |
| `D` (Task Panel) | Dismiss completed tasks |
| `F5` (Graph Panel) | Refresh context subgraph |
| `F6` (Graph Panel) | Prune stale nodes |
| `F7` (Graph Panel) | Export graph to JSON |

Keybinding hints in the footer strip update contextually depending on which pane has focus. When the Task Panel is active: `Space pause  R retry  D dismiss  Enter detail`. When Graph Panel is active: `F5 refresh  F6 prune  F7 export`. Global keys are always shown.

---

## 10. Judging-Criteria Alignment to the Round 1 and Round 2 judging criteria:

**Problem Understanding (R1 · 10pts):** The header bar displays live system context (hostname, uptime, kernel) at all times. The AI speech block always frames its output in terms of the user's problem, not raw data — demonstrating deep problem awareness.

**Idea & Innovation / Innovation & Impact (R1 · 20pts, R2 · 20pts):** The AI speech block visual language is proprietary to AI OS. No existing terminal tool presents AI-narrated intelligence inline with live system data in this layout. The natural-language→cron scheduler with side-by-side NL/cron display is a demo-able differentiator.

**Technical Approach / Complexity (R1 · 20pts, R2 · 20pts):** The pane architecture exposes the context kernel: every pane draws from one shared session state object. This is visible in the UI because selecting a process in the health monitor instantly populates the context pane with relevant log history — demonstrating live cross-tool correlation. The Context Graph Panel makes this architecture legible: judges can *see* the node/edge graph being built in real time, which is a rare quality. The Task Panel's dependency tree (`└─(dep)→ task_id`) visually proves the AI decomposition engine is doing real planning, not just running sequential shell commands.

**Prototype/Progress & Execution Quality (R1 · 20pts, R2 · 20pts):** Build in this order: REPL → System Monitor → Intrusion Monitor → Task Panel (minimum: progress bar + 3 live task rows) → Context Graph (minimum: metrics bar + 5 active nodes). These five components, all styled and interactive, constitute a complete demo loop. Do not present incomplete panes — hide unbuilt modules behind `[coming soon]` dim labels in the sidebar.

**Design & UX (R2 · 10pts):** Every interaction has a consistent visual language. There are no orphaned UI states. The footer always shows available keys. The AI speech block always looks the same regardless of which module triggered it.

**Clarity of Pitch / Presentation & Demo (R1 · 10pts, R2 · 10pts):** The opening demo sequence should be scripted: launch app → show live system health → type a natural language question into REPL → show AI response + correlated log evidence. This 60-second loop demonstrates every core concept visually.

**Scalability & Feasibility (R2 · 10pts):** The P2 and P3 module slots are visible in the sidebar as dim, labelled stubs. This communicates a credible roadmap without overpromising on demo day.

**QnA / Understanding (R2 · 10pts):** Prepare to explain: why Textual over curses, how the context kernel works as shared state, how you prevent the AI from blocking the UI thread (async), and why the AI speech block is visually separated from raw output (trust — the user must always know which output is machine data and which is AI interpretation).

---

## 11. ASCII Art & Decorative Elements

ASCII art in Mappa has one rule: **every piece must earn its place by communicating state, not just decorating.** Art that conveys meaning is architecture. Art that is purely decorative is noise.

### 11.1 Empty State Illustrations

When a pane has no data to show, render a small ASCII illustration with a contextual message.

**No alerts state (Intrusion Monitor):**
```
        .  .  .
     .           .
   .    ╔═════╗    .
  .     ║ ALL ║     .
  .     ║CLEAR║     .
   .    ╚═════╝    .
     .           .
        .  .  .

    no intrusion signals detected
      system has been quiet for
           14h 32m 18s
```
Illustration in `[$text-dim]`, time counter in `[$accent-green]`.

**AI thinking / loading state (REPL while streaming):**
```
   ╔╦╗
    ║  · · ·
   ═╩═
```
The `· · ·` animates as a travelling dot: `·  ` → ` · ` → `  ·` → `· · ·` on a 400ms loop. Render in `[$accent-violet]`.

**No processes flagged (Process Detector):**
```
      /proc
       ├── all good
       ├── nothing unusual
       └── go touch grass

    0 suspicious processes found
```
Label in `[$text-dim]`, count in `[$accent-green]`.

**Scheduler empty state:**
```
    ┌────────────────────┐
    │  no jobs scheduled │
    │                    │
    │  try:              │
    │  > backup nightly  │
    │    at 2am          │
    └────────────────────┘
```
Box in `[$border-dim]`, suggestion in `[$accent-cyan]`.

### 11.2 Alert Severity Banners

When a CRITICAL threat is detected, the context pane header is replaced with a full-width ASCII banner.

```
  ╔══════════════════════════════════════════════════╗
  ║  ⚑  CRITICAL  ·  INTRUSION SIGNAL DETECTED  ⚑  ║
  ╚══════════════════════════════════════════════════╝
```
Full border in `[$accent-red]`, text in `[bold $accent-red]`. This banner pulses: alternates between full brightness and 60% opacity on a 1.2s cycle.

For HIGH severity:
```
  ╒══════════════════════════════════════╕
  │  ⚠  HIGH  ·  ANOMALY DETECTED       │
  ╘══════════════════════════════════════╛
```
In `[$accent-amber]`. Static — no pulse.

### 11.3 Section Dividers

**Standard divider:**
```
  ─────────────────────────────────────────
```
In `[$border-dim]`.

**Named divider:**
```
  ──── PROCESSES ─────────────────────────
```
Label in `[$text-secondary]`, dashes in `[$border-dim]`.

**AI section divider (before speech block):**
```
  ┄┄┄┄ mappa says ┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄
```
In `[$accent-violet]` at 60% opacity.

### 11.4 Command Execution Frame

When Mappa executes a shell command on behalf of the user:

```
  ╭─ exec ────────────────────────────────╮
  │  $ sudo ufw deny from 192.168.1.47   │
  ╰───────────────────────────────────────╯
  ├── stdout ─────────────────────────────
  │  Rules updated
  │  Rules updated (v6)
  └───────────────────────────────────────
```
Frame borders in `[$border-mid]`, `exec` label in `[$accent-amber]`, command in `[$syntax-cmd]`, stdout in `[$text-secondary]`.

### 11.5 Sparkline Mini-Charts

Use this character set strictly for all sparklines:

```
▁ ▂ ▃ ▄ ▅ ▆ ▇ █
```

Map 0–100% to the 8 characters linearly. Always show 20 data points (last 40 seconds at 2s resolution).

**Header bar format:**
```
  cpu ▁▂▁▃▄▅▆▄▃▂▁▁▂▃▄▅▄▃▂▁  42%   mem ████████████▇▆▅▄▃▂▁▂  71%
```

CPU colours: `[$accent-green]` < 70%, `[$accent-amber]` 70–90%, `[$accent-red]` > 90%.
Memory: always `[$accent-cyan]`.

---

## 12. Micro-Interactions

Micro-interactions are the polish that separates a prototype from a product. In a TUI these are achieved through timed character substitution, cursor animation, and reactive colour changes — not CSS transitions.

### 12.1 Typing Cursor

- Character: `▋` · visible 600ms → invisible 400ms → repeat
- Colour: `[$accent-cyan]`
- On focus loss: changes to `_` in `[$text-dim]`, non-blinking

### 12.2 AI Response Stream

1. `╔╦╗ · · ·` thinking glyph appears immediately.
2. Text replaces it character by character as tokens arrive.
3. Trailing `▋` cursor in `[$accent-violet]` advances with each token.
4. On completion: cursor disappears, final `╵` cap renders, token/latency badge fades in: `[312 tok · 1.4s]` in `[$text-dim]`.

### 12.3 Row Selection

- Selected row: background → `[$bg-overlay]`, left edge gets `▌` in `[$accent-cyan]`.
- Context pane: instant swap to detail for selected row (no animation — speed is the animation).

### 12.4 Alert Arrival

1. Sidebar badge increments with a 200ms flash: `[$accent-red]` → settles.
2. One-line notification bar slides down from beneath the header:
   ```
   ⚑  new intrusion signal — 5 failed logins · 03:14:22    [view] [dismiss]
   ```
   `[$accent-red]` background, `[$text-inverse]` text. Auto-dismisses after 8s.
3. REPL input is never interrupted. In-progress typing is preserved.

### 12.5 Startup Sequence

```
t=0.0s   Black screen.
t=0.1s   Mappa ASCII wordmark renders top-to-bottom, one row per frame (8 frames).
t=0.9s   Tagline "map your machine" types in character by character.
t=1.2s   Progress bar appears, begins filling.
t=1.2s   Loading labels cycle (Section 0).
t=2.7s   Progress bar full.
t=2.8s   "mappa is ready."
t=3.0s   Splash dissolves: characters replaced by spaces sweeping left-to-right over 200ms.
t=3.2s   Main layout appears instantly — fully formed, no fade.
```

The left-to-right dissolve sweep is the key detail. It feels like the machine wiping the curtain away.

### 12.6 Module Switch (Ctrl+1–6)

1. Primary pane clears instantly.
2. New module's pane header renders (1 frame).
3. Data rows populate top-to-bottom, 2–3 rows per frame.
4. "Materialising data" feel — no spinner needed.

### 12.7 New Process Flag (live detection)

1. Row appears at `[$text-primary]`.
2. Over 3 frames (~150ms): `$text-primary` → `$accent-amber` → `$accent-red`.
3. `⚑` prefix pops in at frame 3.
4. AI speech block streams in below the row.

### 12.8 Stat Value Changes (System Monitor)

| Condition | Behaviour |
|---|---|
| Value jumps >5% | Renders in `[$accent-amber]` for 2s, then returns to normal |
| Value crosses 90% | Stays `[$accent-red]` until it drops below threshold |
| Elevated value drops | 1s flash in `[$accent-green]` |
| Normal fluctuation | No colour change |

### 12.9 REPL History (↑ key)

Previous command types in at ~30 chars/second — visibly fast but not instant. Gives the impression Mappa is replaying its own memory. Press ↑ again mid-type to skip to the full command instantly.

### 12.10 Task Row Slide-In

When the AI adds a new task to the Task Panel mid-execution:
1. A blank row appears at the correct priority position (1 frame).
2. The status glyph renders first: `○` in `[$text-secondary]`.
3. Task description types in left-to-right at ~40 chars/second.
4. If the task has a dependency link, the `└─(dep)→ task_id` line appears below it one frame later.
5. Total slide-in time per task: ~300ms. If multiple tasks arrive simultaneously, they stagger with 80ms delay between each.

When a task completes:
1. Status glyph changes: `●` → `✓` with a 150ms colour transition `$accent-cyan` → `$accent-green`.
2. The entire row dims to `[$text-dim]` over 400ms — it recedes without disappearing.
3. The progress bar updates immediately: filled block count increments, stat line rerenders.
4. If this completion unblocks a queued task, that task's status transitions `○ queued` → `● running` within the same frame with a brief `[$accent-cyan]` flash on its glyph.

When a task fails:
1. Status glyph changes: `●` → `✗` with an instant snap to `[$accent-red]`.
2. Entire row flashes `[$accent-red]` at full opacity for 200ms, then settles to a steady red row.
3. The sidebar TASKS badge switches from `[●]` to `[✗]` in `[$accent-red]`.

### 12.11 Context Graph Node Updates

When the context kernel adds a new node (triggered by a REPL response or task execution):
1. The new node row appears at the bottom of the ACTIVE NODES section.
2. Node text renders left-to-right character by character at ~50 chars/second.
3. The metrics bar at the top of the pane increments: node count flashes briefly in `[$accent-cyan]` then returns to `[$text-primary]`.
4. The REPL context footprint badge updates in the same frame: `[ctx: 17n · ~360t]` → `[ctx: 18n · ~380t]`.

When nodes are pruned (`F6`):
1. Stale nodes in the COMPRESSED section clear top-to-bottom, one row per frame.
2. Metrics bar decrements with each cleared node.
3. A one-line AI speech block appears briefly: `│  pruned 9 stale nodes · saved ~120t  ╵` in `[$accent-green]`, auto-dismisses after 2s.

When a node is flagged by the security module:
1. The node row in the Graph Panel gains `⚑ flagged` suffix — rendered in `[$accent-red]`, appended character by character.
2. The edge line connecting it to a related entity changes colour from `[$border-mid]` to `[$accent-amber]`.

### 12.12 Help Overlay (`?` key)

Covers primary pane only. Sidebar and REPL stay live.

```
┌──────────────── mappa · keybindings ────────────────┐
│                                                      │
│  navigation                                          │
│  ──────────────────────────────────                  │
│  Ctrl+1  REPL          Ctrl+4  Tasks                 │
│  Ctrl+2  System        Ctrl+5  Graph                 │
│  Ctrl+3  Security      Ctrl+6  Config Editor         │
│                                                      │
│  global actions                                      │
│  ──────────────────────────────────                  │
│  /       ask mappa anything                          │
│  Enter   expand selected row                         │
│  X       acknowledge alert                           │
│  Ctrl+K  clear REPL                                  │
│  Tab     cycle pane focus                            │
│  Q       quit                                        │
│                                                      │
│  task panel                    graph panel           │
│  ──────────────────────────    ──────────────────    │
│  Space  pause / resume         F5  refresh graph     │
│  R      retry failed           F6  prune nodes       │
│  D      dismiss done           F7  export JSON       │
│                                                      │
│             press ? or Esc to close                  │
└──────────────────────────────────────────────────────┘
```

Draw animation: border renders first (top → right → bottom → left, ~100ms), then content fills top-to-bottom.

---

## 14. Do-Not Rules

- **Never** use a white or light background. The entire TUI must be dark.
- **Never** render raw JSON or dict reprs to the screen. All data must be formatted into labelled columns or AI-narrated prose.
- **Never** show a loading spinner without also showing what is loading and why.
- **Never** use more than 3 accent colours in a single pane simultaneously.
- **Never** present an AI-generated output without visually distinguishing it from system output. The AI speech block is non-negotiable.
- **Never** let an alert steal focus or interrupt user typing.
- **Never** use `print()` statements or raw terminal output that bypasses Textual's layout engine.
- **Never** abbreviate column headers to the point of ambiguity (e.g., use `CPU %` not `C%`).
- **Never** have an empty pane. If a module has no data yet, show an AI placeholder: `No anomalies detected in the last 24 hours.` in `[$text-dim]`.

---

## 15. Demo Day Checklist

Before presenting, verify:

- [ ] Header bar renders correctly with live hostname, uptime, and time.
- [ ] REPL accepts input, streams an AI response, and renders it in the cyan speech block.
- [ ] At least one AI-narrated security alert is visible (can be seeded with test data).
- [ ] System health pane shows live CPU/memory values updating every 2 seconds.
- [ ] Sidebar navigation switches panes with `Ctrl+1–6`.
- [ ] Footer keybinding strip is always visible at the bottom of the screen.
- [ ] Unbuilt modules show as dim stubs — not blank or erroring.
- [ ] The interface runs at ≥ 60 FPS with no visible flicker on the demo machine's terminal.
- [ ] Font is a monospace Nerd Font or equivalent with Unicode glyph support for `▌●◉⚑╷╵│`.
