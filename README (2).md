# PS-03 — Investor Portfolio Risk & Opportunity Engine

> **Real-Time Portfolio Intelligence & Advisor Copilot**

An explainable portfolio intelligence platform for advisors that analyzes investor portfolios, detects configurable risks and opportunities, prioritizes client issues, explains why each insight was generated, and later simulates market movements and portfolio scenarios in real time.

---

## 1. Problem Statement

### PS-03: Investor Portfolio Risk & Opportunity Engine

Investment data is often available as holdings and transactions, but advisors need to convert that data into **prioritized client conversations**.

The goal of PS-03 is to build an **explainable portfolio intelligence MVP** that identifies meaningful portfolio risks and opportunities and explains why they matter.

The project is focused on:

- Portfolio analytics
- Configurable insight rules
- Prioritization
- Opportunity/risk quantification
- Advisor explainability
- Action-oriented presentation

### Important Scope Boundary

The system is **not** intended to:

- Provide regulated investment advice
- Predict market returns
- Automatically execute trades

The core system is an **advisor decision-support and portfolio-analysis platform**.

---

# 2. Product Vision

Instead of building a dashboard that only displays charts, the system converts portfolio data into an advisor workflow:

```text
Investor / Portfolio Data
          ↓
Data Ingestion
          ↓
Normalization
          ↓
Portfolio Analytics
          ↓
Configurable Rule Engine
          ↓
Risk / Opportunity Insights
          ↓
Priority Scoring
          ↓
Explainability
          ↓
Advisor Action Queue
          ↓
Optional Scenario / What-If Analysis
          ↓
Real-Time Market Simulation
```

The final product is intended to feel like an **advisor portfolio intelligence platform**, not a generic finance dashboard.

---

# 3. Core PS-03 Requirements

## 3.1 Input Data

The system should support:

### Investor Profile

- Risk category
- Age band
- Optional investment objective

### Portfolio Holdings

- Mutual funds
- Equities
- Debt
- Cash

### Holding-Level Fields

- Instrument
- Category
- Invested value
- Current value
- Sector
- Asset class
- Optional cost
- Optional return

### Optional Data

- Target asset allocation
- Model allocation
- Underlying fund holdings for overlap analysis

---

# 4. Phase-Wise Development Roadmap

The project will be developed in phases.

```text
PHASE 0
Foundation
    ↓
PHASE 1
PS-03 Core Requirements
    ↓
PHASE 2
PS-03 Bonus / Differentiators
    ↓
PHASE 3
Real-Time Market Simulation
    ↓
PHASE 4
AI / Intelligence Layer
    ↓
PHASE 5
Production Polish & Demo
```

The most important rule:

> **Phase 3 must reuse the same portfolio analytics and rule engine built in Phase 1.**

The market simulator is a dynamic input source, not a separate financial-analysis system.

---

# 5. PHASE 0 — Foundation

## Objective

Set up the project architecture, development environment, database, authentication foundation, API conventions, and frontend design system.

### Frontend

- Next.js
- TypeScript
- Tailwind CSS
- shadcn/ui
- TanStack Query
- Recharts
- Framer Motion

### Backend

- Python
- FastAPI
- Pydantic
- SQLAlchemy 2
- Alembic

### Database

- Neon PostgreSQL

### Infrastructure

- Docker
- Docker Compose
- GitHub Actions

### Later Infrastructure

- Redis
- WebSockets
- ARQ background workers
- S3-compatible object storage

---

# 6. PHASE 1 — PS-03 Core Features

## Objective

Build the complete mandatory PS-03 system before adding any bonus or real-time features.

---

## 6.1 Authentication & Roles

### Roles

#### ADMIN

- Manage advisors
- Manage global rule configuration
- Manage system settings
- View system-wide analytics

#### ADVISOR

- View investors
- View portfolios
- Analyze portfolios
- View risks/opportunities
- Configure advisor rules
- Manage advisor actions
- Generate reports

### Investor / Client

Investor is primarily a **domain entity**, not necessarily an application login role.

---

# 6.2 Investor Management

Features:

