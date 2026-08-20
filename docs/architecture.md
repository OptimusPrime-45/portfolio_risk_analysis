# Architecture

Implementation notes for the PS-03 Investor Portfolio Risk & Opportunity Engine.
The product spec lives in [`new_readme.md`](../new_readme.md); this document
records **how the spec was actually built** and the decisions taken where the
spec left room.

---

## 1. The one rule that shapes everything

> Every number on screen must be reproducible from `(snapshot_id, rule_config_id)`.

That single constraint drives four structural choices:

| Constraint | Mechanism |
|---|---|
| Reproducible numbers | The engine is **pure** — no ORM, no clock, no I/O |
| Reproducible inputs | Snapshots are **immutable**; new data is a new snapshot |
| Reproducible thresholds | Config is **versioned and fingerprinted** per run |
| Stable advisor state | Insights carry a **fingerprint** across re-runs |

---

## 2. Layering

```
API layer        FastAPI routers · auth/role/ownership guards
   │                 depends on ↓ only
Service layer    orchestration: DB in, engine call, DB out
   │                 depends on ↓ only
Engine           pure functions over dataclasses  ← unit-testable, no DB
   │
Data access      SQLAlchemy 2.0 async · Alembic
```

The hard rule is **`app/engine/**` never imports SQLAlchemy or FastAPI**. It
receives `PortfolioContext` / `InvestorContext` / `EngineConfig` dataclasses and
returns an `EngineResult`. Services own the translation in both directions.

Two things fall out of this for free:

- **Rules are unit-testable.** A golden fixture is a hand-built dataclass, not a
  database. `tests/unit/engine` runs with no database at all.
- **The what-if simulator is trivial.** Mutate a copy of the context, run the
  same pipeline, diff the two `EngineResult`s. No parallel "simulation engine"
  can drift from the real one, because there is only one engine.

### Shared contracts

`app/core/constants.py` and `app/engine/contracts.py` are the two files every
layer imports and no layer may fork. Enums are declared once; the frontend
mirrors their **values** in `frontend/types/enums.ts`.

---

## 3. The analysis pipeline

```
raw holdings
   │  normalise      derive weight/gain/return, apply taxonomy, flag data quality
   ▼
   │  aggregate      slices by asset_class · sector · instrument · sub_category · amc
   ▼
   │  resolve        5-level scope precedence, key-level merge → config_fingerprint
   ▼
   │  evaluate       registry iterates enabled rules → RuleFinding[]
   ▼
   │  suppress       below min_opportunity_amount → retained, flagged, not shown
   ▼
   │  score          priority_score → severity band → health deduction
   ▼
   │  explain        hydrate templates → explanation_text, suggested_action, evidence_json
   ▼
EngineResult → persisted as analysis_run + insights + portfolio_metrics
```

### Determinism

`EngineResult.scored` is ordered by severity rank desc → priority_score desc →
affected_amount desc → rule_code. Ties never reorder between runs, so a
before/after comparison diffs cleanly.

---

## 4. Decisions taken where the spec was open

These were genuine forks in the road. Recording them because the reasoning is
not recoverable from the code alone.

### 4.1 `Unclassified` is a data-quality signal, not an insight

Mutual funds have no sector and direct equities have no AMC, so both land in an
`Unclassified` bucket. On a realistic portfolio that bucket is often the
*largest* slice — on the Demo-1 portfolio it is ~43%, larger than the 42%
Financial Services exposure the demo exists to headline.

**Decision:** rules that iterate a dimension (`SECTOR_CONCENTRATION`,
`AMC_CONCENTRATION`) skip the `Unclassified` bucket entirely. The denominator
stays total portfolio value — the spec's 42%-of-₹20L arithmetic depends on that —
but absence of data never becomes a concentration finding. The unclassified
share surfaces through `DataQualityFlags` as the count banner section 17 asks
for.

### 4.2 `IDLE_CASH` binds against the larger threshold

`idle_cash_amount` (₹2,00,000) and `idle_cash_pct` (8%) can both trip at once and
disagree about how much cash is actually excess.

**Decision:** the rule **fires** if either threshold is exceeded, but the
affected amount is always measured against `max(amount_threshold, pct_threshold)`.
On the Demo-2 portfolio (₹21,00,000 with ₹4,20,000 cash) that is
max(₹2,00,000, ₹1,68,000) = ₹2,00,000 → deployable **₹2,20,000**, which is the
figure the spec asserts. Binding against the smaller threshold would produce
₹2,52,000 and miss.

The losing threshold is kept in `evidence` so the explainability panel can show
both candidates and which one bound.

### 4.3 Suppressed findings are retained, not dropped

