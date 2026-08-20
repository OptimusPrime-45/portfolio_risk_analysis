# Synthetic CAS dataset

Deterministic holdings files backing the five demo scenarios in
[`new_readme.md` section 14](../../new_readme.md). Every scenario is arithmetic,
not luck — the expected rupee figures below are reproducible from a clean
database on every run.

## File format

One row per holding. Header is required; column order is not significant.

| Column | Required | Notes |
|---|:---:|---|
| `isin` | – | Blank for cash rows and unlisted instruments. Matched against the instruments master first. |
| `scheme_code` | – | AMFI scheme code for mutual funds; second-choice match key. |
| `symbol` | – | Exchange ticker for equities. |
| `name` | ✅ | Falls back to this for provisional instrument creation. |
| `instrument_type` | ✅ | `equity` / `mutual_fund` / `etf` / `bond` / `fd` / `cash` |
| `asset_class` | ✅ | `equity` / `debt` / `hybrid` / `cash` / `commodity` / `alternate` |
| `sub_category` | – | `large_cap`, `mid_cap`, `liquid`, `gilt`, `corporate_bond`, … |
| `sector` | – | Equities only. Funds resolve a sector by look-through, or bucket as `Unclassified`. |
| `industry` | – | |
| `amc_or_issuer` | – | Fund house. Drives `AMC_CONCENTRATION`. |
| `benchmark_name` | – | |
| `folio_number` | – | |
| `units` | ✅ | Must be > 0. Zero and negative units are rejected at ingestion. |
| `avg_cost_price` | – | Missing cost basis suppresses return-based rules for that holding. |
| `current_price` | ✅ | |
| `price_date` | ✅ | ISO `YYYY-MM-DD`. Older than 7 days raises a staleness warning. |
| `holding_since` | – | Drives `min_holding_period_days` on `UNDERPERFORMING_HOLDING`. |

`current_value = units × current_price`, `invested_value = units × avg_cost_price`.
Cash is carried as an ordinary row with `instrument_type = cash`; ingestion also
totals those rows into `portfolio_snapshots.cash_balance`.

`fund-lookthrough.csv` is a separate shape (`fund_isin, fund_name,
underlying_isin, underlying_name, sector, weight_pct, as_of_date`) and populates
`fund_holdings`, which powers `FUND_OVERLAP` and MF sector look-through.

## Scenarios and their expected output

Thresholds are the section 16 defaults resolved at `risk_category` scope.
`min_opportunity_amount` is ₹25,000 globally, so anything smaller is suppressed
(logged, not shown) rather than dropped.

### 1. `moderate-01-sector-concentration.csv` — Demo 1
Moderate investor, portfolio **₹20,00,000**, 10 holdings.

| Rule | Observed | Threshold | Affected |
|---|---|---|---|
| `SECTOR_CONCENTRATION` — Financial Services | **42.00%** (₹8,40,000) | 30% | **₹2,40,000** |
| `SINGLE_STOCK_CONCENTRATION` — HDFC Bank | 21.00% | 15% | ₹1,20,000 |
| `SINGLE_STOCK_CONCENTRATION` — ICICI Pru Corporate Bond | 20.00% | 15% | ₹1,00,000 |

Financial Services is HDFC Bank ₹4,20,000 + ICICI Bank ₹2,60,000 + SBI Cards
₹1,60,000. Asset allocation (equity 57%, debt 35.5%, cash 7.5%) sits inside the
moderate model bands, and cash is below both idle-cash thresholds, so the sector
card is the headline with nothing competing for attention.

### 2. `moderate-02-idle-cash.csv` — Demo 2
Moderate investor, portfolio **₹21,00,000**, 10 holdings.

| Rule | Observed | Threshold | Affected |
|---|---|---|---|
| `IDLE_CASH` (opportunity) | **₹4,20,000** | ₹2,00,000 | **₹2,20,000** |
| `ASSET_ALLOCATION_MISMATCH` — cash | 20.00% | band 3–12 (+7pp drift) | ₹1,68,000 |

Cash is ₹2,00,000 savings + ₹2,20,000 SBI Liquid Fund. Both idle-cash thresholds
trip (₹2,00,000 and 8% = ₹1,68,000); the **binding threshold is the larger**,
₹2,00,000, giving deployable ₹2,20,000.