- Create investor
- Update investor
- View investor
- Search investors
- Filter investors
- Assign advisor
- Store risk category
- Store age band
- Store investment objective

Example:

```text
Investor
├── Name
├── Risk Profile
├── Age Band
├── Investment Objective
└── Advisor
```

---

# 6.3 Portfolio Management

Each investor can have one or more portfolio snapshots.

```text
Investor
    ↓
Portfolio
    ↓
Holdings
```

Portfolio fields:

- Total value
- As-of date
- Currency

Holding fields:

- Instrument
- Instrument type
- Asset class
- Sector
- Category
- Quantity
- Invested value
- Current value
- Cost
- Return

---

# 6.4 Data Ingestion

Support:

- CSV upload
- Portfolio import
- Validation
- Normalization
- Preview before import

Pipeline:

```text
CSV / CAS-like Data
        ↓
Parser
        ↓
Validation
        ↓
Missing / inconsistent field detection
        ↓
Normalization
        ↓
Database
```

Example validation:

```text
8,421 rows detected

✓ 8,390 valid
⚠ 24 missing sector
⚠ 7 duplicate holdings
```

---

# 6.5 Synthetic Dataset Generator

Create a controlled synthetic data generator for development and demonstrations.

Support:

- Number of investors
- Holdings per investor
- Risk profiles
- Asset classes
- Sectors
- Portfolio sizes

Generate deliberate scenarios:

- High concentration
- Low diversification
- High idle cash
- Allocation mismatch
- Risk-profile mismatch
- Normal portfolios

Example:

```text
500 Investors
5–20 Holdings / Investor

Conservative
Moderate
Aggressive

Generate Dataset
```

This ensures all PS demo scenarios can be reproduced reliably.

---

# 6.6 Portfolio Normalization

Aggregate holdings into:

- Asset-class view
- Sector view
- Instrument view
- Category view

Pipeline:

```text
Raw Holdings
     ↓
Normalization
     ↓
Aggregated Portfolio State
```

---

# 6.7 Portfolio Analytics Engine

Calculate:

- Total portfolio value
- Invested value
- Current value
- Asset allocation
- Sector exposure
- Instrument exposure
- Cash percentage
- Top holdings
- Diversification metrics
- Return metrics where data is available

This layer must remain independent from FastAPI and SQLAlchemy.

---

# 6.8 Configurable Insight Rule Engine

The system must implement **at least four meaningful rules**.

Recommended implementation: all six.

### Rule 1 — Single Stock Concentration

Example:

```text
TCS exposure = 32%
Threshold = 25%

→ High concentration
```

### Rule 2 — Sector Concentration

Example:

```text
IT exposure = 42%
Threshold = 30%

→ High concentration
```

### Rule 3 — Idle Cash

Example:

```text
Cash = ₹4.2L
Threshold = ₹2L

→ Deployment opportunity
```

### Rule 4 — Asset Allocation Mismatch

Example:

```text
Target Equity = 60%
Actual Equity = 78%

→ Allocation mismatch
```

### Rule 5 — Diversification Issue

Example:

```text
One stock/fund dominates the portfolio

→ Diversification alert
```

### Rule 6 — Risk Profile Mismatch

Example:

```text
Risk Profile = Conservative
Portfolio = Highly equity concentrated

→ Risk-profile mismatch
```

---

# 6.9 Data-Driven Rule Configuration

Rules must not be hardcoded into the core decision logic.

Example configuration:

```text
Rule:
SECTOR_CONCENTRATION

Threshold:
30%

Severity:
HIGH

Minimum Amount:
₹50,000

Enabled:
true
```

Recommended database structure:

```text
Rule
├── rule_type
├── name
├── description
├── enabled
└── version

RuleConfiguration
├── rule_id
├── threshold
├── severity_weight
├── priority_weight
├── minimum_amount
├── effective_from
└── configuration_json
```

Changing a threshold should not require changing application code.

---

# 6.10 Priority Engine

Each generated insight receives:

- Severity
- Priority score
- Affected financial value

Example:

```text
91 🔴 Rahul Sharma
87 🔴 Priya Shah
72 🟠 Amit Patel
54 🟡 Vansh Kumar
```