Section 17 asks that an advisor be able to ask *"why didn't this fire?"*. A
finding below `min_opportunity_amount` is therefore marked
`suppressed=True` with a `suppression_reason` and routed to
`EngineResult.suppressed` — it is excluded from the action queue but survives in
the run log. The Demo-3 portfolio deliberately produces one (a ₹10,000
single-stock excess against a ₹25,000 floor) so the behaviour is demonstrable.

### 4.4 `total_amount_at_risk` de-duplicates by holding

A holding can be named by both a single-stock finding and a sector finding.
Summing `affected_amount` across insights would double-count it and inflate the
book-level number an advisor reads first. Run totals therefore de-duplicate via
`insight_holdings` attribution, per section 17.

### 4.5 Health-score deductions are capped per rule

Ten low-severity findings at 3 points each would take 30 points off a
fundamentally sound portfolio. Each `rule_code` contributes its deduction **once**,
so the score reflects distinct problems rather than finding volume.

### 4.6 A failing rule degrades, it does not abort

A rule that raises is caught, recorded in `EngineResult.rule_errors[code]`, and
the run continues. One bad plug-in must not cost the advisor the other nine
rules' output.

### 4.7 Ownership violations return 404, not 403

`require_investor_access` returns *not found* when an advisor reaches for a
client outside their book. A 403 would confirm the client code exists, letting
one advisor enumerate another's book.

### 4.8 Money is `Decimal` end to end

Every monetary and percentage value is `Decimal` in Python and `Numeric` in
Postgres — never `float`. The acceptance bar is "affected_amount correct to the
rupee", and binary floating point cannot meet it.

---

## 5. Configuration resolution

Five scopes, merged **key by key** rather than object by object, least specific
first:

```
global  →  risk_category  →  segment  →  advisor  →  investor
```

Key-level merging is what lets an investor override change only
`max_sector_pct` while still inheriting `max_single_instrument_pct` from their
risk category. `ResolvedConfig.param_sources` records the winning scope per key,
which is what the UI renders as *"threshold source: risk_category:moderate"*.

### Fingerprinting

`config_fingerprint` is a SHA-256 over the canonicalised resolved set — all rule
params, priority weights, minimum amounts and scoring settings. Canonicalisation
(`app/utils/hashing.py`) sorts keys and normalises `Decimal`/`float` so
`0.30000000000000004` can never produce a different hash from `0.3`.

Change a threshold → new fingerprint → new run → the before/after comparison in
Demo Scenario 5 is a diff of two runs, not a recomputation.

---

## 6. Insight lifecycle

`insight_fingerprint = rule_code:dimension:dimension_value`

On re-run, a finding with a fingerprint matching an insight the advisor already
acknowledged, snoozed or dismissed inherits that state instead of resurfacing as
new. Insights from the prior run that no longer fire are marked `resolved`;
insights replaced by a newer run are `superseded`. Without this, every threshold
tweak would re-noise the entire action queue.

---

## 7. Immutability and governance

- **Snapshots** are never mutated. Re-ingesting demotes `is_latest` on the prior
  snapshot and inserts a new one; a partial unique index enforces one live
  snapshot per portfolio.
- **Rule configs** are never destructively updated. A threshold write inserts a
  new version and chains the old row via `superseded_by_id`.
- **Rule definitions** referenced by historical insights are soft-deleted only.
- Every config write and every insight dismissal lands in `audit_logs` with
  before/after JSON.

---

## 8. Frontend

Next.js 16 App Router. Route groups `(auth)` / `(advisor)` / `(admin)` carry
their own shells and guards.

- **The API is the source of truth for authorisation.** `proxy.ts` (Next 16
  renamed `middleware.ts`) redirects on role for UX only; every endpoint
  re-checks server-side.
- The JWT lives in an **httpOnly cookie**. `app/api/[...proxy]/route.ts` is a
  thin BFF that injects it as a bearer token, so the token is never readable
  from client JavaScript.
- Money formatting is mirrored between `backend/app/utils/money.py` and
  `frontend/lib/format.ts` — Indian 2-digit grouping, lakh/crore compaction —
  so a value rendered in a PDF and the same value on screen read identically.

---

## 9. Testing strategy

| Layer | Tool | What it proves |
|---|---|---|
| Engine | pytest, no DB | Golden fixtures reproduce the spec's rupee figures exactly |
| Config resolver | pytest | Precedence, key-level merge, fingerprint stability |
| Services | pytest + async session | Carry-forward, versioning, snapshot immutability |
| API | httpx ASGI transport | Role and ownership enforcement at the boundary |

The engine tests are the load-bearing ones: they assert
`affected_amount == Decimal("240000")` to the rupee, not "approximately".
