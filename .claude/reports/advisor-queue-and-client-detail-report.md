# Implementation Report — Advisor Queue + Client Detail

**Plan**: `docs/tickets/goal-probability-triage.md` → TICKET-9 (no per-ticket plan)
**Branch**: `feature/scenario-engine-core` · **Status**: COMPLETE

## Summary

Built the two screens the product exists for. The queue answers "who do I call, and why" before any scrolling —
a **Call first** banner names one client and the one thing to raise with them, over a ranked list where the
reason sits on the row. The client detail shows the goal probability with its outcome range, the priced actions
that would move it, and the rule findings with their explainability panel.

The severity comparison is a **toggle on the queue itself**, not a separate page: seeing both orderings side by
side is the product's argument, and burying it behind navigation means nobody sees it in a demo.

## Tasks completed

| Task | File | Action |
|---|---|---|
| Corrected drifted `ActionQueueItem` type, added `Insight` | `frontend/src/lib/types.ts` | UPDATE |
| Per-client insights endpoint | `frontend/src/lib/api-client.ts` | UPDATE |
| Probability bar, outcome range, headline block | `frontend/src/components/goal-probability.tsx` | CREATE |
| Priced action card, insight card, phrasing guard | `frontend/src/components/action-card.tsx` | CREATE |
| The queue, with the severity toggle | `frontend/src/app/(app)/queue/page.tsx` | REWRITE |
| Client detail | `frontend/src/app/(app)/clients/[id]/page.tsx` | CREATE |
| Client rows link into detail | `frontend/src/app/(app)/clients/page.tsx` | UPDATE |

## Acceptance criteria

| AC | How it is met | Verified |
|---|---|---|
| Cold open → who to call and why, < 30s, no navigation | "Call first" banner is the first thing under the header: client, band, probability, and the action with its Δ | by construction |
| Every probability traceable to a versioned assumption set (M2) | `AssumptionProvenance` renders inside `GoalProbabilityHeadline`, so a probability cannot be shown without its version | by construction + grep |
| Both orderings viewable for the same book | Toggle on the queue; severity data fetched eagerly so switching is instant | build + route smoke test |
| The word "optimal" appears nowhere | `grep -rin "optimal" src/` → **no occurrences** | **automated grep** |
| Actions read as "Discuss…" / "Review…" | `toConversationPrompt` coerces every backend string before render | code + grep |
| Clients who cannot be assessed shown separately (M6) | Distinct "Not assessed" card with the reason on each row | by construction |

## Validation results

| Check | Result |
|---|---|
| `npx tsc --noEmit` | **pass**, zero errors under `strict` |
| `npm run build` | **pass** — 7 routes incl. dynamic `/clients/[id]` |
| Production server: `/login` `/queue` `/clients` `/clients/[id]` `/admin/assumptions` | **all 200** |
| `grep -rin "optimal" src/` | **no occurrences** |
| `pytest tests/unit` (backend untouched) | **229 passed** |

## Deviations from the plan

1. **Recharts is installed but unused.** The ticket named it for the distribution chart. The projection gives
   exactly three numbers — p5, median, p95 — and I render them as a range bar with the target marked. A density
   curve would draw a smooth shape the model has not earned: the analytic path is a *moment-matched
   approximation*, and a curve implies detail it does not have. The range bar says "between ₹1.4Cr and ₹11.2Cr,
   most likely ₹4.8Cr", which is the honest version of the same message. Recharts stays for T10 if the
   before/after comparison wants it.
2. **The severity comparison is a toggle, not a second screen.** The ticket said both orderings must be
   viewable; putting them on one screen makes the comparison immediate.
3. **Ineligible moves are shown, greyed, with their reason** — not filtered out. An advisor who spots an
   obvious-looking trade and cannot find it will assume the tool missed it. "We considered this and rejected it
   because it raises volatility" is both more honest and more persuasive than silence.
4. **The client detail resolves its run id via the triage queue**, because no "latest run for this investor"
   endpoint exists. One extra request over a small book, no backend change. Flagged in-file as wanting a real
   endpoint if the book grows.
5. **`toConversationPrompt` coerces phrasing at the last moment.** Backend templates already comply; this is a
   second line of defence, because a directive reaching the screen turns rule-based analysis into something
   reading like regulated advice.
6. **A comment was reworded so the "optimal" grep stays clean.** The comment originally named the banned word
   while explaining the rule, which made the automated check report a false positive. A greppable invariant is
   worth more than the literal word in a docstring.
7. **Still on `feature/scenario-engine-core`** — T1–T9 on one branch, nothing committed.

## Issues encountered

**A real type drift, caught before it became a runtime bug.** The `ActionQueueItem` type I wrote in T8 guessed
the field names — `id`, `investor_name` — and the actual `ActionQueueItemResponse` uses `insight_id`,
`client_name`, `client_code`. TypeScript could not catch it because the values come from `fetch` as `unknown` and
are asserted. The severity queue would have rendered a column of `undefined` on stage. Fixed by reading the
Pydantic schema rather than trusting the earlier guess.

**This is exactly the hazard T8 flagged.** Hand-written types with no codegen drift silently, and the drift only
appears at runtime. It has now happened once, in the same session that introduced them. If anything on this
project deserves a follow-up ticket, it is generating `types.ts` from the OpenAPI schema.

**"No action recovers this goal" is rendered as a finding, not an empty state.** When `best_action` is null the
banner says the conversation is about the goal itself — horizon, contributions, or target. That is a real
answer, and showing a blank there would read as a missing feature.

**Cost is labelled as unmodelled on every priced action.** The PRD lists tax and transaction costs as an
explicit non-goal, so each eligible action carries "Tax and transaction costs are not modelled." A ΔP shown
without that line implies the move is free.

**None of this has rendered real data.** Every screen is verified by compile, type-check and HTTP status only.
Layout under real content — long client names, twelve rows, a client with no projection — is unverified. The
first `npm run dev` against a seeded database is where the visual bugs will surface.

## Ready for the next step

Frontend builds, type-checks, and serves all seven routes. Backend at 229 passing. Uncommitted on
`feature/scenario-engine-core` alongside T1–T8.

**T10 is the last build ticket** — the admin assumptions editor and the before/after re-run, which is the demo's
closing scene. `/admin/assumptions` currently renders the active set read-only; T10 adds versioned editing and
the comparison.
