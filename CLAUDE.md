# CLAUDE.md — Axiom: Cognitively-Aware Personalized Learning OS
> Single source of truth for all developers and AI agents working on this system.
> Last updated: 2026-04-13

---

## ⚠️ Scrapped / On-Hold Components

| Directory | Status | Reason |
|-----------|--------|--------|
| `/mappa/` | **SCRAPPED (do not delete, do not build on)** | Python TUI + Kernel + Router complexity deferred. All LLM calls now live inside the Next.js boundary. |

---

## 0. Repository Map

```
HackX-Mappa/
├── client/                        # The entire active system lives here
│   ├── src/
│   │   ├── app/
│   │   │   ├── actions/           # ALL DB writes go here (Server Actions only)
│   │   │   │   ├── tasks.ts       # Task CRUD, scheduler runner, chunk persistence
│   │   │   │   └── report.ts      # Observation + baseline management
│   │   │   └── dashboard/         # All user-facing routes
│   │   └── lib/                   # Pure logic — NO DB calls
│   │       ├── types.ts           # Canonical data contracts
│   │       ├── schedule.ts        # 7-stage scheduler pipeline
│   │       ├── energyModel.ts     # Axiom budget formulas
│   │       ├── scoring.ts         # Task prioritization math
│   │       ├── chunking.ts        # Task fragmentation across days
│   │       ├── constraints.ts     # Load balancing + diversity entropy
│   │       ├── feedback.ts        # State machine + weight learning
│   │       └── rag-engine.ts      # PDF/image → Topic[] → Task[]
│   └── trends/trends_analyser/    # Trend Intelligence (being repurposed)
│       ├── client/                # Next.js trend UI (existing)
│       └── server/                # Python pipeline (ViralPostsPipeline → LearningROIPipeline)
├── mappa/                         # ⚠️ SCRAPPED — do not modify or build on
└── CLAUDE.md                      # This file
```

---

## 1. High-Level Vision

Axiom is a **cognitively-aware personalized learning OS**. Its thesis: learning performance is governed by two signals — cognitive load availability (axiom budget) and topic-time alignment (right content in the right energy window). The system does not motivate. It allocates.

**Three inviolable contracts:**
1. No content is delivered outside the learner's scheduled axiom budget for a section.
2. Mastery score from the Assessment Agent gates topic progression in the Roadmap DAG.
3. Trend Intelligence only surfaces topics where learning ROI exceeds a configurable threshold.

**Three tightly coupled problems it solves:**

| Problem | Component | Status |
|---------|-----------|--------|
| What to learn | Trend Intelligence Layer + Roadmap Agent | Trend: built (embedded in dashboard). Roadmap: stub exists. |
| When to learn | Cognitive Scheduler (axiom-budget aware) | Built and functional. |
| How to learn | Dynamic Content Generation Engine | Partial — cheatsheet, story, course agents exist. |

---

## 2. System Architecture

### Runtime Boundaries

There is now **one primary runtime boundary** (Next.js) and one **optional sidecar** (Python trend pipeline). LLM calls happen inside Next.js API routes using the AI SDK or direct API calls — no external Python process required.

```
┌────────────────────────────────────────────────────────┐
│  Next.js Client — /client/                              │
│                                                         │
│  Browser (React)                                        │
│     ↕ Server Actions / RSC                              │
│  Server (Node.js)                                       │
│     ├── /src/lib/        Pure math (scheduler, energy) │
│     ├── /src/app/actions/ DB writes (Vercel Postgres)  │
│     ├── /src/app/api/    LLM proxy routes (new)        │
│     └── /src/lib/ai/     LLM client wrappers (new)    │
│                                                         │
│  DB: Vercel Postgres                                    │
└──────────────────┬─────────────────────────────────────┘
                   │ subprocess / HTTP (Phase 5 only)
                   ▼
┌────────────────────────────────────────────────────────┐
│  Trend Intelligence Sidecar — /client/trends/.../server/│
│  Python pipeline — runs on demand or nightly cron       │
│  Writes results to Vercel Postgres via Server Action    │
└────────────────────────────────────────────────────────┘
```

