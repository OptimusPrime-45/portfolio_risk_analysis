# Ticket Breakdown — Goal-Probability Triage for Advisor Books

**Epic:** [`goal-probability-triage.prd.md`](../../goal-probability-triage.prd.md)
**Architecture:** [`goal-probability-triage.architecture.md`](../../goal-probability-triage.architecture.md)
**Sliced:** 2026-08-21 · **Constraint:** < 48 hours · **Codebase:** `neeraj` @ `5022c66`

---

## Epic summary

Keep the existing rules engine and add a goal-aware triage layer on top: capture each client's goal,
compute goal-achievement probability under versioned admin-owned assumptions, price candidate actions
by the probability they recover, and rank the advisor's book by **recoverable goal risk** instead of
breach severity. The goal layer is a **second pass over an unchanged analysis run** — additive, so if
it's cut for time the system degrades to today's product rather than breaking.

---

## Prerequisite (not a ticket — do this first)

**The working tree is empty.** Every file exists only in git. Nothing below can start until
`git restore` brings the codebase back to disk. Also: `numpy` is missing from `requirements.txt`
despite the README claiming it, and `conftest.py` is 0 bytes so the existing test files don't run.

---

## Tickets

### TICKET-1 — Scenario engine core (pure) + modelling spikes ⚠️ **BLOCKING GATE**

**Scope.** Build `app/engine/scenario/` as a pure module — no ORM, no DB, no API. Capital-market
assumptions dataclass; one wealth process with **two evaluations**: closed-form lognormal (ranking)
and vectorised Monte Carlo (detail). Concentration volatility premium `σ = σ_assetmix × (1 + k × concentration)`.
Deterministic seeding from `(snapshot_id, config_fingerprint)`.

Carries all three architecture spikes as tests, because they validate exactly this code:
- **S1** — rank divergence: ~15 synthetic investors, goal-ranked vs severity-ranked, diff top 5
- **S2** — analytic vs MC agree within tolerance across a horizon/volatility sweep
- **S3** — concentration premium `k` sweep: sane ΔP ordering, top-5 stable under low/base/high assumptions

**Acceptance criteria.**
- Same inputs → bit-identical P(goal) across runs (PRD M4)
- `|analytic − MC| < tolerance` asserted in a test that runs in CI
- S1 produces a divergence number; S3 produces a stability verdict
- Zero imports from `app.models`, `app.services`, or sqlalchemy

> **Decision rule — the epic pivots on this.** S1 divergence ≥2 of top 5 → build the goal layer.
> ~0 divergence → severity was already a sufficient proxy; **stop and ship the rules demo instead.**
> S3 top-5 churns under plausible assumptions → ship an at-risk **set with bands**, not a ranked
> list (changes TICKET-7 and TICKET-9).

**Context.** Architecture → *Recommended approach* (both key ideas), *Simulation method*, *Spikes*.
Existing pattern to mirror: `app/engine/scoring/prioritiser.py` (pure helper, plain dataclasses).
Watch the **Decimal↔float boundary** — money is `Decimal` everywhere in this repo.

**Files.** New `app/engine/scenario/{assumptions,process,projection,concentration}.py` ·
`app/engine/contracts.py` (add `GoalContext`, `CapitalMarketAssumptions`, `GoalProjection`) ·
`requirements.txt` (+numpy) · `tests/unit/test_scenario.py`
**Size.** ~900–1300 lines (~40% tests) · **Depends on:** none

---

### TICKET-2 — Goals & assumptions domain

**Scope.** The persistence and admin surface for the two new governed entities. `goals` (investor
1→N, MVP uses primary only). `assumption_sets` + `assumption_entries`, versioned with
`effective_from` / `superseded_by_id` / `is_active`, correlation matrix as JSON on the set. Alembic
migration. CRUD services. Goal routes under investors (advisor-writable); assumption routes under
admin (admin-only, audit-logged).

**Acceptance criteria.**
- Editing an assumption set creates a **new version**; the old row survives (never destructively updated)
- Every assumption write lands in `audit_logs` with before/after, same path as rule config writes
- An advisor hitting an assumption write route gets **403 from the API**, not just a hidden link
- One primary goal per investor resolves unambiguously

**Context.** Architecture → *Data model*, *Boundaries & contracts*. **Mirror the versioning pattern in
`app/services/config_service.py` and `app/models/config.py` — do not extend `rule_configs` itself**
(it's keyed by `rule_code`; assumptions are per-asset-class and global, and forcing them in invents a
fake rule). `Investor` already has `investment_horizon_years`. Auth guards: `app/core/dependencies.py`.

