# Implementation Report — Triage Queue + Book-Wide Fan-Out

**Plan**: `docs/tickets/goal-probability-triage.md` → TICKET-7 (no per-ticket plan)
**Branch**: `feature/scenario-engine-core` · **Status**: COMPLETE — *query layer written but never executed
against Postgres. See Issues.*

## Summary

Built the screen the product exists for: `/triage-queue`, ranking an advisor's book by **recoverable goal risk**
instead of breach severity, computed at read time over the projections TICKET-6 persists. Implemented the empty
`batch_service.py` as a synchronous book-wide fan-out — no Celery, no Redis.

**`/action-queue` is untouched.** Both orderings are live at once, deliberately: comparing them over the same
book is the product's central claim, and replacing severity in place would have destroyed the comparison.

## Tasks completed

| Task | File | Action |
|---|---|---|
| Ranking logic (pure) | `backend/app/engine/triage.py` | CREATE |
| Queue assembly + scoping | `backend/app/services/triage_service.py` | CREATE |
| Synchronous book fan-out | `backend/app/services/batch_service.py` | CREATE (was 0 bytes) |
| Response schemas | `backend/app/schemas/triage.py` | CREATE (was 0 bytes) |
| Triage endpoint | `backend/app/api/v1/routes/triage_queue.py` | CREATE |
| Batch endpoints | `backend/app/api/v1/routes/batch.py` | CREATE (was 0 bytes) |
| Router registration | `backend/app/api/v1/router.py` | UPDATE |
| Unit tests | `backend/tests/unit/test_triage.py` | CREATE |

**New endpoints (42 routes total):**

```
GET  /api/v1/triage-queue          ranked by recoverable goal risk
POST /api/v1/batch/analyse         re-analyse a book (my_book | firm)
GET  /api/v1/batch/{id}
GET  /api/v1/action-queue          UNCHANGED - the original severity ordering
```

## The ranking

```
goal_risk   = 1 - P(goal)                        how far off track
recoverable = best ELIGIBLE delta-P / 10pp        how much is fixable
value       = portfolio value / normalisation cap how much is at stake

triage_score = 100 * (0.50*goal_risk + 0.30*recoverable + 0.20*value)
```

Run over the seeded book, the queue an advisor would open on:

```
 #  client          score  P(goal)  breaches
 1  DEMO-CONS-02    49.66   0.0429     0     <- severity is blind to this client
 2  DEMO-MOD-04     48.49   0.0702     0     <- severity is blind to this client
 3  DEMO-CONS-03    46.20   0.1480     0     <- severity is blind to this client
 4  DEMO-CONS-01    44.29   0.1942     1
 5  DEMO-AGG-03     40.40   0.2640     0     <- severity is blind to this client
 ...
12  DEMO-MOD-06     12.40   0.8120     0
```

**The top three clients breach nothing at all.** The severity queue scores them zero and says nothing about any
of them. That is the epic's claim, running.

## Tests added

**`test_triage.py` — 22 tests, all passing.**

- **Components** — goal risk as the complement of probability, recoverability normalised against 10pp and
  clamped, value normalised against the admin cap and clamped, zero-cap guard, and the weighted blend asserted
  against a hand-computed 44.00.
- **Unranked clients (4 tests)** — a client with no projection comes back `is_ranked=False` with a reason, *not*
  scored zero. Reason preserved, never dropped, always sorted after ranked clients.
- **Ordering (6 tests)** — more at-risk ranks higher; recoverability breaks ties at equal risk; **an
  unrecoverable client still ranks high** (PRD Q4 — they need a conversation, not a trade); **portfolio value
  does not dominate**, so the queue cannot silently become an AUM sort; deterministic; empty book returns empty.
- **The claim, asserted** — rank the seeded book and require that **at least two of the top five breach nothing**,
  with an explicit failure message saying the goal layer has stopped adding information over the rules engine if
  it ever regresses.
- **Purity** — subprocess check that `app.engine.triage` pulls in no ORM.

## Validation results

