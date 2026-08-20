# Rule catalogue

Ten deterministic rules. Every one is a plug-in class registered in
`app/engine/rules/registry.py` — adding a rule means adding one file, not
editing a dispatcher.

Nothing here forecasts returns or recommends a trade. A rule observes a metric,
compares it to a configured threshold, and reports the gap in rupees.

---

## The plug-in contract

```python
class BaseRule(ABC):
    code: str                       # SECTOR_CONCENTRATION
    name: str
    insight_type: InsightType       # risk | opportunity
    dimension: Dimension            # instrument | sector | asset_class | cash | portfolio | fund_pair
    required_params: list[str]
    default_priority_weight: int    # 1-10, business importance
    explanation_template: str       # with {placeholders}
    action_template: str

    def evaluate(self, ctx: PortfolioContext,
                 investor: InvestorContext,
                 cfg: ResolvedConfig) -> list[RuleFinding]: ...
```

A rule sees **only** dataclasses. No session, no clock, no network. Anything it
needs about the portfolio is already on `ctx`; anything tunable is already
resolved onto `cfg`.

---

## Catalogue

| # | Code | Type | Observed | Threshold param(s) | Affected amount |
|---|---|---|---|---|---|
| 1 | `SINGLE_STOCK_CONCENTRATION` | risk | Max single instrument weight % | `max_single_instrument_pct` | (weight − threshold) × portfolio value |
| 2 | `SECTOR_CONCENTRATION` | risk | Weight % per sector | `max_sector_pct` | excess pp × portfolio value |
| 3 | `ASSET_ALLOCATION_MISMATCH` | risk | Actual vs model band per asset class | `model_allocation` + `drift_tolerance_pp` | rupees to reach the nearest band edge |
| 4 | `IDLE_CASH` | **opportunity** | Cash + liquid balance | `idle_cash_amount`, `idle_cash_pct` | amount above the **binding** threshold |
| 5 | `RISK_PROFILE_MISMATCH` | risk | Portfolio equity % vs profile band | `profile_equity_band` | value outside the band |
| 6 | `LOW_DIVERSIFICATION` | risk | Effective holdings count / HHI | `min_holdings`, `max_hhi` | portfolio value |
| 7 | `AMC_CONCENTRATION` | risk | Weight % per fund house | `max_amc_pct` | excess amount |
| 8 | `FUND_OVERLAP` | risk | Pairwise overlap % between funds | `max_overlap_pct` | overlapping corpus |
| 9 | `UNDERPERFORMING_HOLDING` | **opportunity** | Absolute return % | `underperf_threshold_pct`, `min_holding_period_days` | holding value |
| 10 | `SMALL_HOLDING_CLUTTER` | **opportunity** | Holdings below X% weight | `min_holding_weight_pct` | sum of those holdings |

Rules 1–5 are the MVP critical path (`MVP_RULE_CODES` in
`app/core/constants.py`). Rules 6–10 are additive and touch nothing in the first
five.

---

## Default thresholds

From README section 16. The **Scope** column is load-bearing: it decides whether
a value lives on one global row or three risk-category rows, and getting it
wrong silently moves every demo number.

| Parameter | Conservative | Moderate | Aggressive | Scope |
|---|---|---|---|---|
| `max_single_instrument_pct` | 10 | 15 | 20 | `risk_category` |
| `max_sector_pct` | 25 | 30 | 35 | `risk_category` |
| `max_amc_pct` | 30 | 35 | 40 | `risk_category` |
| `idle_cash_pct` | 10 | 8 | 5 | `risk_category` |
| `min_holdings` | 8 | 10 | 12 | `risk_category` |
| `equity_band` | 20–35 | 40–65 | 65–85 | `risk_category` |
| `drift_tolerance_pp` | 5 | 7 | 10 | `risk_category` |
| `idle_cash_amount` | ₹2,00,000 | — | — | `global` |
| `max_overlap_pct` | 30 | 35 | 40 | `global` |
| `min_opportunity_amount` | ₹25,000 | — | — | `global` |

### Model allocations (target %, with min–max band)

