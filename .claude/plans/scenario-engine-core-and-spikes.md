# Feature: Scenario Engine Core (pure) + Modelling Spikes

The following plan should be complete, but it's important that you validate documentation and codebase patterns and task sanity before you start implementing.

Pay special attention to naming of existing utils, types and models. Import from the right files.

> ⚠️ **BEFORE ANYTHING:** the working tree is empty — every source file exists only in git. Run `git status`;
> if the backend shows as deleted, `git restore .` first. Nothing below can be validated otherwise.

---

## Feature Description

Build `app/engine/scenario/` — a **pure, DB-free** module that turns a portfolio, an investor's goal, and a set
of capital-market assumptions into a **probability that the goal is achieved**, plus the distribution of
outcomes around it. Two evaluation paths over one model: a fast **analytic** path (used later to rank a whole
book) and a **Monte Carlo** path (used later for one client's detail view). Includes a **concentration
volatility premium** so that de-concentrating a portfolio measurably improves its odds.

The three modelling spikes from the architecture ship **as tests in this ticket**, because they validate exactly
this code. One of them is a go/no-go gate for the entire epic.

## User Story

As an **independent RIA/MFD advisor**
I want **each client's goal expressed as a probability, with the outcome range around it**
So that **I can tell who is genuinely off track instead of who merely tripped a threshold**

## Problem Statement

The existing engine is entirely portfolio-relative: it computes weights, compares them to thresholds, and scores
breaches. Nothing in the codebase represents what a client is *trying to achieve*, so two investors with
identical exposures rank identically even when one is 22 years from retirement and the other is 3 years from a
house down-payment. Without a goal-probability primitive, the re-ranked triage queue (TICKET-7) has nothing to
rank on and the epic's hypothesis cannot be tested.

## Solution Statement

A pure module mirroring the existing `app/engine/scoring/prioritiser.py` convention — plain dataclasses in,
plain results out, zero ORM. One `WealthProcess` defines the model; `projection.py` evaluates it analytically by
moment-matching, `simulator.py` evaluates it by simulation. Concentration enters as a multiplicative volatility
premium so that rules which don't change asset-class weights still produce a non-zero effect. Seeding is derived
from `(snapshot_id, config_fingerprint)` so results are bit-reproducible.

## Out of Scope / Non-Goals

- **No database, no ORM, no migrations, no API routes.** This module must be importable with no DB running. Persistence is TICKET-6, the API is TICKET-7.
- **No inflation modelling.** Targets and returns are **nominal**. The advisor sets a nominal target. *(Deliberate: the PRD example mentions a "required real return", so this is a simplification, not an oversight.)*
- **No per-instrument returns.** Simulation is asset-class level only (equity / debt / cash / alternate).
- **No optimizer.** Nothing here searches for weights.
- **No HHI term** in the concentration function for MVP — normalised threshold excess only (see Q3 in Open Questions).
- **Not changing:** `BaseRule.evaluate`, the existing analysis pipeline in `analysis_service.run_analysis`, `Prioritiser`, or any existing rule. This ticket is purely additive.
- **No multi-goal handling.** One primary goal per investor (epic decision).

## Feature Metadata

**Feature Type**: New Capability
**Estimated Complexity**: High *(the maths is the risk, not the plumbing)*
**Primary Systems Affected**: `app/engine/` only
**Dependencies**: `numpy` (**not currently in `requirements.txt` despite the README claiming it**)

## Related Work

**Implements**: TICKET-1 · **Epic**: [`docs/tickets/goal-probability-triage.md`](../../docs/tickets/goal-probability-triage.md)
**Architecture**: [`goal-probability-triage.architecture.md`](../../goal-probability-triage.architecture.md) — inherited, not reopened
**PRD**: [`goal-probability-triage.prd.md`](../../goal-probability-triage.prd.md)

**Forward-references**: TICKET-4 (candidate moves consume this) · TICKET-6 (persists these outputs)

---

## CONTEXT REFERENCES

### Relevant Codebase Files — YOU MUST READ THESE BEFORE IMPLEMENTING

- `backend/app/engine/scoring/prioritiser.py` (whole file, ~120 lines) — **the pattern to mirror.** Pure module: module-level `@dataclass` definitions, a class of `@staticmethod`/`@classmethod`, `Decimal` arithmetic, explicit `quantize`. Your module should read like this one.
- `backend/app/engine/contracts.py` (whole file) — where `GoalContext`, `CapitalMarketAssumptions` and `GoalProjection` get added. Note `InvestorContext` is `@dataclass(frozen=True)`; `PortfolioContext` is mutable and carries pre-computed `weights_by_asset_class` / `weights_by_sector`.
- `backend/app/engine/metrics/aggregator.py` — shows how `weights_by_asset_class` is populated. **Your code consumes these, never recomputes them.**
- `backend/tests/unit/test_engine.py` (lines 1–90) — the test convention: plain sync `def test_*()`, hand-built `Decimal` contexts, no fixtures, no DB.
- `backend/app/engine/rules/sector_concentration.py` — the one implemented rule; shows `Decimal` handling and `evidence["why"]`.
- `backend/pytest.ini` — `pythonpath = .`, `testpaths = tests`, `asyncio_mode = auto`.

### New Files to Create

- `backend/app/engine/scenario/__init__.py` — package marker
- `backend/app/engine/scenario/assumptions.py` — default capital-market assumptions + default correlation matrix + builders
- `backend/app/engine/scenario/concentration.py` — the concentration factor
- `backend/app/engine/scenario/process.py` — `WealthProcess`: portfolio moments, lognormal calibration, terminal-wealth moments
- `backend/app/engine/scenario/projection.py` — analytic P(goal) and percentiles
- `backend/app/engine/scenario/simulator.py` — Monte Carlo path generation
- `backend/app/engine/scenario/seeding.py` — deterministic seed derivation
- `backend/tests/unit/test_scenario.py` — unit tests for the module
- `backend/tests/unit/test_scenario_spikes.py` — S1, S2, S3

### Files to Update

- `backend/app/engine/contracts.py` — add `GoalContext`, `CapitalMarketAssumptions`, `GoalProjection`
- `backend/requirements.txt` — add `numpy`

### Relevant Documentation

- [NumPy `Generator` / `default_rng`](https://numpy.org/doc/stable/reference/random/generator.html) — *Why:* the only correct way to get reproducible draws; **do not use `np.random.seed`** (legacy global state, and it will make determinism flaky under parallel tests).
- [NumPy `Generator.standard_normal`](https://numpy.org/doc/stable/reference/random/generated/numpy.random.Generator.standard_normal.html) — *Why:* generate the whole `(n_paths, horizon)` block in one call rather than looping.
- [Python `math.erf`](https://docs.python.org/3/library/math.html#math.erf) — *Why:* normal CDF without adding scipy.
- [Lognormal distribution — moments](https://en.wikipedia.org/wiki/Log-normal_distribution#Arithmetic_moments) — *Why:* the moment-matching formulas below come from here; useful to verify the algebra.

### Patterns to Follow

**Pure-module convention** (from `prioritiser.py`) — dataclasses at module level, logic in a class of static methods, no I/O:

```python
@dataclass
class ScoringParams:
    weight_breach: Decimal
    ...

class Prioritiser:
    @staticmethod
    def calculate_score(finding: RuleFinding, config: ResolvedConfig, params: ScoringParams) -> Decimal:
        ...
        return priority_score.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
```

**Divide-by-zero guardrail** — `prioritiser.py` explicitly handles a zero threshold rather than letting it raise. Do the same for zero portfolio value, zero horizon, and zero volatility.

**Decimal quantisation** — money and percentages are quantised on the way out (`Decimal("0.01")`, `ROUND_HALF_UP`).

**Test convention** (from `test_engine.py`) — build contexts by hand, assert exact `Decimal` values with a comment showing the arithmetic.

---

## THE MODEL (implement exactly this)

> Get this section right and the rest is plumbing. Every formula below is stated so it can be unit-tested
> independently.

### 1. Portfolio moments from asset-class assumptions

Given weights `w_i` (asset class), expected annual simple returns `m_i`, volatilities `s_i`, correlations `ρ_ij`:

```
m_p = Σ w_i · m_i
Σ_ij = ρ_ij · s_i · s_j
s_p = sqrt(wᵀ Σ w)
```

**Assumption to document in the docstring:** the portfolio is **rebalanced annually to fixed weights**. This is
what collapses the problem to a single-dimensional process — and it's why the Monte Carlo only needs 1-D draws.

### 2. Concentration volatility premium

```
e_sector = max(0, (max_sector_weight − max_sector_pct) / max_sector_pct)
e_single = max(0, (max_single_weight − max_single_pct) / max_single_pct)
c        = clamp(0.5·e_sector + 0.5·e_single, 0, 1)
s_adj    = s_p × (1 + k·c)
```

A portfolio inside its configured limits gets `c = 0` and therefore **no premium** — that property is the whole
defensibility argument, so assert it in a test. `k` defaults to `0.5`, calibrated by S3.

### 3. Single-period lognormal calibration (moment-matched)

Match a lognormal to the annual gross return `G` with `E[G] = 1 + m_p` and `SD[G] = s_adj`:

```
a      = 1 + m_p
σ_L²   = ln(1 + s_adj² / a²)
μ_L    = ln(a) − σ_L²/2
```

**Both paths must use these same `μ_L`, `σ_L`.** That is what keeps analytic and MC describing one model.

### 4. Terminal wealth with contributions — exact moments

With `W_0` initial wealth and annual contribution `C_j` at the end of year `j`, and `G_t` iid:

```
W_T = W_0 · Π(t=1..T) G_t  +  Σ(j=1..T) C_j · Π(t=j+1..T) G_t
```

Let `a = E[G] = 1 + m_p` and `b = E[G²] = a² + s_adj²`. With coefficients `c_0 = W_0`, `c_j = C_j`:

```
E[W_T]   = Σ_i c_i · a^(T−i)
E[W_T²]  = Σ_i c_i² · b^(T−i)  +  2 · Σ_(i<j) c_i·c_j · a^(j−i) · b^(T−j)
Var[W_T] = E[W_T²] − E[W_T]²
```

These are **exact** — derive them in the docstring and unit-test them against Monte Carlo means.

### 5. Analytic P(goal) — moment-matched lognormal approximation

`W_T` is a **sum of lognormals and has no closed form.** Fit a lognormal to the exact moments above:

```
σ_W² = ln(1 + Var[W_T] / E[W_T]²)
μ_W  = ln(E[W_T]) − σ_W²/2

P(W_T ≥ K) = Φ( (μ_W − ln K) / σ_W )
percentile(q) = exp(μ_W + σ_W · Φ⁻¹(q))          # p5, median, p95

Φ(x) = 0.5 · (1 + erf(x / √2))
```

> **This is an approximation, and the plan says so on purpose.** With zero contributions it is exact (a product
> of lognormals *is* lognormal); with contributions it is a moment-matched fit. Spike S2 measures the error
> rather than assuming it away.

### 6. Monte Carlo

```
rng   = np.random.default_rng(seed)
Z     = rng.standard_normal((n_paths, T))          # one block, no python loop over paths
G     = np.exp(μ_L + σ_L · Z)
W     = W_0                                        # vectorised over paths
for t in range(T):                                 # loop over T only (T ≤ ~40)
    W = W · G[:, t] + C[t]
P(goal) = mean(W ≥ K);  percentiles from np.percentile(W, [5, 50, 95])
```

Standard error of the probability ≈ `sqrt(p(1−p)/n_paths)` ≈ **0.005 at n=10,000** — that's the floor for any
tolerance you choose in S2.

### 7. Determinism

```
seed = int.from_bytes(sha256(f"{snapshot_id}:{config_fingerprint}".encode()).digest()[:8], "big")
```

Same inputs → same seed → bit-identical output. **Never `np.random.seed`.**

---

## IMPLEMENTATION PLAN

### Phase 1: Contracts & assumptions

Add the shared dataclasses and the default assumption values. Nothing computes yet.

**Tasks:** extend `contracts.py`; create `scenario/assumptions.py` with defaults and the 4×4 correlation matrix; add `numpy`.

### Phase 2: The model

**Depends on:** Phase 1

**Tasks:** `concentration.py`, `process.py` (portfolio moments → lognormal calibration → exact terminal moments), `seeding.py`.

### Phase 3: The two evaluation paths

**Depends on:** Phase 2
**Independent of each other:** `projection.py` and `simulator.py` can be written in parallel — they share only `WealthProcess`.

### Phase 4: Tests & spikes

**Depends on:** Phase 3

**Tasks:** unit tests, then S2 → S3 → S1 (in that order: S1's verdict is only meaningful once the premium behaves).

---

## STEP-BY-STEP TASKS

Execute in order. Each is atomic and independently testable.

### UPDATE `backend/requirements.txt`

- **IMPLEMENT**: add `numpy` on its own line, matching the existing unpinned style.
- **GOTCHA**: the README claims "pandas + numpy" but **neither is installed**. Add numpy only — pandas isn't needed here.
- **VALIDATE**: `cd backend && pip install -r requirements.txt && python -c "import numpy; print(numpy.__version__)"`
- **SATISFIES**: prerequisite for AC #1

### UPDATE `backend/app/engine/contracts.py`

- **IMPLEMENT**: append three dataclasses — `GoalContext` (goal_id, investor_id, goal_type, target_amount: Decimal, target_date: date, horizon_years: int, annual_contribution: Decimal, priority: int); `CapitalMarketAssumptions` (assumption_set_id, version, expected_returns: Dict[str, Decimal], volatilities: Dict[str, Decimal], correlations: Dict[Tuple[str, str], Decimal], concentration_k: Decimal); `GoalProjection` (probability: Decimal, median/p5/p95: Decimal, method: str, seed: int, assumption_set_id, n_paths: Optional[int]).
- **PATTERN**: mirror the existing dataclass style — `contracts.py:30-60`. Use `frozen=True` for `CapitalMarketAssumptions` and `GoalContext` (inputs, like `InvestorContext`); leave `GoalProjection` mutable.
- **IMPORTS**: `Tuple` into the existing `typing` import; `date` is already imported.
- **GOTCHA**: keep everything `Decimal` at the contract boundary. Float appears **only inside** `scenario/`.
- **VALIDATE**: `cd backend && python -c "from app.engine.contracts import GoalContext, CapitalMarketAssumptions, GoalProjection; print('ok')"`
- **SATISFIES**: AC #1

### CREATE `backend/app/engine/scenario/__init__.py` and `assumptions.py`

- **IMPLEMENT**: `ASSET_CLASSES = ("equity", "debt", "cash", "alternate")`. `DEFAULT_EXPECTED_RETURNS` / `DEFAULT_VOLATILITIES` / `DEFAULT_CORRELATIONS` (symmetric 4×4, diagonal 1.0) as module constants with a **source comment on every number** — a judge will ask where they came from. `DEFAULT_CONCENTRATION_K = Decimal("0.5")`. A `default_assumptions()` builder returning `CapitalMarketAssumptions`. A `to_float_matrix(assumptions, asset_classes)` helper producing the numpy covariance inputs.
- **GOTCHA**: correlation lookup must be **order-insensitive** — store one direction, read both, or normalise the key tuple. Silent `KeyError` here is a classic.
- **GOTCHA**: any asset class present in the portfolio but missing from assumptions must raise a clear error, **never default silently to zero** — a silent zero would understate risk, which is the worst possible failure direction.
- **VALIDATE**: `cd backend && python -c "from app.engine.scenario.assumptions import default_assumptions; a=default_assumptions(); print(a.expected_returns, a.concentration_k)"`
- **SATISFIES**: AC #1

### CREATE `backend/app/engine/scenario/concentration.py`

- **IMPLEMENT**: `concentration_factor(portfolio: PortfolioContext, max_sector_pct: Decimal, max_single_pct: Decimal) -> Decimal` per §2. Read sector weights from `portfolio.weights_by_sector`; max single weight from `max(h.weight_pct for h in portfolio.holdings)`.
- **PATTERN**: guardrail style of `prioritiser.py:44-50` (explicit zero-denominator branch).
- **GOTCHA**: `weights_by_sector` is populated by `MetricsAggregator` — **do not recompute it.** If it's empty (aggregator not run, or an all-cash portfolio) return `Decimal("0")`, don't raise.
- **GOTCHA**: thresholds arrive as percentage points (`30` = 30%), matching README §16 — not fractions.
- **VALIDATE**: `cd backend && pytest tests/unit/test_scenario.py -k concentration -q`
- **SATISFIES**: AC #4

### CREATE `backend/app/engine/scenario/seeding.py`

- **IMPLEMENT**: `derive_seed(snapshot_id: str, config_fingerprint: str) -> int` per §7.
- **IMPORTS**: `hashlib`
- **GOTCHA**: **never `np.random.seed`** — use the returned int with `np.random.default_rng(seed)` at each call site.
- **VALIDATE**: `cd backend && python -c "from app.engine.scenario.seeding import derive_seed as d; assert d('a','b')==d('a','b') and d('a','b')!=d('a','c'); print('ok')"`
- **SATISFIES**: AC #2

### CREATE `backend/app/engine/scenario/process.py`

- **IMPLEMENT**: `WealthProcess` holding calibrated `mu_log`, `sigma_log`, `a`, `b`. Classmethod `from_portfolio(portfolio, assumptions, concentration, ...)` doing §1 → §2 → §3. Method `terminal_moments(w0, contributions) -> (mean, variance)` implementing §4 **exactly**.
- **PATTERN**: `Prioritiser` — a class of static/class methods over module-level dataclasses.
- **IMPORTS**: `numpy as np`, `math`, `Decimal`
- **GOTCHA**: convert `Decimal → float` **once**, at entry. Mixing `Decimal` and `float` raises `TypeError` in Python; mixing them via `float(Decimal)` in a loop is where precision bugs hide.
- **GOTCHA**: the `E[W_T²]` double sum is `O(T²)`. `T ≤ 40`, so a plain nested loop is fine and far easier to verify than a clever recursion. **Prefer the readable version.**
- **GOTCHA**: zero volatility must not divide by zero — with `s_adj = 0`, `σ_L = 0` and wealth is deterministic. Handle it: probability becomes 1.0 or 0.0.
- **VALIDATE**: `cd backend && pytest tests/unit/test_scenario.py -k process -q`
- **SATISFIES**: AC #1, AC #4

### CREATE `backend/app/engine/scenario/projection.py`

- **IMPLEMENT**: `norm_cdf` / `norm_ppf` helpers (erf-based; `norm_ppf` via a rational approximation — Acklam or Moro — since `math` has no inverse). `project_analytic(process, w0, contributions, target) -> GoalProjection` per §5, `method="analytic"`, `n_paths=None`.
- **IMPORTS**: `math` (no scipy)
- **GOTCHA**: guard `E[W_T] <= 0` and `Var <= 0` before any `ln`. A zero-value portfolio with no contributions is a real input — return probability 0, don't raise.
- **GOTCHA**: quantise outputs to `Decimal` on the way out (probability to 4dp, money to 2dp) per the `prioritiser.py` convention.
- **VALIDATE**: `cd backend && pytest tests/unit/test_scenario.py -k analytic -q`
- **SATISFIES**: AC #1, AC #3

### CREATE `backend/app/engine/scenario/simulator.py`

- **IMPLEMENT**: `simulate(process, w0, contributions, target, seed, n_paths=10_000) -> GoalProjection` per §6, `method="monte_carlo"`.
- **GOTCHA**: generate `(n_paths, T)` in **one** `standard_normal` call. Looping over paths in Python will be ~1000× slower and will not survive book-wide use.
- **GOTCHA**: loop over `T` only, accumulating wealth across all paths at once.
- **GOTCHA**: same `μ_L`, `σ_L` from `WealthProcess` as the analytic path — **do not recalibrate here.** Divergent calibration is precisely the failure mode the hybrid decision was designed to avoid.
- **VALIDATE**: `cd backend && pytest tests/unit/test_scenario.py -k monte_carlo -q`
- **SATISFIES**: AC #1, AC #2

### CREATE `backend/tests/unit/test_scenario.py`

- **IMPLEMENT**: unit tests per the Testing Strategy below.
- **PATTERN**: `tests/unit/test_engine.py:28-80` — plain sync functions, hand-built `Decimal` contexts, arithmetic shown in comments.
- **VALIDATE**: `cd backend && pytest tests/unit/test_scenario.py -q`
- **SATISFIES**: AC #1–#5

### CREATE `backend/tests/unit/test_scenario_spikes.py` — S2, then S3, then S1

- **IMPLEMENT**:
  - **S2** — sweep horizon {5,10,22,30} × volatility {0.08,0.15,0.25} × contributions {0, 120000}. Assert `|analytic − MC| ≤ 0.02` absolute. **Print the full error table.**
  - **S3** — sweep `k ∈ {0.1,0.25,0.5,0.75,1.0}`. Assert a de-concentrated portfolio's P(goal) is **strictly greater** than the concentrated one at equal asset-class weights (the reason the premium exists at all). Then re-run a ~15-investor book under low/base/high assumptions and **print top-5 membership stability**.
  - **S1** — build ~15 synthetic investors with varied goals/horizons; construct `RuleFinding`s by hand and score them through the **real `Prioritiser`** for the severity ordering; compute the goal ordering; assert **≥2 of the top 5 differ**. **Print both orderings side by side.**
- **GOTCHA**: `Prioritiser.score_findings` needs `ScoringParams` and `SeverityBandDef` — build them from README §16 defaults (`w_breach/w_amount/w_rule = 0.40/0.40/0.20`, `amount_normalisation_cap = 1000000`).
- **GOTCHA**: these tests must be **deterministic** — fixed seeds, no wall-clock, no randomness outside the seeded rng. A flaky gate is worse than no gate.
- **GOTCHA**: use `print()` and run with `-s`; the *numbers* are the deliverable, not just a green tick.
- **VALIDATE**: `cd backend && pytest tests/unit/test_scenario_spikes.py -s -q`
- **SATISFIES**: AC #6, AC #7, AC #8

---

## TESTING STRATEGY

### Unit Tests (`test_scenario.py`)

| Test | Asserts |
|---|---|
| `test_portfolio_moments_two_asset` | Hand-computed `m_p`, `s_p` for a 60/40 portfolio with known ρ |
| `test_concentration_zero_when_within_limits` | Compliant portfolio → `c == 0` → **`s_adj == s_p` exactly** |
| `test_concentration_increases_with_breach` | 42% sector vs 30% limit → `c > 0`, monotonic in the breach |
| `test_lognormal_calibration_roundtrip` | `exp(μ_L + σ_L²/2) == a` within 1e-9 |
| `test_terminal_moments_no_contributions` | `E[W_T] == W_0·a^T` exactly |
| `test_terminal_moments_match_mc` | Exact moments vs MC sample mean/var within MC error |
| `test_analytic_exact_when_no_contributions` | Zero contributions → analytic is **exact**, matches MC within sampling error |
| `test_determinism` | Same seed → identical probability, twice |
| `test_different_fingerprint_different_seed` | Changing the fingerprint changes the draw |
| `test_zero_volatility` | Deterministic wealth → probability is exactly 0 or 1 |
| `test_zero_portfolio_value` | Returns probability 0, does not raise |
| `test_purity` | `import app.engine.scenario` pulls in **no** sqlalchemy/app.models |

### Integration Tests

**None in this ticket** — there is nothing to integrate with yet. Integration arrives in TICKET-6.

### Edge Cases

Zero portfolio value · zero horizon (target date today/past) · zero volatility · target already met at `t=0`
(probability → 1) · unreachable target (probability → 0, must not underflow to `NaN`) · portfolio with an
asset class absent from assumptions (**must raise, not default**) · all-cash portfolio (no sectors → `c = 0`) ·
single-holding portfolio (`max_single = 100%`).

---

## VALIDATION COMMANDS

### Level 1: Syntax & Import

> **Note:** this repo has **no linter or formatter configured** — no ruff, black, or mypy in `requirements.txt`. Don't invent one; compile-check instead.

```bash
cd backend && python -m compileall -q app/engine/scenario
cd backend && python -c "import app.engine.scenario.projection, app.engine.scenario.simulator; print('imports ok')"
```

### Level 2: Unit Tests

```bash
cd backend && pytest tests/unit/test_scenario.py -q
```

### Level 3: No Regressions

```bash
cd backend && pytest tests/unit -q      # existing test_engine.py must stay green
```

### Level 4: The Spikes (the actual deliverable)

```bash
cd backend && pytest tests/unit/test_scenario_spikes.py -s -q
```

Read the printed output. **Report the S1 divergence number and the S3 stability verdict to the user before any downstream ticket starts.**

### Level 5: Purity Check

```bash
cd backend && python -c "
import sys, app.engine.scenario.projection, app.engine.scenario.simulator
bad = [m for m in sys.modules if m.startswith(('sqlalchemy','app.models','app.services'))]
assert not bad, f'purity violated: {bad}'
print('pure ok')"
```

---

## ACCEPTANCE CRITERIA

- [ ] **AC #1** — `app/engine/scenario/` produces a `GoalProjection` (probability, p5, median, p95) from a portfolio + goal + assumptions
- [ ] **AC #2** — Same `(snapshot_id, config_fingerprint)` → **bit-identical** probability across runs *(PRD M4)*
- [ ] **AC #3** — Analytic and MC use the **same calibrated `μ_L`, `σ_L`**; neither recalibrates independently
- [ ] **AC #4** — A portfolio inside its configured limits receives **exactly zero** concentration premium
- [ ] **AC #5** — Module imports with **no DB running** and pulls in no sqlalchemy / `app.models` / `app.services`
- [ ] **AC #6 (S2)** — `|analytic − MC| ≤ 0.02` across the horizon × volatility × contribution sweep, error table printed
  > **Rewritten from the epic.** The original said analytic must be the *exact* closed form of the MC process. With contributions (Q1 default (a)), terminal wealth is a **sum of lognormals with no closed form**, so exactness is unachievable. This AC validates a **moment-matched approximation** within a stated tolerance instead. Exactness still holds — and is separately tested — in the zero-contribution case.
- [ ] **AC #7 (S3)** — De-concentrating strictly increases P(goal) at equal asset-class weights; `k` sweep printed; top-5 stability under the low/base/high sweep reported
- [ ] **AC #8 (S1)** — Goal-ranked vs severity-ranked orderings computed over one synthetic book; divergence reported
- [ ] All Level 1–5 validation commands pass
- [ ] Existing `tests/unit/test_engine.py` still green

---

## COMPLETION CHECKLIST

- [ ] Working tree restored before starting
- [ ] All tasks completed in order, each validated immediately
- [ ] All five validation levels executed
- [ ] Spike numbers **reported to the user**, not just asserted
- [ ] No linting/type errors introduced (compile check clean)
- [ ] No regressions in `tests/unit`
- [ ] Acceptance criteria all met
- [ ] **Go/no-go call made on S1 before TICKET-6 begins**

---

## OPEN QUESTIONS / ASSUMPTIONS

**Settled at the Phase 2 gate (user chose defaults):**

1. **Contributions included**, via moment-matched lognormal. Consequence: AC #6 rewritten as above.
2. **Nominal terms only** — no inflation modelling. The advisor's target is nominal.
3. **Concentration = normalised threshold excess**, 50/50 sector/single blend, clamped `[0,1]`. **HHI excluded** — it would penalise portfolios that are inside their limits, which breaks AC #4.
4. **Seeded 4×4 default correlation matrix**, admin-overridable in TICKET-2.
5. **S1 severity ordering runs through the real `Prioritiser`** on hand-built findings — keeps this ticket dependency-free.

**Still open (do not block this ticket):**

- **`k = 0.5` is a guess.** S3 is what turns it into a defensible number. If the sweep shows no `k` giving sane ordering, escalate — that would undermine the epic's concentration decision.
- **Contribution timing** — assumed **end of year**. Beginning-of-year raises every probability slightly. Cosmetic here; must match whatever TICKET-2 captures.
- **Annual time steps** assumed. Monthly would be more realistic for SIPs and ~12× the compute. Revisit only if S2 error is unacceptable.
- **Default return/volatility values** are placeholders needing a defensible source before demo day. They're admin-editable, so this doesn't block, but *someone will ask on stage.*

---

## NOTES (open canvas)

**Why the concentration premium exists at all.** Simulation runs at asset-class granularity. Selling ₹2.4L of
financials and buying other equity leaves asset-class weights *identical* — so `SECTOR_CONCENTRATION` and
`SINGLE_STOCK_CONCENTRATION` would price at exactly ΔP = 0, including the brief's flagship demo scenario. The
premium is what lets a within-equity move register. It is the **most questionable modelling choice in the epic**,
which is why AC #4 (zero premium inside limits) and S3 (calibration + stability) both exist. If `k` can't be
calibrated sanely, say so loudly rather than shipping a number that moves the ranking for reasons nobody can
defend.

**Why 1-D Monte Carlo is correct here.** Fixed weights + annual rebalancing means the portfolio return
distribution is fully described by `(m_p, s_adj)`. Correlations enter *only* through `s_p`. So there's no need to
simulate four correlated asset classes and re-aggregate — and this is also *why* the analytic and MC paths can
share one calibration. If weights ever drift between rebalances, this collapses and both paths need rework.

**Rejected: simulating asset classes separately with Cholesky.** More "realistic"-looking, ~4× the compute, and
it would produce results that differ from the analytic path in ways that are tedious to reconcile — the exact
failure the hybrid decision was chosen to avoid. Fixed-weight rebalancing makes it unnecessary.

**Rejected: scipy for `norm.cdf`/`norm.ppf`.** One dependency for two functions; `math.erf` plus a rational
approximation for the inverse is ~20 lines and removes an install risk under time pressure.

**Sequencing.** Run **S2 → S3 → S1**, not in numeric order. S2 proves the two paths agree; S3 proves the premium
behaves. Only then is S1's divergence number *meaningful* — running S1 first risks a verdict driven by a bug in
the premium rather than by real signal.

**Confidence: 8/10.** The plumbing is low-risk and the pattern to mirror is unambiguous. The risk is
concentrated in two places: the `E[W_T²]` algebra (§4) — which is why it's unit-tested against MC rather than
trusted — and `k` calibration, which is genuinely unknown until S3 runs.

## AMENDMENTS

<!-- newest at the bottom -->
