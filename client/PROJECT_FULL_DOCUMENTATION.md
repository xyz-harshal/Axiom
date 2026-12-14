# Axiom Client — Complete Project Documentation (`client/`)

This document explains the full active application that lives inside `client/` in this repository.

---

## 1. What this project is

`client/` is a **Next.js 16 App Router application** for **Axiom**, a cognitively-aware learning and task scheduling system.

At a high level, it combines:

1. **Deterministic scheduling math** (axiom/energy budget, section allocation, task scoring, constraint checks).
2. **Learning content generation** (course slides, story chapters, cheat sheets, short bits, flashcards).
3. **Roadmap generation** (DAG-like learning plans and node progression).
4. **Trend intelligence** (news + Reddit + Hacker News signals with LLM insight overlays).
5. **User onboarding and profile-driven personalization**.
6. **State + UI dashboards** for day/week planning, matrix views, reports, trends, and learning flows.

---

## 2. Core stack and runtime

## Framework and language
- **Next.js** `16.2.2`
- **React** `19.2.4`
- **TypeScript** (`strict: true`)
- App Router + Server Actions

## Styling and UI
- Global CSS (`src/app/globals.css`)
- Tailwind CSS v4 (configured via PostCSS plugin)
- Biome for linting/formatting
- shadcn/ui base config present (`components.json`)

## Data and auth
- **@vercel/postgres** for DB access
- JWT cookie auth (`token`) using `jsonwebtoken`
- Password hashing with `bcrypt`

## AI / generation
- Gemini client via `@google/genai` through `src/lib/gemini.ts`
- Additional libs: `@xenova/transformers`, `onnxruntime-web`, VAD packages, OCR (`tesseract.js`), PDF parsing (`pdfjs-dist`)

---

## 3. Application architecture (inside `client/src`)

## `src/app/`
- Route layer (pages/layouts) + all server actions.
- Dashboard routes are protected through `src/proxy.ts` (JWT check, redirects to `/login`).

## `src/app/actions/`
Server-side DB + orchestration entry points:

- `auth.ts`: user registration, login/logout, profile CRUD, users table bootstrap.
- `tasks.ts`: task CRUD, scoring integration, scheduler run/persist, sources storage, chunk persistence, section weights/performance APIs.
- `report.ts`: baseline + daily observation modeling and persistence.
- `roadmap.ts`: roadmap generation/persistence/listing and completion progression.
- `trends.ts`: trend caching, trend fetch + LLM enrichment, topic search/insights/subtopics/interests.
- `courses.ts`: persist generated course JSON by task.
- `voice.ts`: transcript-to-action parser using Gemini.

## `src/lib/`
Domain logic and generation agents:

- `types.ts`: canonical types (tasks, schedules, roadmap, reports, energy, etc.).
- `energyModel.ts`: axiom formulas (`BASE_AXIOMS=50`, section weights, cost/gain, weight updates).
- `scoring.ts`: urgency and task score formulas + subtask scoring.
- `constraints.ts`: load checks, entropy, anti-starvation reorder.
- `schedule.ts`: deterministic scheduler pipeline and output shaping.
- `feedback.ts`: section-efficiency updates + state transition rules.
- `engine.ts`: slot-time helpers, CL calculator, legacy scheduling helpers, burnout analytics.
- `rag-engine.ts`: topic extraction + PDF/image/text parsing + task construction.
- `rag-utils.ts` + `rag-config.ts`: remote RAG backend integration.
- `roadmap-agent.ts`: LLM-based roadmap DAG generation + state recomputation.
- Generators:
  - `course-agent.ts`
  - `story-agent.ts`
  - `cheatsheet-agent.ts`
  - `short-bit-agent.ts`
  - `flashcard-agent.ts`
- Trend subsystem:
  - `trend-engine/fetchNews.ts`
  - `trend-engine/fetchReddit.ts`
  - `trend-engine/fetchHackerNews.ts`
  - `trend-engine/processTrends.ts`
  - `trend-engine/scoring.ts`
  - `trend-engine/topicMapper.ts`
  - `trend-engine/types.ts`
- `store.tsx`: global React context/reducer state container.

## `src/components/`
Client UI widgets for:
- dashboard shell, timeline/matrix/scheduling UI, reports, roadmap visualization, trends, onboarding, voice layer, and task operations.

---

## 4. Route map (major pages)