**Files.** New `app/models/goal.py`, `app/models/assumption.py` · new alembic version ·
`app/services/{goal,assumption}_service.py` · `app/schemas/{goal,assumption}.py` ·
`app/api/v1/routes/goals.py`, `app/api/v1/routes/admin/assumptions.py` · `app/api/v1/router.py`
**Size.** ~900–1300 lines · **Depends on:** none

---

### TICKET-3 — The three missing rules

**Scope.** Implement `IDLE_CASH`, `ASSET_ALLOCATION_MISMATCH`, `SINGLE_STOCK_CONCENTRATION` against
the existing `BaseRule` contract. These three plus the existing `SECTOR_CONCENTRATION` are exactly
what the brief's 5 mandated demo scenarios require. Golden-fixture unit tests per rule.

**Acceptance criteria.**
- Each rule fires on its mandated scenario with `affected_amount` correct to the rupee (README §14)
- Each writes its own `evidence["why"]` — that's where explanation text comes from in this codebase
- `@register_rule` registration works; `validate_config` catches missing params
- **`BaseRule.evaluate` signature unchanged** — goals never enter a rule

**Context.** Copy the shape of `app/engine/rules/sector_concentration.py` (the one implemented rule,
5KB). Contracts: `app/engine/contracts.py`. Thresholds per risk category: README §16. Rules 5–11 are
an explicit **non-goal**.

**Files.** `app/engine/rules/{idle_cash,asset_allocation_mismatch,single_stock_concentration}.py` ·
`app/engine/rules/__init__.py` · `tests/unit/test_engine.py`
**Size.** ~600–900 lines · **Depends on:** none — **fully parallel, ideal second track**

---

### TICKET-4 — Candidate moves + what-if (pure)

**Scope.** Implement the empty `app/engine/simulator/whatif.py` as pure move-application:
`PortfolioContext + Move → PortfolioContext`. Generate candidate moves from `RuleFinding`s, with the
**destination taken from `model_allocations`** — "shift one step toward the model allocation, along
the dimension the rule flagged." One function serves both candidate pricing and the advisor's
interactive simulator.

**Acceptance criteria.**
- Applying a move never mutates the input context (snapshot immutability holds)
- Each of the 4 rule codes produces a well-formed candidate move
- Weights still sum to 100% (±0.01) after any move
- Pure — no ORM session, no DB

**Context.** Architecture → *Recommended approach*, idea 1. `whatif.py` is currently 0 bytes.
`model_allocations` / `model_portfolios` already exist in `app/models/config.py`.

**Files.** `app/engine/simulator/whatif.py` · `app/engine/scenario/candidates.py` ·
`app/engine/contracts.py` (add `CandidateMove`, `MovePricing`) · `tests/unit/test_whatif.py`
**Size.** ~500–800 lines · **Depends on:** none (works against known rule codes) — **parallel track**

---

### TICKET-5 — Seed data + minimal test harness

**Scope.** All four seed scripts are 0 bytes — **there is no demo data at all.** Seed instruments,
rule definitions, model portfolios, severity bands/scoring settings, a default assumption set, and
~15 demo investors with holdings and goals shaped to fire the 5 mandated scenarios. Stand up
`conftest.py` for the new engine tests only.

**Acceptance criteria.**
- One command reseeds from clean; running twice gives identical data (deterministic, not random)
- The 5 mandated demo scenarios each fire on their designated investor
- The book has enough goal/horizon variety for the ranking to be visibly non-trivial
- **Do not revive the API test suite** — harness covers the new maths only

**Context.** README §14 (scenario table with exact expected values), §16 (config defaults).
Existing seed stubs in `backend/seeds/`.

**Files.** `seeds/{seed_instruments,seed_rules,seed_models,seed_demo_investors}.py` · `tests/conftest.py`
**Size.** ~700–1000 lines · **Depends on:** TICKET-2 (goals/assumptions must exist to seed them)

---

### TICKET-6 — Goal projection pass + fingerprint extension ⭐ **KEYSTONE**

**Scope.** Wire the second pass into the analysis run. After rules produce findings: build
`GoalContext` + assumptions → baseline P(goal) → price each candidate via what-if → persist
`goal_projections` and `candidate_pricings`. **Extend `config_fingerprint` to cover the assumption
set version and goal inputs.**