Priority should consider:

```text
Configured Severity
        +
Magnitude of Violation
        +
Financial Value Affected
        +
Rule-specific Priority Weight
```

The exact scoring formula should be documented and deterministic.

---

# 6.11 Opportunity / Risk Quantification

Every possible insight should show financial impact.

Bad:

```text
High concentration
```

Better:

```text
IT Sector Concentration

Observed: 42%
Threshold: 30%
Excess: +12 percentage points
Affected Value: ₹4.2L
```

---

# 6.12 Explainability

Every insight must answer:

### What happened?

```text
Observed: 42%
```

### What was the threshold?

```text
Threshold: 30%
```

### Why was it triggered?

```text
42% > 30%
```

### How much is affected?

```text
₹4.2L
```

### Which rule generated it?

```text
Sector Concentration v1.0
```

---

# 6.13 Advisor Action Queue

The main dashboard should prioritize client conversations.

Example:

```text
TODAY'S PRIORITIES

🔴 Rahul Sharma
Sector concentration
42% vs 30%
₹4.2L affected

[Review]

🔴 Priya Shah
Risk-profile mismatch
₹7.8L affected

[Review]

🟠 Amit Patel
Single-stock concentration
₹2.4L affected

[Review]
```

---

# 6.14 Action Lifecycle

Although not the minimum PS requirement, this makes the product operational.

```text
NEW
 ↓
REVIEWED
 ↓
ACTION CREATED
 ↓
IN PROGRESS
 ↓
RESOLVED
```

Action fields:

- Status
- Assigned advisor
- Due date
- Notes
- Created timestamp
- Updated timestamp

---

# 6.15 Core Screens

### Advisor Dashboard

- Client count
- Portfolio value / AUM
- Critical insights
- Priority queue
- Portfolio distribution

### Client 360

- Investor profile
- Portfolio value
- Risk profile
- Allocation
- Holdings
- Insights
- Advisor actions

### Portfolio Analytics

- Asset allocation
- Sector exposure
- Instrument exposure
- Concentration
- Diversification

### Insight Detail

- Rule
- Observed value
- Threshold
- Difference
- Affected amount
- Severity
- Priority
- Reason

### Rule Configuration

- Rule list
- Thresholds
- Severity
- Minimum opportunity amount
- Enable/disable
- Recalculate

---

# 7. PHASE 1 EXIT CRITERIA

Do not begin the market simulator until all of these work:

```text
✓ Authentication
✓ Investor management
✓ Portfolio management
✓ CSV ingestion
✓ Validation
✓ Normalization
✓ Portfolio metrics
✓ At least 4 rules
✓ Recommended 6 rules
✓ Configurable thresholds
✓ Priority scoring
✓ Affected value
✓ Explainability
✓ Advisor action queue
✓ Rule recalculation
✓ Core demo scenarios
```

---

# 8. PHASE 2 — PS-03 Bonus / Differentiator Features

After the mandatory PS is complete, implement the strongest bonus features.

---

## 8.1 Fund Overlap Analysis

Analyze underlying fund holdings.

Example:

```text
Fund A
 ├── TCS 10%
 ├── Reliance 8%

Fund B
 ├── TCS 12%
 ├── Reliance 9%
```

Detect indirect exposure:

```text
TCS combined exposure = 22%
```

Output:

```text
Hidden Concentration

TCS
Direct + Fund Exposure

Combined: 22%
```

---

## 8.2 Rebalancing / What-If Simulator

Allow advisors to simulate hypothetical allocation changes.

Example:

```text
Current

Equity 70%
Debt   20%
Cash   10%

Move ₹2L Equity → Debt

        ↓

Equity 62%
Debt   28%
Cash   10%
```

Then re-run the same rule engine.

---

## 8.3 Model Portfolio Mapping

Create predefined models:

```text
Conservative
Moderate
Aggressive
```

Compare:

```text
Actual Portfolio
       vs
Model Portfolio
```

---

## 8.4 Advisor-Defined Client Segments

Allow different configurations by client segment.

Example:

```text
Conservative
Sector threshold = 20%

Moderate
Sector threshold = 30%

Aggressive
Sector threshold = 40%
```

