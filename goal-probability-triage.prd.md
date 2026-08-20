# PRD — Goal-Probability Triage for Advisor Books

**Status:** Draft · **Date:** 2026-08-21 · **Supersedes the product framing in** `Readme.md` (PS-03)
**Constraint:** < 48 hours to demo · **Author:** megamindsresearch@gmail.com
**Architecture:** [`goal-probability-triage.architecture.md`](./goal-probability-triage.architecture.md) — the *how*, decided separately

> **What this document is.** Intent — the problem, the bet, and how we'd know we were wrong.
> **What it is not.** Engineering decisions. The component architecture, optimizer formulation,
> and ML/deterministic split supplied as input have been deliberately parked for `plan-architecture`
> (see Appendix A). They are good decisions; they are not PRD decisions.

---

## 0. Scope — locked

**Keep the existing 11 portfolio rules. Add goal-aware triage on top:**

1. **Capture** each client's goal — target corpus, target date, priority — in advisor-run onboarding.
2. **Calculate** goal-achievement probability under **versioned, Admin-owned assumptions**.
3. **Simulate** candidate actions and price each one by the goal probability it recovers.
4. **Rank** the advisor's book by **recoverable goal risk**, not breach severity.

The rules engine is not rewritten, not replaced, and not deprecated. It keeps running exactly as
built and takes on two new jobs: it **constrains** what the system may propose, and it **supplies
the candidate moves** that step 3 prices. Every insight card, threshold, config scope, fingerprint
and audit path in `Readme.md` survives intact.

**What changes is the ordering.** Today the queue answers *"what breached, and by how much money?"*
After this, it answers *"whose objective is slipping, how much of it can I get back, and what will
that cost?"* The breach is still shown — it stops being the thing that decides who gets called.

---

## 1. Problem Statement

An **independent RIA/MFD advisor** carrying 30–200 clients starts each week with no reliable way to
answer the only question that matters: *whose situation has actually deteriorated relative to what
they are trying to achieve?*

What the advisor can see today is portfolio-relative: allocations, drift, concentration, returns.
What they cannot see is person-relative. Two clients with identical 42% exposure to financial
services are not in identical trouble — one is 22 years from retirement with surplus income, the
other is 3 years from a house down-payment with no buffer. Today both surface identically, or not
at all.

**The cost of not solving it:** advisor attention is allocated by whoever calls loudest, whichever
threshold happens to breach, or account size. Clients drift off their goals silently, and the drift
is discovered late — when the remaining horizon is too short for the fix to work. The advisor's
scarcest asset is the ~5 conversations a week that change an outcome, and today those 5 are chosen
essentially at random.

> **Note on the existing system.** The committed PS-03 engine ranks by `severity × affected_amount`
> — a portfolio-relative measure. It answers "what breached?" It does not answer "who is off track?"
> Those are different questions, and today's queue conflates them.

---

## 2. Evidence

| # | Claim | Status |
|---|---|---|
| E1 | The advisor's core job is triage across a book, not analysis of one portfolio | **Evidenced** — PS-03 brief defines the deliverable as "a prioritised, explainable action queue so an advisor knows *which client to call first and why*" (`Readme.md` §1) |
| E2 | Explainability is a hard requirement, not a nice-to-have | **Evidenced** — "every number shown on screen must be reproducible from `(snapshot_id, rule_config_id)`" (`Readme.md` §2) |
| E3 | Configurable, versioned, audited assumptions are already a judged capability | **Evidenced** — Demo Scenario 15 (threshold change → recalculation → before/after delta) is the brief's flagship scenario (`Readme.md` §14) |
| E4 | Today's system has no representation of what a client is trying to achieve | **Evidenced** — schema carries `risk_category`, `model_portfolios`, thresholds; no goal, target corpus, horizon, or return assumption exists (`Readme.md` §9, §16) |
| E5 | Advisors would re-prioritise their week if shown goal risk instead of breach severity | **Assumption** — validate by showing both orderings over the same book and measuring rank divergence (§7, M1) |
| E6 | Advisors trust a probability enough to act on it | **Assumption** — untested. Mitigated by never presenting a bare number: every probability ships with its assumption set and a sensitivity band |
| E7 | Indian mass-affluent clients have articulable goals an advisor can capture at onboarding | **Assumption** — no advisor interviews conducted. Validate via 3 advisor conversations post-demo |

