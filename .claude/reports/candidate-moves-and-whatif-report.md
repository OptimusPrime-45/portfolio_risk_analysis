# Implementation Report — Candidate Moves + What-If

**Plan**: `docs/tickets/goal-probability-triage.md` → TICKET-4 (no per-ticket plan; built from the ticket entry,
the architecture, and TICKET-1's risk-seeking finding)
**Branch**: `feature/scenario-engine-core` · **Status**: COMPLETE

## Summary

Implemented the empty `whatif.py` as pure move-application (`PortfolioContext + Move → PortfolioContext`) and
built candidate generation and pricing on top. Rules identify the problem, the model portfolio defines the
destination, simulation prices the improvement — no action is ever invented, every candidate traces to a
threshold breach the rules engine already explains.

**The guardrail from TICKET-1's finding is built into eligibility, not bolted on.** A move that raises portfolio
volatility is never eligible, however attractive its ΔP looks, because for a client behind their goal added risk
*raises* P(goal). Delta-P only ranks the moves that survive that check.

## Tasks completed

| Task | File | Action |
|---|---|---|
| `MoveLeg`, `CandidateMove`, `MovePricing` contracts | `backend/app/engine/contracts.py` | UPDATE |
| Pure move application + weight recompute + pro-rata legs | `backend/app/engine/simulator/whatif.py` | CREATE (was 0 bytes) |
| Candidate generation + pricing + guardrail | `backend/app/engine/scenario/candidates.py` | CREATE |
| Unit tests | `backend/tests/unit/test_candidates.py` | CREATE |

**Two move families:**

- **intra-class** (sector, single-holding) — sell the concentrated position, buy back into the *same* asset
  class. Asset-class weights are unchanged by design, so the entire effect flows through the concentration
  volatility premium. This is exactly the family that would price at zero without it.
- **cross-class** (idle cash, allocation mismatch) — sell from the source class, buy into classes underweight
  against the model, distributed by shortfall against target.

## Tests added

**`test_candidates.py` — 24 tests, all passing.**

- **What-if invariants** — input never mutated, total value preserved, weights recomputed and summing to 100
  (±0.01) at both holding and asset-class level, sells capped at available value, fully-liquidated holdings
  dropped, synthetic placeholders created, pro-rata legs summing *exactly* to the move amount.
- **Generation** — a well-formed candidate for each of the four rule codes; intra-class preserves asset-class
  weights; cross-class shifts them the right way; allocation mismatch produces the exact ₹6,60,000 from Demo
  Scenario 3; findings with no expressible move or zero amount are skipped rather than turned into empty actions.
- **The guardrail (4 tests)** — a volatility-increasing move is never eligible; **it stays ineligible even when
  its ΔP is positive** (the case that makes the guardrail necessary rather than tidy); `best_candidate` returns
  `None` when nothing is eligible rather than falling back to the best rejected move; eligible sorts before
  ineligible.
- **Purity** — subprocess check that neither module pulls in sqlalchemy, `app.models` or `app.services`.

## Validation results

| Check | Result |
|---|---|
| `compileall app/engine` | **pass** |
| `pytest tests/unit/test_candidates.py` | **24 passed** |
| `pytest tests/unit` (full) | **115 passed**, no regressions (91 prior + 24 new) |
| Engine purity | **pass** |

## Deviations from the plan

1. **Destinations are capped at the single-holding limit, with the overflow going to a diversified
   placeholder.** This is the most significant deviation and it came out of a smoke test — see Issues. The
   ticket implied plain pro-rata redeployment.
2. **`generate_candidates` takes an optional `max_single_pct`.** Needed for the cap above. Optional so callers
   that don't have it still get the old pro-rata behaviour rather than an error.
3. **Pricing uses the ANALYTIC path on both sides, never Monte Carlo.** The comparison has to be like-for-like,
   and MC sampling noise (~0.005 at 10k paths) is the same order as the deltas being measured — it would drown
   the signal. MC stays for the single-client detail view, as designed.
4. **`MovePricing` reports volatility and concentration on both sides**, not just ΔP. The guardrail needs the
   risk direction, and TICKET-9 will want to show *why* a move helps rather than only how much.
5. **`candidates.py` imports `AssetAllocationMismatchRule._resolve_band`** — a scenario module reaching into a
   rule module. Both are pure so no purity boundary is crossed, and duplicating band-resolution logic would be
   worse: it would let the rule and the mover disagree about what "outside the band" means.
6. **A second ineligibility reason: a move that changes neither risk nor probability.** Cheap to detect, and it
   stops the queue showing an advisor an action worth nothing.
7. **Still on `feature/scenario-engine-core`** — T1–T4 are all on one branch, nothing committed yet.

## Issues encountered

**The first working version produced advice that was quietly wrong, and the guardrail caught it.**

Smoke-testing Scenario 1 (42% financials), the naive move sold ₹2.4L of financials and redeployed pro-rata into
the only other equity holding — taking TCS from 15% to 27%. The result:

```
concentration 0.40 -> 0.40      volatility unchanged      delta-P 0.0000
```

The sector breach was "fixed" by manufacturing a single-holding breach. Net risk identical. The guardrail
refused it (no risk reduction), which is the right outcome — but the *candidate* was the problem, not the
pricing. With destinations capped at the single-holding limit and the overflow routed to a diversified
placeholder, the same finding now prices as:

```
concentration 0.40 -> 0.00      volatility 0.1161 -> 0.0968      P(goal) 0.5766 -> 0.6159  (+3.93 pts)
```

Worth stating plainly: a naive implementation here produces a recommendation that looks reasonable on a card,
survives review, and is worth nothing. It was caught by running the thing rather than by reading it.

**Placeholders are allocations, never instruments.** When a destination class holds nothing (or every position
is at its cap), the move creates `synthetic:<asset_class>`, labelled "Model allocation — {class}". Security
selection is an explicit non-goal, so the system proposes *where the money should sit*, not what to buy.
TICKET-9 should render these as placeholders, not as instrument recommendations.

**Unverified against a database.** Pure-engine tests only. Wiring this into an analysis run and persisting
`candidate_pricings` is TICKET-6.

**Note for TICKET-7.** `best_candidate` returning `None` is a meaningful state — "this client is off track and
no defensible action recovers it." Those clients should probably rank *high* (they need a conversation, not a
trade), but that is PRD open question Q4 and is deliberately not decided here.

## Ready for the next step

115 unit tests pass, no regressions, engine purity intact. Uncommitted on `feature/scenario-engine-core`
alongside TICKET-1, TICKET-2 and TICKET-3.

**Wave 1 is now complete except T8.** T1 ✅ · T2 ✅ · T3 ✅ · T4 ✅ · **T8 (frontend foundation) still has zero
files** and remains the largest unbuilt surface. TICKET-6 (the keystone) is unblocked.
