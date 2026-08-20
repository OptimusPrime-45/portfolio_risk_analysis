# Implementation Report — Goals & Assumptions Domain

**Plan**: `docs/tickets/goal-probability-triage.md` → TICKET-2 (no per-ticket plan; built from the ticket
entry plus the inherited architecture decisions)
**Branch**: `feature/scenario-engine-core` · **Status**: COMPLETE — *with DB-dependent acceptance criteria
implemented but unverified; see Issues*

## Summary

Added the two governed entities the goal layer needs: `goals` (what each investor is trying to achieve,
captured in advisor-run onboarding) and `assumption_sets` + `assumption_entries` (versioned capital-market
assumptions). Assumption writes mirror `ConfigService.create_or_version_rule_config` exactly — never update in
place, always supersede and version, always audit-log with before/after.

Also built the two **bridges to the pure scenario engine** — `AssumptionService.to_capital_market_assumptions`
and `GoalService.to_goal_context` — which are the only places the ORM meets TICKET-1's engine. That boundary is
what keeps `app/engine/scenario` importable with no database running, and it is re-asserted by a test.

## Tasks completed

| Task | File | Action |
|---|---|---|
| Goal model | `backend/app/models/goal.py` | CREATE |
| Assumption set + entry models | `backend/app/models/assumption.py` | CREATE |
| Model registration | `backend/app/models/__init__.py` | UPDATE |
| `Investor.goals` relationship | `backend/app/models/investor.py` | UPDATE |
| Migration (3 tables, 2 partial unique indexes, 6 checks) | `backend/alembic/versions/a1b2c3d4e5f6_create_goals_and_assumptions.py` | CREATE |
| Goal schemas | `backend/app/schemas/goal.py` | CREATE |
| Assumption schemas | `backend/app/schemas/assumption.py` | CREATE |
| Goal service + engine bridge | `backend/app/services/goal_service.py` | CREATE |
| Assumption service + engine bridge + fingerprint payload | `backend/app/services/assumption_service.py` | CREATE |
| Goal routes (advisor) | `backend/app/api/v1/routes/goals.py` | CREATE |
| Assumption routes (admin) | `backend/app/api/v1/routes/admin/assumptions.py` | CREATE |
| Router registration | `backend/app/api/v1/router.py` | UPDATE |
| Unit tests | `backend/tests/unit/test_goals_assumptions.py` | CREATE |

**New endpoints (7):**

```
GET    /api/v1/investors/{id}/goals
POST   /api/v1/investors/{id}/goals
PUT    /api/v1/investors/{id}/goals/{goal_id}
DELETE /api/v1/investors/{id}/goals/{goal_id}      (soft delete)
GET    /api/v1/admin/assumptions
GET    /api/v1/admin/assumptions/active
PUT    /api/v1/admin/assumptions                    (creates version N+1)
```

## Tests added

**`test_goals_assumptions.py` — 26 tests, all passing.** Deliberately DB-free, covering the three things that
can be wrong without a database:

- **Schema validation at the edge** — past/today target dates, non-positive targets, negative contributions,
  duplicate asset classes, malformed correlation keys, out-of-range correlations, correlations referencing an
  asset class with no entry, negative volatility, empty entry list.
- **Engine bridges** — horizon rounding (including that 11 months does not collapse to zero and report
  certainty), goal → `GoalContext`, contribution schedule length, assumption set → `CapitalMarketAssumptions`,
  order-insensitive correlation lookup, and that a *missing* correlation raises rather than defaulting.
- **Fingerprint payload** — stable for identical input, and **changes when the equity return or `k` changes**.
  This is the linchpin TICKET-6 depends on: without it, the demo's closing scene silently reuses the old run.
- **End to end** — ORM-shaped assumption set + ORM-shaped goal, through the bridges, produce a real projection.
  Plus `test_lowering_equity_return_lowers_probability`, which asserts the demo's closing scene directly.

## Validation results

