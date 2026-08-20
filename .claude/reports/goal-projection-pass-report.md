# Implementation Report — Goal Projection Pass + Fingerprint Extension (KEYSTONE)

**Plan**: `docs/tickets/goal-probability-triage.md` → TICKET-6 (no per-ticket plan)
**Branch**: `feature/scenario-engine-core` · **Status**: COMPLETE — *persistence written and DDL-verified but
never executed against Postgres. See Issues.*

## Summary

Wired the goal layer into the analysis run as a **second pass over an unchanged pipeline**. Rules still produce
findings exactly as before; the new pass consumes them, projects the goal under the active assumption set, prices
each candidate move, and persists both. The run fingerprint now folds in the assumption set and goal inputs — the
single change that makes an assumption edit produce a new, diffable run instead of silently reinterpreting an old
one.

**Two pure modules were extracted so the keystone is testable with no database**: `app/engine/fingerprint.py`
and `app/engine/scenario/goal_pass.py`. `analysis_service` now does only I/O around them.

## Tasks completed

| Task | File | Action |
|---|---|---|
| Fingerprint composition (pure) | `backend/app/engine/fingerprint.py` | CREATE |
| The goal pass + move serialisation (pure) | `backend/app/engine/scenario/goal_pass.py` | CREATE |
| Projection + candidate pricing tables | `backend/app/models/projection.py` | CREATE |
| `projection_status` / `projection_note` on the run | `backend/app/models/analysis.py` | UPDATE |
| Model registration | `backend/app/models/__init__.py` | UPDATE |
| Migration (2 tables, 2 columns, 5 indexes, 2 checks) | `backend/alembic/versions/b2c3d4e5f6a7_create_goal_projections.py` | CREATE |
| Response schemas | `backend/app/schemas/analysis.py` | UPDATE |
| Pipeline wiring + persistence + run detail | `backend/app/services/analysis_service.py` | UPDATE |
| Unit tests | `backend/tests/unit/test_goal_pass.py` | CREATE |

**The pipeline now reads:**

```
STEP 1-3   data, config resolution                     (unchanged)
STEP 3b    load primary goal + active assumption set   (NEW - before the fingerprint,
                                                        because they are part of it)
           compose_run_fingerprint(configs, assumptions, goal)
STEP 4-5   rules -> findings -> score -> health         (unchanged)
STEP 5b    goal pass over the SCORED findings           (NEW, pure)
STEP 7a-c  run, metrics, insights                       (unchanged + status columns)
STEP 7d    goal_projections + candidate_pricings        (NEW)
```

## Tests added

**`test_goal_pass.py` — 26 tests, all passing.**

- **Happy path** — projection with ordered percentiles, priced candidates, an eligible best move, analytic as the
  default method, Monte Carlo available for the detail view.
- **Every way it declines to produce a number (5 tests)** — no goal, no assumptions, empty portfolio, an asset
  class with no assumption. Each returns a *named status and a note*, never an exception. A parametrized test
  asserts every failure status carries an explanation.
- **Determinism** — same seed → identical probability; different seed → different simulation.
- **Fingerprint (9 tests)** — stable for identical inputs, insensitive to config *ordering* and dict key
  ordering, changes when an assumption changes, when a rule config changes, when a goal target changes;
  **unchanged when only a goal's name changes**; still composes with no goal at all; and drives a different seed
  so two runs with different return expectations cannot share one.
- **End to end on the seeded book** — all 12 investors project without error, and lowering equity 11% → 8% pushes
  essentially every client's odds down (Demo Scenario 15, asserted across the book).
- **Purity** — subprocess check that neither new module pulls in sqlalchemy, `app.models` or `app.services`.

## Validation results

