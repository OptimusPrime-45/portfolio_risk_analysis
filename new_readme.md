# PS-03 — Investor Portfolio Risk & Opportunity Engine

**Explainable portfolio intelligence MVP for wealth advisors.**
Converts raw holdings data into a prioritised, explainable action queue so an advisor knows *which client to call first and why*.

> **Scope note:** This system performs deterministic, rule-based data analysis. It does **not** provide regulated investment advice, does **not** forecast market returns, and does **not** execute trades. Every insight is traceable to an observed metric, a configured threshold and a rule definition.

---

## 1. Table of Contents

1. [Problem Framing](#2-problem-framing)
2. [Tech Stack](#3-tech-stack)
3. [Roles & Permission Matrix](#4-roles--permission-matrix)
4. [System Architecture](#5-system-architecture)
5. [Detailed Workflow Architecture](#6-detailed-workflow-architecture)
6. [Rule Engine Design](#7-rule-engine-design)
7. [Prioritisation & Scoring Model](#8-prioritisation--scoring-model)
8. [Database Schema](#9-database-schema)
9. [Folder Structure](#10-folder-structure)
10. [API Surface](#11-api-surface)
11. [Screen Inventory](#12-screen-inventory)
12. [Development Phases](#13-development-phases)
13. [Demo Scenario Mapping](#14-demo-scenario-mapping)
14. [Bonus / Differentiator Hooks](#15-bonus--differentiator-hooks)
15. [Configuration Defaults](#16-configuration-defaults)
16. [Edge Cases & Guardrails](#17-edge-cases--guardrails)

---

## 2. Problem Framing

| Input | Engine | Output |
|---|---|---|
| Investor profile (risk category, age band, objective) | Normalisation → Metrics → Rules → Scoring | Prioritised risk/opportunity cards |
| Synthetic CAS / holdings (MF, equity, debt, cash) | Configurable thresholds resolved per scope | Affected amount + severity |
| Optional target/model allocation | Explainability payload per insight | Observed vs threshold + reason |
| Optional fund constituent data | Advisor action queue builder | Suggested high-level action |

**Core design principle:** every number shown on screen must be reproducible from `(snapshot_id, rule_config_id)`. No black-box scoring, no ML in the critical path.

---

## 3. Tech Stack

| Layer | Choice | Notes |
|---|---|---|
| Frontend | **Next.js 14+ (App Router), TypeScript** | Server components for read-heavy views, client components for interactive config/simulator |
| UI | Tailwind CSS + shadcn/ui + Recharts | Allocation donuts, drift bars, severity cards |
| State/Data | TanStack Query + Zustand (light) | Query cache keyed by `analysis_run_id` |
| Backend | **FastAPI (Python 3.11+)** | Pydantic v2 schemas, async routers |
| ORM | **SQLAlchemy 2.0 (async)** + Alembic | Declarative models, versioned migrations |
| Database | **Neon Postgres (serverless)** | Branching used for demo/reset data |
| Auth | JWT (access + refresh), bcrypt/argon2 | Role claim: `advisor` \| `admin` |
| Background work | FastAPI BackgroundTasks (MVP) → Celery/RQ + Redis (scale) | Batch analysis, PDF generation |
| Numerics | pandas + numpy | Normalisation and aggregation layer |
| Reporting | WeasyPrint / ReportLab | Bonus: advisor PDF pack |
| Testing | pytest + httpx (BE), Vitest + Playwright (FE) | Rule engine has golden-fixture tests |

---

## 4. Roles & Permission Matrix

### Advisor
Operational user. Works within their own book of clients.

### Admin
Configuration and governance user. Owns rule definitions, thresholds, model portfolios, users and audit.

| Capability | Advisor | Admin |
|---|:---:|:---:|
| Login / profile | ✅ | ✅ |
| View own assigned investors | ✅ | ✅ (all) |
| Upload / ingest portfolio data | ✅ (own clients) | ✅ (any) |
| Trigger analysis run | ✅ | ✅ |
| View insights & action queue | ✅ (own) | ✅ (all, read) |
| Acknowledge / dismiss / snooze insight | ✅ | ⚠️ read-only |
| Run what-if simulator | ✅ | ✅ |
| Generate client report | ✅ | ✅ |
| Batch analysis across own book | ✅ | ✅ (firm-wide) |
| Create/edit **rule definitions** | ❌ | ✅ |
| Edit **global / segment / risk-profile thresholds** | ❌ | ✅ |
| Edit **client-level threshold override** | ✅ (if delegation flag on) | ✅ |
| Manage severity bands & scoring weights | ❌ | ✅ |
| Manage model portfolios & target allocations | ❌ | ✅ |
| Manage users, assign investors to advisors | ❌ | ✅ |
| View audit log | ❌ | ✅ |

> Enforcement is two-layered: FastAPI dependency (`require_role`, `require_investor_access`) at the API, and route-group guards in Next.js middleware for UX. **The API is the source of truth** — the UI guard is convenience only.

---

## 5. System Architecture

```
┌──────────────────────────────────────────────────────────────────────────┐
│                         CLIENT (Browser)                                  │
│  Next.js App Router  ·  /(advisor)  ·  /(admin)  ·  /(auth)               │
│  Server Components (read views)  +  Client Components (config, simulator) │
└───────────────┬──────────────────────────────────────────────────────────┘
                │ HTTPS / JSON  (JWT in httpOnly cookie)
                │ Next Route Handlers act as thin BFF proxy (token injection)
┌───────────────▼──────────────────────────────────────────────────────────┐
│                        FastAPI APPLICATION                                │
│  ┌────────────────────────────────────────────────────────────────────┐  │
│  │ API LAYER      routers: auth, investors, portfolios, ingestion,    │  │
│  │                analysis, insights, rules, models, admin, reports   │  │
│  │                deps: auth guard, role guard, ownership guard       │  │
│  └───────────────┬────────────────────────────────────────────────────┘  │
│  ┌───────────────▼────────────────────────────────────────────────────┐  │
│  │ SERVICE LAYER  investor_service · ingestion_service ·              │  │
│  │                analysis_service · insight_service ·                │  │
│  │                config_service · report_service · batch_service     │  │
│  └───────────────┬────────────────────────────────────────────────────┘  │
│  ┌───────────────▼────────────────────────────────────────────────────┐  │
│  │ INTELLIGENCE ENGINE  (pure, deterministic, DB-agnostic)            │  │
│  │                                                                     │  │
│  │   ① Parser/Validator → ② Normaliser → ③ Metric Builder →           │  │
│  │   ④ Config Resolver → ⑤ Rule Registry (plug-in rules) →            │  │
│  │   ⑥ Scorer/Prioritiser → ⑦ Explainer → ⑧ Action Mapper            │  │
│  └───────────────┬────────────────────────────────────────────────────┘  │
│  ┌───────────────▼────────────────────────────────────────────────────┐  │
│  │ DATA ACCESS    SQLAlchemy 2.0 async repositories · Alembic         │  │
│  └───────────────┬────────────────────────────────────────────────────┘  │
└──────────────────┼───────────────────────────────────────────────────────┘
                   │
        ┌──────────▼──────────┐        ┌──────────────────────┐
        │   Neon Postgres     │        │  Object/File Storage │
        │  (holdings, rules,  │        │  (CAS uploads, PDFs) │
        │   insights, audit)  │        │  local FS in MVP     │
        └─────────────────────┘        └──────────────────────┘
```

### Architectural rules
1. **Engine purity** — `app/engine/*` receives plain dataclasses/DataFrames, returns plain results. No ORM sessions inside. This makes rules unit-testable and the what-if simulator trivial (same engine, unsaved input).
2. **Snapshot immutability** — holdings are never mutated. New data = new `portfolio_snapshot`. Insights always point at one snapshot.
3. **Config fingerprinting** — every analysis run stores a hash of the resolved config set. Changing a threshold produces a new fingerprint → a new run → side-by-side comparison for Demo Scenario 15.
4. **Insight idempotency** — a stable `insight_fingerprint` (`rule_code + dimension + dimension_value`) lets the system carry forward `acknowledged`/`dismissed` state across re-runs instead of resurfacing noise.

---

## 6. Detailed Workflow Architecture

### 6.1 End-to-end pipeline

```
STEP 0  AUTH
  Login → JWT (role, user_id) → httpOnly cookie → all requests scoped

STEP 1  INGESTION
  Advisor uploads CAS/holdings CSV/JSON  ─or─  selects seeded synthetic investor
        │
        ├─ ingestion_jobs row created (status = pending)
        ├─ Schema validation (required columns, types, dates)
        ├─ Row-level validation (negative units, null ISIN, unknown asset class)
        ├─ Instrument resolution:
        │      ISIN/scheme_code match → instruments master
        │      no match → create provisional instrument (flag: unmapped = true)
        ├─ Valid rows → holdings ; invalid rows → error_report_json
        └─ portfolio_snapshot created (as_of_date, is_latest = true;
                                       previous snapshot demoted)

STEP 2  NORMALISATION
  Raw holdings → canonical frame
        ├─ Currency + unit normalisation
        ├─ current_value = units × current_price (or supplied)
        ├─ invested_value = units × avg_cost  (or supplied)
        ├─ unrealised_gain, absolute return %
        ├─ Taxonomy mapping:
        │      instrument_type → asset_class (equity/debt/hybrid/cash/alternate)
        │      scheme → sub_category (large/mid/small cap, liquid, gilt…)
        │      equity → sector / industry
        │      MF → look-through sector via fund_holdings (if available)
        └─ weight_pct = current_value / portfolio_current_value

STEP 3  METRIC BUILD
  Aggregations persisted to portfolio_metrics (one row per dimension slice)
        ├─ by asset_class      (equity 62%, debt 20%, cash 18%…)
        ├─ by sector           (financials 42%, IT 15%…)
        ├─ by instrument       (single-stock/single-fund weights)
        ├─ by category         (large cap, liquid fund…)
        ├─ by AMC/issuer       (concentration at fund-house level)
        └─ portfolio totals    (invested, current, gain, cash balance, count)

STEP 4  CONFIG RESOLUTION
  For each active rule_definition, resolve effective params by precedence:
        investor override  >  advisor override  >  segment  >
        risk_category  >  global default
  Output: ResolvedConfig{rule_code, params, severity_weights,
                         min_opportunity_amount, priority_weight}
  A SHA-256 of the full resolved set = config_fingerprint

STEP 5  RULE EXECUTION
  analysis_run created (status = running)
  Rule registry iterates enabled rules, each receives
        (PortfolioContext, InvestorContext, ResolvedConfig)
  and returns 0..N RuleFinding objects:
        rule_code, dimension, dimension_value,
        observed_value, threshold_value, operator,
        breach_magnitude, affected_amount, contributing_holding_ids,
        evidence (dict)
  Findings below min_opportunity_amount are suppressed (with a suppressed flag
  retained in the run log for transparency).

STEP 6  SCORING & PRIORITISATION
        breach_norm  = clamp((observed − threshold) / threshold, 0, 1)
        amount_norm  = min(affected_amount / normalisation_cap, 1)
        rule_norm    = rule_priority_weight / max_rule_weight
        priority_score = 100 × (w_breach·breach_norm
                               + w_amount·amount_norm
                               + w_rule·rule_norm)
        severity = severity_band lookup(priority_score)
  Portfolio health score = 100 − Σ(severity_deduction) clamped to [0,100]

STEP 7  EXPLAINABILITY RENDERING
  Explanation template hydrated with real values:
    "Financial services makes up 42.0% of the portfolio (₹8,40,000)
     against the configured 30% sector concentration limit for a
     Moderate risk profile. Excess exposure: 12.0 pp ≈ ₹2,40,000."
  Suggested action template hydrated:
    "Discuss trimming ~₹2.4L of financial-sector exposure and
     redeploying into under-weight sectors."
  Both stored on the insight row → screen and PDF read the same text.

STEP 8  PERSISTENCE
  insights inserted (+ insight_holdings link rows)
  Prior-run state carried forward via insight_fingerprint
  analysis_run marked success with totals + health score

STEP 9  ACTION QUEUE ASSEMBLY
  Advisor dashboard queries insights across the advisor's book:
        ORDER BY severity_rank DESC, priority_score DESC, affected_amount DESC
        WHERE status = 'open'
  Grouped by investor → "Call Ramesh first: 2 high-severity, ₹6.6L affected"

STEP 10 ADVISOR ACTION LOOP
  acknowledge / snooze(until) / dismiss(reason) / mark_discussed
        → insight_actions row + insight.status update + audit_log entry

STEP 11 CONFIG CHANGE RE-RUN  (Demo Scenario 15)
  Admin edits sector threshold 30% → 40%
        → new rule_config version (old row retained, effective_from set)
        → affected portfolios flagged stale
        → re-run triggered (manual button or auto)
        → new analysis_run with new config_fingerprint
        → UI shows "Before vs After": insight count, severity mix, health score
```

### 6.2 Sequence — "Analyse a portfolio"

```
Advisor UI        Next BFF        FastAPI          Engine           Neon
    │                │               │                │               │
    ├─ POST analyse ─►               │                │               │
    │                ├─ + JWT ──────►│                │               │
    │                │               ├─ authz check ──┼──────────────►│
    │                │               ├─ load snapshot ┼──────────────►│
    │                │               ├─ resolve config┼──────────────►│
    │                │               ├─ run pipeline ►│               │
    │                │               │                ├─ normalise    │
    │                │               │                ├─ metrics      │
    │                │               │                ├─ rules        │
    │                │               │                ├─ score        │
    │                │               │◄─ findings ────┤               │
    │                │               ├─ persist run + insights ──────►│
    │                │◄─ run_id ─────┤                │               │
    │◄─ 202 + run_id ┤               │                │               │
    ├─ GET /insights?run_id ────────►│                │               │
    │◄─ prioritised cards ───────────┤                │               │
```

### 6.3 Batch (advisor-wide) flow

```
Advisor/Admin → POST /batch/analyse {scope: my_book | firm}
   → batch_run created
   → fan-out: for each investor's latest snapshot → analysis pipeline
   → aggregate rollup: top rules fired, total ₹ at risk, total ₹ opportunity,
     clients with idle cash, clients breaching allocation
   → "Advisor-wide opportunity" screen: e.g. "₹42L idle cash across 9 clients"
```

---

## 7. Rule Engine Design

### 7.1 Plug-in contract

Every rule is a class registered in a registry, so adding a rule = adding one file.

```
BaseRule
  code                : str            # SECTOR_CONCENTRATION
  name                : str
  insight_type        : risk | opportunity
  dimension           : instrument | sector | asset_class | cash | portfolio
  required_params     : list[str]
  explanation_template: str
  action_template     : str

  def evaluate(ctx: PortfolioContext,
               investor: InvestorContext,
               cfg: ResolvedConfig) -> list[RuleFinding]
```

### 7.2 Rule catalogue (MVP = first 5; rest are stretch)

| # | Code | Type | Observed metric | Threshold param | Affected amount | Explanation gist |
|---|---|---|---|---|---|---|
| 1 | `SINGLE_STOCK_CONCENTRATION` | Risk | Max single instrument weight % | `max_single_instrument_pct` | (weight − threshold) × portfolio value | One holding dominates the portfolio |
| 2 | `SECTOR_CONCENTRATION` | Risk | Weight % per sector | `max_sector_pct` | Excess pp × portfolio value | Sector exposure exceeds diversification limit |
| 3 | `ASSET_ALLOCATION_MISMATCH` | Risk | Actual vs model band per asset class | `model_allocation` bands + `drift_tolerance_pp` | Rebalancing amount to reach target | Allocation drifted outside the model band |
| 4 | `IDLE_CASH` | Opportunity | Cash + liquid balance (₹ and %) | `idle_cash_amount`, `idle_cash_pct` | Amount above threshold | Un-deployed cash earning sub-optimal return |
| 5 | `RISK_PROFILE_MISMATCH` | Risk | Portfolio equity % vs risk-profile band | `profile_equity_band` | Value outside band | Portfolio aggressiveness ≠ stated risk category |
| 6 | `LOW_DIVERSIFICATION` | Risk | Effective holdings count / HHI index | `min_holdings`, `max_hhi` | Portfolio value | Too few effective positions |
| 7 | `AMC_CONCENTRATION` | Risk | Weight % per fund house | `max_amc_pct` | Excess amount | Single AMC dominance |
| 8 | `FUND_OVERLAP` (bonus) | Risk | Pairwise overlap % between funds | `max_overlap_pct` | Overlapping corpus | Two funds hold the same underlying stocks |
| 9 | `UNDERPERFORMING_HOLDING` | Opportunity | Absolute return % vs category benchmark flag | `underperf_threshold_pct`, `min_holding_period_days` | Holding value | Review candidate (no advice, review flag only) |
| 10 | `SMALL_HOLDING_CLUTTER` | Opportunity | Holdings below X% weight | `min_holding_weight_pct` | Sum of those holdings | Consolidation opportunity |

### 7.3 Config scope precedence

```
┌────────────────────────────────────────────────────┐
│ 1. INVESTOR  override  (scope_type = investor)     │  most specific
│ 2. ADVISOR   override  (scope_type = advisor)      │
│ 3. SEGMENT   (mass / affluent / HNI)               │
│ 4. RISK_CATEGORY (conservative/moderate/aggressive)│
│ 5. GLOBAL default                                  │  fallback
└────────────────────────────────────────────────────┘
Resolver merges params key-by-key (not whole-object replace),
so a client override can change only `max_sector_pct` and inherit the rest.
```

### 7.4 Explainability payload (stored per insight)

```
{
  "rule_code": "SECTOR_CONCENTRATION",
  "dimension": "sector",
  "dimension_value": "Financial Services",
  "observed": {"value": 42.0, "unit": "pct", "amount": 840000},
  "threshold": {"value": 30.0, "unit": "pct", "operator": ">",
                "source_scope": "risk_category:moderate",
                "config_version": 3},
  "breach": {"magnitude_pp": 12.0, "excess_amount": 240000},
  "contributing_holdings": [
     {"name": "HDFC Bank", "value": 420000, "weight": 21.0},
     {"name": "ICICI Bank", "value": 260000, "weight": 13.0},
     {"name": "SBI Cards",  "value": 160000, "weight":  8.0}
  ],
  "why": "Sector weight exceeds the configured limit for this risk profile.",
  "computed_at": "2026-08-20T10:14:22Z",
  "config_fingerprint": "a91c…"
}
```

---

## 8. Prioritisation & Scoring Model

```
breach_norm  = clamp((observed − threshold) / threshold, 0, 1)      # relative breach
amount_norm  = min(affected_amount / amount_normalisation_cap, 1)   # ₹ materiality
rule_norm    = rule_priority_weight / max_rule_priority_weight      # business weight

priority_score = 100 × ( w_breach·breach_norm
                       + w_amount·amount_norm
                       + w_rule·rule_norm )

default weights: w_breach = 0.40, w_amount = 0.40, w_rule = 0.20   (admin-editable)
```

**Severity bands** (admin-editable in `severity_bands`):

| Band | Score range | Colour token | Deduction from health score |
|---|---|---|---|
| Critical | 80–100 | red | 25 |
| High | 60–79 | orange | 15 |
| Medium | 35–59 | amber | 8 |
| Low | 0–34 | slate | 3 |

**Portfolio health score** = `clamp(100 − Σ deductions, 0, 100)`, with per-rule deduction capped once so ten low-severity items can't sink a fundamentally sound portfolio. Displayed with a breakdown ("−25 sector concentration, −15 allocation drift") so it is explainable, not a magic number.

---

## 9. Database Schema

Tables, fields and relationships only. Conventions: every table has `id` (UUID PK), `created_at`, `updated_at` unless noted. `↦` denotes a foreign key.

### 9.1 Identity & governance

**`users`**
| Field | Type | Notes |
|---|---|---|
| id | UUID | PK |
| email | string | unique |
| password_hash | string | |
| full_name | string | |
| role | enum | `advisor` \| `admin` |
| phone | string | nullable |
| is_active | bool | default true |
| last_login_at | timestamp | nullable |
| created_by | UUID ↦ users.id | nullable, self-ref |

**`advisor_profiles`** *(1:1 with users where role = advisor)*
| Field | Type | Notes |
|---|---|---|
| id | UUID | PK |
| user_id | UUID ↦ users.id | unique |
| employee_code | string | |
| branch | string | |
| segment_focus | enum | mass / affluent / HNI |
| can_override_thresholds | bool | delegation flag |

**`audit_logs`**
| Field | Type | Notes |
|---|---|---|
| id | UUID | PK |
| actor_user_id | UUID ↦ users.id | |
| action | string | `RULE_CONFIG_UPDATED`, `INSIGHT_DISMISSED`… |
| entity_type | string | |
| entity_id | UUID | |
| before_json | JSONB | nullable |
| after_json | JSONB | nullable |
| ip_address | string | nullable |
| created_at | timestamp | |

---

### 9.2 Client & portfolio domain

**`investors`**
| Field | Type | Notes |
|---|---|---|
| id | UUID | PK |
| advisor_id | UUID ↦ users.id | owning advisor |
| client_code | string | unique |
| full_name | string | |
| email / phone | string | nullable |
| age_band | enum | `<30`, `30-45`, `45-60`, `60+` |
| risk_category | enum | conservative / moderate / aggressive |
| investment_objective | enum | nullable — growth / income / preservation / tax_saving |
| segment | enum | mass / affluent / HNI |
| model_portfolio_id | UUID ↦ model_portfolios.id | nullable override |
| investment_horizon_years | int | nullable |
| kyc_status | enum | nullable |
| is_active | bool | |

**`portfolios`** *(container; one investor may hold multiple, e.g. self + spouse)*
| Field | Type | Notes |
|---|---|---|
| id | UUID | PK |
| investor_id | UUID ↦ investors.id | |
| name | string | "Primary CAS" |
| base_currency | string | default INR |
| source | enum | cas_upload / manual / api / seed |
| is_primary | bool | |

**`portfolio_snapshots`** *(immutable point-in-time state)*
| Field | Type | Notes |
|---|---|---|
| id | UUID | PK |
| portfolio_id | UUID ↦ portfolios.id | |
| ingestion_job_id | UUID ↦ ingestion_jobs.id | nullable |
| as_of_date | date | |
| total_invested_value | numeric(18,2) | |
| total_current_value | numeric(18,2) | |
| total_unrealised_gain | numeric(18,2) | |
| cash_balance | numeric(18,2) | |
| holdings_count | int | |
| is_latest | bool | only one true per portfolio |

**`instruments`** *(master data)*
| Field | Type | Notes |
|---|---|---|
| id | UUID | PK |
| isin | string | nullable, indexed |
| scheme_code / symbol | string | nullable |
| name | string | |
| instrument_type | enum | equity / mutual_fund / etf / bond / fd / cash |
| asset_class | enum | equity / debt / hybrid / cash / commodity / alternate |
| sub_category | string | large_cap / mid_cap / liquid / gilt … |
| sector | string | nullable (equities) |
| industry | string | nullable |
| amc_or_issuer | string | nullable |
| benchmark_name | string | nullable |
| currency | string | |
| is_unmapped | bool | true if auto-created during ingestion |
| is_active | bool | |

**`holdings`**
| Field | Type | Notes |
|---|---|---|
| id | UUID | PK |
| snapshot_id | UUID ↦ portfolio_snapshots.id | |
| instrument_id | UUID ↦ instruments.id | |
| folio_number | string | nullable |
| units | numeric(20,4) | |
| avg_cost_price | numeric(18,4) | nullable |
| current_price | numeric(18,4) | |
| price_date | date | |
| invested_value | numeric(18,2) | |
| current_value | numeric(18,2) | |
| unrealised_gain | numeric(18,2) | derived |
| absolute_return_pct | numeric(9,4) | derived |
| weight_pct | numeric(9,4) | derived, stored |
| asset_class_override | string | nullable |
| sector_override | string | nullable |
| holding_since | date | nullable |

**`transactions`** *(optional enrichment — SIP detection, holding period)*
| Field | Type | Notes |
|---|---|---|
| id | UUID | PK |
| portfolio_id | UUID ↦ portfolios.id | |
| instrument_id | UUID ↦ instruments.id | |
| txn_type | enum | buy / sell / sip / dividend / switch_in / switch_out / redemption |
| txn_date | date | |
| units | numeric(20,4) | |
| price | numeric(18,4) | |
| amount | numeric(18,2) | |

**`fund_holdings`** *(look-through constituents — powers overlap analysis)*
| Field | Type | Notes |
|---|---|---|
| id | UUID | PK |
| fund_instrument_id | UUID ↦ instruments.id | the mutual fund |
| underlying_instrument_id | UUID ↦ instruments.id | nullable if unmapped |
| underlying_name | string | |
| underlying_isin | string | nullable |
| sector | string | nullable |
| weight_pct | numeric(9,4) | |
| as_of_date | date | |

**`ingestion_jobs`**
| Field | Type | Notes |
|---|---|---|
| id | UUID | PK |
| uploaded_by | UUID ↦ users.id | |
| investor_id | UUID ↦ investors.id | nullable until resolved |
| file_name | string | |
| file_type | enum | csv / json / xlsx |
| storage_path | string | |
| total_rows / valid_rows / error_rows | int | |
| status | enum | pending / validating / success / partial / failed |
| error_report_json | JSONB | row-level errors |

---

### 9.3 Configuration domain (admin-owned)

**`model_portfolios`**
| Field | Type | Notes |
|---|---|---|
| id | UUID | PK |
| name | string | "Moderate Balanced v2" |
| risk_category | enum | default mapping target |
| description | text | |
| version | int | |
| is_active | bool | |
| created_by | UUID ↦ users.id | |

**`model_allocations`** *(child of model_portfolios)*
| Field | Type | Notes |
|---|---|---|
| id | UUID | PK |
| model_portfolio_id | UUID ↦ model_portfolios.id | |
| asset_class | enum | equity / debt / cash / hybrid / alternate |
| min_pct | numeric(6,2) | |
| target_pct | numeric(6,2) | |
| max_pct | numeric(6,2) | |

> Constraint: per model, `Σ target_pct = 100`.

**`rule_definitions`** *(catalogue — what a rule is)*
| Field | Type | Notes |
|---|---|---|
| id | UUID | PK |
| code | string | unique — `SECTOR_CONCENTRATION` |
| name | string | |
| description | text | |
| insight_type | enum | risk / opportunity |
| dimension | enum | instrument / sector / asset_class / cash / portfolio / fund_pair |
| default_params_json | JSONB | `{"max_sector_pct": 30}` |
| param_schema_json | JSONB | drives admin form rendering + validation |
| explanation_template | text | with `{placeholders}` |
| action_template | text | |
| default_priority_weight | int | 1–10 |
| is_system | bool | system rules cannot be deleted, only disabled |
| is_active | bool | |

**`rule_configs`** *(scoped, versioned values — what a rule is set to)*
| Field | Type | Notes |
|---|---|---|
| id | UUID | PK |
| rule_definition_id | UUID ↦ rule_definitions.id | |
| scope_type | enum | global / risk_category / segment / advisor / investor |
| scope_ref_id | UUID | nullable (null for global; enum value stored in scope_ref_key) |
| scope_ref_key | string | nullable — e.g. `moderate`, `HNI` |
| params_json | JSONB | partial override, merged by resolver |
| priority_weight | int | nullable override |
| min_opportunity_amount | numeric(18,2) | nullable override |
| is_enabled | bool | |
| version | int | |
| effective_from | timestamp | |
| superseded_by_id | UUID ↦ rule_configs.id | nullable — history chain |
| created_by | UUID ↦ users.id | |

> Unique active config per `(rule_definition_id, scope_type, scope_ref_key, is_enabled=true)`.

**`severity_bands`**
| Field | Type | Notes |
|---|---|---|
| id | UUID | PK |
| name | enum | low / medium / high / critical |
| min_score / max_score | numeric(6,2) | |
| health_deduction | numeric(6,2) | |
| colour_token | string | |
| sort_order | int | |

**`scoring_settings`**
| Field | Type | Notes |
|---|---|---|
| id | UUID | PK |
| scope_type | enum | global / advisor |
| scope_ref_id | UUID | nullable |
| weight_breach | numeric(4,2) | default 0.40 |
| weight_amount | numeric(4,2) | default 0.40 |
| weight_rule | numeric(4,2) | default 0.20 |
| amount_normalisation_cap | numeric(18,2) | default 1,000,000 |
| health_formula_version | string | |
| is_active | bool | |

---

### 9.4 Analysis & output domain

**`analysis_runs`**
| Field | Type | Notes |
|---|---|---|
| id | UUID | PK |
| portfolio_id | UUID ↦ portfolios.id | |
| snapshot_id | UUID ↦ portfolio_snapshots.id | |
| batch_run_id | UUID ↦ batch_runs.id | nullable |
| triggered_by | UUID ↦ users.id | |
| trigger_type | enum | manual / ingestion / config_change / batch / simulation |
| config_fingerprint | string | SHA-256 of resolved config set |
| status | enum | queued / running / success / failed |
| started_at / completed_at | timestamp | |
| duration_ms | int | |
| insights_count | int | |
| total_amount_at_risk | numeric(18,2) | |
| total_opportunity_amount | numeric(18,2) | |
| health_score | numeric(6,2) | |
| error_message | text | nullable |

**`portfolio_metrics`** *(cached normalised aggregates per snapshot)*
| Field | Type | Notes |
|---|---|---|
| id | UUID | PK |
| snapshot_id | UUID ↦ portfolio_snapshots.id | |
| dimension_type | enum | asset_class / sector / instrument / sub_category / amc |
| dimension_value | string | "Financial Services" |
| invested_value | numeric(18,2) | |
| current_value | numeric(18,2) | |
| weight_pct | numeric(9,4) | |
| holdings_count | int | |

> Unique on `(snapshot_id, dimension_type, dimension_value)`.

**`insights`**
| Field | Type | Notes |
|---|---|---|
| id | UUID | PK |
| analysis_run_id | UUID ↦ analysis_runs.id | |
| investor_id | UUID ↦ investors.id | denormalised for queue queries |
| rule_definition_id | UUID ↦ rule_definitions.id | |
| rule_config_id | UUID ↦ rule_configs.id | which config produced it |
| insight_fingerprint | string | `rule_code:dimension:value` — carries state across runs |
| insight_type | enum | risk / opportunity |
| title | string | |
| dimension | enum | |
| dimension_value | string | |
| observed_value | numeric(18,4) | |
| observed_unit | enum | pct / amount / count / ratio |
| observed_amount | numeric(18,2) | ₹ behind the metric |
| threshold_value | numeric(18,4) | |
| threshold_operator | enum | `>` `<` `outside_band` |
| threshold_source_scope | string | "risk_category:moderate" |
| breach_magnitude | numeric(18,4) | |
| affected_amount | numeric(18,2) | headline ₹ |
| priority_score | numeric(6,2) | |
| severity | enum | low / medium / high / critical |
| explanation_text | text | rendered |
| suggested_action | text | rendered |
| evidence_json | JSONB | full payload (§7.4) |
| status | enum | open / acknowledged / snoozed / dismissed / resolved / superseded |
| snoozed_until | timestamp | nullable |

**`insight_holdings`** *(which holdings drive this insight)*
| Field | Type | Notes |
|---|---|---|
| id | UUID | PK |
| insight_id | UUID ↦ insights.id | |
| holding_id | UUID ↦ holdings.id | |
| contribution_amount | numeric(18,2) | |
| contribution_weight_pct | numeric(9,4) | |

**`insight_actions`** *(advisor workflow trail)*
| Field | Type | Notes |
|---|---|---|
| id | UUID | PK |
| insight_id | UUID ↦ insights.id | |
| advisor_id | UUID ↦ users.id | |
| action_type | enum | acknowledge / snooze / dismiss / mark_discussed / reopen |
| note | text | nullable |
| snooze_until | timestamp | nullable |
| created_at | timestamp | |

**`batch_runs`**
| Field | Type | Notes |
|---|---|---|
| id | UUID | PK |
| initiated_by | UUID ↦ users.id | |
| scope | enum | my_book / firm / segment |
| scope_ref_key | string | nullable |
| investor_count / completed_count / failed_count | int | |
| status | enum | queued / running / success / partial / failed |
| summary_json | JSONB | rollup: top rules, total ₹ idle cash, etc. |
| started_at / completed_at | timestamp | |

---

### 9.5 Bonus-feature tables

**`overlap_results`**
| Field | Type | Notes |
|---|---|---|
| id | UUID | PK |
| analysis_run_id | UUID ↦ analysis_runs.id | |
| fund_a_instrument_id | UUID ↦ instruments.id | |
| fund_b_instrument_id | UUID ↦ instruments.id | |
| overlap_pct | numeric(6,2) | weight-based |
| common_holdings_count | int | |
| overlapping_amount | numeric(18,2) | |
| details_json | JSONB | common stock list with weights |

**`simulations`** *(what-if / rebalancing)*
| Field | Type | Notes |
|---|---|---|
| id | UUID | PK |
| portfolio_id | UUID ↦ portfolios.id | |
| base_snapshot_id | UUID ↦ portfolio_snapshots.id | |
| created_by | UUID ↦ users.id | |
| name | string | |
| input_changes_json | JSONB | `[{action: sell, instrument_id, amount}, …]` |
| resulting_metrics_json | JSONB | post-change allocation |
| resulting_insights_json | JSONB | insights that would remain/disappear |
| health_score_before / health_score_after | numeric(6,2) | |
| is_saved | bool | |

**`reports`**
| Field | Type | Notes |
|---|---|---|
| id | UUID | PK |
| investor_id | UUID ↦ investors.id | |
| analysis_run_id | UUID ↦ analysis_runs.id | |
| report_type | enum | client_summary / advisor_action_pack / batch_rollup |
| file_path | string | |
| status | enum | generating / ready / failed |
| generated_by | UUID ↦ users.id | |
| generated_at | timestamp | |

---

### 9.6 Relationship map

```
users(advisor) ──1:N──► investors ──1:N──► portfolios ──1:N──► portfolio_snapshots
users(admin)   ──1:N──► rule_configs                                    │
users          ──1:1──► advisor_profiles                                │
                                                                        ├──1:N──► holdings ──N:1──► instruments
investors      ──N:1──► model_portfolios ──1:N──► model_allocations     │
portfolios     ──1:N──► transactions ──N:1──► instruments               ├──1:N──► portfolio_metrics
instruments    ──1:N──► fund_holdings ──N:1──► instruments (underlying) │
                                                                        └──1:N──► analysis_runs
rule_definitions ──1:N──► rule_configs (scoped, versioned)                          │
rule_definitions ──1:N──► insights                                                  ├──1:N──► insights
rule_configs     ──1:N──► insights                                                  ├──1:N──► overlap_results
insights ──1:N──► insight_holdings ──N:1──► holdings                                └──0:1──► reports
insights ──1:N──► insight_actions ──N:1──► users
batch_runs ──1:N──► analysis_runs
ingestion_jobs ──1:1──► portfolio_snapshots
users ──1:N──► audit_logs
```

**Key indexes to create:**
`insights(investor_id, status, severity, priority_score DESC)` · `insights(analysis_run_id)` · `insights(insight_fingerprint)` · `holdings(snapshot_id)` · `portfolio_metrics(snapshot_id, dimension_type)` · `portfolio_snapshots(portfolio_id, is_latest)` · `rule_configs(rule_definition_id, scope_type, scope_ref_key)` · `instruments(isin)`

---

## 10. Folder Structure

### 10.1 Repository root

```
portfolio-risk-engine/
├── backend/
├── frontend/
├── docs/
│   ├── architecture.md
│   ├── rule-catalogue.md
│   ├── demo-script.md
│   └── erd.png
├── data/
│   └── synthetic/            # sample CAS CSVs for demo
├── docker-compose.yml
├── .env.example
└── README.md
```

### 10.2 Backend (FastAPI)

```
backend/
├── app/
│   ├── main.py                       # app factory, CORS, routers, lifespan
│   ├── core/
│   │   ├── config.py                 # pydantic-settings, Neon URL, JWT secrets
│   │   ├── security.py               # hashing, JWT encode/decode
│   │   ├── dependencies.py           # get_db, get_current_user, require_role,
│   │   │                             # require_investor_access
│   │   ├── exceptions.py             # domain exceptions + handlers
│   │   ├── logging.py
│   │   └── constants.py              # enums: AssetClass, Severity, RuleCode…
│   ├── db/
│   │   ├── base.py                   # DeclarativeBase, naming convention
│   │   ├── session.py                # async engine + session factory (Neon pooling)
│   │   └── init_db.py
│   ├── models/                       # SQLAlchemy ORM (1 file per domain)
│   │   ├── user.py
│   │   ├── investor.py
│   │   ├── portfolio.py              # portfolios, snapshots, holdings, transactions
│   │   ├── instrument.py             # instruments, fund_holdings
│   │   ├── config.py                 # rule_definitions, rule_configs,
│   │   │                             # model_portfolios, severity_bands, scoring
│   │   ├── analysis.py               # analysis_runs, portfolio_metrics
│   │   ├── insight.py                # insights, insight_holdings, insight_actions
│   │   ├── batch.py                  # batch_runs, ingestion_jobs
│   │   ├── bonus.py                  # overlap_results, simulations, reports
│   │   └── audit.py
│   ├── schemas/                      # Pydantic v2 request/response
│   │   ├── auth.py  investor.py  portfolio.py  holding.py
│   │   ├── rule.py  insight.py  analysis.py  admin.py
│   │   ├── simulation.py  report.py  common.py
│   ├── api/
│   │   └── v1/
│   │       ├── router.py             # aggregates all routers
│   │       └── routes/
│   │           ├── auth.py
│   │           ├── investors.py
│   │           ├── portfolios.py
│   │           ├── ingestion.py
│   │           ├── analysis.py
│   │           ├── insights.py
│   │           ├── action_queue.py
│   │           ├── simulation.py
│   │           ├── reports.py
│   │           ├── batch.py
│   │           └── admin/
│   │               ├── rules.py
│   │               ├── models.py     # model portfolios
│   │               ├── scoring.py
│   │               ├── users.py
│   │               └── audit.py
│   ├── repositories/                 # thin data-access, keeps services clean
│   │   ├── investor_repo.py  portfolio_repo.py  insight_repo.py
│   │   ├── config_repo.py    analysis_repo.py
│   ├── services/                     # orchestration (DB + engine)
│   │   ├── auth_service.py
│   │   ├── ingestion_service.py      # parse → validate → persist snapshot
│   │   ├── instrument_service.py     # ISIN resolution, taxonomy mapping
│   │   ├── analysis_service.py       # the pipeline conductor
│   │   ├── insight_service.py        # state carry-forward, action queue
│   │   ├── config_service.py         # CRUD + versioning + fingerprint
│   │   ├── simulation_service.py
│   │   ├── batch_service.py
│   │   ├── report_service.py
│   │   └── audit_service.py
│   ├── engine/                       # ★ PURE — no ORM, no I/O
│   │   ├── contracts.py              # PortfolioContext, InvestorContext,
│   │   │                             # ResolvedConfig, RuleFinding dataclasses
│   │   ├── pipeline.py               # normalise → metrics → rules → score → explain
│   │   ├── normalisation/
│   │   │   ├── normaliser.py
│   │   │   ├── taxonomy.py           # instrument_type → asset_class maps
│   │   │   └── lookthrough.py        # MF → underlying sector expansion
│   │   ├── metrics/
│   │   │   ├── aggregator.py         # by asset_class/sector/instrument/amc
│   │   │   └── indices.py            # HHI, effective holdings count
│   │   ├── rules/
│   │   │   ├── base.py               # BaseRule ABC
│   │   │   ├── registry.py           # @register decorator, discovery
│   │   │   ├── single_stock_concentration.py
│   │   │   ├── sector_concentration.py
│   │   │   ├── asset_allocation_mismatch.py
│   │   │   ├── idle_cash.py
│   │   │   ├── risk_profile_mismatch.py
│   │   │   ├── low_diversification.py
│   │   │   ├── amc_concentration.py
│   │   │   ├── fund_overlap.py
│   │   │   └── small_holding_clutter.py
│   │   ├── config_resolver.py        # scope precedence + param merge + fingerprint
│   │   ├── scoring/
│   │   │   ├── prioritiser.py        # priority_score, severity band
│   │   │   └── health_score.py
│   │   ├── explain/
│   │   │   ├── templates.py
│   │   │   └── renderer.py           # hydrate templates, format ₹ in lakh/crore
│   │   └── simulator/
│   │       └── whatif.py             # apply changes → re-run pipeline in memory
│   ├── workers/
│   │   ├── tasks.py                  # batch analysis, PDF generation
│   │   └── scheduler.py              # optional periodic re-run
│   └── utils/
│       ├── money.py                  # ₹ formatting: 4,20,000 → "₹4.2 L"
│       ├── validators.py
│       └── hashing.py
├── alembic/
│   ├── env.py
│   └── versions/
├── seeds/
│   ├── seed_rules.py                 # 10 rule_definitions + global configs
│   ├── seed_models.py                # 3 model portfolios by risk category
│   ├── seed_instruments.py
│   └── seed_demo_investors.py        # ★ the 5 demo scenarios
├── tests/
│   ├── conftest.py
│   ├── unit/engine/                  # golden fixtures per rule
│   ├── unit/services/
│   └── integration/api/
├── requirements.txt  /  pyproject.toml
└── Dockerfile
```

### 10.3 Frontend (Next.js App Router)

```
frontend/
├── src/
│   ├── app/
│   │   ├── layout.tsx
│   │   ├── page.tsx                      # role-based redirect
│   │   ├── (auth)/
│   │   │   └── login/page.tsx
│   │   ├── (advisor)/
│   │   │   ├── layout.tsx                # advisor shell + guard
│   │   │   ├── dashboard/page.tsx        # ★ Action Queue (book-level)
│   │   │   ├── clients/
│   │   │   │   ├── page.tsx              # client list + health chips
│   │   │   │   └── [investorId]/
│   │   │   │       ├── page.tsx          # portfolio summary + allocation
│   │   │   │       ├── insights/page.tsx # prioritised risk/opportunity cards
│   │   │   │       ├── holdings/page.tsx
│   │   │   │       ├── simulator/page.tsx
│   │   │   │       ├── overlap/page.tsx
│   │   │   │       └── history/page.tsx  # run comparison
│   │   │   ├── upload/page.tsx
│   │   │   ├── batch/page.tsx            # advisor-wide opportunities
│   │   │   └── reports/page.tsx
│   │   ├── (admin)/
│   │   │   ├── layout.tsx                # admin shell + guard
│   │   │   ├── rules/
│   │   │   │   ├── page.tsx              # rule catalogue
│   │   │   │   └── [ruleCode]/page.tsx   # scoped threshold editor + impact preview
│   │   │   ├── models/page.tsx           # model portfolios & allocation bands
│   │   │   ├── scoring/page.tsx          # severity bands, weights
│   │   │   ├── users/page.tsx            # advisors, investor assignment
│   │   │   ├── audit/page.tsx
│   │   │   └── overview/page.tsx         # firm-wide analytics
│   │   └── api/                          # BFF route handlers (token injection)
│   │       └── [...proxy]/route.ts
│   ├── components/
│   │   ├── ui/                           # shadcn primitives
│   │   ├── layout/                       # Sidebar, Topbar, RoleBadge
│   │   ├── portfolio/
│   │   │   ├── AllocationDonut.tsx
│   │   │   ├── SectorBar.tsx
│   │   │   ├── DriftChart.tsx            # actual vs model band
│   │   │   ├── HoldingsTable.tsx
│   │   │   └── HealthScoreGauge.tsx
│   │   ├── insights/
│   │   │   ├── InsightCard.tsx           # ★ observed vs threshold + ₹ + action
│   │   │   ├── SeverityPill.tsx
│   │   │   ├── ExplainabilityPanel.tsx   # "why this fired"
│   │   │   ├── ContributingHoldings.tsx
│   │   │   ├── ActionQueue.tsx
│   │   │   └── InsightFilters.tsx
│   │   ├── admin/
│   │   │   ├── RuleConfigForm.tsx        # rendered from param_schema_json
│   │   │   ├── ScopeSelector.tsx
│   │   │   ├── ThresholdImpactPreview.tsx  # ★ Demo 15
│   │   │   └── AllocationBandEditor.tsx
│   │   ├── simulator/
│   │   │   ├── WhatIfPanel.tsx
│   │   │   └── BeforeAfterCompare.tsx
│   │   └── common/                       # EmptyState, ErrorBoundary, Money, Skeletons
│   ├── lib/
│   │   ├── api/                          # typed clients per domain
│   │   ├── auth.ts                       # session helpers
│   │   ├── query-client.ts
│   │   ├── format.ts                     # ₹ lakh/crore, pp, dates
│   │   └── severity.ts                   # colour + rank maps
│   ├── hooks/                            # useInsights, useAnalysisRun, useRuleConfig
│   ├── types/                            # mirrors backend Pydantic schemas
│   ├── store/                            # UI state (filters, selected run)
│   ├── config/                           # nav definitions per role
│   └── middleware.ts                     # route-group role guard
├── public/
├── tailwind.config.ts
├── next.config.js
└── package.json
```

---

## 11. API Surface

| Method | Endpoint | Role | Purpose |
|---|---|---|---|
| POST | `/api/v1/auth/login` | public | JWT issue |
| POST | `/api/v1/auth/refresh` | any | Rotate token |
| GET | `/api/v1/auth/me` | any | Session + role |
| GET | `/api/v1/investors` | advisor/admin | List (scoped to book) |
| POST | `/api/v1/investors` | advisor/admin | Create client |
| GET | `/api/v1/investors/{id}` | advisor/admin | Profile + latest health |
| PATCH | `/api/v1/investors/{id}` | advisor/admin | Update risk profile/segment |
| POST | `/api/v1/investors/{id}/portfolios/upload` | advisor | Ingest CAS file |
| GET | `/api/v1/ingestion/{job_id}` | advisor | Validation report |
| GET | `/api/v1/portfolios/{id}/snapshots` | advisor | Snapshot history |
| GET | `/api/v1/portfolios/{id}/summary` | advisor | Totals + allocation views |
| GET | `/api/v1/portfolios/{id}/holdings` | advisor | Normalised holdings |
| POST | `/api/v1/portfolios/{id}/analyse` | advisor/admin | Trigger run |
| GET | `/api/v1/analysis-runs/{run_id}` | advisor/admin | Run status + totals |
| GET | `/api/v1/analysis-runs/compare` | advisor/admin | Before/after two runs (**Demo 15**) |
| GET | `/api/v1/insights` | advisor/admin | Filter: investor, severity, type, status |
| GET | `/api/v1/insights/{id}` | advisor/admin | Full explainability payload |
| POST | `/api/v1/insights/{id}/actions` | advisor | Acknowledge / snooze / dismiss |
| GET | `/api/v1/action-queue` | advisor | ★ Cross-client prioritised queue |
| POST | `/api/v1/simulations` | advisor | What-if run (not persisted unless saved) |
| GET | `/api/v1/portfolios/{id}/overlap` | advisor | Fund overlap matrix |
| POST | `/api/v1/batch/analyse` | advisor/admin | Book/firm-wide run |
| GET | `/api/v1/batch/{id}` | advisor/admin | Rollup summary |
| POST | `/api/v1/reports` | advisor | Generate PDF |
| GET | `/api/v1/admin/rules` | admin | Rule catalogue |
| POST | `/api/v1/admin/rules` | admin | Define custom rule |
| GET | `/api/v1/admin/rules/{code}/configs` | admin | All scoped configs |
| PUT | `/api/v1/admin/rules/{code}/configs` | admin | Upsert scoped threshold (new version) |
| POST | `/api/v1/admin/rules/{code}/preview-impact` | admin | ★ "N insights would change" |
| GET/PUT | `/api/v1/admin/model-portfolios` | admin | Allocation bands |
| GET/PUT | `/api/v1/admin/scoring` | admin | Weights + severity bands |
| GET/POST | `/api/v1/admin/users` | admin | Advisor management, investor assignment |
| GET | `/api/v1/admin/audit-logs` | admin | Governance trail |

---

## 12. Screen Inventory

### Advisor
1. **Action Queue (home)** — cross-client list sorted by severity → priority → ₹. Each row: client, insight title, severity pill, affected ₹, one-line reason, "Discuss" CTA.
2. **Client list** — health score chip, open insight count, total AUM, last analysed.
3. **Portfolio summary** — totals, gain/loss, allocation donut (asset class), sector bar, top-10 holdings, health gauge with deduction breakdown.
4. **Insights** — prioritised cards. Each card shows: title · severity · **observed vs threshold** · affected ₹ · contributing holdings · "Why this fired" expander · suggested action · action buttons.
5. **Allocation vs model** — actual bar against min/target/max band, drift in pp and ₹.
6. **Simulator** — sell/buy sliders → live recalculated allocation, health score before/after, insights resolved.
7. **Fund overlap** — matrix heat map + common-holdings drill-down.
8. **Batch opportunities** — "₹42L idle cash across 9 clients", "6 clients breaching sector limit".
9. **Upload & validation report**.

### Admin
1. **Rule catalogue** — all rules, active scopes, fired counts.
2. **Rule config editor** — scope selector (global/risk/segment/advisor/investor), form auto-rendered from `param_schema_json`, **impact preview** before save, version history.
3. **Model portfolio editor** — allocation bands per risk category with 100% validation.
4. **Scoring settings** — weights, severity bands, normalisation cap, health deductions.
5. **User & assignment management** — advisors, investor reassignment, delegation flags.
6. **Audit log** — who changed which threshold, when, before/after.
7. **Firm overview** — insight distribution, top rules, ₹ at risk across the firm.

---

## 13. Development Phases

### Phase 0 — Foundation *(setup)*
**Do:** Monorepo scaffold · Neon project + branches (`main`, `dev`, `demo`) · FastAPI app factory + health route · Next.js App Router shell + Tailwind/shadcn · SQLAlchemy async session + Alembic init · `.env.example` · CI lint/test.
**Exit:** `GET /health` returns green from Next.js through the BFF proxy.

### Phase 1 — Identity, roles & core entities
**Do:** `users`, `advisor_profiles`, `investors`, `portfolios` models + migrations · JWT auth, hashing, refresh · `require_role` / `require_investor_access` dependencies · login page, middleware route guards, role-based nav · seed one admin + two advisors + investors.
**Exit:** Advisor sees only their own clients; admin sees all; an advisor hitting an admin route gets 403 from the **API**, not just a hidden link.

### Phase 2 — Ingestion & portfolio data
**Do:** `instruments`, `holdings`, `portfolio_snapshots`, `transactions`, `ingestion_jobs` · CSV/JSON parser with row-level validation · instrument resolution + provisional creation · snapshot creation with `is_latest` toggle · upload UI + validation report screen · 5 synthetic CAS files.
**Exit:** Upload a CAS → snapshot with correct totals; a deliberately broken row is reported, not silently dropped.

### Phase 3 — Normalisation & metrics
**Do:** `engine/normalisation` + `engine/metrics` (pure) · taxonomy maps · derived fields (weight, gain, return) · `portfolio_metrics` persistence · summary API · allocation donut, sector bar, holdings table.
**Exit:** Portfolio summary screen renders asset-class, sector, category and instrument views that sum to 100% (±0.01 rounding tolerance).

### Phase 4 — Rule engine & configuration ★ core
**Do:** `rule_definitions`, `rule_configs`, `model_portfolios`, `model_allocations`, `severity_bands`, `scoring_settings` · `BaseRule` + registry · **implement rules 1–5** · config resolver with 5-level precedence and key-level merge · config fingerprinting · seed defaults · golden-fixture unit tests per rule.
**Exit:** `pytest tests/unit/engine` green; a fixture portfolio with 42% financials fires exactly one `SECTOR_CONCENTRATION` finding with `affected_amount` correct to the rupee.

### Phase 5 — Scoring, explainability & persistence
**Do:** `prioritiser` + `health_score` · explanation/action template renderer with ₹ lakh-crore formatting · `analysis_runs`, `insights`, `insight_holdings` · insight fingerprint + state carry-forward · analysis API (trigger + fetch).
**Exit:** Trigger analysis → insights persisted with severity, priority score, rendered explanation naming observed value, threshold and reason.

### Phase 6 — Advisor experience
**Do:** InsightCard, SeverityPill, ExplainabilityPanel, ContributingHoldings · client detail insights page · allocation-vs-model drift chart · health gauge with breakdown · `insight_actions` + acknowledge/snooze/dismiss · **Action Queue** across the book.
**Exit:** Advisor opens the app and immediately sees which client to call first, with the ₹ and the reason on the card.

### Phase 7 — Admin console
**Do:** Rule catalogue + config editor rendered from `param_schema_json` · scope selector · versioning with `superseded_by_id` · **impact preview** endpoint · model portfolio editor with 100% validation · severity/weight settings · user & assignment management · `audit_logs` on every config write.
**Exit:** Admin changes the sector threshold 30% → 40%, saves, re-runs, and the UI shows the before/after insight delta. **This is Demo Scenario 15.**

### Phase 8 — Demo hardening
**Do:** Seed the 5 mandated scenarios deterministically · run-comparison screen · empty/error/loading states · ₹ formatting audit · rounding consistency · demo script in `docs/demo-script.md` · one-command reset (`seed_demo_investors.py`).
**Exit:** Full demo runs end-to-end twice from a clean database without manual intervention.

### Phase 9 — Bonus differentiators *(pick by remaining time)*
Priority order for judge impact: **① what-if simulator → ② fund overlap → ③ batch advisor-wide → ④ PDF report → ⑤ advisor-defined rules by segment.**
Each is additive and does not touch the Phase 4–6 critical path.

### Phase 10 — Polish
Perf indexes · pagination on holdings/insights · response caching by `analysis_run_id` · accessibility pass · README/architecture docs · deployment (Vercel + Render/Fly + Neon).

---

## 14. Demo Scenario Mapping

| # | Scenario | Seeded setup | Expected output |
|---|---|---|---|
| 1 | **Sector concentration** — 42% vs 30% | Investor `MODERATE-01`, ₹20L portfolio, ₹8.4L in financial services | **High** severity card: observed 42.0% · threshold 30.0% · affected **₹2,40,000** excess · contributing: HDFC Bank, ICICI Bank, SBI Cards · action: "Discuss trimming ~₹2.4L of financial exposure" |
| 2 | **Idle cash** — ₹4.2L vs ₹2L | Same or separate investor with ₹4.2L in cash/liquid | **Opportunity** card: observed ₹4,20,000 · threshold ₹2,00,000 · deployable **₹2,20,000** · action: "Discuss staged deployment of ₹2.2L" |
| 3 | **Allocation mismatch** | Conservative investor holding 68% equity; model band 20–35% | **Critical** card: observed 68% equity · band max 35% · rebalancing amount ₹6,60,000 · reason cites `model_portfolio: Conservative v1` |
| 4 | **Single-holding dominance** | One stock at 31% vs 15% threshold | **High** card: observed 31.0% · threshold 15.0% · affected ₹3,20,000 · diversification action |
| 5 | **Threshold change → recalculation** | Admin edits `max_sector_pct` 30 → 40 for `risk_category:moderate` | Impact preview: "1 insight would resolve, severity mix changes." After re-run: new `analysis_run` with new `config_fingerprint`; sector insight now **Medium** (42 vs 40) or resolved at 45; **before/after comparison view** shows the delta and health score movement |

> Each scenario is a deterministic seed function so the demo is repeatable, not luck.

---

## 15. Bonus / Differentiator Hooks

| Feature | How the architecture already supports it | Extra work |
|---|---|---|
| **Fund overlap** | `fund_holdings` look-through table + `FUND_OVERLAP` rule slot + `overlap_results` | Pairwise weight-intersection computation + heat-map UI |
| **What-if simulator** | Engine is pure → feed a mutated `PortfolioContext`, don't persist | `whatif.py` + before/after UI |
| **Model portfolio mapping** | `model_portfolios` / `model_allocations` / `investors.model_portfolio_id` | Mapping UI + gap-to-model table |
| **Advisor-defined rules by segment** | `rule_configs.scope_type = segment \| advisor` already in schema | Enable the scope in the admin form + delegation flag check |
| **Report / PDF** | `reports` table + rendered `explanation_text` reused verbatim | WeasyPrint template + async job |
| **Batch advisor-wide** | `batch_runs` + fan-out over latest snapshots | Rollup aggregation + opportunity screen |

---

## 16. Configuration Defaults

| Parameter | Conservative | Moderate | Aggressive | Scope |
|---|---|---|---|---|
| `max_single_instrument_pct` | 10 | 15 | 20 | risk_category |
| `max_sector_pct` | 25 | 30 | 35 | risk_category |
| `max_amc_pct` | 30 | 35 | 40 | risk_category |
| `idle_cash_amount` (₹) | 2,00,000 | 2,00,000 | 2,00,000 | global |
| `idle_cash_pct` | 10 | 8 | 5 | risk_category |
| `min_holdings` | 8 | 10 | 12 | risk_category |
| `equity_band` (min–max %) | 20–35 | 40–65 | 65–85 | risk_category |
| `drift_tolerance_pp` | 5 | 7 | 10 | risk_category |
| `max_overlap_pct` | 30 | 35 | 40 | global |
| `min_opportunity_amount` (₹) | 25,000 | 25,000 | 25,000 | global |
| `w_breach / w_amount / w_rule` | 0.40 / 0.40 / 0.20 | — | — | global |
| `amount_normalisation_cap` (₹) | 10,00,000 | — | — | global |

**Model allocations (target %)**

| Asset class | Conservative | Moderate | Aggressive |
|---|---|---|---|
| Equity | 25 (20–35) | 55 (40–65) | 75 (65–85) |
| Debt | 60 (50–70) | 35 (25–45) | 18 (10–28) |
| Cash | 10 (5–15) | 7 (3–12) | 5 (2–8) |
| Alternate | 5 (0–10) | 3 (0–8) | 2 (0–7) |

---

## 17. Edge Cases & Guardrails

**Data**
- Zero/near-zero portfolio value → skip percentage rules, emit a data-quality notice instead of dividing by zero.
- Missing `avg_cost_price` → suppress return-based rules for that holding; flag `data_completeness` on the run.
- Unmapped instruments (`is_unmapped = true`) → bucket as `Unclassified`, surface a count banner; never silently classify as equity.
- Negative/zero units → rejected at ingestion with a row-level error.
- Duplicate ISIN rows in one file → aggregate units, don't double count.
- Stale prices (`price_date` older than N days) → warning chip on the summary.

**Rules**
- Findings below `min_opportunity_amount` are suppressed but logged, so an advisor can ask "why didn't this fire?"
- Overlapping rules (single-stock + sector both firing on the same holding) → allowed, but `insight_holdings` shows the shared attribution so the ₹ isn't read as additive; the run-level `total_amount_at_risk` de-duplicates by holding.
- Health-score deduction capped per rule so noise can't zero a healthy portfolio.

**Governance**
- Every threshold write creates a new version; nothing is destructively updated.
- Deleting a `rule_definition` is soft-only when historical insights reference it.
- Advisors cannot edit thresholds unless `can_override_thresholds` is set, and only at `scope_type = investor`.
- All config writes and insight dismissals land in `audit_logs` with before/after.

**Product framing**
- Every insight card carries the disclaimer that output is rule-based analysis for advisor discussion, not investment advice.
- Suggested actions are phrased as conversation prompts ("Discuss…", "Review…"), never as directives ("Sell…", "Buy…").