---

## 8.5 Batch Analysis

Analyze multiple clients together.

Example:

```text
500 Clients

73 Concentration Issues
41 Allocation Mismatches
29 Idle Cash Opportunities
18 Risk-Profile Mismatches
```

Then identify advisor-wide priorities.

---

## 8.6 Portfolio Health Score

Optional overall score:

```text
Portfolio Health
78 / 100

Risk Alignment       85
Diversification      68
Allocation            81
Concentration        59
Cash Efficiency       82
```

The score must be explainable.

---

## 8.7 PDF Report Generation

Generate an advisor-ready report containing:

- Investor profile
- Portfolio summary
- Allocation
- Key holdings
- Risks
- Opportunities
- Affected amount
- Severity
- Explanations
- High-level advisor actions

---

## 8.8 Rule Versioning

Example:

```text
Sector Concentration

v1.0 → 30%
v1.1 → 35%
v1.2 → 25%
```

Every insight should retain the rule version that generated it.

---

# 9. PHASE 3 — REAL-TIME MARKET SIMULATION

This phase differentiates the project beyond the base PS.

## Important Principle

The simulator should **feed the PS-03 engine**.

Do not build a second portfolio analytics system.

```text
Market Simulator
       ↓
Price Update
       ↓
Portfolio Valuation
       ↓
Portfolio Analytics
       ↓
Existing Rule Engine
       ↓
Existing Priority Engine
       ↓
Real-Time Advisor Dashboard
```

---

# 9.1 Synthetic Market Engine

Create a controlled simulated market.

Support:

- Market index
- Sectors
- Instruments
- Price
- Volume
- Volatility
- Timestamp

Example:

```text
TCS       ₹4,200.20   +0.84%
INFOSYS   ₹1,742.10   +1.21%
RELIANCE  ₹2,945.40   -0.32%
```

---

# 9.2 Market Regimes

Support:

```text
NORMAL
BULL
BEAR
VOLATILE
CRASH
RECOVERY
```

---

# 9.3 Correlated Price Simulation

Avoid completely random independent prices.

Conceptually:

```text
Stock Return =
Market Factor
+
Sector Factor
+
Stock Factor
+
Noise
```

This produces more believable market behavior.

---

# 9.4 Real-Time Portfolio Valuation

When a simulated price changes:

```text
Market Price
     ↓
Holding Value
     ↓
Portfolio Value
     ↓
Allocation
     ↓
Exposure
     ↓
Rules
```

Example:

```text
TCS

₹4,200
 ↓
₹4,240

100 shares

₹4.20L
 ↓
₹4.24L
```

---

# 9.5 Real-Time Rule Triggering

Example:

```text
IT Exposure

39.8%
 ↓
40.2%
 ↓
42.1%

Threshold = 40%

       ↓

Rule Triggered
       ↓
New Insight
       ↓
Priority Score
       ↓
Advisor Alert
```

---

# 9.6 WebSocket Architecture

```text
Market Simulator
       ↓
Redis Pub/Sub
       ↓
FastAPI
       ↓
Portfolio Engine
       ↓
Rule Engine
       ↓
WebSocket
       ↓
Next.js
```

No page refresh should be required.

---

# 9.7 Scenario Lab

Support scenarios such as:

```text
IT Sector Shock
Banking Selloff
Market Rally
Market Crash
High Volatility
Custom Shock
```

Example:

```text
IT       -8%
Banking  -2%
Energy   +1%
Market   -3%
```

Run the scenario against portfolios and calculate hypothetical impact.

---

# 9.8 Stress Testing

Allow advisors to ask:

> Which clients are most exposed to this scenario?

Example:

```text
IT -8% Scenario

1. Rahul
   IT exposure: 48%

2. Priya
   IT exposure: 42%

3. Amit
   IT exposure: 39%
```

This turns the market simulation into an advisor prioritization tool.

---

# 9.9 Market Replay

Allow:

```text
[Play] [Pause] [Reset]

Speed:
1x | 5x | 10x | 50x

Scenario:
IT Sector Crash
```

The dashboard should visibly react as the scenario runs.