### LLM Architecture

All LLM calls use **Gemini** via `/client/src/lib/gemini.ts`.
Pattern: rate-limited, retried, JSON-aware. Adapted from `trends_analyser/client/src/lib/gemini.ts`.

```
Server Action  →  getGeminiResponse(prompt, isJson, model?)
                     ↓ @google/genai GoogleGenAI
                     ↓ model: gemini-2.5-flash-lite (default)
                     → string (JSON or plain text)
```

**Note:** The `model` parameter is respected. Default is `gemini-2.5-flash-lite`. Do not hardcode a different model in the call body — use the parameter.

`getGeminiResponse()` is called only from **Server Actions** — never from client components or lib files.
GEMINI_API_KEY is set in `.env.local`.

### Module Map

| Module | Location | Responsibility | Status |
|--------|----------|----------------|--------|
| **Axiom Scheduler** | `/client/src/lib/schedule.ts` | Deterministic 7-stage pipeline | ✅ Built |
| **Energy Model** | `/client/src/lib/energyModel.ts` | Axiom budget math, section weights | ✅ Built |
| **RAG Engine** | `/client/src/lib/rag-engine.ts` | PDF/image → topics → Task[] | ✅ Built |
| **Feedback System** | `/client/src/lib/feedback.ts` | State machine, weight learning | ✅ Built |
| **Report System** | `/client/src/app/actions/report.ts` | DailyObservation, ReportBaseline | ✅ Built |
| **LLM Client** | `/client/src/lib/ai/llmClient.ts` | Provider wrapper (Groq/Gemini/Ollama) | ❌ Phase 1 |
| **Cheatsheet Agent** | `/client/src/lib/cheatsheet-agent.ts` | Generates cheatsheets from task/topic | ⚠️ Partial |
| **Story Agent** | `/client/src/lib/story-agent.ts` | Narrative chapter generation | ⚠️ Partial |
| **Course Agent** | `/client/src/lib/course-agent.ts` | Course plan generation | ⚠️ Partial |
| **Content API Route** | `/client/src/app/api/content/route.ts` | Streams LLM response to client | ❌ Phase 1 |
| **Assessment Agent** | `/client/src/lib/assessmentAgent.ts` | Mastery score (0–1) from session | ❌ Phase 2 |
| **Roadmap Agent** | `/client/src/lib/roadmap-agent.ts` | DAG of prerequisite topics | ⚠️ Stub exists, not integrated |
| **Trend Engine** | `/client/src/lib/trend-engine/` | News/Reddit/HN signal aggregation + scoring | ✅ Built |
| **Trends Dashboard** | `/client/src/app/dashboard/trends/` | Full trend intelligence page | ✅ Built |
| **Trends Summary** | `/client/src/components/trends/TrendsSummary.tsx` | Compact 3-column embed in main dashboard | ✅ Built |
| **Trend Intelligence ROI** | `/client/trends/.../server/learning_roi.py` | Skill ROI vs hashtag virality | ❌ Phase 5 |
| **Avatar + Voice** | TBD | TTS over `LearningSession.content` | ❌ Phase 3 |

---

## 3. Data Flow

### Flow 1: Syllabus → Schedule (exists today)

```
User uploads PDF
  → rag-engine.ts: extractTextFromFile()
  → rag-engine.ts: extractTopics()
  → rag-engine.ts: buildTasksFromContext() → Task[]
  → tasks.ts Server Action: saveBulkTasks()
  → tasks.ts: runSchedulerAction()
      → getSectionWeights() from DB
      → getUserProfile() from DB
      → schedule.ts: runScheduler(tasks, startDate, sectionWeights, userProfile)
      → extractScheduleChunks(output)
      → saveChunks(chunks) to task_chunks table
  → DaySchedule[] returned to client
```

### Flow 2: Session Delivery (Phase 1 target)

