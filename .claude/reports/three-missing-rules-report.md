# Implementation Report — The Three Missing Rules

**Plan**: `docs/tickets/goal-probability-triage.md` → TICKET-3 (no per-ticket plan; built from the ticket entry
plus the reference implementation)
**Branch**: `feature/scenario-engine-core` · **Status**: COMPLETE

## Summary

Implemented `IDLE_CASH`, `SINGLE_STOCK_CONCENTRATION` and `ASSET_ALLOCATION_MISMATCH` against the existing
`BaseRule` contract, mirroring `sector_concentration.py` in structure, `Decimal` handling and evidence payload.
Together with the rule that already existed, these four are exactly what the brief's five mandated demo
scenarios require.

**`BaseRule.evaluate` was not touched** — goals never enter a rule, per the architecture. All three rules are
registered and visible through the same import path `analysis_service` already uses, so they will execute on the
next analysis run with no service change.

## Tasks completed

| Task | File | Action |
|---|---|---|
| Idle cash opportunity rule | `backend/app/engine/rules/idle_cash.py` | CREATE |
| Single-holding concentration rule | `backend/app/engine/rules/single_stock_concentration.py` | CREATE |
| Asset allocation mismatch rule | `backend/app/engine/rules/asset_allocation_mismatch.py` | CREATE |
| Rule registration | `backend/app/engine/rules/__init__.py` | UPDATE |
| Unit tests | `backend/tests/unit/test_rules.py` | CREATE |

## Tests added

**`test_rules.py` — 24 tests, all passing.** The headline three assert the mandated demo scenarios **to the
rupee**, with the arithmetic shown in the docstring:

| Scenario | Setup | Expected | Result |
|---|---|---|---|
| **2 — Idle cash** | ₹4.2L cash, ₹2L / 10% thresholds, ₹20L portfolio | deployable **₹2,20,000** | ✅ |
| **3 — Allocation mismatch** | 68% equity vs 20–35% band, ₹20L portfolio | rebalance **₹6,60,000** | ✅ |
| **4 — Single holding** | one stock at 31% vs 15%, ₹20L portfolio | affected **₹3,20,000** | ✅ |

Plus: both-thresholds-required logic for idle cash (each direction), binding-threshold selection, the
cash-balance fallback, underweight detection, band derivation from target ± tolerance, bare-target band form,
a missing asset class treated as zero weight rather than a silent pass, uninterpretable bands skipped rather
than guessed, zero-portfolio-value guards on all three, missing-param validation, ordering by severity, and a
conformance test asserting every finding carries `evidence["why"]` and the config fingerprint.

## Validation results

| Check | Result |
|---|---|
| `compileall app/engine/rules` | **pass** |
| Registry — all four rules registered with correct `required_params` | **pass** |
| Rules visible via `analysis_service`'s import path | **pass** |
| `pytest tests/unit/test_rules.py` | **24 passed** |
| `pytest tests/unit` (full) | **91 passed**, no regressions (67 prior + 24 new) |
| Engine purity (rules + scenario, no ORM) | **pass** |

## Deviations from the plan

1. **New file `tests/unit/test_rules.py` rather than extending `test_engine.py`.** The ticket said
   `test_engine.py`. A separate file keeps the new rules' tests together and avoids a merge conflict with
   whoever is editing the existing test file in parallel — this is Wave 1, meant to run concurrently.
2. **Still on `feature/scenario-engine-core`.** T1, T2 and T3 are now all on one branch, since nothing has been
   committed yet. They will need splitting before `piv-create-pr` if you want three PRs.
3. **`IDLE_CASH` fires only when BOTH thresholds are breached** (AND, not OR). The ticket didn't specify.
   Either alone is noisy: 12% of a small portfolio is barely a lakh, and ₹3L in a ₹2Cr portfolio is a rounding
   error. Both directions are tested.
4. **Deployable amount is measured against the BINDING threshold** — `max(flat_amount, pct × value)`. Otherwise
   the rule proposes deploying cash the other threshold immediately wants back. Happens to give exactly
   ₹2,20,000 for Scenario 2, since both thresholds land on ₹2L there.
5. **Cash is read from cash-class holdings, falling back to `cash_balance`, never both.** `cash_balance` is
   *derived from* cash holdings in `ingestion_service.py:255`, so adding them would double count. Tested.
6. **`ASSET_ALLOCATION_MISMATCH` reads its bands from `params_json`.** ⚠️ **This is a contract other tickets
   depend on.** A rule only receives `(PortfolioContext, InvestorContext, ResolvedConfig)` — `model_allocations`
   rows are not passed, and the signature is fixed — so the bands must travel in config:

   ```json
   {
     "model_allocation": {
       "equity": {"min_pct": 20, "target_pct": 25, "max_pct": 35},
       "debt":   {"min_pct": 50, "target_pct": 60, "max_pct": 70}
     },
     "drift_tolerance_pp": 5
   }
   ```

   Key names deliberately match the `model_allocations` table columns so **TICKET-5 can seed it as a direct
   copy**. Omitted min/max are derived as `target_pct ± drift_tolerance_pp` (Readme §16's form); both shapes are
   tested. **TICKET-4 reads the same structure to find the move destination.**
7. **Affected amount is the distance to the nearest BAND EDGE, not to target.** That is the smallest trade which
   resolves the breach, and it is what Demo Scenario 3's ₹6,60,000 actually is (68% − 35% = 33pp on ₹20L).
   Rebalancing to *target* would have given ₹8,60,000 and missed the brief's number.
8. **`SINGLE_STOCK_CONCENTRATION` applies to any instrument, not only equities.** Readme §7.2 defines the metric
   as "max single instrument weight", and a portfolio that is 60% one debt fund is a real concentration.
   **Deliberately broader than the scenario engine's volatility premium**, which counts equity/alternate only —
   that premium models idiosyncratic market risk, this rule flags single-name dependence. Different questions.
   The difference is documented in both files so it doesn't read as an inconsistency.
9. **A band that cannot be interpreted is skipped, not guessed at.** Inventing a threshold would produce an
   insight nobody can trace back to a config, which breaks the reproducibility promise.

## Issues encountered

**One test fixture bug, caught and fixed — the rule was right.** My first Scenario 4 fixture put the remaining
69% of the portfolio in a single "diversified fund", which of course also breaches a 15% single-holding limit, so
the rule correctly returned two findings. The fixture now spreads the remainder across six 11.5% holdings, which
is what a portfolio with one dominant stock actually looks like. Worth noting because it is exactly the kind of
thing that would have looked like a rule bug under time pressure.

**Rules 5–11 remain an explicit non-goal** (`AMC_CONCENTRATION`, `LOW_DIVERSIFICATION`, `FUND_OVERLAP`,
`UNDERPERFORMING_HOLDING`, `SMALL_HOLDING_CLUTTER`, `RISK_PROFILE_MISMATCH`) — their files are still 0 bytes.
That is the agreed scope, not an oversight.

**Nothing here is verified against a database.** These are pure-engine unit tests. The rules will not fire in a
real run until `rule_definitions` and `rule_configs` rows exist for their codes — that is TICKET-5's seeding
work, and `ASSET_ALLOCATION_MISMATCH` in particular needs the `model_allocation` params structure above.

## Ready for the next step

91 unit tests pass, no regressions, engine purity intact. Changes uncommitted on
`feature/scenario-engine-core` alongside TICKET-1 and TICKET-2.

**Wave 1 status:** T1 ✅ · T2 ✅ · T3 ✅ · T4 (candidates + what-if) and T8 (frontend foundation) still open.
T8 is the longest pole and still has zero files.