---

# 10. PHASE 4 — AI / Intelligence Layer

AI is optional and should be added only after the deterministic system is working.

## Architecture

```text
Deterministic Analytics
        ↓
Structured Insights
        ↓
LLM
        ↓
Natural Language Explanation
```

The LLM should **not calculate financial metrics** or decide whether a rule has triggered.

Use AI for:

- Portfolio summaries
- Natural-language explanations
- Advisor Copilot
- Client review summaries
- "Explain this portfolio"
- "What changed since the last review?"

Example:

```text
Advisor:
Why was Rahul's portfolio flagged?

Copilot:
IT exposure is currently 42%, above the configured
30% threshold. Approximately ₹4.2L of the portfolio
is exposed to the sector.
```

All numerical facts must come from the analytics engine/database.

---

# 11. PHASE 5 — Production Polish

## Security

- Authentication
- RBAC
- Input validation
- CORS configuration
- Rate limiting
- Secure secrets
- Database connection security

## Reliability

- Error handling
- Structured logging
- Retry mechanisms
- Background jobs
- Health checks

## Observability

- API latency
- Error monitoring
- Background-job status
- Market simulation status
- Audit logs

## Testing

### Backend

```text
Pytest
```

Test heavily:

- Portfolio calculations
- Allocation calculations
- Rule conditions
- Priority scoring
- Explainability
- Scenario calculations

### Frontend

```text
Vitest
```

### End-to-End

```text
Playwright
```

---

# 12. Recommended Tech Stack

## Frontend

| Technology | Purpose |
|---|---|
| Next.js | Web application |
| TypeScript | Type safety |
| Tailwind CSS | Styling |
| shadcn/ui | UI components |
| TanStack Query | Server state/API caching |
| Recharts | Analytics charts |
| Framer Motion | Motion / transitions |

## Backend

| Technology | Purpose |
|---|---|
| Python | Analytics/backend language |
| FastAPI | API + WebSockets |
| Pydantic | Validation / schemas |
| SQLAlchemy 2 | ORM |
| Alembic | Database migrations |
| Pandas | Data ingestion / batch analytics |
| NumPy | Numerical calculations |

## Database

| Technology | Purpose |
|---|---|
| Neon | Managed PostgreSQL |
| PostgreSQL | Primary source of truth |

## Real-Time / Async

| Technology | Purpose |
|---|---|
| Redis | Cache + Pub/Sub |
| WebSockets | Live frontend updates |
| ARQ | Background jobs |

## Storage

| Technology | Purpose |
|---|---|
| S3-compatible storage | CAS/CSV/Excel/PDF files |

## DevOps

| Technology | Purpose |
|---|---|
| Docker | Containerization |
| Docker Compose | Local development |
| GitHub Actions | CI/CD |

## Testing

| Technology | Purpose |
|---|---|
| Pytest | Backend/domain tests |
| Vitest | Frontend tests |
| Playwright | E2E tests |

---

# 13. System Architecture

```text
                         ┌─────────────────────────┐
                         │        NEXT.JS          │
                         │                         │
                         │ Advisor Dashboard       │
                         │ Client 360              │
                         │ Portfolio Analytics     │
                         │ Insights                │
                         │ Rules                   │
                         │ Scenario Lab            │
                         │ Live Market             │
                         └────────────┬────────────┘
                                      │
                               REST + WebSocket
                                      │
                                      ▼
                         ┌─────────────────────────┐
                         │        FASTAPI          │
                         │                         │
                         │ API Layer               │
                         │ Application Services    │
                         │ Portfolio Analytics     │
                         │ Rule Engine             │
                         │ Priority Engine         │
                         │ Scenario Engine         │
                         │ Market Simulation       │
                         └──────┬─────────┬────────┘
                                │         │
                       ┌────────┘         └────────┐
                       ▼                           ▼
                ┌──────────────┐            ┌─────────────┐
                │     NEON     │            │    REDIS    │
                │ PostgreSQL   │            │             │
                │              │            │ Cache       │
                │ Users        │            │ Pub/Sub     │
                │ Investors    │            │ Jobs        │
                │ Portfolios   │            └──────┬──────┘
                │ Holdings     │                   │
                │ Rules        │                   ▼
                │ Insights     │            ┌─────────────┐
                │ Analysis     │            │    ARQ      │
                │ Market Data  │            │   Workers   │
                └──────────────┘            │             │
                                            │ Batch       │
                                            │ Reports     │
                                            │ Simulation  │
                                            └─────────────┘
```