```
User opens scheduled task in dashboard
  → Client passes: { taskId, mode, axiomBudget }
  → Server Action: validate axiom budget (computeAxiomCost from energyModel.ts)
      → if axiomCost > axiomBudget: abort, return error
  → Client fetch: POST /api/content/generate (Next.js API route)
      → /src/lib/ai/llmClient.ts: stream(prompt, systemPrompt[mode])
          → Groq/Gemini streams tokens
      → Stream SSE back to client
  → Client renders streaming LearningSession
  → Server Action: saveSession(sessionId, taskId, mode, axiomCost)
      → INSERT INTO learning_sessions
```

### Flow 3: Assessment → Mastery → DAG Unlock (Phase 2)

```
Session ends
  → Server Action: scoreSession(AssessmentInput)
      → POST /api/assessment/score (Next.js API route)
          → llmClient: assess(sessionContent, learnerResponses)
          → Returns AssessmentResult { masteryScore, weakAreas, recommendedAction }
      → saveMastery(taskId, AssessmentResult)
          → INSERT INTO task_mastery
  → roadmapAgent.ts: checkUnlocks(subjectId, masteryMap)
      → if masteryScore >= MASTERY_UNLOCK_THRESHOLD (0.70):
          → successor TopicNodes marked unlocked
  → Next runSchedulerAction() call auto-completes mastered tasks
```

### Flow 4: Trend Signal → Schedule Recalibration (Phase 5)

```
Nightly cron (or on-demand trigger)
  → LearningROIPipeline.run(topics: string[])
      → Reuse existing extractors (reddit, youtube, google trends)
      → remap analytics to TopicROISignal
  → Server Action: upsertTopicROI(LearningROIReport)
      → UPSERT INTO topic_roi
  → Next runSchedulerAction():
      → getTopicROI(taskSubjects) before scoring
      → Pass roiBoost to enrichTask() → computeTaskScore()
      → High-ROI topics rise; declining topics fall
```

---

## 4. Module Interfaces (Critical)

### 4.1 LLM Client (Phase 1 — build first)

```typescript
// /client/src/lib/ai/llmClient.ts (new)
// Model the pattern from: trends/trends_analyser/client/src/lib/ai.ts

export type LLMProvider = "groq" | "gemini" | "ollama";

export interface LLMRequest {
  prompt: string;
  systemPrompt: string;
  temperature?: number;       // default 0.7
  maxTokens?: number;         // default 2048
  provider?: LLMProvider;     // default "groq"
}

export interface LLMResponse {
  content: string;
  usage?: { inputTokens: number; outputTokens: number };
}

// For streaming (Content Engine):
export async function streamLLM(req: LLMRequest): Promise<ReadableStream>

// For non-streaming (Assessment):
export async function callLLM(req: LLMRequest): Promise<LLMResponse>
```

**Provider config** via env vars (already pattern-established in trends):
- `GROQ_API_KEY` — Groq (default, already used in `trends/`)
- `GEMINI_API_KEY` — Gemini fallback
- `OLLAMA_HOST` — optional local override

### 4.2 Content Engine (Phase 1)

```typescript
// /client/src/lib/contentEngine.ts (new)

export type LearningMode = "storytelling" | "short_bits" | "one_shot";

export interface ContentRequest {
  taskId: string;
  taskName: string;
  subject: string;
  difficulty: number;             // 1–10
  axiomBudget: number;            // section's remaining axioms
  mode: LearningMode;
  priorMastery?: number;          // 0.0–1.0 from task_mastery if exists
  contextChunks?: string[];       // from rag-engine.ts chunkText()
}

export interface LearningSession {
  taskId: string;
  mode: LearningMode;
  content: string;                // markdown
  estimatedDuration: number;      // minutes
  axiomCost: number;              // from energyModel.computeAxiomCost()
  sessionId: string;              // uuid
  generatedAt: string;            // ISO timestamp
}

// Called from a Server Action; actual LLM call goes via /api/content/generate
export function buildContentPrompt(req: ContentRequest): { prompt: string; systemPrompt: string }
export function computeSessionAxiomCost(req: ContentRequest): number
```