| Check | Result |
|---|---|
| `compileall` on all new/changed modules | **pass** |
| Router registration — all 7 endpoints resolve | **pass** (39 routes total) |
| Alembic single head + chain | **pass** — `a1b2c3d4e5f6 ← 406f2269ab2d ← 3c22ce216bb9 ← 54694034220d ← None` |
| Migration DDL renders (offline `--sql`) | **pass** — both partial unique indexes emit correct `WHERE` clauses |
| `pytest tests/unit/test_goals_assumptions.py` | **26 passed** |
| `pytest tests/unit` (full) | **67 passed**, no regressions (41 prior + 26 new) |
| Scenario engine purity still holds | **pass** |

## Deviations from the plan

1. **Same branch as TICKET-1, not a new one.** TICKET-1's work is uncommitted, and I don't commit without being
   asked. Per the skill's "already on a feature branch → use it", T2 went onto `feature/scenario-engine-core`.
   **Consequence:** these two tickets will land as one PR unless they're split before `piv-create-pr`.
2. **Direct session queries in services, no repository class.** `investor_repo.py` is 0 bytes and
   `investor_service` queries directly, so both patterns exist in this codebase. Followed the one that matches
   an equivalent domain service rather than the config layer's repository.
3. **Added DB-level constraints the ticket didn't specify** — 6 CHECK constraints, and two partial unique
   indexes: one active primary goal per investor, and at most one active assumption set. The second matters:
   the engine must never have to guess which assumptions produced a number.
4. **`AssumptionService.fingerprint_payload()` added** — not in the ticket. TICKET-6 must fold assumptions into
   `config_fingerprint`, and the stable serialisation belongs next to the model it describes. Tested here so
   TICKET-6 inherits it working.
5. **Goal writes are audit-logged too.** The ticket only required it for assumption writes. Goals are
   client-affecting data on the same governance surface, and `AuditService.log_action` made it nearly free.
6. **Correlations stored as strings in JSONB** (`{"equity|debt": "0.15"}`). `Decimal` is not JSON-serialisable,
   and storing floats would introduce drift into a number the product promises is reproducible.
7. **No `gen_random_uuid()` server default.** My first draft had one; existing migrations generate UUIDs
   Python-side via the ORM default, so I removed it to match rather than introduce a divergence that would also
   have added a `pgcrypto` availability assumption.

## Issues encountered

**1. A real bug in my own code, caught before it shipped.** The first version of
`create_or_version_assumption_set` inserted the new active set and *then* deactivated the old one. Because
`uq_assumption_sets_single_active` is a partial unique index checked per statement, two active rows would exist
momentarily and the insert would fail — a failure that only appears against a real Postgres, never in a DB-free
test. The outgoing set is now deactivated and flushed first, with the ordering constraint documented in-code.

**2. Four declared dependencies were not installed** in this environment: `email-validator`, `asyncpg`,
`passlib`/`bcrypt`/`python-jose`/`python-multipart`, and `alembic`. All are in `requirements.txt`; none were
present. I installed them to validate imports. **Anyone setting up fresh needs `pip install -r requirements.txt`
— the environment had drifted from the manifest.**

**3. No database, and no `.env`.** `settings` requires `DATABASE_URL` and `JWT_SECRET_KEY`, neither of which
exists, so route imports were validated with inline dummy env vars (nothing written to disk). **This means four
acceptance criteria are implemented but NOT verified end to end:**

- Editing an assumption creates a new version and the old row survives
- Every assumption write lands in `audit_logs` with before/after
- An advisor calling an assumption write route gets 403 *from the API*
- One primary goal per investor resolves unambiguously

They are enforced structurally — `require_admin` on every assumption write route, `AuditService.log_action` on
the same path as config writes, the partial unique index plus a service-level 409 guard — and the DDL renders
correctly. But structural enforcement is not the same as a passing integration test, and I'd rather say so than
imply coverage that doesn't exist. **First thing to do once a database is available: apply the migration and
exercise these four paths.**

**4. Pre-existing, unchanged:** `pytest.ini` sets `asyncio_mode = auto` without `pytest-asyncio` installed,
warning on every run. Harmless for sync unit tests; it will bite whoever revives the API tests in TICKET-5.

## Ready for the next step

67 unit tests pass, no regressions, scenario-engine purity intact. Changes uncommitted on
`feature/scenario-engine-core`, alongside TICKET-1.

**Unblocks:** TICKET-5 (seeds can now create goals and a default assumption set) and — together with TICKET-1 and
TICKET-4 — TICKET-6.