---

# 14. Backend Architecture Principles

Keep financial/domain logic independent of FastAPI and SQLAlchemy.

```text
FastAPI
   ↓
Application Service
   ↓
Domain Logic
   ├── Portfolio Analytics
   ├── Rule Engine
   ├── Priority Engine
   └── Scenario Engine
   ↓
Persistence
   ↓
PostgreSQL
```

A rule should not directly depend on:

- HTTP
- FastAPI
- SQLAlchemy
- PostgreSQL

Example:

```text
SectorConcentrationRule
        ↓
evaluate(portfolio, config)
        ↓
Insight
```

This makes the rule engine deterministic and easy to test.

---

# 15. Backend Folder Structure

```text
backend/
│
├── app/
│   ├── main.py
│   │
│   ├── core/
│   │   ├── config.py
│   │   ├── security.py
│   │   └── dependencies.py
│   │
│   ├── api/
│   │   └── v1/
│   │       ├── auth.py
│   │       ├── investors.py
│   │       ├── portfolios.py
│   │       ├── holdings.py
│   │       ├── analysis.py
│   │       ├── insights.py
│   │       ├── rules.py
│   │       └── reports.py
│   │
│   ├── db/
│   │   ├── session.py
│   │   └── base.py
│   │
│   ├── models/
│   │   ├── user.py
│   │   ├── investor.py
│   │   ├── portfolio.py
│   │   ├── holding.py
│   │   ├── rule.py
│   │   ├── insight.py
│   │   └── analysis.py
│   │
│   ├── schemas/
│   │   ├── user.py
│   │   ├── investor.py
│   │   ├── portfolio.py
│   │   ├── holding.py
│   │   ├── rule.py
│   │   ├── insight.py
│   │   └── analysis.py
│   │
│   ├── services/
│   │   ├── portfolio/
│   │   │   ├── normalizer.py
│   │   │   ├── calculator.py
│   │   │   └── aggregator.py
│   │   │
│   │   ├── analytics/
│   │   │   ├── allocation.py
│   │   │   ├── exposure.py
│   │   │   ├── concentration.py
│   │   │   └── diversification.py
│   │   │
│   │   ├── rules/
│   │   │   ├── base.py
│   │   │   ├── engine.py
│   │   │   ├── stock_concentration.py
│   │   │   ├── sector_concentration.py
│   │   │   ├── idle_cash.py
│   │   │   ├── allocation_mismatch.py
│   │   │   ├── diversification.py
│   │   │   └── risk_profile.py
│   │   │
│   │   ├── prioritization/
│   │   │   └── scorer.py
│   │   │
│   │   ├── explainability/
│   │   │   └── builder.py
│   │   │
│   │   └── ingestion/
│   │       ├── csv.py
│   │       └── validator.py
│   │
│   ├── market/
│   │   ├── engine.py
│   │   ├── instruments.py
│   │   ├── price_model.py
│   │   ├── regimes.py
│   │   └── scenarios.py
│   │
│   ├── realtime/
│   │   ├── websocket.py
│   │   └── events.py
│   │
│   └── workers/
│       ├── analysis.py
│       ├── reports.py
│       └── simulation.py
│
├── alembic/
├── tests/
├── pyproject.toml
├── Dockerfile
└── .env.example
```

---

# 16. Frontend Folder Structure