**Content API route** (`/client/src/app/api/content/route.ts`):
- Receives `ContentRequest` as JSON body
- Builds prompt via `buildContentPrompt()`
- Calls `streamLLM()` and pipes to SSE response

**System prompt templates** (store in `/client/src/lib/ai/prompts/`):
- `storytelling.ts` — narrative arc, analogies, real-world hook first
- `short_bits.ts` — bullet-point chunks, one concept per block, Feynman-style
- `one_shot.ts` — dense single-pass explanation, exam-ready summary format

### 4.3 Assessment Agent (Phase 2)

```typescript
// /client/src/lib/assessmentAgent.ts (new)

export const MASTERY_UNLOCK_THRESHOLD = 0.70;

export interface AssessmentInput {
  taskId: string;
  sessionId: string;
  mode: LearningMode;
  sessionContent: string;
  learnerResponses?: string[];    // optional Q&A during session
}

export interface AssessmentResult {
  taskId: string;
  sessionId: string;
  masteryScore: number;           // 0.0–1.0
  masteryLevel: "novice" | "developing" | "proficient" | "expert";
  weakAreas: string[];
  recommendedAction: "repeat" | "proceed" | "review_prerequisites";
  assessedAt: string;
}

// Mastery level mapping:
// novice:      < 0.40
// developing:  0.40 – 0.69
// proficient:  0.70 – 0.89  ← MASTERY_UNLOCK_THRESHOLD
// expert:      >= 0.90

export function buildAssessmentPrompt(input: AssessmentInput): { prompt: string; systemPrompt: string }
export function parseAssessmentResponse(raw: string): AssessmentResult
```

**Assessment API route** (`/client/src/app/api/assessment/route.ts`):
- Receives `AssessmentInput`
- Calls `callLLM()` (non-streaming — need structured JSON back)
- Returns `AssessmentResult`

### 4.4 Roadmap Agent (Phase 4)

```typescript
// /client/src/lib/roadmapAgent.ts (new)

export interface TopicNode {
  id: string;                     // slug from topic name
  taskId?: string;                // linked Task.id if task exists
  label: string;
  prerequisites: string[];        // TopicNode.id[]
  masteryScore: number;           // 0 if no session recorded
  unlocked: boolean;              // all prerequisites >= MASTERY_UNLOCK_THRESHOLD
  depth: number;                  // DAG depth (root = 0)
}

export interface RoadmapGraph {
  subjectId: string;
  nodes: TopicNode[];
  edges: Array<{ from: string; to: string }>;
  currentFocus: string;           // TopicNode.id of the active task
  completionPct: number;
}

// DAG built deterministically from Task[].order within same Task.subject
// No LLM required at Phase 4
export function buildRoadmapGraph(tasks: Task[], masteryMap: Record<string, number>): RoadmapGraph
export function checkUnlocks(graph: RoadmapGraph): RoadmapGraph
```

### 4.5 Trend Intelligence (Phase 5)

```python
# /client/trends/trends_analyser/server/learning_roi.py (new)
# Subclass/repurpose of ViralPostsPipeline in pipeline.py

@dataclass
class TopicROISignal:
    topic: str
    current_relevance_score: float    # 0.0–1.0
    roi_slope: float                  # positive = growing
    declining_in_months: int
    recommended_priority_boost: float # additive to computeTaskScore
    source_signals: list[str]         # ["google_trends", "reddit", "stackoverflow"]
    computed_at: str

@dataclass
class LearningROIReport:
    signals: list[TopicROISignal]
    high_roi_topics: list[str]        # slope > 0 AND relevance > 0.6
    declining_topics: list[str]       # declining_in_months < 12
    pipeline_run_at: str

class LearningROIPipeline:
    """Reuses reddit/youtube/google_trends extractors from existing pipeline.
    get_hashtag_analytics() → remap count/avg_score to relevance_score.
    Groq prediction reuses existing decline probability call."""
    def run(self, topics: list[str]) -> LearningROIReport: ...
```