| Check | Result |
|---|---|
| `compileall` on all changed modules | **pass** |
| `pytest tests/unit/test_goal_pass.py` | **26 passed** |
| `pytest tests/unit` (full) | **207 passed**, no regressions (181 prior + 26 new) |
| Alembic single head + chain | **pass** — `b2c3d4e5f6a7 ← a1b2c3d4e5f6 ← 406f2269ab2d ← …` |
| Migration DDL renders (offline `--sql`) | **pass** |
| FastAPI app builds; 39 routes resolve | **pass** |
| Engine purity | **pass** |

## Deviations from the plan

1. **`config_resolver.py` was NOT changed.** The ticket said the fingerprint lives in two places and both need
   extending. On reading it, only the run-level hash should change: `config_resolver` computes a *per-rule*
   fingerprint from that rule's params, and assumptions are neither rule-scoped nor rule-specific. Folding them
   in there would stamp the same assumption hash onto every rule's fingerprint — duplicated, misleading, and it
   would make a rule config look like it changed when only an assumption did.
2. **Two pure modules extracted rather than putting the logic in the service.** This is the significant
   deviation. Without it, none of the keystone would be testable before Postgres exists; with it, 26 tests cover
   the parts that can actually be wrong.
3. **Projection tables live in `app/models/projection.py`, not `analysis.py`.** The ticket said `analysis.py`.
   They are a distinct domain with their own relationships, and `analysis.py` is already two models long.
4. **Added `projection_status` and `projection_note` to `analysis_runs`** — not in the ticket. Without them, a
   run with no projection is indistinguishable from a run where projection *failed*, and the advisor sees a blank
   with no explanation. Both nullable, so the column addition is safe.
5. **Candidates are priced from SCORED findings, not raw ones.** A finding suppressed by
   `min_opportunity_amount` must not reappear as a recommended action — that would route around a guardrail the
   product already has.
6. **`move_json` stores Decimals as strings.** These are rupee amounts the simulator will replay; float
   round-tripping would leave the replayed move a few paise off the priced one.
7. **Removed the now-unused `hashlib` import** from `analysis_service`.
8. **Still on `feature/scenario-engine-core`** — T1–T6 all on one branch, nothing committed.

## Issues encountered

**Fingerprints are not backward-compatible.** The composition changed from
`sha256("".join(sorted(fingerprints)))` to a structured hash including the assumption and goal payloads, so the
same rule configs now produce a *different* fingerprint than before this ticket. Practically moot — no runs
exist yet — but if any had, the first re-run after deploy would look like a config change. Worth knowing before
this lands anywhere with data.

**A bug in my test harness, not the code.** The `_run` helper used `goal if goal is not None else _goal()`, so
passing `goal=None` — the exact state under test — silently got the default back and four tests failed against
correct behaviour. Replaced with an explicit `_UNSET` sentinel. Flagging it because the failure looked like a
product bug for a minute, and it is a pattern worth avoiding in the other test files.

**Nothing has touched a database.** The DDL renders and the app builds, but these are unverified until Postgres
exists:

- whether `goal_projections` / `candidate_pricings` rows actually insert
- the `insight_id` link on each candidate — it depends on the fingerprint
  `rule_code:dimension:dimension_value` matching between the insight loop and the move, which is asserted by
  construction but never observed
- that `get_analysis_run` returns the projection through the API
- that `compare_analysis_runs` shows a genuine delta after an assumption change

**First thing once a DB exists:** `alembic upgrade head` → `python -m seeds.seed_all` → run an analysis on
`DEMO-MOD-01` → change the equity assumption via the admin API → re-run → diff the two runs. That is the demo's
closing scene end to end, and it is the single highest-value integration check available.

## Ready for the next step

207 unit tests pass, no regressions, engine purity intact. Uncommitted on `feature/scenario-engine-core`
alongside T1–T5.

**T1 ✅ T2 ✅ T3 ✅ T4 ✅ T5 ✅ T6 ✅ — the keystone is in.** TICKET-7 (triage queue + book-wide fan-out) is
unblocked and is now the last backend ticket. **T8 (frontend) still has zero files** and is the only thing
between this and a demo.
