# Kaboom AI Take-Home: 2.2 Cross-CRM Contact Sync & Conflict Resolution Engine

- **Name:** Naman Ostwal
- **College and roll number:** *Pune Institute of Computer Technology & 42429*
- **Problem:** 2.2 Cross-CRM contact sync with conflict resolution

---

## Demo Video

- **2–3 Minute Interview Walkthrough:** [Watch Demo Video on Google Drive](https://drive.google.com/file/d/1_6V3EEVnuSVpr1w77CWIa4ttMEaR5nWb/view?usp=sharing)

---

## Live Deployed App (Vercel)

- **Live URL:** [https://kaboom-crm-sync-web.vercel.app/](https://kaboom-crm-sync-web.vercel.app/)

This project is deployed end-to-end on **Vercel** using the **Next.js 4-Tab Console** backed by the **FastAPI Sync Engine** (via Next.js server-side `/api/*` rewrites), live **Gemini (`gemini-3.5-flash-lite`)** LLM adjudication (plus an **Offline Heuristic Mode** toggle), and a **private Vercel Blob store** persisting SQLite WAL snapshots across serverless invocations.

> *Note:* To keep this submitted repository (`kaboom-2.2-pict-72300587h`) focused on the zero-dependency fresh-clone local run, the Vercel deployment configuration (`vercel` Blob snapshot persistence and the `POST /reset` endpoint) lives in a dedicated private deployment mirror (`kaboom-crm-sync-vercel`).

### How to Use & Reset the Live Website

1. **Reset the Database Anytime (`Reset DB`):**
   - Click the red **`Reset DB`** button in the top-right header (available from every tab).
   - This clears all 6 persisted tables (`unified_contacts`, `sync_cursors`, `idempotency_log`, `hitl_review_queue`, `audit_provenance`, `outbox_events`) and removes the Vercel Blob snapshot so the app returns cleanly to `0` contacts and `0` outbox events.
2. **Preview Safely (`Run Dry-Run Preview`):**
   - On **Sync & Diffs**, optionally toggle **Offline Heuristic Mode** (unchecked = live Gemini LLM; checked = deterministic local heuristics), then click **Run Dry-Run Preview** to inspect all proposed merges, `KEEP_SEPARATE` decisions, and `evidence_id` badges without writing to the database.
3. **Commit & Verify Idempotency (`Execute Live Sync`):**
   - Click **Execute Live Sync** to commit unified contacts, enqueue/dispatch outbox events, and populate the **HITL Queue**. Click **Execute Live Sync** a second time immediately after to observe `Idemp. Drop` skipping unchanged payloads.
4. **Resolve Human Reviews (`HITL Queue`):**
   - Switch to **HITL Queue** to review escalated clusters (shared inboxes, partial/missing identifiers, etc.), read supporting activity evidence, and click **Approve Merge**, **Keep Separate**, or **Ignore**.
5. **Inspect Field Provenance (`Contacts CRM` & `Outbox & Audit`):**
   - Open **Contacts CRM** and click **Trace** on any golden contact to inspect per-field `rule_applied` and evidence provenance, or switch to **Outbox & Audit** to view dispatched egress events and audit entries.

---

## Quickstart (3 Commands from a Fresh Clone)

Runs end-to-end locally with zero external infrastructure (SQLite in WAL mode + deterministic offline LLM fallback when no API key is configured in `.env`):

### Windows (PowerShell)

```powershell
# 1. Create virtual environment and install backend dependencies
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt

# 2. Run the unit tests, 16-case evaluation scorecard, and incremental Run 1 -> Delta -> Run 2 demo
pytest -v
python eval/run_eval.py
python scripts/demo_incremental.py

# 3. Start the FastAPI backend + Next.js HITL & Diff Console (run frontend in a second terminal)
uvicorn backend.app.main:app --reload --port 8000
cd frontend; npm install; npm run dev
```

### macOS / Linux

```bash
# 1. Create virtual environment and install backend dependencies
python -m venv .venv && source .venv/bin/activate && pip install -r requirements.txt

# 2. Run the unit tests, 16-case evaluation scorecard, and incremental Run 1 -> Delta -> Run 2 demo
pytest -v && python eval/run_eval.py && python scripts/demo_incremental.py

# 3. Start the FastAPI backend + Next.js HITL & Diff Console (run frontend in a second terminal)
uvicorn backend.app.main:app --reload --port 8000
cd frontend && npm install && npm run dev
```

Open `http://localhost:3000` in your browser to use the **4-Tab Sync, HITL, Contacts, and Outbox Console**.

---

## Setup Details

### Environment Variables (`.env.example`)
Copy `.env.example` to `.env` if you want to enable a live LLM provider (never commit `.env` or real keys):

- `LLM_PROVIDER=auto` (`auto | gemini | openai | ollama | mock`) — automatically selects Gemini if `GEMINI_API_KEY` is set, OpenAI if `OPENAI_API_KEY` is set, local Ollama via `OPENAI_BASE_URL=http://localhost:11434/v1`, or deterministic offline fallback if no keys are configured.
- `SQLITE_DB_PATH=data/sync_state.db` — SQLite WAL state file.
- `CONFIDENCE_THRESHOLD=0.85` — Deterministic confidence gate below which decisions route to HITL.

---

## How to Run the Demo

1. **Dry-Run Preview (no SQLite mutations, no cursor advancement):**
   ```bash
   python -m backend.app.pipeline.sync_engine --dry-run --mock-llm
   ```
2. **Two-Run Incremental Sync Demo (Run 1 Baseline -> 4 Delta Mutations -> Run 2 Incremental -> Run 3 No-Op):**
   ```bash
   python scripts/demo_incremental.py
   ```
3. **Interactive UI Console (`http://localhost:3000`):**
   - **Tab 1 — Sync & Diffs:** Click **Run Dry-Run Preview** to inspect Git-style field diffs (`- rejected` / `+ chosen`, `rule_applied`, and `evidence_id` badges), then click **Execute Live Sync** to commit atomically.
   - **Tab 2 — HITL Queue:** Inspect flagged ambiguous clusters (shared-inbox trap `sales@aperture-analytics.io` and partial match `S. K. Patel` vs `Sanjay Patel`), review supporting snippets, and click **Approve Merge**, **Keep Separate**, or **Ignore**.
   - **Tab 3 — Contacts CRM:** Search golden contacts and click any row (or **Trace**) to open the slide-over audit drawer with full field-by-field provenance.
   - **Tab 4 — Outbox & Audit:** Inspect asynchronous downstream CRM egress events (`PENDING` → `DISPATCHED`) alongside the immutable audit provenance stream.

---

## How to Run the Evaluation Set and Results

Commands:
```bash
# Deterministic offline mode (zero API keys required)
python eval/run_eval.py --mock-llm

# Live LLM mode (uses .env provider, falls back cleanly if unconfigured)
python eval/run_eval.py
```

Observed results on the 16 curated test cases (`eval/eval_dataset.json`):

| Metric | Offline Fallback (`mock`) | Live Gemini (`gemini-3.5-flash-lite`) |
| :--- | :--- | :--- |
| **Overall Decision Accuracy** | **100.0% (16/16)** | **100.0% (16/16)** |
| **Merge Precision** | **100.0%** | **100.0%** |
| **Merge Recall** | **100.0%** | **100.0%** |
| **Merge F1 Score** | **100.0%** | **100.0%** |
| **Human-Handoff (`FLAG_FOR_HUMAN`) Recall** | **100.0%** | **100.0%** |
| **Shared-Inbox Trap Safety** | **100.0%** | **100.0%** |
| **Citation Grounding Rate** | **100.0%** | **100.0%** |
| **Avg / P95 Latency** | **0.26 ms / 1.36 ms** | **1057.66 ms / 2120.98 ms** |

Test suite (`pytest -v`): **13 passed** covering DSU transitive closure & incoming-only sub-bucket blocking, E.164/title/shared-inbox normalization, SQLite WAL batched `BEGIN IMMEDIATE` commits, cursor filtering, dry-run non-mutation, intra-batch & cross-run SHA-256 idempotency, concurrent sync lock safety, and anti-hallucination citation/corroboration guardrails.

---

## Architecture

Built around a **hybrid deterministic + selective AI philosophy** (minimize latency, minimize compute/LLM spend, and enforce strict trust guardrails) using a **Hexagonal (Ports & Adapters), Event-Driven Architecture** that isolates domain models and policy rules (`backend/app/domain/`) from abstract ports (`backend/app/ports/`) and swappable infrastructure adapters (`backend/app/adapters/`):

### 1. Hexagonal System Architecture & 5-Stage Pipeline

> Core sync rules stay completely decoupled from storage, CRM APIs, and AI providers—enabling zero-dependency local runs today and drop-in distributed scaling behind the same ports.

<p align="center">
  <img width="640" alt="Hexagonal System Architecture and 5-Stage Data Pipeline" src="https://github.com/user-attachments/assets/b26f3816-c909-4cc9-9682-17d77518b0dc" />
</p>

### 2. Hybrid Conflict Resolution Decision Flow (Speed, Cost & Trust Funnel)

> Unchanged repeats drop at `O(1)`, clean singletons and identical pairs bypass the LLM at `0 ms` (`$0` token cost), and only genuine conflicts invoke Gemini (with automatic deterministic fallback) before external policy guardrails validate confidence and citations.

<p align="center">
  <img width="100%" alt="Hybrid Conflict Resolution Decision Flow" src="https://github.com/user-attachments/assets/9d9d09ec-7bfd-4d56-a8d5-06ca6ccfc880" />
</p>

### Production Migration Path (Ports -> Distributed Stack)
Because storage, outbox queueing, CRM ingestion, and AI adjudication sit behind ABC ports:
- **SQLite WAL (`SQLiteStateRepository`) -> PostgreSQL**: Swap `StateRepositoryPort` to an asyncpg/SQLAlchemy adapter with row-level `FOR UPDATE SKIP LOCKED` on the transactional outbox.
- **In-Process `AsyncOutboxWorker` -> Apache Kafka + Cadence/Temporal**: Replace the asyncio outbox poller with Debezium CDC or a Kafka producer publishing `outbox_events`, consumed by Cadence/Temporal durable workflows for rate-limited Salesforce/HubSpot API retries.
- **In-Memory `InvertedContactIndex` -> Redis**: Materialize `email`, `phone_e164`, and `company_domain` hash buckets in Redis sets for sub-millisecond horizontal blocking across millions of contacts.

---

## Conflict-Resolution Policy

All rules and thresholds live in [`backend/app/domain/policies.py`](backend/app/domain/policies.py) and [`backend/app/pipeline/blocker.py`](backend/app/pipeline/blocker.py):

| Scenario | Policy Rule | Threshold / Condition | Outcome | Evidence Cited |
| :--- | :--- | :--- | :--- | :--- |
| **Shared Inbox Trap** | `SHARED_INBOX_TRAP` (Rule 1) | `^(sales\|info\|support\|...)@` mapped to >=2 distinct names | `FLAG_FOR_HUMAN` (`conf <= 0.40`) | Conflicting record IDs / activity |
| **Job Hopper (With Proof)** | `ACTIVITY_TRANSITION_OVERRIDE` (Rule 2) | Different companies + matching phone/email OR transition snippet | `AUTO_MERGE` (newer company/email, older in `secondary_emails`) | Exact `activity_id` (e.g. `act-001`) |
| **Job Hopper (No Proof)** | `UNCORROBORATED_COMPANY_CHANGE` (Rule 2) | Different companies + missing/non-matching phone & zero activity proof | `FLAG_FOR_HUMAN` | Source record ID |
| **Title Variants** | `CANONICAL_TITLE_NORMALIZATION` (Rule 3) | Equivalent canonical title (`VP Sales`, `Vice President of Sales`, `Head of Sales`) | `AUTO_MERGE` (full formal title retained) | Source record ID + transcript `activity_id` |
| **Large Seniority Conflict** | `SENIORITY_CONFLICT_HITL` (Rule 3) | Seniority gap >= 2 tiers without corroborating activity | `FLAG_FOR_HUMAN` | Source record ID |
| **Same-Name Collision** | `DISTINCT_PEOPLE_KEEP_SEPARATE` | Different corporate domains/emails + different non-null phones + 0 shared activities | `KEEP_SEPARATE` (2 golden contacts) | Both source record IDs |
| **Ambiguous Partial Match** | `AMBIGUOUS_PARTIAL_MATCH` | Initial/partial name (`token_sort_ratio < 85`) + missing email / truncated phone | `FLAG_FOR_HUMAN` | Badge scan `activity_id` / record ID |
| **Low Confidence Gate** | `CONFIDENCE_GATE` (Rule 4) | Any decision with `confidence_score < 0.85` | Overridden to `FLAG_FOR_HUMAN` | Existing traces |

---

## Synthetic Data

Generated deterministically with `python scripts/generate_data.py --seed 42` using 100% fictional B2B companies (*Northwind Logistics, Vandelay Systems, Aperture Analytics, Solis Energy, Cobalt Freight, Kestrel Bio, Harborline Retail, Foundry Robotics, Stratos Cloud, Meridian Health*) and fictional people. See [`data/README.md`](data/README.md) for file details and exact JSON schemas to add custom reviewer test cases.

---

## Assumptions

- Default phone region is `US` (`+1`) when a 10-digit phone omits a country prefix; international numbers with explicit country codes (e.g., `+91 98201 44510`) parse natively via `phonenumbers` to E.164 (`+919820144510`).
- Truncated phone numbers under 10 digits (e.g., `+1-312-555-01`) are treated as `phone_e164 = None` rather than coerced into false E.164 blocking keys.
- In a single-person `info@` or `sales@` record (`Grace Sato`), the contact is flagged `is_shared_inbox=True` and preserved safely; only when 2+ distinct person names share a role inbox does the guard trigger `FLAG_FOR_HUMAN`.

---

## Key Design Decisions and Trade-Offs

- **O(1) Inverted Hash Indexing + DSU instead of O(N^2) fuzzy cross-joins:** RapidFuzz comparisons only execute inside small `company_domain` / `company_stem` buckets and exact-name activity-bridge checks, guaranteeing linear scaling while capturing transitive links (A matches B on email; B matches C on phone).
- **Single Batched `BEGIN IMMEDIATE` Transaction + Outbox:** Accumulating all `CanonicalContact`, `AuditProvenanceRecord`, `HitlReviewItem`, `OutboxEvent`, `IdempotencyEntry`, and `CursorAdvance` writes in memory and committing once eliminates SQLite lock contention and guarantees contacts and egress events never drift out of sync.
- **Fast-Path Bypass + Scatter-Gather LLM (`Instructor`):** Clean singletons, identical pairs, and obvious shared-inbox traps resolve in 0ms without LLM tokens; remaining conflicts execute concurrently via `asyncio.gather()` + `asyncio.Semaphore` with pre-sliced activity snippets (1–3 records instead of the entire log).
- **Deterministic Offline Fallback:** Ensures every CLI, API, UI, and evaluation command works identically out of the box with zero API keys, while supporting Gemini (`google-genai`), OpenAI, and Ollama via `Instructor`.

---

## AI Usage Notes

- **Tools used & workflow:** Used IDE AI assistance to scaffold the Hexagonal Ports & Adapters skeleton, Pydantic v2 schemas, `Instructor`-typed LLM adjudicator, Next.js HITL/Diff console, and synthetic data / evaluation harnesses.
- **Example of an AI error caught during verification:** During evaluation testing on `eval-02` (`Robert Alvarez` vs `Bob Alvarez`), the initial `_pick_preferred_name()` helper selected the first candidate whose name appeared anywhere in the sliced email snippet. Because `act-ev-002` contained `"Bob Alvarez (Robert Alvarez)"` and HubSpot had a newer timestamp, the system picked `"Bob Alvarez"` over the formal name `"Robert Alvarez"`. Our field-level assertion in `eval/run_eval.py` caught the mismatch (`full_name='Bob Alvarez' != 'Robert Alvarez'`), and we fixed `_pick_preferred_name()` to prioritize formal non-nickname spellings ahead of snippet recency. A second bug caught by `pytest` was `SQLiteStateRepository.init_schema()` calling `conn.executescript()` inside `BEGIN IMMEDIATE` followed by `COMMIT`—Python's `sqlite3.executescript()` commits implicitly, raising `OperationalError: cannot commit - no transaction is active`; we replaced it with explicit `conn.execute()` DDL calls inside the transaction.

---

## Known Limitations and What I Would Build Next

- **In-memory blocking index:** Currently loads persisted `unified_contacts` from SQLite at sync start; beyond ~100k contacts, I would back `InvertedContactIndex` with Redis hash sets or SQLite generated columns/indexes.
- **Unstructured ingestion & semantic blocking:** Add embedding-based vector retrieval for multi-hop activity threads and Slack/calendar events alongside keyword/participant indexing.
- **Two-way CRM writeback & conflict replay:** Replace the simulated `AsyncOutboxWorker` with real Salesforce Bulk/REST and HubSpot Batch CRM connectors with exponential backoff and dead-letter queueing.
