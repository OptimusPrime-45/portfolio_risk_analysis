# Implementation Report — Demo Hardening

**Plan**: `docs/tickets/goal-probability-triage.md` → TICKET-11
**Branch**: `feature/scenario-engine-core` · **Status**: **PARTIAL** — everything buildable is built; the central
acceptance criterion is blocked on database credentials. See *Blocked*.

## Summary

Built the demo-hardening tooling: a preflight check that names which layer is broken, a one-command idempotent
reset, a written run sheet, the missing `.env.example`, and fixes for two real demo-path defects the audit
surfaced.

**What is NOT done: running the demo end to end, twice, from a clean database.** That is TICKET-11's headline
criterion and it cannot be faked. PostgreSQL 18 is installed and running on this machine, but it requires a
password I do not have and will not guess.

## Tasks completed

| Task | File | Action |
|---|---|---|
| Backend environment template (did not exist) | `backend/.env.example` | CREATE |
| Preflight check — 9+ checks with named failures | `backend/scripts/preflight.py` | CREATE |
| One-command idempotent reset | `backend/seeds/reset_demo.py` | CREATE |
| `status` on the fetch hook | `frontend/src/lib/use-api.ts` | UPDATE |
| Empty-state fix on the admin screen | `frontend/src/app/(app)/admin/assumptions/page.tsx` | UPDATE |
| Demo run sheet | `docs/demo-script.md` | CREATE |

## Two real defects found and fixed

**1. A fresh database made the admin screen look broken.** With no assumption set seeded,
`GET /admin/assumptions/active` returns 404 and the page rendered a **red error box**. That is an empty state
with a next step, not a failure — and "clean install looks broken" is the worst possible first impression. The
fetch hook now exposes the HTTP status so a page can tell "nothing here yet" from "this broke", and the screen
renders guidance plus a *Check again* button.

**2. There was no `.env.example`.** "Run it from clean" silently depended on already knowing which environment
variables existed. Now documented, including the `CORS_ORIGINS` variable T8 introduced.

## The preflight check

`python -m scripts.preflight` — runs green through the whole pure stack even with the database down, and reports
the database failure precisely:

```
Configuration
  [PASS] Settings load                          env=development
  [PASS] CORS origins configured                ['http://localhost:3000']
  [PASS] Declared dependencies installed

Pure engine (no database required)
  [PASS] Rule plugins registered                4 rules
  [PASS] Scenario engine produces a projection  P(goal)=0.6238
  [PASS] Scenario 1 sector concentration        Rs.240000.00
  [PASS] Scenario 2 idle cash                   Rs.220000.00
  [PASS] Scenario 3 allocation mismatch         Rs.660000.00
  [PASS] Scenario 4 single holding              Rs.320000.00

Database
  [FAIL] Database reachable
         InvalidPasswordError: password authentication failed for user "postgres"
         Check DATABASE_URL in .env and that Postgres is running.
```

With a database it additionally checks: migrations at head, seed present with counts, **exactly one active
assumption set**, analysis runs exist, and projections were produced (catching the case where runs exist but
every one recorded `projection_status != success`).

## Audit results

**Page states** — all four data screens now handle loading, error and empty. `/login` and `/` have no
collections and legitimately need no empty state.

| Page | loading | error | empty |
|---|---|---|---|
| `/queue` | ✅ | ✅ | ✅ |
| `/clients` | ✅ | ✅ | ✅ |
| `/clients/[id]` | ✅ | ✅ | ✅ |
| `/admin/assumptions` | ✅ | ✅ | ✅ *(fixed)* |

**Phrasing invariants** — all pass, all greppable:

- no occurrence of "optimal" anywhere in `src/`
- no `Sell`/`Buy` directives in rendered JSX
- the "not investment advice" disclaimer is present in the shell, so it travels with every screen