**Honest framing:** this is a hackathon build against a written brief (PS-03). No advisor interviews,
no design partner, no usage data. The problem is grounded in the brief and in the structure of the
existing system; the *switching* claims (E5–E7) are reasoned, not observed, and are marked as such.
Success at the demo horizon means a defensible, reproducible demonstration — not market traction.

---

## 3. Thesis — why build this, why now

**A rule breach is not client harm.** Every tool in the Indian market — Value Research, Kuvera,
INDmoney, Zerodha Console, the advisor's own Excel — computes portfolio characteristics and flags
deviations. Concentration, overlap, drift and XIRR are commodity outputs, available free, one
portfolio at a time. Competing on "we compute your exposures" is competing on table stakes.

**The unserved question is book-wide and person-relative.** No tool ranks *a whole book* by how much
of each client's objective is recoverable. That requires three things simultaneously, which is why
nobody has it: a quantitative representation of each client's objective, a way to price the gap
between where they are and where they need to be, and a way to compare that gap *across* clients on
one scale. Analytics tools have none of these, because they are built for one portfolio at a time.
Advisor CRMs have none of them, because they model relationships, not portfolios.

**Why the change makes the advisor switch.** Today the advisor's queue tells them a threshold moved.
The proposed queue tells them a client's odds moved, how much of that is recoverable, and what it
would cost to recover. The advisor's decision changes from *"should I mention this?"* to *"is this
worth the call this week?"* — which is the decision they are actually making.

**Why now, in this build.** The expensive machinery already exists and was built for a different
purpose: versioned configuration with five-level scope precedence, config fingerprinting, impact
preview, audit logging, before/after run comparison, and a pure engine that accepts unsaved input
(built for the what-if simulator). Return and risk assumptions are structurally *the same kind of
object as a threshold*. That means the differentiator — governed, versioned, inspectable assumptions
— costs a fraction of what it would cost greenfield.

**Why we are not shipping the optimizer or ML.** The input framing is right that "ML predicts,
optimization decides, rules constrain." It is also right that the binding constraint is not
computing the optimum — it is **not knowing whether the assumptions are true.** A team that ships a
mathematically elegant optimizer over unexamined return assumptions has built the exact failure the
input warns about. So the bet is inverted: **ship the uncertainty machinery first, the optimizer
second.** Governed assumptions plus simulation is the defensible core; the optimizer is an upgrade
to a system that already knows what it doesn't know.

---

## 4. Hypothesis

> *Drafted by me; we skipped this gate. Challenge the wording before building.*

```
We believe that ranking an advisor's book by RECOVERABLE GOAL RISK — rather than by
rule-breach severity — will cause independent advisors to contact a materially different
set of clients, resulting in advisor attention landing on the clients whose objectives
are genuinely at risk and still fixable.

We'll know we're RIGHT if:
  · Over the same seeded book, the goal-ranked queue and the severity-ranked queue
    disagree on the top 5 by at least 2 of the 5 (rank divergence is real, not
    cosmetic) — measurable at the demo horizon, on synthetic data.
  · An advisor shown both orderings picks the goal-ranked one and can articulate why,
    unprompted — 3 of 3 advisor conversations within 2 weeks post-demo.

We'll know we're WRONG if:
  · The two queues rank the same clients in essentially the same order. Then the goal
    layer is expensive decoration: severity was already a sufficient proxy, and we
    should ship the rules engine and stop.
  · Advisors look at the probability, ignore it, and scroll to the rule card anyway —
    meaning the unit of trust is the observable breach, not the modelled outcome.
  · Changing the return assumption within a defensible range (e.g. equity 8%–12%)
    reorders the top of the queue. Then the ranking is an artefact of an unknowable
    input, and we must present bands rather than an order.
```

**The third wrong-condition is the important one** and it is cheap to test: re-run the book under
low/base/high assumption sets and measure whether the top of the queue is stable. If it isn't, the
product's honest output is a *set* of at-risk clients, not a ranked list — and we should say so
rather than sort by noise.

---

## 5. Target User & JTBD

**Primary user — the independent RIA/MFD advisor.** 30–200 clients. Runs on Excel plus fund-house
portals. No quant team. Reviews client portfolios quarterly at best, reactively at worst. Buys and
uses the tool themselves.

**Job to be done:**

> **When** I sit down on Monday with 60 clients and no signal about which conversations matter,
> **I want to** see who is drifting away from what they're actually trying to achieve and what one
> change would most improve their odds, **so I can** spend the week on the five calls that change
> outcomes instead of the fifty that don't.

