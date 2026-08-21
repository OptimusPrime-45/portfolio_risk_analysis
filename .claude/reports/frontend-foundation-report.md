# Implementation Report — Frontend Foundation

**Plan**: `docs/tickets/goal-probability-triage.md` → TICKET-8 (no per-ticket plan)
**Branch**: `feature/scenario-engine-core` · **Status**: COMPLETE — *and unlike T1–T7, this one actually runs.*

## Summary

There was no frontend on any branch. Built the Next.js foundation: app shell with role-aware nav, login, a fully
typed API client, the four page states as shared primitives, and CORS on the FastAPI side to make the client-only
architecture work.

**This is the first ticket verified by execution rather than inference** — `npm run build` compiles all six
routes, `tsc --noEmit` is clean, and the production server was started and served `/login` and `/queue` over
HTTP. No database was needed for any of that.

## Tasks completed

| Task | File | Action |
|---|---|---|
| CORS middleware + configurable origins | `backend/app/main.py`, `backend/app/core/config.py` | UPDATE |
| Project config (Next, TS, Tailwind, PostCSS) | `frontend/{package.json,tsconfig.json,next.config.mjs,tailwind.config.ts,postcss.config.mjs}` | CREATE |
| Types mirroring every backend schema | `frontend/src/lib/types.ts` | CREATE |
| Indian rupee / probability formatting | `frontend/src/lib/format.ts` | CREATE |
| Typed API client + token handling | `frontend/src/lib/api-client.ts` | CREATE |
| Auth context | `frontend/src/lib/auth-context.tsx` | CREATE |
| Fetch hook with loading/error/retry | `frontend/src/lib/use-api.ts` | CREATE |
| UI primitives + the four states | `frontend/src/components/ui/index.tsx` | CREATE |
| Authenticated shell + nav guard | `frontend/src/components/app-shell.tsx` | CREATE |
| Root layout, landing redirect, login | `frontend/src/app/{layout.tsx,page.tsx,login/page.tsx}` | CREATE |
| Route group + three pages | `frontend/src/app/(app)/**` | CREATE |

**Routes:** `/` (redirect) · `/login` · `/queue` · `/clients` · `/admin/assumptions` (admin-only in nav)

## Validation results

| Check | Result |
|---|---|
| `npm install` | **pass**, clean |
| `npx tsc --noEmit` | **pass**, zero errors under `strict` |
| `npm run build` | **pass** — 6 routes, 87.2 kB shared JS |
| Production server serves `/login` | **pass** — 200, correct copy rendered |
| Production server serves `/queue` | **pass** — 200 |
| `pytest tests/unit` after the CORS change | **229 passed**, no regressions |
| FastAPI CORS middleware registered | **pass** — origins `['http://localhost:3000']` |

## Deviations from the plan

1. **UI primitives hand-written instead of installed via the shadcn CLI.** That CLI is interactive and cannot run
   unattended; this is nine small components in the same Tailwind idiom. No scaffolding step, nothing to
   configure, and the primitives match the app rather than a generic template.
2. **No TanStack Query or Zustand** (both named in the README's stack). Each screen makes one or two calls and a
   reload button is the only cache invalidation this needs. `useApi` is ~40 lines and does the job; a query
   library would be more surface than benefit at this size. Easy to swap in later — every call already goes
   through one client module.
3. **Recharts installed but unused so far.** The outcome-distribution chart belongs to TICKET-9; installing it now
   means that ticket does not start with a dependency change.
4. **Three pages built, not just the shell.** The ticket scoped T8 to foundation, but a nav whose links 404 is not
   a foundation anyone can build on. `/queue` in particular calls the real `/triage-queue` contract and exercises
   all four states, which is what proves the foundation works. **They are deliberately thin — the real queue is
   T9 and the assumptions editor is T10.**
5. **Backend CORS config is a settings field (`cors_origins`), not a wildcard.** `allow_origins=["*"]` is
   incompatible with credentialed requests and is the wrong default to leave in a repo.
6. **Still on `feature/scenario-engine-core`** — T1–T8 all on one branch, nothing committed.

## Issues encountered

**The security trade-off is real and I want it on the record rather than buried.** The architecture chose
client-only Next.js with no BFF, so the access token lives in `localStorage` and any XSS on this origin can read
it. The httpOnly-cookie posture in README §5 exists precisely to prevent that. This is fine for a demo against
seeded synthetic data; it is **not** fine against real client portfolios. It is documented at the top of
`api-client.ts` where the next person will actually see it, and restoring the BFF is the first security task
after the deadline.

**Money arrives as strings and is kept that way.** FastAPI serialises `Decimal` to a JSON string. The types
declare these as `string`, and parsing happens only in `format.ts` at the point of display — so a float never
round-trips back to the API and reintroduces the drift the backend works hard to avoid.

**Rupee formatting uses `en-IN` grouping.** `₹8,40,000`, not `₹840,000`. Western grouping on an Indian advisor's
screen reads as a bug, and every expected figure in the brief is quoted in lakhs and crores.

**Types are hand-written and can drift.** There is no OpenAPI codegen step, and adding one under this deadline
would cost more than it saves. Each type block names the Pydantic model it mirrors so drift is at least findable.
If the backend contract changes, `types.ts` must change with it — nothing enforces that automatically.

**Probability changes are labelled in points, not percent.** `formatDeltaPoints` renders `+3.9 pts`. Calling a
change in a probability a percentage invites the reader to think it is relative, which would misstate the one
number the product is built around.

**The nav guard is convenience, not security.** Hiding the Assumptions link from advisors stops an honest
mistake; `require_role` on the API is what actually stops them. Noted in `app-shell.tsx` so nobody mistakes one
for the other.

## Ready for the next step

Frontend builds, type-checks and serves. Backend still at 229 passing tests. Uncommitted on
`feature/scenario-engine-core` alongside T1–T7.

**T9 (advisor queue + client detail) and T10 (admin assumptions + before/after) are unblocked** — every contract
they need is typed, the client is wired, and the four page states already exist.

**Still nothing has run against a database.** The single sequence that would validate T1–T8 together:
`alembic upgrade head` → `python -m seeds.seed_all` → start FastAPI → `npm run dev` → sign in as
`advisor1@example.com` → the queue renders the seeded book.