**Rupee and rounding** — covered by tests rather than by eye: the four mandated figures render as `₹2.40L`,
`₹2.20L`, `₹6.60L`, `₹3.20L`, Indian lakh/crore grouping is asserted against `8,40,000`, and probability changes
render in **points** not percent.

## Validation results

| Check | Result |
|---|---|
| `python -m scripts.preflight` (no DB) | **9 pass, 1 fail** — the fail is the database, correctly named |
| `python -m seeds.reset_demo` without `--force` | **refuses**, prints the target, exits 1 |
| `pytest tests/unit` | **229 passed** |
| `npx tsc --noEmit` | **pass** |
| `npm run build` | **pass** |
| `npm test` | **21 passed** |
| Page-state audit | **4/4 data pages complete** |
| Phrasing invariants | **3/3 pass** |

## Blocked — the one thing that is not done

**AC: "Full demo runs end to end twice from a clean database with zero manual intervention."**

PostgreSQL 18 is installed and the `postgresql-x64-18` service is **running** on `localhost:5432`. It rejects
connections without a password, there is no `.pgpass` and no `PG*` environment variables, and I did not attempt
to guess credentials.

Everything needed to complete this is written and waiting:

```bash
cd backend
cp .env.example .env          # set DATABASE_URL to a database you own
python -m seeds.reset_demo --force
python -m scripts.preflight
```

**Unverified until that runs** — and this is the accumulated risk from all eleven tickets, in one list:

- Whether the two migrations apply cleanly to an empty database
- Whether the partial unique indexes behave (`one active primary goal per investor`, `single active assumption set`)
- Whether `seed_all` is genuinely idempotent on a second run
- Whether the flush-ordering fix in `AssumptionService` actually avoids the unique-index violation
- Whether `goal_projections` / `candidate_pricings` insert, and whether `insight_id` links correctly
- Whether the batch fan-out completes over the seeded book, and whether `BatchRun` survives the inner commits
- Whether the triage queue's joins and advisor scoping return what the unit tests predict
- Whether any screen's layout survives twelve real rows and long client names

Every one of these is written and unit-tested in isolation. **None of them have met each other.**

## Deviations from the plan

1. **Status is PARTIAL, not COMPLETE.** The ticket's headline criterion requires a database. Marking this
   complete would misrepresent what was verified — and T11's entire purpose is to stop the demo failing on stage.
2. **Added `scripts/preflight.py`** — not in the ticket. The ticket asks for a demo that works twice; a check
   that names the broken layer is worth more than a checklist someone follows by hand.
3. **`reset_demo.py` drops the schema rather than running `alembic downgrade base`.** Downgrade only unwinds what
   the migrations created; a drifted schema would survive and collide on the way back up. Dropping is the only
   genuinely idempotent reset.
4. **`--force` is mandatory on the reset.** It is destructive, and this is the sort of command that gets run from
   the wrong terminal.
5. **`.env.example` added for the backend** — strictly a T8-era gap, but it blocks "run from clean", which is
   this ticket.
6. **Still on `feature/scenario-engine-core`** — T1–T11 on one branch, nothing committed.

## Issues encountered

**The Docker daemon is not running**, so spinning up a throwaway Postgres was not an option either. The local
Postgres 18 service is the only database on the machine.

**I deliberately did not try common passwords.** Guessing credentials against a service on someone's machine is
not something to do unprompted, even locally, and even when it would unblock useful work.

**SQLite is not a substitute.** The schema uses `JSONB`, native `UUID`, and partial unique indexes with `WHERE`
clauses. Running against SQLite would have produced a green result that proves nothing about the real target —
worse than an honest gap.

## Ready for the next step

Everything buildable is built and green: 229 backend tests, 21 frontend tests, clean build and type-check, both
audits passing.

**To finish TICKET-11, I need a database I can connect to.** Once `backend/.env` points at one, the remaining
work is a single sequence — `reset_demo --force` → `preflight` → walk `docs/demo-script.md` → repeat — and it is
the only thing standing between this project and a verified end-to-end demo.
