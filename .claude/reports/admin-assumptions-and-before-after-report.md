# Implementation Report — Admin Assumptions + Before/After

**Plan**: `docs/tickets/goal-probability-triage.md` → TICKET-10 (no per-ticket plan)
**Branch**: `feature/scenario-engine-core` · **Status**: COMPLETE

## Summary

Built the demo's closing scene. An admin edits the capital-market assumptions, saves — which creates version N+1
rather than overwriting — re-runs the whole book, and sees exactly which clients moved from on-track to at-risk,
with the per-client delta in percentage points.

Also added a **frontend test runner**, which was missing across T8–T10. 21 tests now cover the pure logic most
likely to be silently wrong on screen: rupee grouping, the delta arithmetic behind the comparison, the
probability bands, and the phrasing guard.

## Tasks completed

| Task | File | Action |
|---|---|---|
| `AssumptionSetCreate` + `AuditLogEntry` types, `created_by` | `frontend/src/lib/types.ts` | UPDATE |
| Typed save payload + audit-log endpoint | `frontend/src/lib/api-client.ts` | UPDATE |
| Book-wide before/after diff | `frontend/src/components/book-impact.tsx` | CREATE |
| Assumptions editor, version history, re-run flow | `frontend/src/app/(app)/admin/assumptions/page.tsx` | REWRITE |
| Vitest config + `npm test` | `frontend/vitest.config.ts`, `frontend/package.json` | CREATE / UPDATE |
| Pure-logic tests | `frontend/src/lib/__tests__/logic.test.ts` | CREATE |

## The closing scene, as built

1. Admin edits equity expected return 11.0 → 8.0. The row highlights and is marked **edited** before saving.
2. **Save new version & re-run book** — one button, three steps:
   - snapshot the triage queue *as it currently stands*
   - `PUT /admin/assumptions` → version N+1, previous version retained and superseded
   - `POST /batch/analyse` (firm scope) → every client re-projected against the new set
3. **Impact on the book** appears: clients affected, odds worsened, **crossed into at-risk**, then a per-client
   table ordered by largest deterioration — `62.0% → 38.0%  −24.0 pts`, with the band transition beside it.
4. **Version history** shows each version with its date and the actual change from the audit trail
   (`equity return 11.0% → 8.0%`), attributed to "you" or "another admin".

Closing line on the screen: *"Nothing about these portfolios changed. Only the assumption did."*

## Acceptance criteria

| AC | How it is met |
|---|---|
| Editing creates a visible new version; history browsable | `PUT` always versions; history panel lists every version with the active one badged |
| Re-run produces a new run and shows the delta | Batch re-analysis, then a client-side diff of the queue before vs after |
| The change is attributed — who, when, old → new | Audit `before_json` / `after_json` render as real value changes, with timestamp and actor |

## Tests added

**`logic.test.ts` — 21 tests, all passing.**

- **Formatting** — Indian lakh/crore grouping asserted against `8,40,000`; the four mandated demo figures render
  as `₹2.40L` / `₹2.20L` / `₹6.60L` / `₹3.20L`; missing values render an em dash, never `NaN`.
- **Delta labelling** — `+3.9 pts`, not `+3.9%`, with the sign always shown.
- **Bands** — coarse by design, and "Not assessed" is distinct from "At risk" (PRD M6).
- **Phrasing guard** — `"Sell 5% of Reliance."` becomes `"Discuss: sell 5% of Reliance."`; existing prompts pass
  through untouched.
- **`diffBook` (7 tests)** — per-client points delta, ordering by worst deterioration, the crossed-into-at-risk
  flag (a client already below 50% worsening does *not* count as crossing), band transitions, an unassessed
  client treated as unchanged rather than a plunge to zero, a client appearing only after the re-run, and the
  empty book.

## Validation results