**Scheduler integration** — extend `scoring.ts`:
```typescript
// CURRENT:
function computeTaskScore(priorityNum, difficulty, urgency, eTask): number
// PHASE 5:
function computeTaskScore(priorityNum, difficulty, urgency, eTask, roiBoost = 0): number
// Score = (2 × priorityNum + difficulty + 3 × urgency + roiBoost) / E_task
```

---

## 5. Integration Plan

### Current Pain Points

| Problem | Location | Fix |
|---------|----------|-----|
| No LLM access from Next.js | — | Build `/src/lib/ai/llmClient.ts`; pattern from `trends/.../src/lib/ai.ts` |
| Trend analyzer is social-media-focused | `/client/trends/.../generators/` | Repurpose extractors as topic popularity signals; do not delete existing generators |
| Scheduler scores tasks without ROI signal | `scoring.ts` `computeTaskScore()` | Add `roiBoost = 0` param (non-breaking default) |
| No mastery tracking | DB schema | Add `task_mastery` table to `createTasksTables()` |
| No session memory | DB schema | Add `learning_sessions` table |
| No DAG construction | — | `roadmapAgent.ts` derives DAG from `Task.order` + `Task.subject` — no new DB table needed |

### Integration Sequence

**Phase 1 (do these in order):**
1. Create `/client/src/lib/ai/llmClient.ts` — provider wrapper with `streamLLM()` and `callLLM()`
2. Create `/client/src/lib/ai/prompts/` — three system prompt files
3. Create `/client/src/app/api/content/route.ts` — streaming endpoint
4. Create `/client/src/lib/contentEngine.ts` — `buildContentPrompt()`, `computeSessionAxiomCost()`
5. Add `learning_sessions` table to `createTasksTables()` in `tasks.ts`
6. Wire a Server Action: validate budget → stream → save session
7. Add session view page under `/client/src/app/dashboard/`

**Phase 2 (sequential):**
8. Add `task_mastery` table to `createTasksTables()`
9. Add `saveMastery()` and `getMasteryMap()` Server Actions to `tasks.ts`
10. Create `/client/src/app/api/assessment/route.ts`
11. Create `/client/src/lib/assessmentAgent.ts`
12. Modify `runSchedulerAction()`: fetch mastery map, pass to enrichment before scoring

**Phase 4 (sequential):**
13. Verify `buildTasksFromContext()` in `rag-engine.ts` always sets `order` field
14. Create `/client/src/lib/roadmapAgent.ts`
15. Create `/client/src/app/dashboard/roadmap/page.tsx`

**Phase 5 (sequential):**
16. Create `learning_roi.py` as subclass of `ViralPostsPipeline`
17. Add `topic_roi` table to DB schema
18. Add `upsertTopicROI()` and `getTopicROI()` Server Actions
19. Extend `computeTaskScore()` with `roiBoost` param
20. Extend `runSchedulerAction()` to fetch ROI signals before scoring

---

## 6. Development Phases

### Phase 1 — Content Engine (standalone)
**Build**: `llmClient.ts`, prompt templates, `/api/content/route.ts`, `contentEngine.ts`, session DB table, session view UI
**Accept**: Given any `Task`, `generateSession()` returns a `LearningSession` within axiom budget, correct mode, streamed to UI.

### Phase 2 — Assessment + Scheduler Integration
**Build**: `assessmentAgent.ts`, `/api/assessment/route.ts`, `task_mastery` DB table + Server Actions
**Touch**: `scoring.ts` `enrichTask()`, `tasks.ts` `runSchedulerAction()`
**Accept**: Task with mastery >= 0.70 is auto-completed next scheduler run. Successor promoted.

### Phase 3 — Avatar + Voice *(architectural stub only)*
`LearningSession.content` is plain markdown → TTS input.
Avatar state machine maps to `EnergyLevel` type (`-2` to `+2`). No `types.ts` changes needed.

### Phase 4 — Roadmap Agent (DAG)
**Build**: `roadmapAgent.ts`, `/dashboard/roadmap/page.tsx`
**Touch**: `rag-engine.ts` `buildTasksFromContext()` — ensure `order` always set
**Accept**: Subject with 3+ tasks renders DAG with correct lock/unlock states.

