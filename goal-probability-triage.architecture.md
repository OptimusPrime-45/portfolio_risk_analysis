# Architecture — Goal-Probability Triage for Advisor Books

**Intent:** [`goal-probability-triage.prd.md`](./goal-probability-triage.prd.md) · **Mode:** brownfield
**Date:** 2026-08-21 · **Constraint:** < 48 hours to demo · **Codebase read at:** `neeraj` @ `5022c66`

> High-level approach and the eng-lead calls. Not an implementation plan — per-ticket planning is
> `piv-plan-implementation`.

---

## Problem & goals

An independent advisor with 30–200 clients cannot tell whose objective is actually slipping. The
existing engine answers *"what breached?"*; the goal is to answer *"who is off track, how much is
recoverable, and what will it cost?"* — and to do it so that every number on screen traces back to
a named, versioned assumption. Every decision below is judged against that: **does it make the
ranking defensible, and can it be built and demoed in 48 hours?**

---

## Codebase reality (this changed the plan)

The PRD assumed most of the goal layer was re-wiring existing parts. It isn't.

| | Status |
|---|---|
| **Real** | Auth/roles · investors · portfolios · ingestion (32KB) · config domain with versioning (22KB) · analysis orchestration (19KB) · prioritiser · health score · insight service/repo · admin APIs · `compare_analysis_runs` |
| **Empty (0 bytes)** | 10 of 11 rules · `whatif.py` · `batch_service.py` · explain renderer · all 4 seed scripts · `conftest.py` · utils · normalisation module |
| **Absent** | The entire frontend — no files on any branch |

Three consequences:

1. **`whatif.py` and `batch_service.py` are empty** — the two things candidate pricing and book-wide
   ranking were meant to reuse. They must be built, not wired.
2. **`analysis_service.run_analysis` is the real pipeline**; `pipeline.py` is vestigial. Engine
   modules are pure helpers the service calls. The scenario engine has a clear pattern to follow.
3. **Explanation text comes from `finding.evidence["why"]`**, authored by each rule — the empty
   renderer module is not a gap. Normalisation lives in `ingestion_service`, so the empty
   `engine/normalisation/` isn't a gap either. Both are dead scaffolding from the README.

---

## Approaches considered

| | Approach | Trade-off |
|---|---|---|
| **A** | **Ship PS-03 as originally specced** — finish 11 rules, no goal layer | Lowest risk. Abandons the differentiator; competes on commodity analytics |
| **B** | **All 11 rules, goal probability as display only** — queue still ranked by severity | Safe, complete-looking. Nothing to prove: without re-ranking the PRD hypothesis is untestable |
| **C** | **One rule, deepest possible goal layer** | Strongest differentiator; fails 3 of 5 mandated demo scenarios |
| **D** ✅ | **4 rules + full goal layer** | Covers all 5 mandated scenarios *and* the thesis. Rules 5–11 become an explicit non-goal |

**Chosen: D.** The brief's 5 mandated scenarios need exactly four rules — `SECTOR_CONCENTRATION`
(done), `IDLE_CASH`, `ASSET_ALLOCATION_MISMATCH`, `SINGLE_STOCK_CONCENTRATION` — plus the
threshold-change flow, whose machinery (`compare_analysis_runs`) already exists. That is also the
README's own "MVP = first 5 rules" line. Everything beyond it buys demo completeness at the cost of
the only thing that differentiates the product.

---

## Recommended approach

**The goal layer is a second pass over an unchanged analysis run.**

```
EXISTING (untouched)
  snapshot → metrics → resolve config → rules → findings → score → insights

NEW (second pass, consumes the findings)
  findings          → candidate moves      (destination = model allocation)
  portfolio + goal + assumptions → P(goal) baseline
  each candidate    → apply move (pure)    → P(goal) after → ΔP
                    → persist goal_projection + candidate_pricing

READ TIME
  triage_service    → order the advisor's book across latest runs
```

Nothing in the existing execution path changes except the fingerprint. The rules keep their exact
contract, the insight cards keep rendering, Scenario 15 keeps working — and the goal layer is
additive, which is what makes it survivable under the clock. If the goal pass fails or is cut, the
system degrades to today's product rather than breaking.

**Two ideas carry most of the design:**

**1. Rules find the problem; the model portfolio defines the destination.** A finding says "financials
42% vs 30%, ₹2.4L excess" but says nothing about where that ₹2.4L *goes* — and the destination
entirely determines ΔP. `model_allocations` already encodes where each investor should be, so a
candidate move is *"shift one step toward the model allocation, along the dimension the rule
flagged."* No new configuration, and it's defensible on stage.