### 3. `conservative-01-allocation-mismatch.csv` — Demo 3
Conservative investor, portfolio **₹20,00,000**, 8 holdings.

| Rule | Observed | Threshold | Affected |
|---|---|---|---|
| `ASSET_ALLOCATION_MISMATCH` — equity | **68.00%** | band 20–35 | **₹6,60,000** |
| `RISK_PROFILE_MISMATCH` — equity | 68.00% | band 20–35 | ₹6,60,000 |
| `ASSET_ALLOCATION_MISMATCH` — debt (under) | 25.00% | band 50–70 | ₹5,00,000 |
| `SINGLE_STOCK_CONCENTRATION` ×5 | 11.5–18% | 10% | ₹30,000–₹1,60,000 |
| ~~`SINGLE_STOCK_CONCENTRATION` — HDFC Bank~~ | 10.50% | 10% | ₹10,000 — **suppressed** |

Rebalancing to the nearest band edge: (68% − 35%) × ₹20,00,000 = ₹6,60,000.
The suppressed HDFC Bank finding is the demo for "why didn't this fire?" — it is
retained in the run log with its suppression reason, not silently discarded.

### 4. `moderate-04-single-stock-dominance.csv` — Demo 4
Moderate investor, portfolio **₹20,00,000**, 10 holdings.

| Rule | Observed | Threshold | Affected |
|---|---|---|---|
| `SINGLE_STOCK_CONCENTRATION` — Reliance | **31.00%** | 15% | **₹3,20,000** |
| ~~`SECTOR_CONCENTRATION` — Energy~~ | 31.00% | 30% | ₹20,000 — **suppressed** |

### 5. `aggressive-01-amc-and-overlap.csv` — bonus surface
Aggressive/HNI investor, portfolio **₹50,00,000**, 12 holdings.

| Rule | Observed | Threshold | Affected |
|---|---|---|---|
| `AMC_CONCENTRATION` — HDFC AMC | **42.00%** | 40% | ₹1,00,000 |
| `IDLE_CASH` | ₹3,00,000 | ₹2,50,000 (5% binds) | ₹50,000 |
| `SINGLE_STOCK_CONCENTRATION` — HDFC Flexi Cap | 20.80% | 20% | ₹40,000 |
| `SMALL_HOLDING_CLUTTER` | Tata Motors + Yes Bank | < 2% weight | ₹40,000 |
| `FUND_OVERLAP` — HDFC Flexi Cap vs HDFC Top 100 | see `fund-lookthrough.csv` | 40% | overlapping corpus |

Three HDFC funds totalling ₹21,00,000 drive the AMC card; two of them share
most of their top holdings, which is what makes the overlap heat map interesting.

### 6. `validation-errors-demo.csv` — ingestion guardrails
Not a portfolio — a deliberately broken file proving that bad rows are
**reported, not silently dropped** (section 13 Phase 2 exit criteria). It exercises
every guardrail in section 17:

| Row | Condition | Expected handling |
|---|---|---|
| HDFC Bank ×2 | duplicate ISIN in one file | units aggregated to 250, **not** double counted |
| Infosys | `units = -50` | row rejected, row-level error |
| Reliance | `units = 0` | row rejected, row-level error |
| TCS | `current_price = not-a-number` | row rejected, type error |
| Sun Pharma | `price_date = 19-08-2026` | row rejected, date format error |
| Unknown Structured Product | no ISIN, no type/asset class | provisional instrument, `is_unmapped = true`, bucketed `Unclassified` |
| ICICI Bank | `avg_cost_price` blank | accepted; return-based rules suppressed for it, `data_completeness` flagged |
| ICICI Pru Corp Bond | `price_date` 2026-06-30 | accepted with a stale-price warning |
| NEWCO | `asset_class = unobtainium` | rejected, unknown asset class — never silently classified as equity |

## Regenerating

These files are hand-authored and checked in deliberately: the demo has to be
byte-identical across machines. `backend/seeds/seed_demo_investors.py` reads them
rather than generating data, so a reset restores exactly these numbers.