### Phase 5 — Trend Intelligence + Memory
**Build**: `learning_roi.py`, `topic_roi` DB table + Server Actions
**Touch**: `scoring.ts` `computeTaskScore()`, `tasks.ts` `runSchedulerAction()`
**Accept**: Declining topic (slope < 0, < 12 months) is de-prioritized within one scheduler recalculation.

### Phase 6 — Matrix Learning + Optimization
**Build**: Mastery-weighted efficiency signal into `feedback.ts`. Adaptive chunk sizing from historical `SectionPerformanceRecord.efficiencyRatio`.

---

## 7. Data Models

### Existing Vercel Postgres Tables

```sql
tasks (id VARCHAR PK, user_id, name, type, difficulty INT, duration INT,
       priority, state, subject, deadline DATE, cl FLOAT, cl_breakdown JSONB,
       scheduled_slot JSONB, order INT, created_at TIMESTAMPTZ)

schedules (id SERIAL PK, user_id, schedule_date DATE,
           scheduled_tasks JSONB, energy_used FLOAT, energy_remaining FLOAT)

task_chunks (id SERIAL PK, parent_task_id VARCHAR REFERENCES tasks(id),
             user_id, chunk_index INT, total_chunks INT, duration INT,
             scheduled_day DATE, section VARCHAR, axiom_cost FLOAT, state VARCHAR)

section_weights (user_id VARCHAR PK, morning FLOAT, afternoon FLOAT, evening FLOAT, updated_at)

task_events (id SERIAL PK, task_id REFERENCES tasks(id), user_id,
             from_state VARCHAR, to_state VARCHAR, event_at TIMESTAMPTZ)

section_performance (id SERIAL PK, user_id, section_name VARCHAR,
                     scheduled_axioms FLOAT, actual_axioms FLOAT,
                     efficiency_ratio FLOAT, recorded_at TIMESTAMPTZ)

report_baselines (user_id VARCHAR PK, version INT, wake_time INT, sleep_time INT,
                  peak_focus_windows JSONB, recovery_activities JSONB, updated_at)

daily_observations (user_id VARCHAR, metric_date DATE, actual_wake_min INT,
                    actual_sleep_min INT, context_switches_per_day INT,
                    recovery_adherence_pct FLOAT, session_adherence_pct FLOAT,
                    UNIQUE(user_id, metric_date))
```

### New Tables (add in `createTasksTables()`)

```sql
-- Phase 1
learning_sessions (
  session_id TEXT PK,
  task_id VARCHAR REFERENCES tasks(id),
  user_id VARCHAR,
  mode TEXT,             -- storytelling|short_bits|one_shot
  axiom_cost FLOAT,
  duration_min INT,
  created_at TIMESTAMPTZ
)

-- Phase 2
task_mastery (
  id SERIAL PK,
  task_id VARCHAR REFERENCES tasks(id),
  session_id TEXT,
  mastery_score FLOAT,   -- 0.0–1.0
  mastery_level VARCHAR, -- novice|developing|proficient|expert
  weak_areas JSONB,
  recommended_action VARCHAR,
  assessed_at TIMESTAMPTZ
)

-- Phase 5
topic_roi (
  id SERIAL PK,
  topic TEXT,
  subject TEXT,
  roi_score FLOAT,
  roi_slope FLOAT,
  declining_in_months INT,
  priority_boost FLOAT,
  computed_at TIMESTAMPTZ,
  UNIQUE(topic)
)
```

---

## 8. Design Principles

1. **Determinism First** — `schedule.ts`, `energyModel.ts`, `scoring.ts`, `chunking.ts`, `constraints.ts` are pure functions. No external API calls. No randomness. No DB reads. AI is always downstream of the scheduler.

2. **Axiom Budget is a Hard Constraint** — Compute `axiomCost` via `computeAxiomCost(difficulty, priorityNum)` **before** any LLM call. If `axiomCost > axiomBudget`, abort immediately.