## Core routes
- `/` → landing page (`LandingPage`)
- `/login`
- `/onboarding`
- `/dashboard` (server prefetches trends, then renders main dashboard client)
- `/tasks`, `/report`, `/testgemini`, `/demo`

## Dashboard sections
- `/dashboard/tasks`
- `/dashboard/report`
- `/dashboard/feedback`
- `/dashboard/roadmap`
- `/dashboard/trends`
- `/dashboard/trends/explore?topic=...`
- `/dashboard/tutorial`
- `/dashboard/profile`
- `/dashboard/matrix-demo`

## Task-specific generation routes
- `/dashboard/course/[taskId]`
- `/dashboard/story/[taskId]`
- `/dashboard/cheatsheet/[taskId]`
- `/dashboard/short-bit/[taskId]`
- `/dashboard/flashcard/[taskId]`

## Demo routes
- `/flashcard/demo`
- `/short-bit/demo`

---

## 5. Data model and persistence (tables used/created)

The client app creates/manages multiple tables via actions. Key tables:

- `users`
- `tasks`
- `section_weights`
- `section_performance`
- `schedules`
- `task_events` (read by report flow)
- `sources`
- `task_chunks` (compatibility path)
- `report_baselines`
- `daily_observations`
- `roadmaps`
- `trend_cache`
- `user_interests`
- `courses`

### Notes
- Task scheduling persistence is JSONB-driven (`schedules.days`, `schedules.unscheduled`).
- Most actions resolve user identity from signed JWT cookie (`token`).

---

## 6. Deterministic scheduler model (project’s core logic)

The scheduler in `src/lib/schedule.ts` is deterministic and uses:

1. Pre-scored tasks (`score`, `urgency`, `etask`, `days_remaining`).
2. User profile constraints (wake/sleep windows, commitments, exclusions, focus/low-energy windows).
3. Section budgets via weights (morning/afternoon/evening from base axioms).
4. Anti-starvation ordering.
5. Axiom budget checks + fallback placement paths.
6. Diversity/load metrics for day summaries.

It outputs `DaySchedule[]`, unscheduled IDs, and reasoning logs.

---

## 7. AI and generation pipeline

All generation currently routes through Gemini helper `getGeminiResponse()`:

- Built-in lightweight rate-limiting and retries.
- JSON-cleaning/parsing helper logic for structured outputs.
- Used by roadmap, story, cheat sheet, short-bit, flashcard, trend-insight, and voice-parser flows.

### Generated content modules
- **Course generator**: skeleton + per-slide generation with optional RAG context.
- **Story generator**: one-shot markdown chapter.
- **Cheat sheet**: structured JSON -> markdown/PDF-friendly output.
- **Short bits**: image keyword + 2-paragraph micro-content blocks.
- **Flashcards**: study decks with normalization/fallbacks.

---

## 8. Trend intelligence subsystem

Trend pipeline:

1. Pulls raw signals from **NewsAPI**, **Reddit**, **Hacker News**.
2. Maps titles to topics.
3. Scores topics via weighted formula (frequency + engagement + recency).
4. Computes direction/momentum/time-series.
5. Server action enriches top trends with Gemini-generated insight/outlook.
6. Results cached in `trend_cache` with ~2-hour TTL.

Also supports:
- Topic search and recommendation scoring.
- Topic overview generation with personalized study-hour assumption.
- Subtopic graph generation (closed prerequisite list).
- User domain/profile interest storage.

---

## 9. RAG and extraction subsystem

There are two related paths:

1. **Local parsing path** (`rag-engine.ts`):
   - Extract text from PDF/image/text.
   - Heuristic topic extraction.
   - Build scored task candidates from extracted context.

2. **External RAG backend path** (`rag-utils.ts` + `rag-config.ts`):
   - Fetch relevant chunks from backend cluster APIs.
   - Upload textbooks and list clusters.
   - Inject context into generation prompts.

---

## 10. State management model (`store.tsx`)

Global app state includes:
- tasks
- user profile and section weights
- scheduled day outputs
- reasoning chain/conflict
- burnout and phase state
- roadmap state
- voice state
- theme and UI mode

Reducer supports scheduling updates, manual edits, transitions, roadmap events, and reporting-related updates.

---

## 11. Security and access model

- Protected dashboard routes via `src/proxy.ts` JWT verification.
- Server actions re-validate auth by reading cookie + `JWT_SECRET`.
- Login sets httpOnly cookie with 1-hour token lifetime.

---

## 12. Environment variables referenced