**Acceptance criteria.**
- Existing analysis path is unchanged — insights, scoring, health score all behave identically
- Changing an assumption produces a **new fingerprint → new run**, diffable by the existing `compare_analysis_runs`
- A run with no goal for an investor completes successfully with a null projection (never crashes, never silently ranks)
- Same snapshot + same fingerprint → identical stored probability (PRD M4)

**Context.** Architecture → *Recommended approach* (the pipeline diagram), *Data model*, *fingerprint
is the linchpin*. **`analysis_service.run_analysis` is the real pipeline** — `pipeline.py` is
vestigial, don't use it. Fingerprint currently computed in `config_resolver.py` (~line 101) plus a
run-level hash in `analysis_service.py`; **both need extending.**

**Files.** `app/services/analysis_service.py` · `app/engine/config_resolver.py` ·
`app/models/analysis.py` (+ projection/pricing tables) · new alembic version · `app/schemas/analysis.py`
**Size.** ~800–1200 lines · **Depends on:** TICKET-1, TICKET-2, TICKET-4

---

### TICKET-7 — Triage queue + book-wide fan-out

**Scope.** New **investor-level** `/triage-queue` endpoint ranked by recoverable goal risk, computed
at read time over persisted projections with weights from the existing `scoring_settings`. Implement
the empty `batch_service.py` as a **synchronous** fan-out across the advisor's book.

**Leave `/action-queue` untouched.** The old severity ordering must stay live — S1 compares the two,
and the demo shows them side by side.

**Acceptance criteria.**
- Returns investors ranked by recoverable goal risk, each with best candidate and its ΔP
- Advisor sees only their own book; admin sees all (enforced at the API)
- Investors without a goal appear **visibly unranked**, never silently sorted to the bottom (PRD M6)
- Both orderings retrievable for the same book, so divergence is demonstrable on stage
- No Celery, no Redis

**Context.** Architecture → *Boundaries & contracts* (batch is sync). Existing queue to mirror and
preserve: `app/api/v1/routes/action_queue.py` + `insight_service.get_action_queue`.

**Files.** New `app/api/v1/routes/triage_queue.py` · `app/services/{triage,batch}_service.py` ·
`app/schemas/triage.py` · `app/api/v1/router.py`
**Size.** ~600–900 lines · **Depends on:** TICKET-6

---

### TICKET-8 — Frontend foundation

**Scope.** There is **no frontend on any branch.** Next.js App Router, **client components only, no
BFF** — per the architecture's deliberate deviation. App shell, Tailwind + shadcn, login, role-based
nav, typed API client holding the JWT client-side, CORS configured on FastAPI.

**Acceptance criteria.**
- Login works end to end against FastAPI; token attached to every request
- Advisor and admin see different nav; 401/403 handled without a blank screen
- Loading and error states exist as shared primitives (the demo will hit them)