```text
frontend/
│
├── app/
│   ├── (auth)/
│   │   ├── login/
│   │   └── register/
│   │
│   ├── dashboard/
│   │   ├── page.tsx
│   │   ├── clients/
│   │   ├── insights/
│   │   ├── rules/
│   │   ├── scenarios/
│   │   └── market/
│   │
│   ├── clients/
│   │   └── [clientId]/
│   │       ├── page.tsx
│   │       ├── portfolio/
│   │       ├── allocations/
│   │       └── insights/
│   │
│   └── layout.tsx
│
├── components/
│   ├── dashboard/
│   ├── portfolio/
│   ├── insights/
│   ├── charts/
│   ├── rules/
│   ├── scenarios/
│   ├── market/
│   └── ui/
│
├── lib/
│   ├── api/
│   ├── websocket/
│   └── utils/
│
├── hooks/
│
├── types/
│
└── public/
```

---

# 17. Database Domain Model

Core entities:

```text
User
 │
 └── Advisor
       │
       └── Investor
             │
             └── Portfolio
                   │
                   └── Holding
```

Analytics:

```text
Portfolio
   │
   └── AnalysisRun
         │
         └── Insight
```

Rules:

```text
Rule
 │
 └── RuleConfiguration
```

Bonus:

```text
Fund
 │
 └── FundHolding
```

Real-time:

```text
Instrument
 │
 ├── PriceSnapshot
 └── MarketEvent

Scenario
```

---

# 18. Suggested API Structure

## Authentication

```text
POST /api/v1/auth/login
POST /api/v1/auth/register
```

## Investors

```text
GET    /api/v1/investors
POST   /api/v1/investors
GET    /api/v1/investors/{id}
PATCH  /api/v1/investors/{id}
```

## Portfolios

```text
GET    /api/v1/investors/{id}/portfolios
POST   /api/v1/investors/{id}/portfolios
GET    /api/v1/portfolios/{id}
```

## Holdings

```text
GET    /api/v1/portfolios/{id}/holdings
POST   /api/v1/portfolios/{id}/holdings
```

## Analysis

```text
POST /api/v1/portfolios/{id}/analyze
GET  /api/v1/portfolios/{id}/analysis
```

## Insights

```text
GET   /api/v1/insights
GET   /api/v1/portfolios/{id}/insights
PATCH /api/v1/insights/{id}
```

## Rules

```text
GET   /api/v1/rules
POST  /api/v1/rules
PATCH /api/v1/rules/{id}
```

## Scenarios

```text
POST /api/v1/scenarios/run
GET  /api/v1/scenarios/{id}
```

## Batch Analysis

```text
POST /api/v1/analysis/batch
GET  /api/v1/jobs/{job_id}
```

## Reports

```text
POST /api/v1/portfolios/{id}/report
GET  /api/v1/reports/{id}
```

---

# 19. Real-Time Architecture

```text
             MARKET SIMULATOR
                    │
                Price Tick
                    │
                    ▼
              Redis Pub/Sub
                    │
                    ▼
              FastAPI Worker
                    │
                    ▼
           Portfolio Valuation
                    │
                    ▼
            Portfolio Analytics
                    │
                    ▼
              Rule Engine
                    │
                    ▼
             Insight Update
                    │
                    ▼
                WebSocket
                    │
                    ▼
               Next.js UI
```

The same pipeline is used for both simulated market changes and ordinary portfolio analysis.

---

# 20. Project Development Rules

## Rule 1

Build the mandatory PS before bonus features.

## Rule 2

Build bonus features before the market simulator.

## Rule 3

The market simulator must reuse the core analytics/rule engine.

## Rule 4

Financial calculations must be deterministic and testable.

## Rule 5

AI must not be responsible for calculating financial metrics.

## Rule 6

Every important insight must be explainable.

## Rule 7

Do not hardcode thresholds in business logic.

## Rule 8

Keep domain logic independent of FastAPI and SQLAlchemy.

## Rule 9

Prefer a modular monolith over microservices for the hackathon.

## Rule 10

Do not build features that are unrelated to the PS merely because they look impressive.

---

# 21. Demo Strategy

The final demo should tell a story.

### Step 1 — Import

```text
500 investors
8,421 holdings
```

### Step 2 — Analyze

```text
73 concentration issues
41 allocation mismatches
29 idle-cash opportunities
18 risk-profile mismatches
```

### Step 3 — Prioritize

Open the highest-priority client.

### Step 4 — Explain

Show:

```text
Observed
Threshold
Difference
Affected amount
Rule
Reason
```