**Supporting roles**

| Role | Job in this product |
|---|---|
| **Admin** | Owns and versions the assumptions the whole system reasons from — return, volatility, correlation, thresholds, model portfolios. The governance seat. In an independent-advisor context this is often the same person wearing a second hat, which is fine; the *separation of the decision from the data it rests on* is the point. |
| **Investor** | Exists for identity and permissions. Their data — goals, horizon, income, risk tolerance — enters through an **advisor-run onboarding flow**, not through investor self-service. The onboarding flow is load-bearing; the investor's own screen is not, in this scope. |

**Non-users — explicitly not building for:**
- DIY retail investors with no advisor (a queue is meaningless with one portfolio)
- Anyone wanting trade execution or order routing
- Non-Indian tax and regulatory situations
- Institutional mandates, PMS/AIF compliance workflows
- Advisors wanting security selection or a market view — the system never says an asset will outperform

---

## 6. MVP — the thinnest line that proves the hypothesis

> *Also drafted rather than agreed. This is the cut line I'd defend under 48 hours.*

**Everything below exists to produce one screen: a book-wide queue ranked by recoverable goal risk,
where every number traces to a versioned assumption.** Nothing else ships.

1. **Goal capture in advisor-run onboarding.** Per client: target corpus, target date, priority, and
   the minimum life inputs the objective needs. Enough for a horizon and a required return — not the
   full investor model from the input framing.
2. **Governed capital-market assumptions.** Expected return, volatility and correlation per asset
   class become admin-owned, versioned, scope-resolved config — the same object class as today's
   thresholds, flowing through the same precedence, fingerprinting and audit path.
3. **Scenario engine.** Simulate many market paths per client; output the probability the goal is met
   and the distribution of outcomes (median, 5th, 95th percentile).
4. **Candidate actions, not optimization.** Each rule finding the existing engine already produces
   becomes a *candidate move*. Re-simulate with that move applied. The delta in goal probability is
   the move's value. No solver, no weight vector, no efficient frontier.
5. **The re-ranked queue.** Clients ranked on the blended basis: how far off track, how much is
   recoverable, how much is at stake, and how long since contact.
6. **Assumption-visible explainability.** Every probability displays the assumption set and version
   that produced it, and what the number becomes under low/high assumptions. The system never says
   "optimal" — it says "given these assumptions, and here is how much they matter."
7. **Rules unchanged.** The existing 11 rules keep running and become the constraint and candidate
   layer. No rewrite.

**The demo scene this exists to enable** — an extension of the brief's flagship Scenario 15:

> Admin lowers the long-run equity return assumption from 11% to 8%. Re-run. Four clients move from
> on-track to at-risk, the queue reorders live, and the before/after view shows exactly which
> assumption changed, who changed it, and when. The system has just demonstrated its own model risk.

**Explicitly out of the 48-hour MVP** (thesis, not scope): the optimizer · ML-estimated returns ·
tax-lot and transaction-cost engines · factor and look-through exposure · the investor-facing
surface · the monitoring engine.

**Door check**
- **Two-way (build now, reverse cheaply):** queue ranking basis · scenario count · goal capture
  fields · which rule findings become candidates.
- **One-way (spike before committing):** where assumptions live in the config model — get this wrong
  and versioning, fingerprinting and audit break, which is the entire differentiator. Also: whether
  goal probability is stable enough under plausible assumptions to sort by (wrong-condition three) —
  spike that in the first hours, not on stage.

---

## 7. Success Metrics

| # | Metric | Target | How measured |
|---|---|---|---|
| **M1** | **Rank divergence** — positional disagreement between the goal-ranked and severity-ranked queues over the same book | Top-5 differs by ≥2 clients | Compute both orderings over the seeded book; report the delta. *If this is ~0, the hypothesis is falsified — see §4* |
| **M2** | **Assumption traceability** — probabilities resolving to a named, versioned assumption set | 100% | Every displayed probability carries its config fingerprint; spot-check by clicking through from number to assumption version |
| **M3** | **Ranking stability under uncertainty** | Top-5 membership stable across the low/base/high sweep | Re-run the book under three assumption sets; compare top-5 membership. *Instability changes the product's output shape, not just a number* |
| **M4** | **Reproducibility** | Two runs, same snapshot + same fingerprint → identical probability | Seeded simulation; assert equality across runs. Non-negotiable — an unreproducible probability is not explainable |
| **M5** | **Time to first decision** — cold open to advisor naming who to call and why | < 30 seconds, no navigation | Timed walkthrough on the seeded demo book |
| **M6** | **Coverage** — clients with a goal, and therefore a rank | 100% of seeded; graceful fallback otherwise | Clients lacking a goal must be visibly unranked, never silently sorted to the bottom |