3. **Single DB Write Path** — All Vercel Postgres writes go through Server Actions in `/client/src/app/actions/`. No client component writes directly. No API route writes unless it is a Server Action wrapper.

4. **LLM Calls via API Routes Only** — LLM calls happen in `/client/src/app/api/` routes using `llmClient.ts`. Never in Server Actions, never in `lib/` files, never in client components.

5. **State Machine Integrity** — Task state transitions must go through `canTransition()` and `nextTaskState()` in `feedback.ts`. Direct DB state updates without state machine validation are forbidden.

6. **Shannon Entropy Floor** — Schedules with `diversityEntropy < 0.5` must surface a UI warning. The scheduler already computes it; make it visible.

7. **Mastery Gates Progression** — `masteryScore >= MASTERY_UNLOCK_THRESHOLD (0.70)` is the only key that unlocks a DAG successor. No bypass.

---

## 9. Coding Guidelines

### TypeScript (`/client/`)

- **Formatter**: Biome 2.2.0. `npm run lint` before committing. No ESLint.
- **`/src/lib/` files**: Pure functions only. JSDoc header with formulas. No default exports. No DB calls. No LLM calls. No side effects.
- **Server Actions** (`/src/app/actions/`): `"use server"` first line. Call `createTasksTables()` before any DB op (idempotent bootstrap). First line of logic: `getUserId()` — return `{ error: "Unauthorized" }` if null.
- **API Routes** (`/src/app/api/`): This is the **only** place `llmClient.ts` is called. Return `ReadableStream` for streaming, JSON for non-streaming.
- **DB queries**: `sql` tagged template from `@vercel/postgres`. No string interpolation.
- **New types**: Add to `types.ts` unless strictly local to one module.

### Python (`/client/trends/.../server/`)

- `from __future__ import annotations` + full type hints in all new files.
- Config via `pydantic_settings.BaseSettings` (as in existing `config.py`).
- New pipeline classes subclass existing ones rather than rewriting from scratch.
- File naming: `snake_case.py`.

---

## 10. Future Extensions

**Vector Memory** — Add semantic search over session content. `learning_sessions.session_id` is the join key. Embedding via `@xenova/transformers` (already in `package.json`) in a Node.js worker.

**Passive Energy Detection** — Replace manual `EnergyLevel` input with typing-rhythm/webcam heuristics. `EnergyLevel` type (`-2` to `+2`) already exists — detection just writes to it.

**Adaptive Chunk Sizing** — `computeChunkSize()` reads historical `SectionPerformanceRecord.efficiencyRatio`. Users who over-run morning get smaller morning chunks. Requires `userHistory` param on `shouldChunk()` and `fragmentTask()`.

**Collaborative Roadmaps** — `Workspace` type already has `subjects: string[]` and `type: "course" | "project"`. `topic_roi` is topic-level (not user-level) — extends naturally to shared subjects.

**Better Mastery Modeling** — Bayesian Knowledge Tracing (BKT) layered on top of `task_mastery` table. No schema changes required.

---

## Appendix: Key Formula Reference

```
Axiom Cost:         E_task = 0.6 × difficulty² + 0.8 × priority_num
Recreational Gain:  E_gain = 0.25 × duration (minutes)
Task Score:         Score = (2 × priority_num + difficulty + 3 × urgency [+ roiBoost]) / E_task
Urgency:            U = priority_num / (daysRemaining + 1)
Efficiency Ratio:   R = actualAxioms / scheduledAxioms
Weight Update:      new_weight = old_weight × (1 + 0.2 × (R − 1))
Chunk Size:         min(90, max(30, duration / ceil(duration / 60))) minutes
Diversity Entropy:  H = −Σ p_i × log₂(p_i)  [must be > 0.5]

BASE_AXIOMS:        50 (daily budget — never change without full scheduler audit)
Section Defaults:   morning 0.40 / afternoon 0.35 / evening 0.25
Mastery Threshold:  0.70 (MASTERY_UNLOCK_THRESHOLD — gates DAG progression)
Priority nums:      high → 9, normal → 5, low → 2
```