### Step 5 — Configure

Change:

```text
Sector threshold
30% → 40%
```

Recalculate.

### Step 6 — What-If

Simulate a portfolio allocation change.

### Step 7 — Real-Time Market

Start:

```text
IT Sector Shock
```

Watch portfolio values and insights update live.

### Step 8 — Scenario Analysis

Show which clients are most exposed to the simulated event.

### Step 9 — Advisor Action

Create an action:

```text
Discuss sector concentration
```

This demonstrates:

```text
DATA
 ↓
ANALYTICS
 ↓
RULES
 ↓
EXPLAINABILITY
 ↓
PRIORITIZATION
 ↓
SIMULATION
 ↓
ACTION
```

---

# 22. Development Priority

```text
                    ┌─────────────────┐
                    │   FOUNDATION    │
                    └────────┬────────┘
                             ↓
                    ┌─────────────────┐
                    │   PS-03 CORE    │
                    │                 │
                    │ Data            │
                    │ Analytics       │
                    │ Rules           │
                    │ Priority        │
                    │ Explainability  │
                    │ Advisor Queue   │
                    └────────┬────────┘
                             ↓
                    ┌─────────────────┐
                    │     BONUS       │
                    │                 │
                    │ Fund Overlap    │
                    │ What-if         │
                    │ Models          │
                    │ Batch           │
                    │ Reports         │
                    │ Versioning      │
                    └────────┬────────┘
                             ↓
                    ┌─────────────────┐
                    │ REAL-TIME       │
                    │                 │
                    │ Market Engine   │
                    │ Redis           │
                    │ WebSockets      │
                    │ Scenarios       │
                    │ Stress Testing  │
                    └────────┬────────┘
                             ↓
                    ┌─────────────────┐
                    │ AI / COPILOT    │
                    └────────┬────────┘
                             ↓
                    ┌─────────────────┐
                    │ POLISH + DEMO   │
                    └─────────────────┘
```

---

# 23. Definition of Done

The project is considered complete when:

### Core PS-03

- [ ] Investor profiles work
- [ ] Portfolio ingestion works
- [ ] Data validation works
- [ ] Portfolio normalization works
- [ ] Asset allocation works
- [ ] Sector aggregation works
- [ ] Instrument aggregation works
- [ ] At least four rules work
- [ ] Six recommended rules work
- [ ] Thresholds are configurable
- [ ] Priority scoring works
- [ ] Financial impact is shown
- [ ] Insights are explainable
- [ ] Advisor action queue works
- [ ] Required demo scenarios work

### Bonus

- [ ] Fund overlap
- [ ] What-if simulator
- [ ] Model portfolio mapping
- [ ] Client segmentation
- [ ] Batch analysis
- [ ] PDF reports
- [ ] Portfolio health score
- [ ] Rule versioning

### Real-Time

- [ ] Market simulator
- [ ] Market regimes
- [ ] Price ticks
- [ ] Real-time portfolio valuation
- [ ] Redis Pub/Sub
- [ ] WebSockets
- [ ] Real-time rule triggering
- [ ] Scenario Lab
- [ ] Stress testing
- [ ] Market replay

### Production

- [ ] Authentication
- [ ] RBAC
- [ ] Validation
- [ ] Logging
- [ ] Error handling
- [ ] Unit tests
- [ ] E2E tests
- [ ] Docker
- [ ] CI/CD
- [ ] Deployment

---

# 24. Guiding Principle

> **Don't build a system that merely tells an advisor what happened. Build a system that tells them what changed, why it matters, how much is affected, which clients deserve attention first, and what happens under a hypothetical scenario.**

The mandatory PS-03 functionality remains the foundation. The bonus features deepen portfolio analysis, and the real-time simulation makes the system dynamic without changing the core scope.

---

## Project Status

```text
Phase 0 — Foundation              ⬜
Phase 1 — PS-03 Core              ⬜
Phase 2 — Bonus Features          ⬜
Phase 3 — Real-Time Simulation    ⬜
Phase 4 — AI / Copilot            ⬜
Phase 5 — Production Polish       ⬜
```

## License

To be decided by the team.
