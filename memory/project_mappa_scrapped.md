---
name: Mappa scrapped
description: The /mappa/ Python TUI folder is scrapped for now — do not plan around it or suggest changes to it
type: project
---

The `/mappa/` directory (Python TUI, Textual, ContextKernel, Router, EventBus) is scrapped for the current phase of Axiom development.

**Why:** User decision — likely too complex to integrate in the current hackathon/sprint scope.

**How to apply:** Do not suggest building on Mappa, do not reference `router.py`, `context.py`, `memory.py`, or the FastAPI bridge plan (`/mappa/api/main.py`). The LLM call architecture needs to live entirely within the Next.js client boundary or a separate lightweight service. Do not delete the folder.