**2. Concentration is priced as a volatility premium.** Simulation runs at asset-class granularity
(forced: it's where assumptions and model allocations live, and it keeps correlation 4×4 rather than
100×100). But sector and single-stock moves don't change asset-class weights — so those two rules
would price at exactly ΔP = 0, including the brief's flagship scenario. Resolution:

```
σ_portfolio = σ_assetmix × (1 + k × concentration)
concentration = f(HHI, max_sector_weight, max_single_weight)
k = admin-governed, versioned, visible
```

De-concentrating lowers volatility, which raises P(goal), so all four rules become comparable on one
scale. This is the **most questionable modelling choice in the design** and it is treated
accordingly: `k` is an admin-owned assumption like any other, displayed with the number it produces,
and calibrated by spike S3 before it ships.

---

## Key decisions

### Stack & libraries

| Decision | Why | Alternatives rejected |
|---|---|---|
| **Backend unchanged** — FastAPI · SQLAlchemy 2.0 async · Alembic · Neon | Working, tested, familiar. Zero reason to touch it | — |
| **Add `numpy`** (not currently in `requirements.txt`, despite the README claiming it) | Vectorised path generation; the whole simulation is array ops | Pure-Python loops — too slow across a book |
| **No `scipy`** — normal CDF via `math.erf` | One less dependency for one function | scipy for one CDF |
| **No optimizer library** (cvxpy, PuLP, riskfolio) | There is no solver. Candidates are compared, not solved for | Deferred to the post-MVP optimizer |
| **Frontend: Next.js, client components only, no BFF** | Keeps the README's promised stack true while dropping the server-component + token-proxy plumbing there's no time for | Vite SPA (contradicts documented stack) · full BFF (hours spent on plumbing, not on the differentiator) |
| **Recharts + Tailwind + shadcn** | Already the documented UI stack; the outcome-distribution chart is the one real chart | — |

### Simulation method — hybrid, one model

Closed-form lognormal for the book-wide ranking pass; Monte Carlo for the single-client detail view.
The constraint that makes this safe: **both paths share one calibration** — the same `μ_L`, `σ_L`
derived from the same portfolio moments — so neither can drift from the other. A test asserts
`|analytic − MC| < tolerance`. Two evaluation methods, one model — not two engines that must be kept
in sync.

Determinism (PRD metric M4): `seed = hash(snapshot_id, config_fingerprint)`. Same inputs → bit-identical output.

