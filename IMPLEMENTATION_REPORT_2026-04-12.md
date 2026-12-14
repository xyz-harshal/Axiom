# HackX-Mappa — Detailed Implementation Report (2026-04-12)

This document summarizes the changes implemented during the scheduler/matrix/dashboard integration work, including data-flow fixes, algorithm upgrades, UI updates, and current merge status.

---

## 1. Matrix + Dashboard UX/Behavior Changes

### 1.1 Matrix spacing/layout updates
- Increased visual spacing for scheduled cards (padding/typography/breathing room).
- Reverted dynamic slot compression back to **static slot height** (`30px`) to avoid resizing jitter.
- Removed inner matrix vertical scroll so the matrix can render in full height on page flow.

### 1.2 Awake-window rendering
- Matrix now supports rendering the visible time window from `wakeTime` to `sleepTime` (including wrap across midnight), instead of always showing full 24h.

### 1.3 Subtle zone indicators
- Added low-attention labels inside slots for:
  - Reserved/fixed commitments
  - Peak focus windows
  - Low energy windows
- Labels are transparent/subtle and hidden where a task card is already present.

### 1.4 Drag-and-drop correctness fix
- Fixed ID mismatch between chunk IDs and parent task IDs:
  - Matrix draggable item carries `originalTaskId`.
  - Drop handler resolves to real task ID before persistence.
- Ensures manual drag scheduling updates the intended DB task record.

---

## 2. Scheduling Flow Changes (Pool → Scheduler → UI)

### 2.1 Unscheduled pool behavior
- Matrix task action now moves task back to `unscheduled` pool and persists state/slot reset in DB.

### 2.2 Auto-schedule + Run Scheduler synchronization
- Scheduler actions refresh **both**:
  - persisted schedule (`getLatestSchedule` → `SET_SECTIONS`)
  - persisted tasks (`getTasks` → state refresh)
- This keeps Matrix and Dashboard task-state views aligned after scheduling.

### 2.3 Add Task behavior
- Changed Add Task flow to **pool-first**:
  - new task is scored and inserted as `unscheduled`
  - no immediate auto-allocation on creation
  - scheduling only runs when user explicitly triggers scheduler.

---

## 3. Data Model & Server Actions (Scheduler Inputs)

### 3.1 `section_weights` provisioning
- Added `section_weights` table bootstrap where missing.
- Added registration-time seeding:
  - on user creation, insert default weights row (`0.40 / 0.35 / 0.25`).
- Added fallback seed if a user has no row when scheduler fetches weights.

### 3.2 Scheduler influence payload action
- Added server action: `getSchedulerInfluenceData()`
- Returns all scheduler-influencing fields from DB:
  - `timezone`
  - `wake_time`, `sleep_time`
  - `session_style`, `switch_buffer`, `deadline_style`
  - `peak_focus_windows`, `low_energy_windows`
  - `fixed_commitments`, `hard_exclusions`
  - `recovery_activities`
  - `section_weights`

### 3.3 Profile payload expansion in scheduler pipeline
- Extended scheduler profile fetch path to include all above fields.
- Added JSON normalization for profile columns to safely handle stringified JSON vs JSONB arrays.

---

## 4. Scheduler Algorithm Integrations

### 4.1 Constraints and preferences integrated
- `runScheduler` input expanded with:
  - focus windows
  - switch buffer
  - session/deadline style
  - timezone
  - recovery activities

### 4.2 Placement logic upgrades
- Added best-slot selection with preference scoring:
  - high difficulty/high priority prefers peak windows
  - low-intensity task types prefer low-energy windows
  - heavy tasks avoid low-energy windows
  - urgency/deadline style biases earlier placement
- Added buffer-aware blocking around commitments/exclusions using `switch_buffer`.
- Added recovery-aware extra spacing for high-Etask tasks.
- Added timezone-aware day-of-week derivation.

### 4.3 Matrix/Dashboard section consistency fix
- Added re-bucketing by **final `startSlot`** before output sections:
  - prevents dashboard section labels drifting from matrix slot placement.

---

## 5. Type/Model Consistency Updates

- Replaced legacy `cl`/`duration`/`order` usages in touched paths with:
  - `etask`
  - `completionTime`
  - `sequence`
- Updated affected UI/components where encountered (e.g., matrix demo, bandwidth, task render paths in touched files).

---

## 6. Current Repository State (Important)

At the time of this report, there are active merge conflicts in the working tree that must be resolved before final merge:

- `client/src/app/actions/tasks.ts` (**unmerged**)
- `client/src/components/AddTaskModal.tsx` (**unmerged**)
- `client/src/lib/schedule.ts` (**unmerged**)
- `client/src/lib/store.tsx` (**unmerged**)
- `client/src/lib/gemini.ts` (**unmerged**)
- `client/trends/trends_analyser/client/src/lib/gemini.ts` (**unmerged**)

There is also an unrelated build/type issue in trends area:
- `trends/trends_analyser/client/capacitor.config.ts` requires `@capacitor/cli` types.

---

## 7. Recommended Finalization Checklist

1. Resolve all `<<<<<<< ======= >>>>>>>` markers in the files listed above.
2. Ensure the kept side preserves:
   - pool-first task creation
   - profile-expanded scheduler input
   - section re-bucketing by final `startSlot`
   - synchronized schedule + task refresh in UI actions
3. Run build and smoke-test:
   - create task → appears in unscheduled pool
   - auto schedule / run scheduler → task appears in matrix and dashboard consistently
   - matrix drag/drop persists to DB and reflects in dashboard