**Deliberately not metrics:** engagement, session length, insights generated. A system that generates
more insights is not better; one that generates the *right five* is.

---

## 8. Non-goals

1. **No security selection or market view.** The system never claims an asset will outperform.
2. **No ML in the shipped decision path.** ML remains thesis; governed assumptions ship first.
3. **No optimizer.** Candidate moves are compared, not solved for.
4. **No trade execution or broker integration.**
5. **No investor self-service surface.** Investor data arrives via advisor-run onboarding.
6. **No tax-lot, transaction-cost or capital-gains engine** — a real gap, named: a move that looks
   good pre-tax may not be. The MVP presents cost as unmodelled rather than modelled wrongly.
7. **No real market data ingestion.** Assumptions are governed inputs, not a live feed.
8. **No claim of optimality, ever.** The word does not appear in the UI.
9. **No regulated advice.** Output stays advisor-facing conversation prompts ("Discuss…", "Review…"),
   never directives — per the guardrail already established in `Readme.md` §17.

---

## 9. Open Questions

- [ ] **Q1 — Does the goal ranking actually diverge from severity ranking?** The hypothesis dies here if not. Test on seeded data in the first hours, before building any UI. *(Blocking)*
- [ ] **Q2 — Is the top of the queue stable across plausible assumption sets?** If not, the honest output is an at-risk set, not a ranked list. *(Blocking — changes the product's shape)*
- [ ] **Q3 — What happens to clients with no goal?** Unranked section, inferred default, or excluded? Decides whether the queue is usable before onboarding is complete.
- [ ] **Q4 — Where does "recoverable" break down?** A client who cannot reach their goal by any available move — top of the queue (most at risk) or bottom (nothing to do)? Opposite answers, both defensible.
- [ ] **Q5 — Does an advisor trust a probability, or does it read as false precision?** 87% vs 94% implies confidence the model does not have. Test band vs point presentation.
- [ ] **Q6 — Where is the SEBI line** for an advisor-facing tool that computes goal probability and names actions? Current mitigation is advisor-in-the-loop plus conversation-prompt phrasing; unverified.
- [ ] **Q7 — Do real advisors have goal data at all,** or is onboarding a wall the product never gets past? The biggest real-world risk, entirely untested (E7).
- [ ] **Q8 — Is the admin a real separate person** for an independent advisor, or a hat? Decides whether governance is a feature or friction.

---

## Appendix A — Deliberately handed to `plan-architecture`

The input framing contained substantial engineering thinking. It is **not** decided here, on purpose.
Carry these into the architecture session:

- The component decomposition: investor · asset · market · portfolio · scenario · optimization ·
  tax/cost · monitoring models
- Optimizer formulation (`max E[R(w)] − λ·Risk(w)`), the constraint set, and objective substitution
  (maximise P(goal) rather than expected return)
- The ML/deterministic boundary — "ML predicts, optimization decides, rules constrain"
- Simulation approach, path count, and how correlation structure is represented
- How assumptions attach to the existing config precedence and fingerprinting model **(spike first —
  this is the one-way door)**
- Where goals and the investor model live relative to the existing snapshot-immutability rule
- Whether the scenario engine stays inside the pure engine boundary that `Readme.md` §5 establishes

---

## Appendix B — Relationship to PS-03

This PRD supersedes the *product framing* of `Readme.md`, not its engineering. Specifically it breaks
the scope note *"does not forecast market returns · no ML in the critical path."* Goal probability
requires forward-looking return assumptions — that is a forecast, and pretending otherwise would be
dishonest.

The resolution: **the forecast is never hidden and never asserted.** It is an admin-governed,
versioned, inspectable input whose influence on the answer is displayed alongside the answer. The
system does not claim to know the future; it makes explicit what it has assumed about it, and shows
what changes when that assumption is wrong. Everything else in `Readme.md` — engine purity, snapshot
immutability, config fingerprinting, insight idempotency, the phrasing guardrails — is retained and
extended.