| Asset class | Conservative | Moderate | Aggressive |
|---|---|---|---|
| Equity | 25 (20–35) | 55 (40–65) | 75 (65–85) |
| Debt | 60 (50–70) | 35 (25–45) | 18 (10–28) |
| Cash | 10 (5–15) | 7 (3–12) | 5 (2–8) |
| Alternate | 5 (0–10) | 3 (0–8) | 2 (0–7) |

---

## Scope precedence

```
investor  >  advisor  >  segment  >  risk_category  >  global
```

Merged **key by key**, not object by object. An investor override that sets only
`max_sector_pct` keeps inheriting `max_single_instrument_pct` from their risk
category and `min_opportunity_amount` from global.

`ResolvedConfig.param_sources` records the winning scope per key, which is what
the explainability panel shows as *"threshold source: risk_category:moderate"*.

---

## Cross-cutting behaviour

These apply to every rule and are the difference between a demo and a product.

**`Unclassified` never fires.** Mutual funds have no sector; direct equities have
no AMC. Both bucket as `Unclassified`, which is frequently the largest slice in a
portfolio. Dimension-iterating rules skip it — absence of data is a data-quality
signal, not a concentration finding. Denominators still use total portfolio
value. See `docs/architecture.md` 4.1.

**Suppression is visible.** A finding below `min_opportunity_amount` is not
deleted. It is flagged `suppressed=True` with a reason and kept in the run log,
so an advisor can ask *"why didn't this fire?"* and get an answer.

**Zero-value portfolios short-circuit.** Percentage rules return nothing rather
than dividing by zero; the run carries a data-quality notice instead.

**Missing cost basis suppresses return rules.** `UNDERPERFORMING_HOLDING` skips
any holding without `avg_cost_price` rather than treating a missing cost as zero
and reporting a fictional 100% gain.

**Overlapping findings are allowed but not additive.** A single holding can be
named by both a single-stock and a sector finding. `insight_holdings` records the
shared attribution, and run-level `total_amount_at_risk` de-duplicates by holding
so the headline number is not inflated.

**A failing rule degrades gracefully.** An exception is caught into
`EngineResult.rule_errors[code]`; the other nine rules still produce output.

---

## Explainability

Every finding carries a payload in the README section 7.4 shape:

```json
{
  "rule_code": "SECTOR_CONCENTRATION",
  "dimension": "sector",
  "dimension_value": "Financial Services",
  "observed":  {"value": 42.0, "unit": "pct", "amount": 840000},
  "threshold": {"value": 30.0, "unit": "pct", "operator": ">",
                "source_scope": "risk_category:moderate", "config_version": 3},
  "breach":    {"magnitude_pp": 12.0, "excess_amount": 240000},
  "contributing_holdings": [
    {"name": "HDFC Bank",  "value": 420000, "weight": 21.0},
    {"name": "ICICI Bank", "value": 260000, "weight": 13.0},
    {"name": "SBI Cards",  "value": 160000, "weight":  8.0}
  ],
  "why": "Sector weight exceeds the configured limit for this risk profile.",
  "computed_at": "2026-08-20T10:14:22Z",
  "config_fingerprint": "a91c..."
}
```

The rendered text is stored on the insight row, so the screen, the report and the
API all read the same sentence — they cannot drift.

**Phrasing is a hard constraint.** Suggested actions are conversation prompts —
*"Discuss trimming…"*, *"Review…"* — never directives like *"Sell…"* or *"Buy…"*.
The system supports an advisor conversation; it does not give investment advice.

---

## Adding a rule

1. Create `app/engine/rules/my_rule.py`, subclass `BaseRule`, decorate with
   `@register`.
2. Add the code to `RuleCode` in `app/core/constants.py`.
3. Add its defaults, `param_schema_json`, and templates to
   `app/engine/defaults.py`.
4. Add a golden-fixture test in `tests/unit/engine/`.
5. Re-run `seeds/seed_rules.py` to insert the `rule_definition`.

No dispatcher, no service, and no API change — the registry discovers it and the
admin form renders itself from `param_schema_json`.
