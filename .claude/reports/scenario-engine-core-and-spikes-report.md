# Implementation Report — Scenario Engine Core (pure) + Modelling Spikes

**Plan**: `.claude/plans/scenario-engine-core-and-spikes.md`
**Ticket**: TICKET-1 · **Branch**: `feature/scenario-engine-core` · **Status**: COMPLETE

## Summary

Built `app/engine/scenario/` — a pure, DB-free module that turns a portfolio, a goal and a set of
capital-market assumptions into a goal-achievement probability with its outcome distribution. One
`WealthProcess` calibrates the model; the analytic path (moment-matched lognormal) and the Monte
Carlo path both consume that single calibration, so they cannot drift apart. A concentration
volatility premium lets within-equity moves register a probability change.

All three modelling spikes ship as deterministic tests. **S1 — the gate for the entire epic —
passes: 2 of the top 5 differ between goal-ranked and severity-ranked orderings.** See *Spike
results* for the caveat on that number.

## Tasks completed

| Task | File | Action |
|---|---|---|
| Add numpy | `backend/requirements.txt` | UPDATE |
| Goal/scenario contracts | `backend/app/engine/contracts.py` | UPDATE |
| Package docstring | `backend/app/engine/scenario/__init__.py` | CREATE |
| Default assumptions + covariance inputs | `backend/app/engine/scenario/assumptions.py` | CREATE |
| Concentration premium | `backend/app/engine/scenario/concentration.py` | CREATE |
| Deterministic seeding | `backend/app/engine/scenario/seeding.py` | CREATE |
| Wealth process + exact terminal moments | `backend/app/engine/scenario/process.py` | CREATE |
| Analytic projection | `backend/app/engine/scenario/projection.py` | CREATE |
| Monte Carlo projection | `backend/app/engine/scenario/simulator.py` | CREATE |
| Unit tests | `backend/tests/unit/test_scenario.py` | CREATE |
| Spikes S1/S2/S3 | `backend/tests/unit/test_scenario_spikes.py` | CREATE |

## Tests added

**`test_scenario.py` — 30 tests, all passing.** Portfolio moments against hand-computed values ·
concentration behaviour including the zero-premium-when-compliant property (asserted as *exact*
equality) · lognormal calibration round-trip · `norm_cdf`/`norm_ppf` inverse to 1e-12 · exact
terminal moments validated against 200k-path Monte Carlo · analytic exactness with no contributions ·
determinism and seed sensitivity · edge cases (zero volatility, zero portfolio value, unreachable
target, target already met, unknown asset class, empty weights) · purity check in a subprocess.

**`test_scenario_spikes.py` — 4 tests, all passing.** S2 agreement sweep, S3a premium sweep, S3b
stability sweep, S1 rank divergence.

## Validation results

| Level | Command | Result |
|---|---|---|
| 1 — compile | `python -m compileall -q app/engine/scenario` | **pass** |
| 1 — imports | import projection + simulator | **pass** |
| 2 — unit | `pytest tests/unit/test_scenario.py -q` | **30 passed** |
| 3 — no regressions | `pytest tests/unit -q` | **41 passed** (7 pre-existing `test_engine.py` still green) |
| 4 — spikes | `pytest tests/unit/test_scenario_spikes.py -s -q` | **4 passed** |
| 5 — purity | no sqlalchemy / `app.models` / `app.services` in `sys.modules` | **pass** |

No linter/formatter is configured in this repo, so Level 1 is a compile check, as the plan specified.

## Spike results — the numbers

### S2 — analytic vs Monte Carlo: **PASS**
Worst absolute error **0.0102** across horizons {5,10,22,30} × equity vol {8%,15%,25%} ×
contributions {0, ₹1.2L}, against a 0.02 tolerance (MC standard error ≈ 0.0016 at 100k paths).
**Verdict: the analytic path is usable for book-wide ranking.** Hybrid stands.

### S3a — concentration premium: **PASS**
Premium ordering is correct for reachable goals across `k ∈ {0.1 … 1.0}`. At `k = 0.5`,
de-concentrating a 0.4-concentration portfolio moves P(goal) from 0.7174 → 0.7753 (**+5.8 points**).
`k` scales effect size, not sign — so calibration is a tuning decision, not a correctness risk.

### S3b — ranking stability: **PASS, and better than hoped**
Top-5 membership is **5/5 stable** across equity return 8% / 11% / 14%. Absolute probabilities move
a lot (Das, B.: 0.15 → 0.28 → 0.44) but the *ordering* does not.
**This answers PRD open question Q2: ship a ranked list, not an at-risk set with bands.** TICKET-7
and TICKET-9 keep their planned shape.