| Check | Result |
|---|---|
| `npx tsc --noEmit` | **pass**, zero errors under `strict` |
| `npm run build` | **pass** — 7 routes |
| `npm test` | **21 passed** |
| Route smoke test (5 paths, production server) | **all 200** |
| `grep -rin "optimal" src/` | **no occurrences** |
| `pytest tests/unit` (backend untouched) | **229 passed** |

## Deviations from the plan

1. **The before/after diff is computed client-side, not by a new endpoint.** `compare_analysis_runs` compares
   two runs for ONE portfolio; there is no book-level equivalent. Snapshotting the queue immediately before the
   batch and diffing against a fresh fetch needs no backend change and compares exactly what the advisor was
   looking at a moment ago. **Limitation worth knowing: the snapshot lives in component state, so a page refresh
   between save and re-run loses the "before".** A book-level comparison endpoint would fix that properly.
2. **Save and re-run are one button, not two.** The ticket implies separate steps. Splitting them lets someone
   save a version and forget to re-run, which leaves the queue showing numbers from the *previous* assumptions —
   the most confusing possible state to demo from.
3. **The re-run uses `firm` scope.** The comparison is only meaningful across the whole book, and this screen is
   admin-only, which is the same guard the endpoint enforces.
4. **Correlations are round-tripped unchanged on save, not editable.** Editing a 4×4 matrix is a bigger UI than
   this ticket, but *omitting* correlations from the payload would silently drop them from the new version — a
   real data-loss bug. Explicitly passed through, with a comment saying why.
5. **Attribution reads "by you" / "by another admin", not a name.** The audit API returns `actor_user_id` and
   does not join the user table. Inventing a display name would be worse than saying less; the *change itself*
   comes from `before_json`/`after_json` and is exact.
6. **Added vitest** — not in the ticket, and a new dev dependency. T8–T10 shipped ~1,500 lines of frontend with
   no test runner at all, and `diffBook` is the computation the closing scene rests on. One dependency, one
   config file.
7. **Still on `feature/scenario-engine-core`** — T1–T10 all on one branch, nothing committed.

## Issues encountered

**The correlations round-trip was a real bug I nearly shipped.** `AssumptionSetCreate` requires the full set, and
my first draft of the save payload omitted `correlations` — which would have created each new version with an
empty matrix. Every projection after the first admin edit would then have run on uncorrelated asset classes,
understating portfolio volatility and *raising* every goal probability. It would have looked like a plausible
result rather than an error. Caught by re-reading the backend schema rather than by any test.

**`crossedIntoRisk` needed a definition, and the obvious one is wrong.** "Got worse" is not the same as "crossed
into at-risk". A client at 40% falling to 30% has worsened but was already at risk; counting them would inflate
the headline number the demo leans on. Defined as *was ≥ 50%, now < 50%*, and asserted in a test.

**A page refresh between save and re-run loses the "before" snapshot.** The comparison then does not render until
another save-and-re-run. Acceptable for a scripted demo, and named here so nobody discovers it live.

**Frontend tests cover logic only.** No DOM harness, so nothing verifies that a component actually renders what
these functions return. Layout under real content is still unverified.

**Nothing has run against a database — this remains true for all ten tickets.** The full sequence is now:

```
alembic upgrade head
python -m seeds.seed_all
uvicorn app.main:app          # backend on :8000
npm run dev                   # frontend on :3000
sign in as advisor1@example.com  -> the queue
sign in as admin@example.com     -> assumptions -> equity 11 -> 8 -> save & re-run
```

That last line is the demo, end to end, exercising every ticket from T1 to T10.

## Ready for the next step

Frontend: type-checks, builds, 21 tests passing, 7 routes serving. Backend: 229 tests passing.
Uncommitted on `feature/scenario-engine-core`.

**All ten build tickets are complete.** T1 ✅ T2 ✅ T3 ✅ T4 ✅ T5 ✅ T6 ✅ T7 ✅ T8 ✅ T9 ✅ T10 ✅

**T11 (demo hardening) is the only ticket left**, and its first task is the one thing no ticket has done: run
this against a real Postgres. Every layer is written and unit-tested; none of them have met each other.
