# Implementation Report — Seed Data + Test Harness

**Plan**: `docs/tickets/goal-probability-triage.md` → TICKET-5 (no per-ticket plan)
**Branch**: `feature/scenario-engine-core` · **Status**: COMPLETE — *seed scripts written and import-verified but
never executed; no database available. See Issues.*

## Summary

There was no demo data at all — all four seed scripts were 0 bytes. Built a 12-investor book covering the five
mandated demo scenarios plus enough goal variety for the triage ranking to mean something, along with
instruments, rule definitions, scoped configs, severity bands, scoring settings, model portfolios and a baseline
assumption set.

**The key structural choice: the demo dataset lives in one pure module (`seeds/demo_data.py`) that both the DB
writers and the test suite import.** The seed *scripts* can't be verified without Postgres; the seed *data* can.
So 66 tests push each seeded portfolio through the real engine and assert the mandated scenarios fire to the
rupee — before anyone runs a migration.

## Tasks completed

| Task | File | Action |
|---|---|---|
| Pure demo dataset (the shared source of truth) | `backend/seeds/demo_data.py` | CREATE |
| Idempotency + admin helpers | `backend/seeds/_common.py` | CREATE |
| Instrument master | `backend/seeds/seed_instruments.py` | CREATE (was 0 bytes) |
| Rule definitions, configs, bands, scoring | `backend/seeds/seed_rules.py` | CREATE (was 0 bytes) |
| Model portfolios + assumption set v1 | `backend/seeds/seed_models.py` | CREATE (was 0 bytes) |
| Advisors, investors, portfolios, snapshots, holdings, goals | `backend/seeds/seed_demo_investors.py` | CREATE (was 0 bytes) |
| One-command orchestrator | `backend/seeds/seed_all.py` | CREATE |
| Test harness | `backend/tests/conftest.py` | CREATE (was 0 bytes) |
| Seed verification | `backend/tests/unit/test_seed_data.py` | CREATE |

**One command:** `python -m seeds.seed_all` — instruments → rules → models → investors, every step idempotent.

## The seeded book

Twelve investors across two advisors. Goal probability spans **4% to 88%**:

```
 P(goal)  client          hz  findings
  0.0429  DEMO-CONS-02     5      0     <- most at risk, and severity CANNOT SEE IT
  0.0702  DEMO-MOD-04      7      0     <- likewise
  0.1480  DEMO-CONS-03     4      0     <- likewise
  0.1942  DEMO-CONS-01    10      2     Scenario 3
  0.2640  DEMO-AGG-03     11      0
  0.2987  DEMO-MOD-03      8      1     Scenario 4
  0.3815  DEMO-MOD-02      6      2     Scenario 2
  0.3871  DEMO-MOD-01     22      1     Scenario 1
  0.5779  DEMO-MOD-05     12      0
  0.7102  DEMO-AGG-02     25      0
  0.8120  DEMO-MOD-06     29      0
  0.8761  DEMO-AGG-01     20      0
```

**The three clients most likely to miss their goals breach nothing at all.** Today's severity queue scores them
zero and stays silent. That is the epic's thesis, demonstrated by the seed data rather than argued.

**Mandated scenarios, exact to the rupee (Readme §14):**

| Scenario | Investor | Expected | Result |
|---|---|---|---|
| 1 — sector concentration 42% vs 30% | DEMO-MOD-01 | ₹2,40,000 | ✅ only finding |
| 2 — idle cash ₹4.2L vs ₹2L | DEMO-MOD-02 | ₹2,20,000 | ✅ |
| 3 — conservative at 68% equity | DEMO-CONS-01 | ₹6,60,000 | ✅ |
| 4 — one holding at 31% vs 15% | DEMO-MOD-03 | ₹3,20,000 | ✅ single clean card |
| 5 — threshold 30 → 40 → 45 | DEMO-MOD-01 | insight shrinks then resolves | ✅ ₹2,40,000 → ₹40,000 → gone |

## Tests added

**`test_seed_data.py` — 66 tests, all passing.** Scenario assertions to the rupee · a parametrized check that
each investor fires *exactly* the rules its `expected_rules` field declares (drift between data and its own
documentation is how a demo quietly stops matching its script) · weights summing to 100 · `cash_balance` derived
from cash holdings rather than added to them · determinism (repeat calls byte-identical) · referential integrity
(every holding resolves to a known instrument, codes unique, configs cover all 4 rules × 3 risk categories) ·
**only implemented rules are seeded** (a definition without a plugin appears in the admin catalogue and then
silently never fires) · assumptions cover every asset class in use · model allocation targets summing to 100 with
consistent bands · goals usable, varied, and — the two that matter most — **goal probabilities spread >40 points
across the book, and >30 points across the clean portfolios alone**.