### S1 — rank divergence: **PASS — BUILD THE GOAL LAYER**

```
goal top-5    : Shah D. · Menon K. · Iyer M. · Das B.  · Joshi H.
severity top-5: Shah D. · Reddy S. · Sharma R. · Menon K. · Joshi H.
surfaced by goal ranking, missed by severity: Iyer M., Das B.   (2 of 5)
```

**Read this honestly:** the result is exactly at the decision threshold (2, where the rule was
"≥2"), and the book is synthetic data I constructed. It demonstrates the *mechanism* — goal ranking
can and does surface different clients — but it is not evidence about real advisor books. PRD
evidence item E5 stays an assumption.

**The stronger qualitative finding, which the threshold understates:** severity scores **five of the
fifteen clients at exactly 0** because they breach no thresholds — severity cannot rank them at all.
Goal ranking still separates them (0.9783 vs 0.9824 vs 1.0000). For a clean-but-drifting portfolio,
today's queue is silent by construction. That is a better argument for the epic than the top-5 count.

## Deviations from the plan

1. **`max_single_holding_weight` counts only equity/alternate holdings** (plan said all holdings). With every
   holding counted, a 43% government bond registered as "single-name concentration" and pushed a deliberately
   conservative portfolio to a maximal premium — inverting the intended meaning. Constant `_CONCENTRATION_RISK_CLASSES`,
   documented in-module, covered by `test_debt_heavy_portfolio_is_not_penalised`.
2. **Added `UnknownAssetClassError(KeyError)`** rather than raising bare `KeyError`. Same behaviour the plan
   required (never default silently to zero), but typed so TICKET-6 can surface it as a data-completeness notice
   instead of crashing a run. **Relevant to TICKET-6:** portfolios with unmapped instruments bucketed as
   `Unclassified` (README §17) will raise this — a product decision is needed there.
3. **Replaced one planned test with three.** `test_concentration_raises_probability_when_removed` asserted
   something false — see *Issues* below. Now: `test_concentration_changes_risk_not_return`,
   `test_deconcentration_helps_when_goal_is_reachable`, `test_risk_seeking_crossover_above_the_median`.
4. **Added `scaled_assumptions()`** to `assumptions.py` — not in the plan. Used by S3b's sweep and it is exactly
   the shape of the demo's closing scene (equity 11% → 8%), so it belongs in the module rather than being
   re-improvised per call site.
5. **Added `expected_terminal_wealth` to `GoalProjection`** — not in the plan. Free from both paths and needed to
   validate the exact-moments maths against MC.
6. **S1 asserts on one-way difference** (clients in the goal top-5 absent from the severity top-5) rather than
   symmetric difference, which would double-count each swap and make "≥2" trivially easy.

## Issues encountered

**The risk-seeking reversal — a real finding, and it constrains TICKET-4.**

The concentration premium does **not** monotonically improve goal probability. The crossover sits at
the median outcome:

| Target vs median | Effect of de-concentrating |
|---|---|
| Below median (client on track) | P(goal) **rises** — as intended |
| Above median (client behind) | P(goal) **falls** |

This is a true property of the model, not a bug: a mean-preserving increase in variance pushes
probability mass past a far-away target. Verified across targets ₹60L → ₹1.5Cr with the crossover at
the ₹1.30Cr median.

**Consequence:** if TICKET-4 prices candidate moves on raw ΔP and TICKET-7 ranks on it, the system
will recommend *increasing* concentration for precisely the clients who are furthest behind — the
opposite of prudent advice, delivered with a confident-looking number attached. It is pinned by
`test_risk_seeking_crossover_above_the_median` so the behaviour cannot change silently.

**Recommended guardrail for TICKET-4** (not implemented here — out of this ticket's scope): only
price risk-*reducing* moves, and never surface a candidate whose ΔP comes from added volatility.
Worth 15 minutes of thought before TICKET-4 starts.

**Minor:** `pytest.ini` sets `asyncio_mode = auto` but `pytest-asyncio` is not installed, producing a
`PytestConfigWarning` on every run. Pre-existing, unrelated to this ticket, harmless for sync unit
tests — but it will bite whoever revives the API tests (TICKET-5).

**Environment note:** `numpy` and `pytest` were already installed; `numpy` was missing from
`requirements.txt` and has been added.

## Ready for the next step

All tasks complete, all five validation levels pass, no regressions. Changes are uncommitted on
`feature/scenario-engine-core`.

**Gate verdict: BUILD.** S1, S2 and S3 all clear their decision rules. TICKET-6 is unblocked, and
TICKET-7/TICKET-9 keep their ranked-list shape per S3b.