**Context.** Architecture → *Stack & libraries* (why client-only and why no BFF — a **known, recorded
deviation** from README §5's httpOnly-cookie posture, taken for time). README §12 screen inventory is
**deliberately cut to four screens**.

**Files.** New `frontend/` — app router shell, `lib/api-client.ts`, auth context, layout, login
**Size.** ~600–900 lines · **Depends on:** none — **start immediately, longest pole**

---

### TICKET-9 — Frontend: advisor queue + client detail

**Scope.** The two screens the product exists for. Queue: clients ranked by recoverable goal risk,
each row showing P(goal), the recoverable delta, best action, and cost. Detail: goal probability with
outcome distribution (p5 / median / p95), priced candidate actions with ΔP, and the existing insight
cards with their explainability panel. Every probability displays its **assumption set version**.

**Acceptance criteria.**
- Cold open → advisor can name who to call and why in **under 30 seconds** with no navigation (PRD M5)
- Every probability is traceable on screen to a named, versioned assumption set (PRD M2)
- Both orderings viewable for the same book
- The word "optimal" appears nowhere; actions read as "Discuss…" / "Review…" (README §17)

**Context.** Architecture → *Problem & goals*. PRD §6 (the demo scene), §7 (M2, M5). Recharts for the
distribution chart. **If spike S3 fails, this renders an at-risk set with bands instead of a ranked list.**

**Files.** `frontend/app/(advisor)/queue/*`, `frontend/app/(advisor)/clients/[id]/*`, components
**Size.** ~900–1300 lines · **Depends on:** TICKET-8 · TICKET-7's contract (mock it, then wire)

---

### TICKET-10 — Frontend: admin assumptions + before/after re-run

**Scope.** **This is the closing demo scene.** Admin edits the assumption set (equity return
11% → 8%), saves as a new version, re-runs the book, and sees which clients moved from on-track to
at-risk — with the before/after delta and which assumption changed, by whom, when.

**Acceptance criteria.**
- Editing creates a visible **new version**; history is browsable
- Re-run produces a new run, and the before/after view shows the delta (extends README's Demo Scenario 15)
- The change is attributed — who, when, old value → new value

**Context.** Architecture → *fingerprint is the linchpin*. PRD §6 (the demo scene verbatim).
`compare_analysis_runs` already exists in `analysis_service` — reuse it, don't rebuild it.

**Files.** `frontend/app/(admin)/assumptions/*`, comparison view components
**Size.** ~600–900 lines · **Depends on:** TICKET-8 · TICKET-2's contract

---

### TICKET-11 — Demo hardening

**Scope.** Run the whole thing end to end twice from a clean database. ₹ formatting audit (lakh/crore),
rounding consistency, empty/error/loading states, one-command reset, written demo script.

**Acceptance criteria.**
- Full demo runs twice from clean with zero manual intervention
- All 5 mandated scenarios plus the assumption-change scene fire deterministically
- No unhandled error state reachable on the demo path

**Context.** README §8 (Phase 8 exit criteria), §14. **Do not skip this** — a demo that works once
and not twice is a demo that fails on stage.

**Files.** `seeds/*` · `docs/demo-script.md` · UI state polish
**Size.** ~400–700 lines · **Depends on:** TICKET-7, TICKET-9, TICKET-10

---

## Dependency graph

```mermaid
graph LR
  T1[T1 Scenario engine<br/>+ SPIKES ⚠️] --> T6
  T2[T2 Goals &<br/>assumptions] --> T5
  T2 --> T6
  T2 -.contract.-> T10
  T3[T3 Three rules] --> T11
  T4[T4 Candidates<br/>+ what-if] --> T6
  T5[T5 Seeds +<br/>harness] --> T6
  T6[T6 Projection pass<br/>+ fingerprint ⭐] --> T7
  T7[T7 Triage queue<br/>+ fan-out] --> T9
  T7 --> T11
  T8[T8 FE foundation] --> T9
  T8 --> T10
  T9[T9 Queue +<br/>client detail] --> T11
  T10[T10 Admin<br/>assumptions] --> T11
  T11[T11 Demo hardening]
```

## Suggested execution order

| Wave | Tickets | Notes |
|---|---|---|
| **0** | Restore working tree | Nothing starts until the code is on disk |
| **1** | **T1 · T2 · T3 · T4 · T8** | Five fully independent tracks — no shared files. **T1 is the gate: if S1 shows no divergence, stop and re-plan.** T8 starts now because it's the longest pole. |
| **2** | T5 *(after T2)* · T6 *(after T1+T2+T4)* | T6 is the keystone — everything downstream waits on it |
| **3** | T7 *(after T6)* · T9 · T10 *(after T8 + contracts)* | Frontend builds against mocked contracts, then wires to real endpoints |
| **4** | T11 | Demo hardening — reserve real time for it |

**Parallel-worktree candidates (Wave 1):** T1, T2, T3, T4, T8 touch disjoint file sets. See `/worktree-create`.

---

## Scope reality — read this before starting

**11 tickets × 500–1500 lines ≈ 7,000–12,000 lines in under 48 hours.** With two contributors and no
frontend started, that is not a comfortable fit. Plan the cut line now rather than discovering it at
hour 40.

**Demo-critical spine — cut these last:** T1 · T2 · T6 · T7 · T8 · T9 · T11
*Without these there is no product and no demo.*

**Cut in this order if the clock wins:**
1. **T10** (admin assumptions UI) — expose assumption editing via API + a seeded "before" run instead. Costs you the strongest closing scene; survivable.
2. **T3 down to one rule** (`IDLE_CASH`) — fails mandated scenarios 3 and 4, but the goal thesis still demos.
3. **T4 down to a single candidate type** — price only allocation moves; concentration insights show as unpriced flags.

**Do not cut T11.** A demo that works once and not twice fails on stage.

**Also unresolved:** frontend ownership. Two contributors, four screens, zero frontend files. That's a
scheduling risk, not a technical one, and it's the most likely reason this misses.