- `JWT_SECRET`
- `GEMINI_API_KEY`
- `NEXT_PUBLIC_GEMINI_API_KEY`
- `NEWS_API_KEY`
- `REDDIT_CLIENT_ID`
- `REDDIT_SECRET`
- `RAG_BACKEND_URL`
- `NODE_ENV` (for secure cookie option)

---

## 13. Build/dev commands (from `package.json`)

- `npm run dev`
- `npm run dev:fresh`
- `npm run build`
- `npm run start`
- `npm run lint` (Biome check)
- `npm run format` (Biome format write)

---

## 14. Non-source artifacts in `client/`

- `The Axiom — Cognitive Task Scheduler.pdf`: project concept document.
- `build.log`, `context.txt`, `landing.html`, `rag.html`: prototype/reference assets.
- `demoData.json` + `scripts/seed_demo_user.mjs`: local demo seed data flow.
- `public/`: worker/wasm/onnx/static assets for OCR, embedding, VAD, and UI assets.

---

## 15. Full file inventory (`client/`)

```text
client/AGENTS.md
client/biome.json
client/build.log
client/CLAUDE.md
client/components.json
client/context.txt
client/demoData.json
client/.env.local
client/.gitignore
client/landing.html
client/next.config.ts
client/next-env.d.ts
client/package.json
client/package-lock.json
client/postcss.config.mjs
client/public/embedding-worker.js
client/public/file.svg
client/public/globe.svg
client/public/next.svg
client/public/ort-wasm-simd-threaded.asyncify.wasm
client/public/ort-wasm-simd-threaded.jsep.wasm
client/public/ort-wasm-simd-threaded.jspi.wasm
client/public/ort-wasm-simd-threaded.wasm
client/public/pdf.worker.min.mjs
client/public/silero_vad_legacy.onnx
client/public/silero_vad.onnx
client/public/vad.worklet.bundle.js
client/public/vercel.svg
client/public/window.svg
client/rag.html
client/README.md
client/scripts/seed_demo_user.mjs
client/src/app/actions/auth.ts
client/src/app/actions/courses.ts
client/src/app/actions/report.ts
client/src/app/actions/roadmap.ts
client/src/app/actions/tasks.ts
client/src/app/actions/trends.ts
client/src/app/actions/voice.ts
client/src/app/dashboard/cheatsheet/actions.ts
client/src/app/dashboard/cheatsheet/page.tsx
client/src/app/dashboard/cheatsheet/[taskId]/actions.ts
client/src/app/dashboard/cheatsheet/[taskId]/page.tsx
client/src/app/dashboard/course/[taskId]/page.tsx
client/src/app/dashboard/feedback/page.tsx
client/src/app/dashboard/flashcard/[taskId]/actions.ts
client/src/app/dashboard/flashcard/[taskId]/page.tsx
client/src/app/dashboard/matrix-demo/page.tsx
client/src/app/dashboard/page.tsx
client/src/app/dashboard/profile/page.tsx
client/src/app/dashboard/report/page.tsx
client/src/app/dashboard/roadmap/page.tsx
client/src/app/dashboard/short-bit/[taskId]/actions.ts
client/src/app/dashboard/short-bit/[taskId]/page.tsx
client/src/app/dashboard/story/actions.ts
client/src/app/dashboard/story/page.tsx
client/src/app/dashboard/story/[taskId]/actions.ts
client/src/app/dashboard/story/[taskId]/page.tsx
client/src/app/dashboard/tasks/page.tsx
client/src/app/dashboard/trends/explore/page.tsx
client/src/app/dashboard/trends/page.tsx
client/src/app/dashboard/tutorial/page.tsx
client/src/app/demo/actions.ts
client/src/app/demo/page.tsx
client/src/app/favicon.ico
client/src/app/flashcard/demo/actions.ts
client/src/app/flashcard/demo/page.tsx
client/src/app/flashcard/dummydata.js
client/src/app/flashcard/page.jsx
client/src/app/globals.css
client/src/app/layout.tsx
client/src/app/login/page.tsx
client/src/app/onboarding/layout.tsx
client/src/app/onboarding/page.tsx
client/src/app/page.tsx
client/src/app/report/page.tsx
client/src/app/short-bit/demo/actions.ts
client/src/app/short-bit/demo/page.tsx
client/src/app/short-bit/dummydata.js
client/src/app/short-bit/page.jsx
client/src/app/tasks/page.tsx
client/src/app/testgemini/actions.ts
client/src/app/testgemini/page.tsx
client/src/components/AddTaskModal.tsx
client/src/components/BandwidthCurve.tsx
client/src/components/Bot.tsx
client/src/components/ConflictPanel.tsx
client/src/components/DailyReportView.tsx
client/src/components/Dashboard.tsx
client/src/components/FeedbackUpdatesView.tsx
client/src/components/FlashcardStack.jsx
client/src/components/Header.tsx
client/src/components/LandingPage.tsx
client/src/components/MatrixView.tsx
client/src/components/model.tsx
client/src/components/OnboardingFlow.tsx
client/src/components/ProfileClient.tsx
client/src/components/QuestionRenderer.tsx
client/src/components/ReasoningChain.tsx
client/src/components/ReportView.tsx
client/src/components/RoadmapDAGView.tsx
client/src/components/RoadmapGoalModal.tsx
client/src/components/ScheduleTimeline.tsx
client/src/components/ShortBitStack.jsx
client/src/components/SlideViewer.tsx
client/src/components/TaskBlock.tsx
client/src/components/TaskSidebar.tsx
client/src/components/TasksView.tsx
client/src/components/trends/ExploreClient.tsx
client/src/components/trends/InsightPanel.tsx
client/src/components/trends/InterestsPicker.tsx
client/src/components/trends/SubtopicGraph.tsx
client/src/components/trends/TopicSearch.tsx
client/src/components/trends/TrendCard.tsx
client/src/components/trends/TrendGraph.tsx
client/src/components/trends/TrendsDashboard.tsx
client/src/components/trends/TrendsSummary.tsx
client/src/components/ui/button.tsx
client/src/components/ui/card.tsx
client/src/components/VoiceLayer.tsx
client/src/components/WeeklyMatrix.tsx
client/src/components/WeeklyView.tsx
client/src/lib/cheatsheet-agent.ts
client/src/lib/chunking.ts
client/src/lib/constraints.ts
client/src/lib/course-agent.ts
client/src/lib/course-type.ts
client/src/lib/energyModel.ts
client/src/lib/engine.ts
client/src/lib/feedback.ts
client/src/lib/flashcard-agent.ts
client/src/lib/gemini.ts
client/src/lib/matrix-util.ts
client/src/lib/rag-config.ts
client/src/lib/rag-engine.ts
client/src/lib/rag-utils.ts
client/src/lib/roadmap-agent.ts
client/src/lib/schedule.ts
client/src/lib/scoring.ts
client/src/lib/short-bit-agent.ts
client/src/lib/short-bit-image.ts
client/src/lib/slide-prompts.ts
client/src/lib/slide-types/code.ts
client/src/lib/slide-types/common.ts
client/src/lib/slide-types/conclusion.ts
client/src/lib/slide-types/content-and-code.ts
client/src/lib/slide-types/content-and-image.ts
client/src/lib/slide-types/content.ts
client/src/lib/slide-types/image.ts
client/src/lib/slide-types/index.ts
client/src/lib/slide-types/list.ts
client/src/lib/slide-types/mermaid.ts
client/src/lib/slide-types/quote.ts
client/src/lib/slide-types/section.ts
client/src/lib/slide-types/table.ts
client/src/lib/slide-types/title.ts
client/src/lib/store.tsx
client/src/lib/story-agent.ts
client/src/lib/templates.ts
client/src/lib/transformers-pipeline.ts
client/src/lib/trend-engine/fetchHackerNews.ts
client/src/lib/trend-engine/fetchNews.ts
client/src/lib/trend-engine/fetchReddit.ts
client/src/lib/trend-engine/processTrends.ts
client/src/lib/trend-engine/scoring.ts
client/src/lib/trend-engine/topicMapper.ts
client/src/lib/trend-engine/types.ts
client/src/lib/types.ts
client/src/lib/userProfileStorage.ts
client/src/proxy.ts
client/src/types/pdfjs.d.ts
client/src/types/speech.d.ts
client/The Axiom — Cognitive Task Scheduler.pdf
client/tsconfig.json
client/tsconfig.tsbuildinfo
```

---

## 16. Practical summary

If you treat `client/` as a standalone system, it is an end-to-end product with:
- authentication,
- user profile + cognitive constraints,
- deterministic scheduler + persistence,
- AI learning-content generation,
- roadmap graph lifecycle,
- trend signal ingestion + AI analysis,
- reporting and UI for active daily execution.

