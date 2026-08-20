# Demo Script

**Goal-Probability Triage for Advisor Books** · run time ~6 minutes

The demo has one argument: *a rule breach is not client harm.* Everything below
exists to show that, then to show how much of the answer was an assumption.

---

## 0. Setup (before anyone is watching)

```bash
# --- backend ---------------------------------------------------------------
cd backend
cp .env.example .env                 # fill in DATABASE_URL and JWT_SECRET_KEY
pip install -r requirements.txt

python -m seeds.reset_demo --force   # drop, migrate, seed - idempotent
python -m scripts.preflight          # must print "Ready to demo"

uvicorn app.main:app --reload        # :8000

# --- frontend --------------------------------------------------------------
cd ../frontend
cp .env.example .env.local
npm install
npm run dev                          # :3000
```

**Do not skip `preflight`.** It checks the things that fail silently — missing
migrations, an empty seed, more than one active assumption set, runs that
produced no projection — and names which one broke.

**Seeded accounts**

| Role | Email | Password |
|---|---|---|
| Advisor | `advisor1@example.com` | `AdvisorPassword123!` |
| Admin | `admin@example.com` | `AdminPassword123!` |

**Run it twice.** `reset_demo --force` → `preflight` → walk the script → repeat.
The Phase 8 exit criterion is that the second run is identical to the first.

---

## 1. The problem (30 seconds, no screen)

> An advisor with 60 clients opens their laptop on Monday. Every tool they have
> tells them what *breached* — this portfolio is 42% financials, that one has
> idle cash. None of them tell them **who is actually going to miss their goal.**
> Those are different questions, and today's queue confuses them.

---

## 2. The queue — who to call first (90 seconds)

Sign in as **advisor1**. Land on `/queue`.

**Point at the "Call first" banner before scrolling.** That is the whole
product: one client, their odds, and the one thing to raise.

Then the ranked list. Draw attention to the **breaches** column:

```
 1  Sunil Bhatt      4.3%   at risk     no breaches   <-- say this out loud
 2  Kavita Joshi     7.0%   at risk     no breaches
 3  Prakash Iyer    14.8%   at risk     no breaches
 4  Anita Desai     19.4%   off track   1 open insight
```

> The three clients most likely to miss their goals **breach nothing at all.**
> Every threshold in the system is green for them.

---

## 3. The comparison — why this is different (60 seconds)

Flip the toggle to **Breach severity**. Same book, the original ordering.

> This is what the system did before. It ranks *insights*, so a client who
> breaches nothing cannot appear — however far off track they are. Sunil, Kavita
> and Prakash are simply not on this list.

Flip back. **That is the argument, in one click.**

---

## 4. The client — what would actually help (90 seconds)

Click **Anita Desai** (`DEMO-CONS-01`).

1. **The probability, with its range.** Not a bare number — the p5/median/p95
   spread, the target marked, and *Assumptions v1* underneath it. Say: *every
   probability in this system names the assumptions that produced it.*
2. **What would move the needle.** The priced action, with the change in
   **points** and the volatility falling alongside it.
3. **Considered and not recommended.** If a rejected move is shown, read the
   reason:
   > *"Move increases portfolio volatility. For a goal above the median outcome
   > this can raise P(goal), but recommending added risk to a client who is
   > behind is not defensible advice."*

   This is worth dwelling on. The model will happily tell you that adding risk
   improves the odds of a stretch goal. The system refuses to act on it.
4. **What the rules found** — observed value, threshold, and the scope that set
   it. Every number traces back.

---

## 5. The closing scene — how much of this was an assumption (90 seconds)

Sign in as **admin**. Go to **Assumptions**.

> Every probability you just saw rests on these numbers. They are governed,
> versioned, and nobody can change them without it being recorded.

Change **equity expected return from 11.0 to 8.0**. The row marks itself
*edited*. Click **Save new version & re-run book**.

What happens: version 2 is created (version 1 retained and superseded), the whole
book re-projects, and **Impact on the book** appears.

```
Clients affected  12     Odds worsened  12     Crossed into at-risk  N
Anita Desai      19.4% -> 7.1%    -12.3 pts
...
```

Close on the line under the table:

> **Nothing about these portfolios changed. Only the assumption did.**
> That is how much of every number you saw was an assumption rather than a fact.

Then the version history, showing `equity return 11.0% → 8.0%`, timestamped and
attributed.

---

## 6. If asked

**"Where did 87% come from?"**
Assumption set version, on screen next to the number. Click into Assumptions for
the exact inputs, and the audit trail for who last changed them.

**"Is this financial advice?"**
No. Rule-based analysis for advisor discussion — the disclaimer is on every
screen, and suggested actions are phrased as conversation prompts, never
directives. The advisor decides.

**"How accurate is the model?"**
It is a moment-matched lognormal over admin-governed assumptions, not a forecast.
The honest claim is *"given these assumptions, here are the trade-offs"* — which
is why changing an assumption and re-running is part of the demo rather than
hidden.

**"Why not just optimise the portfolio?"**
Because the binding constraint is not computing an optimum, it is not knowing
whether the assumptions are true. We shipped the uncertainty machinery first.

---

## 7. Known limits — say these before someone finds them

- **Tax and transaction costs are not modelled.** Labelled on every priced action.
- **One primary goal per client.** Multi-goal earmarking is out of scope.
- **Nominal terms.** No inflation modelling; the advisor sets a nominal target.
- **`k` is not empirically calibrated.** The concentration premium coefficient is
  a governed assumption, swept in the spikes, not fitted to data.
- **A page refresh between save and re-run loses the "before" snapshot.** Re-run
  again to restore the comparison.

---

## 8. Recovery

| Symptom | Fix |
|---|---|
| Any screen shows "Cannot reach the API" | The backend is not running. Start uvicorn. |
| Queue is empty | `python -m seeds.reset_demo --force`, then re-run the batch. |
| Clients show "not assessed" | No analysis run yet. Admin → Save & re-run, or `POST /api/v1/batch/analyse`. |
| Assumptions page shows "No assumptions have been set" | Seed did not complete. `python -m seeds.reset_demo --force`. |
| Numbers differ from this script | An assumption version other than v1 is active. Reset. |
| Anything else | `python -m scripts.preflight` — it names the failing layer. |