## Validation results

| Check | Result |
|---|---|
| `compileall seeds` | **pass** |
| All seed modules import; `seed_all.STEPS` resolves | **pass** |
| `pytest tests/unit/test_seed_data.py` | **66 passed** |
| `pytest tests/unit` (full) | **181 passed**, no regressions (115 prior + 66 new) |
| Engine purity | **pass** |

## Deviations from the plan

1. **Three files beyond the ticket's list: `demo_data.py`, `_common.py`, `seed_all.py`.** `demo_data.py` is the
   significant one — separating pure data from DB writers is what makes the seeds verifiable with no database,
   and it is the only reason this ticket has meaningful test coverage at all. `seed_all.py` satisfies the
   "one command reseeds from clean" criterion.
2. **12 investors, not ~15.** Four scenario portfolios plus eight clean ones. Each has to be hand-tuned to avoid
   *unintended* breaches (single-holding limits, sector limits, allocation bands, the idle-cash floor all
   interact), so more investors is real work with diminishing return. Four of the twelve were built by *scaling*
   a clean template, which preserves every percentage-based check — that is the cheap way to extend the book if
   you want more rows.
3. **Four extra debt instruments added** (`DB_DYNAMIC`, `DB_TARGETMAT`, `DB_MEDIUM`, `DB_LOWDUR`). A conservative
   investor must hold 50–70% debt under a **10%** single-holding limit, which needs at least seven debt
   positions. With four instruments it is arithmetically impossible to build a compliant conservative portfolio.
4. **Goal targets calibrated against each portfolio's median projected outcome** (ratios ~0.6× to ~1.35×), not
   picked freehand. See Issues — the first version had six of twelve clients at P ≈ 0.
5. **`conftest.py` is deliberately near-empty and the API test suite is NOT revived**, per the ticket. It
   documents what belongs there when someone does revive it, and flags the `asyncio_mode`/`pytest-asyncio`
   mismatch they will hit first.
6. **Only the four implemented rules are seeded.** Seeding definitions for the seven unimplemented ones would put
   them in the admin catalogue where they would silently never fire. Asserted by a test.
7. **Still on `feature/scenario-engine-core`** — T1–T5 all on one branch, nothing committed.

## Issues encountered

**The first version of the book was a bad demo, and only running it showed that.** With freehand targets, six of
twelve clients sat at P(goal) = 0.0000:

```
0.0000 DEMO-CONS-01 · 0.0000 DEMO-MOD-04 · 0.0001 DEMO-CONS-03 · 0.0002 DEMO-MOD-03 · 0.0004 DEMO-MOD-02
```

A queue where every client reads 0% is exactly as uninformative as one where every client reads 100% — it would
have ranked, sorted and explained nothing. The targets were simply implausible against the portfolios (₹3.5Cr in
ten years from ₹20L at ₹4L/yr). Fixed by computing each portfolio's median projected outcome and setting targets
as a ratio of it. The dataset now spans 4%–88%.

**Three portfolios I had labelled "clean" were not.** `DEMO-MOD-04` was 1pp over its equity band (suppressed, but
still wrong), `DEMO-AGG-01` tripped the aggressive idle-cash floor by exactly ₹25,000, and `DEMO-CONS-02` had
four debt funds at 16–20% each against a 10% single-holding limit. The parametrized `expected_rules` test caught
all three immediately — which is the argument for declaring intent in the data and asserting against it.

**Nothing has touched a database.** The scripts are written, compile, and import; they have never run. Unverified
until a DB exists: idempotency on re-run, the partial unique indexes from TICKET-2, FK ordering, and whether
`Holding`/`PortfolioSnapshot` accept these values. **First thing after `alembic upgrade head`: run
`python -m seeds.seed_all` twice and confirm the second run is a no-op.**

**Horizons drift with the calendar.** Goal `target_date`s are absolute, so horizons shrink as real time passes
and probabilities drift down. Fine for a demo weeks away; if this sits unused for a year, the calibration wants
revisiting.

## Ready for the next step

181 unit tests pass, no regressions. Uncommitted on `feature/scenario-engine-core` alongside T1–T4.

**Wave 1 + T5 complete.** T1 ✅ · T2 ✅ · T3 ✅ · T4 ✅ · T5 ✅. **TICKET-6 (the keystone) is fully unblocked** —
it now has an engine, goals, assumptions, rules, candidate pricing and data to run against. **T8 (frontend) still
has zero files.**