> **Amended 2026-08-21 (TICKET-1 planning).** An earlier version of this section claimed the analytic
> path was the *exact* closed form of the process MC samples, agreeing "by construction." That holds
> only with no contributions. With ongoing contributions (SIPs — decided at TICKET-1's planning gate),
> terminal wealth is a **sum of lognormals, which has no closed form**. The analytic path is therefore
> a **moment-matched lognormal approximation** fitted to exact mean and variance. Spike S2 measures
> that approximation error rather than assuming it away; the zero-contribution case remains exact and
> is separately tested.

### Data model (shape only)

| Entity | Shape | Note |
|---|---|---|
| `goals` | investor 1→N; target amount, target date, priority, contribution | MVP ranks on the **primary goal only**; schema supports many so multi-goal needs no rework |
| `assumption_sets` | versioned container — `effective_from`, `superseded_by_id`, `created_by`, `is_active` | **Mirrors the `rule_configs` versioning pattern deliberately** |
| `assumption_entries` | per asset class: expected return, volatility | Correlation matrix stored as JSON on the set (4×4 — a table is over-engineering) |
| `goal_projections` | per `(analysis_run, goal)`: P(goal), median, p5, p95, method, seed, assumption_set version | The persisted artifact that makes before/after comparison work |
| `candidate_pricings` | per `(analysis_run, finding)`: the move, ΔP, rank | Links a priced action back to the rule that found it |
| **No ranking table** | The queue is a **read-time ordering** over persisted projections | Avoids a staleness problem; ordering weights come from the existing `scoring_settings` |

**Assumptions get their own entity, not a row in `rule_configs`.** `rule_configs` is keyed by
`rule_code`; assumptions are per-asset-class and global. Forcing them in would invent a fake rule and
corrupt the resolver. They mirror the versioning *pattern* without sharing the *table*.

**The fingerprint is extended to cover assumptions and goal inputs.** This is the one change to
existing code, and it's the linchpin: it's what makes changing a return assumption produce a new run
that `compare_analysis_runs` can diff — the demo's closing scene.

### Boundaries & contracts

- **`BaseRule.evaluate` signature does not change.** Goal context never enters a rule. This protects
  the three rules still to be written, the one that exists, and `test_engine.py`. Rules stay ignorant
  of goals; the second pass consumes their output.
- **Engine purity holds.** New `app/engine/scenario/` takes plain dataclasses, returns plain results,
  touches no ORM session — same discipline as `metrics/` and `scoring/`.
- **`whatif.py` finally gets implemented** as pure move-application: `PortfolioContext + Move →
  PortfolioContext`. One function serves both candidate pricing and the advisor's interactive
  simulator. It was always meant to work this way; it was just never written.
- **Decimal ↔ float boundary.** Money is `Decimal` everywhere in this codebase; simulation is
  float64. Conversion happens at the scenario-engine boundary only, and results round to Decimal for
  storage and display. Getting this wrong silently corrupts every rupee figure.
- **Auth: JWT held client-side, CORS to FastAPI.** A **known deviation** from the README's httpOnly-
  cookie + BFF posture, taken for time. Recorded, not hidden.
- **Admin-only writes on assumption sets**, audit-logged on the same path as rule config writes.
- **New API surface:** goals CRUD · assumption sets CRUD + activate · book triage queue · per-client
  projection + candidates. Designed frontend-agnostic so UI work can proceed in parallel.
- **Batch is a synchronous fan-out** over the advisor's book. No Celery, no Redis, no queue
  infrastructure — the demo book is tens of investors, not thousands.

---

## Missing pieces

Everything the approach needs that does not exist yet:

**Backend** — 3 rules (`IDLE_CASH`, `ASSET_ALLOCATION_MISMATCH`, `SINGLE_STOCK_CONCENTRATION`) ·
scenario engine · `whatif.py` · candidate generation from findings · triage/batch service ·
goals + assumptions domain (models, migrations, services, admin routes) · fingerprint extension ·
**all four seed scripts** (currently 0 bytes — there is no demo data at all)

**Test harness** — `conftest.py` is empty, so the 8 existing test files almost certainly don't run.
Recommendation: **do not revive the API test suite.** Stand up only what protects the risky new
maths — engine unit tests, the analytic↔MC agreement test, and the determinism assertion.

**Frontend — the whole thing.** Four screens: login · advisor queue (the hero) · client detail
(probability, distribution, priced candidates, insight cards) · admin assumptions with re-run and
before/after. This is the single largest unbuilt surface and the most likely thing to run out of
clock.

---

## Spikes & experiments

**S1 — Does goal ranking diverge from severity ranking?** *(blocking; PRD Q1)*
The hypothesis dies here if not. Build before any UI work.
- **Spike:** seed ~15 investors with varied goals/horizons, compute both orderings, diff the top 5. **Timebox: 2h**
- **Decision rule:** ≥2 of top 5 differ → build the goal layer. ~0 divergence → severity was already a sufficient proxy; ship the rules demo instead.

**S2 — Do the analytic and Monte Carlo paths agree?**
- **Spike:** same inputs through both, sweep horizons and volatilities. **Timebox: 1h**
- **Decision rule:** within tolerance → keep hybrid, lock the test in. Systematic divergence → drop analytic, run MC everywhere.

**S3 — Is the concentration premium sane, and is the ranking stable?** *(blocking; PRD Q2)*
The most questionable modelling choice, and the one a judge is most likely to probe.
- **Spike:** sweep `k`; check ΔP ordering matches intuition; re-run the book under low/base/high assumptions. **Timebox: 2h**
- **Decision rule:** sensible ordering and stable top-5 → ship ranked. Top-5 churns under plausible assumptions → **present an at-risk set with bands, not a ranked list.** That changes the product's output shape, so it must be learned early, not on stage.

---

## Open questions

- [ ] **Ranking weights** — the blend of goal risk × recoverability × value × staleness. Reuses `scoring_settings`; the actual weights are guesses until S1 data exists.
- [ ] **Clients with no goal** (PRD Q3) — architecture supports an unranked section; the product call isn't made.
- [ ] **Unreachable goals** (PRD Q4) — a client no move can save: top of queue or bottom? Opposite answers, both defensible.
- [ ] **Correlation matrix origin** — admin-entered, or a fixed defensible default? Fewer numbers to defend argues for a seeded default the admin can override.
- [ ] **Contribution modelling** — are ongoing SIPs part of the projection? Materially changes P(goal) and needs a field at goal capture if yes.
- [ ] **Frontend ownership** — with two contributors and zero frontend files, who builds four screens in 48 hours is a scheduling risk, not a technical one.
- [ ] **Presentation format** (PRD Q5) — point estimate vs band. S3 may force the answer.

---

## Deferred to post-MVP

The optimizer · ML-estimated returns · tax and transaction-cost engines · factor and look-through
exposure · sector-level assumptions · multi-goal earmarking · the investor-facing surface · the
monitoring engine · rules 5–11 · Celery/Redis · reviving the API test suite.