| Check | Result |
|---|---|
| `compileall` on all new modules | **pass** |
| `pytest tests/unit/test_triage.py` | **22 passed** |
| `pytest tests/unit` (full) | **229 passed**, no regressions (207 prior + 22 new) |
| FastAPI app builds; 42 routes; both queues live | **pass** |
| Engine purity | **pass** |

## Deviations from the plan

1. **Ranking weights are named constants, not read from `scoring_settings`.** The ticket said to take weights
   from there, but `weight_breach` / `weight_amount` / `weight_rule` mean *breach magnitude*, *rupees affected*
   and *rule importance* — none of which is goal risk or recoverability. Mapping them across would have been a
   pun, not reuse, and would make the admin screen lie about what it controls. **The
   `amount_normalisation_cap` IS reused**, because it means exactly the same thing in both places. The weights
   are documented in-module as guesses pending spike S1 data, which the architecture already flagged as an open
   question.
2. **The fourth ranking dimension — time since last contact — is NOT implemented.** Nothing in the schema records
   when an advisor last spoke to a client. Deriving it from insight timestamps would measure *activity*, not
   contact, and a ranking that quietly measures the wrong thing is worse than one that measures less. Documented
   in-module.
3. **Pure `app/engine/triage.py` extracted**, so the ranking is testable without a database — the same split
   that made TICKET-6 verifiable.
4. **`unranked` is a separate list in the response, not a flag on one list.** "We cannot assess this client" and
   "this client is fine" must never look the same on screen (PRD M6).
5. **Ineligible moves are excluded in the query**, not filtered in the UI. A move that raises volatility must
   never reach the client as the recommended action, and leaving that to the frontend would make it one careless
   render away from being wrong.
6. **Latest-run-per-investor resolved in Python, not with a window function.** A demo book is tens of clients and
   the obvious version is easier to verify than a `DISTINCT ON`. Noted in-module as wanting a lateral join at
   firm scale.
7. **Batch schemas live in `schemas/triage.py`** rather than a separate file — they are two small models
   consumed by the same feature.
8. **Still on `feature/scenario-engine-core`** — T1–T7 all on one branch, nothing committed.

## Issues encountered

**`run_analysis` commits internally, which shapes the batch design.** Each client's analysis commits its own
transaction, so the `BatchRun` row is detached by the time the loop finishes and has to be re-fetched before the
summary is written. Two consequences worth stating rather than discovering later:

- A batch is **not atomic**. If it fails halfway, the clients already analysed keep their new runs. That is the
  behaviour I want (progress is preserved, and a re-run is idempotent in effect), but it is a property, not an
  accident.
- A failure on one client is **recorded in `summary_json.failures` and the fan-out continues**. Losing an entire
  book run because one portfolio holds an unmappable instrument would be a much worse outcome than a `partial`
  run that names the client and the error.

**Caught a duplicated ranking call in my own code** — `rank_clients` was being run twice over the same inputs,
once into a dict that was never read. Removed. Harmless at demo scale, but it is exactly the kind of thing that
becomes a mystery at 200 clients.

**The whole query layer is unverified.** Ranking is well covered; none of this has run:

- advisor-vs-admin scoping actually filtering the book
- latest-run resolution picking the right run per investor
- the joins through `Portfolio` → `PortfolioSnapshot` and `GoalProjection` → `CandidatePricing`
- whether the batch fan-out completes over the seeded book
- `BatchRun` re-fetch behaving as expected after the inner commits

**First integration check once a DB exists:** `alembic upgrade head` → `seed_all` → `POST /batch/analyse` →
`GET /triage-queue` and compare against `GET /action-queue`. That single sequence exercises T1 through T7 end to
end and reproduces the table above from real data.

## Ready for the next step

229 unit tests pass, no regressions, engine purity intact. Uncommitted on `feature/scenario-engine-core`
alongside T1–T6.

**The backend is complete.** T1 ✅ T2 ✅ T3 ✅ T4 ✅ T5 ✅ T6 ✅ T7 ✅.

**T8, T9 and T10 — the entire frontend — still have zero files.** Every backend contract they need is now
stable and documented. That is the only remaining work between here and a demo, and it is the largest single
piece left.
