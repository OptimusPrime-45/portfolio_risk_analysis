"""
The demo dataset, as pure declarative data.

WHY THIS MODULE EXISTS SEPARATELY FROM THE SEED SCRIPTS
-------------------------------------------------------
The seed scripts write to Postgres, so they cannot be verified without a live
database. The DATA can be. Everything below is plain Python - no ORM, no
session, no I/O - so the seed writers and the test suite import the SAME
numbers, and `tests/unit/test_seed_data.py` can prove the five mandated demo
scenarios actually fire, to the rupee, before anyone runs a migration.

DETERMINISM
-----------
No randomness, no wall-clock. Values are fixed rupee amounts, not generated.
Re-running a seed produces byte-identical data, which is what makes the demo
repeatable rather than lucky (Readme S14).

PORTFOLIO CONSTRUCTION NOTES
----------------------------
Each demo portfolio is built so the INTENDED rule fires and unintended ones do
not - holdings are spread thinly enough to stay under single-holding limits, and
cash sits inside its model band unless the scenario is about cash. Where a
second finding is unavoidable given Readme S16's own defaults, it is noted on the
investor and is a legitimate finding rather than noise.
"""

from datetime import date
from decimal import Decimal
from typing import Any, Dict, List, Tuple


# The as-of date every seeded snapshot carries. Fixed so runs are reproducible.
AS_OF_DATE = date(2026, 8, 21)

RISK_CONSERVATIVE = "conservative"
RISK_MODERATE = "moderate"
RISK_AGGRESSIVE = "aggressive"


# =====================================================================
# Scoring configuration (Readme S8, S16)
# =====================================================================

SEVERITY_BANDS: List[Dict[str, Any]] = [
    {"name": "critical", "min_score": Decimal("80"), "max_score": Decimal("100"),
     "health_deduction": Decimal("25"), "colour_token": "red", "sort_order": 1},
    {"name": "high", "min_score": Decimal("60"), "max_score": Decimal("79.99"),
     "health_deduction": Decimal("15"), "colour_token": "orange", "sort_order": 2},
    {"name": "medium", "min_score": Decimal("35"), "max_score": Decimal("59.99"),
     "health_deduction": Decimal("8"), "colour_token": "amber", "sort_order": 3},
    {"name": "low", "min_score": Decimal("0"), "max_score": Decimal("34.99"),
     "health_deduction": Decimal("3"), "colour_token": "grey", "sort_order": 4},
]

SCORING_SETTINGS: Dict[str, Any] = {
    "scope_type": "global",
    "weight_breach": Decimal("0.40"),
    "weight_amount": Decimal("0.40"),
    "weight_rule": Decimal("0.20"),
    "amount_normalisation_cap": Decimal("1000000"),
    # String(50) on the model, and app/schemas/admin.py defaults to "v1".
    "health_formula_version": "v1",
}

#: Findings below this rupee amount are suppressed but logged, so an advisor can
#: still ask "why didn't this fire?" (Readme S17).
MIN_OPPORTUNITY_AMOUNT = Decimal("25000")


# =====================================================================
# Model portfolios (Readme S16)
# =====================================================================

MODEL_ALLOCATIONS: Dict[str, Dict[str, Dict[str, Decimal]]] = {
    RISK_CONSERVATIVE: {
        "equity": {"min_pct": Decimal("20"), "target_pct": Decimal("25"), "max_pct": Decimal("35")},
        "debt": {"min_pct": Decimal("50"), "target_pct": Decimal("60"), "max_pct": Decimal("70")},
        "cash": {"min_pct": Decimal("5"), "target_pct": Decimal("10"), "max_pct": Decimal("15")},
        "alternate": {"min_pct": Decimal("0"), "target_pct": Decimal("5"), "max_pct": Decimal("10")},
    },
    RISK_MODERATE: {
        "equity": {"min_pct": Decimal("40"), "target_pct": Decimal("55"), "max_pct": Decimal("65")},
        "debt": {"min_pct": Decimal("25"), "target_pct": Decimal("35"), "max_pct": Decimal("45")},
        "cash": {"min_pct": Decimal("3"), "target_pct": Decimal("7"), "max_pct": Decimal("12")},
        "alternate": {"min_pct": Decimal("0"), "target_pct": Decimal("3"), "max_pct": Decimal("8")},
    },
    RISK_AGGRESSIVE: {
        "equity": {"min_pct": Decimal("65"), "target_pct": Decimal("75"), "max_pct": Decimal("85")},
        "debt": {"min_pct": Decimal("10"), "target_pct": Decimal("18"), "max_pct": Decimal("28")},
        "cash": {"min_pct": Decimal("2"), "target_pct": Decimal("5"), "max_pct": Decimal("8")},
        "alternate": {"min_pct": Decimal("0"), "target_pct": Decimal("2"), "max_pct": Decimal("7")},
    },
}

MODEL_PORTFOLIOS: List[Dict[str, Any]] = [
    {"name": "Conservative v1", "risk_category": RISK_CONSERVATIVE, "version": 1,
     "description": "Capital preservation with a modest growth sleeve."},
    {"name": "Moderate v1", "risk_category": RISK_MODERATE, "version": 1,
     "description": "Balanced growth with meaningful downside cushioning."},
    {"name": "Aggressive v1", "risk_category": RISK_AGGRESSIVE, "version": 1,
     "description": "Long-horizon growth, tolerant of drawdowns."},
]

DRIFT_TOLERANCE_PP: Dict[str, Decimal] = {
    RISK_CONSERVATIVE: Decimal("5"),
    RISK_MODERATE: Decimal("7"),
    RISK_AGGRESSIVE: Decimal("10"),
}


# =====================================================================
# Rule definitions and their scoped configuration (Readme S7.2, S16)
# =====================================================================

RULE_DEFINITIONS: List[Dict[str, Any]] = [
    {
        "code": "SECTOR_CONCENTRATION",
        "name": "Sector Concentration",
        "description": "A single sector exceeds the configured diversification limit.",
        "insight_type": "risk",
        "dimension": "sector",
        "default_params_json": {"max_sector_pct": 30},
        "param_schema_json": {
            "max_sector_pct": {"type": "number", "min": 5, "max": 100, "unit": "pct"}
        },
        "explanation_template": (
            "{dimension_value} makes up {observed:.1f}% of the portfolio "
            "({observed_amount}) against the configured {threshold:.1f}% limit."
        ),
        "action_template": "Discuss trimming ~{affected_amount} of {dimension_value} exposure.",
        "default_priority_weight": 7,
    },
    {
        "code": "SINGLE_STOCK_CONCENTRATION",
        "name": "Single Holding Concentration",
        "description": "One holding dominates the portfolio.",
        "insight_type": "risk",
        "dimension": "instrument",
        "default_params_json": {"max_single_instrument_pct": 15},
        "param_schema_json": {
            "max_single_instrument_pct": {"type": "number", "min": 1, "max": 100, "unit": "pct"}
        },
        "explanation_template": (
            "{dimension_value} is {observed:.1f}% of the portfolio against a "
            "{threshold:.1f}% single-holding limit."
        ),
        "action_template": "Discuss reducing {dimension_value} by ~{affected_amount}.",
        "default_priority_weight": 8,
    },
    {
        "code": "IDLE_CASH",
        "name": "Idle Cash",
        "description": "Un-deployed cash above the investor's working reserve.",
        "insight_type": "opportunity",
        "dimension": "cash",
        "default_params_json": {"idle_cash_amount": 200000, "idle_cash_pct": 8},
        "param_schema_json": {
            "idle_cash_amount": {"type": "number", "min": 0, "unit": "amount"},
            "idle_cash_pct": {"type": "number", "min": 0, "max": 100, "unit": "pct"},
        },
        "explanation_template": (
            "Cash and liquid holdings total {observed_amount} ({observed:.1f}%), "
            "above the configured reserve of {threshold_amount}."
        ),
        "action_template": "Discuss staged deployment of {affected_amount}.",
        "default_priority_weight": 5,
    },
    {
        "code": "ASSET_ALLOCATION_MISMATCH",
        "name": "Asset Allocation Mismatch",
        "description": "Allocation has drifted outside the investor's model band.",
        "insight_type": "risk",
        "dimension": "asset_class",
        "default_params_json": {},
        "param_schema_json": {
            "model_allocation": {"type": "object", "unit": "pct"},
            "drift_tolerance_pp": {"type": "number", "min": 0, "max": 50, "unit": "pp"},
        },
        "explanation_template": (
            "{dimension_value} allocation is {observed:.1f}%, outside the model "
            "band of {min_pct:.1f}%-{max_pct:.1f}%."
        ),
        "action_template": "Discuss rebalancing {affected_amount} to return to the band.",
        "default_priority_weight": 9,
    },
]


def rule_configs() -> List[Dict[str, Any]]:
    """
    Risk-category-scoped rule parameters, straight from Readme S16.

    ASSET_ALLOCATION_MISMATCH carries the model bands in params_json because a
    rule only receives (PortfolioContext, InvestorContext, ResolvedConfig) -
    model_allocations rows never reach it. Key names match the table columns so
    this is a direct copy (see TICKET-3).
    """
    configs: List[Dict[str, Any]] = []

    sector_limits = {RISK_CONSERVATIVE: 25, RISK_MODERATE: 30, RISK_AGGRESSIVE: 35}
    single_limits = {RISK_CONSERVATIVE: 10, RISK_MODERATE: 15, RISK_AGGRESSIVE: 20}
    cash_pct_limits = {RISK_CONSERVATIVE: 10, RISK_MODERATE: 8, RISK_AGGRESSIVE: 5}

    for risk in (RISK_CONSERVATIVE, RISK_MODERATE, RISK_AGGRESSIVE):
        configs.append({
            "rule_code": "SECTOR_CONCENTRATION",
            "scope_type": "risk_category", "scope_ref_key": risk,
            "params_json": {"max_sector_pct": sector_limits[risk]},
            "priority_weight": 7, "min_opportunity_amount": MIN_OPPORTUNITY_AMOUNT,
        })
        configs.append({
            "rule_code": "SINGLE_STOCK_CONCENTRATION",
            "scope_type": "risk_category", "scope_ref_key": risk,
            "params_json": {"max_single_instrument_pct": single_limits[risk]},
            "priority_weight": 8, "min_opportunity_amount": MIN_OPPORTUNITY_AMOUNT,
        })
        configs.append({
            "rule_code": "IDLE_CASH",
            "scope_type": "risk_category", "scope_ref_key": risk,
            "params_json": {"idle_cash_amount": 200000, "idle_cash_pct": cash_pct_limits[risk]},
            "priority_weight": 5, "min_opportunity_amount": MIN_OPPORTUNITY_AMOUNT,
        })
        configs.append({
            "rule_code": "ASSET_ALLOCATION_MISMATCH",
            "scope_type": "risk_category", "scope_ref_key": risk,
            "params_json": {
                "model_allocation": {
                    ac: {k: float(v) for k, v in band.items()}
                    for ac, band in MODEL_ALLOCATIONS[risk].items()
                },
                "drift_tolerance_pp": float(DRIFT_TOLERANCE_PP[risk]),
            },
            "priority_weight": 9, "min_opportunity_amount": MIN_OPPORTUNITY_AMOUNT,
        })

    return configs


# =====================================================================
# Capital-market assumptions (TICKET-2)
# =====================================================================

ASSUMPTION_SET: Dict[str, Any] = {
    "name": "Seed defaults v1",
    "description": (
        "Long-run nominal Indian-market figures. Starting points for the admin to "
        "govern - the demo lowers equity from 11% to 8% to show model risk."
    ),
    "concentration_k": Decimal("0.5"),
    "entries": [
        {"asset_class": "equity", "expected_return_pct": Decimal("11.0"), "volatility_pct": Decimal("16.0")},
        {"asset_class": "debt", "expected_return_pct": Decimal("7.0"), "volatility_pct": Decimal("5.0")},
        {"asset_class": "cash", "expected_return_pct": Decimal("5.0"), "volatility_pct": Decimal("1.0")},
        {"asset_class": "alternate", "expected_return_pct": Decimal("9.0"), "volatility_pct": Decimal("14.0")},
    ],
    "correlations": {
        "equity|debt": Decimal("0.15"),
        "equity|cash": Decimal("0.00"),
        "equity|alternate": Decimal("0.60"),
        "debt|cash": Decimal("0.30"),
        "debt|alternate": Decimal("0.10"),
        "cash|alternate": Decimal("0.00"),
    },
}


# =====================================================================
# Instrument catalogue
# =====================================================================

def _inst(code, name, itype, asset_class, sector=None, amc=None, sub=None):
    return {
        "code": code, "name": name, "instrument_type": itype,
        "asset_class": asset_class, "sector": sector, "amc_or_issuer": amc,
        "sub_category": sub, "currency": "INR",
    }


INSTRUMENTS: List[Dict[str, Any]] = [
    # Equity - financial services
    _inst("EQ_HDFCBANK", "HDFC Bank Ltd", "equity", "equity", "Financial Services", "HDFC"),
    _inst("EQ_ICICIBANK", "ICICI Bank Ltd", "equity", "equity", "Financial Services", "ICICI"),
    _inst("EQ_SBICARD", "SBI Cards & Payment Services", "equity", "equity", "Financial Services", "SBI"),
    _inst("EQ_BAJFIN", "Bajaj Finance Ltd", "equity", "equity", "Financial Services", "Bajaj"),
    # Equity - other sectors
    _inst("EQ_TCS", "Tata Consultancy Services", "equity", "equity", "Technology", "Tata"),
    _inst("EQ_INFY", "Infosys Ltd", "equity", "equity", "Technology", "Infosys"),
    _inst("EQ_RELIANCE", "Reliance Industries Ltd", "equity", "equity", "Energy", "Reliance"),
    _inst("EQ_SUNPHARMA", "Sun Pharmaceutical Industries", "equity", "equity", "Healthcare", "Sun"),
    _inst("EQ_HINDUNILVR", "Hindustan Unilever Ltd", "equity", "equity", "Consumer Staples", "HUL"),
    _inst("EQ_LT", "Larsen & Toubro Ltd", "equity", "equity", "Industrials", "L&T"),
    _inst("EQ_MARUTI", "Maruti Suzuki India Ltd", "equity", "equity", "Automobile", "Maruti"),
    _inst("EQ_ULTRACEMCO", "UltraTech Cement Ltd", "equity", "equity", "Materials", "UltraTech"),
    _inst("EQ_TITAN", "Titan Company Ltd", "equity", "equity", "Consumer Discretionary", "Tata"),
    _inst("EQ_NTPC", "NTPC Ltd", "equity", "equity", "Utilities", "NTPC"),
    # Equity mutual funds
    _inst("MF_LARGECAP", "Bluechip Large Cap Fund", "mutual_fund", "equity", "Diversified Equity", "Axis", "large_cap"),
    _inst("MF_FLEXICAP", "Flexi Cap Growth Fund", "mutual_fund", "equity", "Diversified Equity", "Parag", "flexi_cap"),
    _inst("MF_MIDCAP", "Emerging Mid Cap Fund", "mutual_fund", "equity", "Mid Cap Equity", "Kotak", "mid_cap"),
    _inst("MF_INTL", "Global Equity Feeder Fund", "mutual_fund", "equity", "International Equity", "Motilal", "international"),
    # Debt
    _inst("DB_GILT", "Government Securities Fund", "mutual_fund", "debt", None, "SBI", "gilt"),
    _inst("DB_CORPBOND", "Corporate Bond Fund", "mutual_fund", "debt", None, "HDFC", "corporate_bond"),
    _inst("DB_SHORTTERM", "Short Duration Debt Fund", "mutual_fund", "debt", None, "ICICI", "short_duration"),
    _inst("DB_BANKPSU", "Banking & PSU Debt Fund", "mutual_fund", "debt", None, "Axis", "banking_psu"),
    _inst("DB_DYNAMIC", "Dynamic Bond Fund", "mutual_fund", "debt", None, "Kotak", "dynamic_bond"),
    _inst("DB_TARGETMAT", "Target Maturity Index Fund", "mutual_fund", "debt", None, "Nippon", "target_maturity"),
    _inst("DB_MEDIUM", "Medium Duration Debt Fund", "mutual_fund", "debt", None, "SBI", "medium_duration"),
    _inst("DB_LOWDUR", "Low Duration Debt Fund", "mutual_fund", "debt", None, "HDFC", "low_duration"),
    # Cash / liquid
    _inst("CH_LIQUID_A", "Liquid Fund A", "mutual_fund", "cash", None, "HDFC", "liquid"),
    _inst("CH_LIQUID_B", "Liquid Fund B", "mutual_fund", "cash", None, "ICICI", "liquid"),
    _inst("CH_SAVINGS", "Savings Sweep Balance", "cash", "cash", None, None, "sweep"),
    # Alternate
    _inst("AL_GOLD", "Gold Exchange Traded Fund", "etf", "alternate", None, "Nippon", "gold"),
]

INSTRUMENTS_BY_CODE = {i["code"]: i for i in INSTRUMENTS}

#: The four demo-scenario clients target ~0.8x their median outcome: on
#: track, but carrying a real fixable breach. Above the median, de-risking
#: LOWERS P(goal) (see the risk-seeking crossover), so no action would ever
#: be recommendable and the 'recoverable' half of the product is invisible.
#:
#: Goal targets are calibrated against each portfolio's MEDIAN projected
#: outcome so the seeded book spans the probability range - a queue where
#: every client reads 0% is as uninformative as one where every client reads
#: 100%. Ratios sit roughly between 0.6x median (comfortably on track) and
#: 1.35x median (a real stretch). See tests/unit/test_seed_data.py.

#: Cost basis ratio per asset class, so unrealised gains look plausible without
#: randomness. invested_value = current_value / ratio.
_COST_RATIO = {"equity": Decimal("1.22"), "debt": Decimal("1.06"),
               "cash": Decimal("1.01"), "alternate": Decimal("1.15")}


# =====================================================================
# Advisors
# =====================================================================

ADVISORS: List[Dict[str, str]] = [
    {"email": "advisor1@example.com", "full_name": "Meera Krishnan", "password": "AdvisorPassword123!"},
    {"email": "advisor2@example.com", "full_name": "Rohit Bansal", "password": "AdvisorPassword123!"},
]


# =====================================================================
# Demo investors
# =====================================================================
# holdings are (instrument_code, current_value_in_rupees).
# Every portfolio totals a round number so the expected rupee figures in
# Readme S14 are exact rather than approximate.

DEMO_INVESTORS: List[Dict[str, Any]] = [
    {
        "client_code": "DEMO-MOD-01",
        "full_name": "Ramesh Sharma",
        "advisor_email": "advisor1@example.com",
        "risk_category": RISK_MODERATE,
        "segment": "affluent",
        "age_band": "45-55",
        "investment_objective": "growth",
        "scenario": "Demo Scenario 1 - sector concentration 42% vs 30%",
        "expected_rules": ["SECTOR_CONCENTRATION"],
        "holdings": [
            # Financial services = 42% (Rs.8.4L), spread so no single holding breaches 15%
            ("EQ_HDFCBANK", "280000"), ("EQ_ICICIBANK", "280000"), ("EQ_SBICARD", "280000"),
            # Rest of equity -> 55% total
            ("EQ_TCS", "160000"), ("EQ_SUNPHARMA", "100000"),
            # Debt 40%
            ("DB_GILT", "200000"), ("DB_CORPBOND", "200000"),
            ("DB_SHORTTERM", "200000"), ("DB_BANKPSU", "200000"),
            # Cash 5% - inside the moderate 3-12% band, below the idle-cash floor
            ("CH_LIQUID_A", "100000"),
        ],
        "goal": {"goal_type": "retirement", "name": "Retirement corpus",
                 "target_amount": "22000000", "target_date": date(2048, 8, 21),
                 "annual_contribution": "240000", "priority": 1},
    },
    {
        "client_code": "DEMO-MOD-02",
        "full_name": "Priya Nair",
        "advisor_email": "advisor1@example.com",
        "risk_category": RISK_MODERATE,
        "segment": "affluent",
        "age_band": "35-45",
        "investment_objective": "growth",
        "scenario": "Demo Scenario 2 - idle cash Rs.4.2L vs Rs.2L",
        # The cash band is also breached at 21% vs a 3-12% model band. That is a
        # real finding, not noise: Readme S16's own defaults make both fire.
        "expected_rules": ["IDLE_CASH", "ASSET_ALLOCATION_MISMATCH"],
        "holdings": [
            ("CH_LIQUID_A", "210000"), ("CH_LIQUID_B", "210000"),          # cash 21%
            ("MF_LARGECAP", "200000"), ("MF_FLEXICAP", "200000"),          # equity 50%
            ("EQ_INFY", "200000"), ("EQ_HINDUNILVR", "200000"),
            ("EQ_MARUTI", "200000"),
            ("DB_GILT", "200000"), ("DB_CORPBOND", "200000"),              # debt 29%
            ("DB_SHORTTERM", "180000"),
        ],
        "goal": {"goal_type": "house", "name": "Home purchase",
                 "target_amount": "4400000", "target_date": date(2032, 8, 21),
                 "annual_contribution": "300000", "priority": 1},
    },
    {
        "client_code": "DEMO-CONS-01",
        "full_name": "Anita Desai",
        "advisor_email": "advisor1@example.com",
        "risk_category": RISK_CONSERVATIVE,
        "segment": "hni",
        "age_band": "55-65",
        "investment_objective": "preservation",
        "scenario": "Demo Scenario 3 - conservative investor holding 68% equity",
        # Equity over the band and debt under it are two halves of one mismatch.
        "expected_rules": ["ASSET_ALLOCATION_MISMATCH"],
        "holdings": [
            # Equity 68% across 8 holdings of 8.5% each (conservative single limit is 10%)
            ("MF_LARGECAP", "170000"), ("MF_FLEXICAP", "170000"), ("MF_MIDCAP", "170000"),
            ("EQ_TCS", "170000"), ("EQ_HDFCBANK", "170000"), ("EQ_SUNPHARMA", "170000"),
            ("EQ_LT", "170000"), ("EQ_TITAN", "170000"),
            # Debt 27% - under the 50-70% conservative band
            ("DB_GILT", "180000"), ("DB_CORPBOND", "180000"), ("DB_SHORTTERM", "180000"),
            # Cash 5% - inside the 5-15% band
            ("CH_LIQUID_A", "100000"),
        ],
        "goal": {"goal_type": "retirement", "name": "Retirement income",
                 "target_amount": "8800000", "target_date": date(2036, 8, 21),
                 "annual_contribution": "400000", "priority": 1},
    },
    {
        "client_code": "DEMO-MOD-03",
        "full_name": "Arjun Mehta",
        "advisor_email": "advisor2@example.com",
        "risk_category": RISK_MODERATE,
        "segment": "affluent",
        "age_band": "35-45",
        "investment_objective": "growth",
        "scenario": "Demo Scenario 4 - single holding at 31% vs 15%",
        # Energy also sits at 31% vs a 30% limit, but that 1pp excess is only
        # Rs.20,000 and is suppressed by min_opportunity_amount (Readme S17).
        "expected_rules": ["SINGLE_STOCK_CONCENTRATION"],
        "holdings": [
            ("EQ_RELIANCE", "620000"),                                     # 31%, sector Energy
            ("EQ_TCS", "120000"), ("EQ_HDFCBANK", "120000"),
            ("EQ_SUNPHARMA", "120000"), ("EQ_MARUTI", "120000"),           # equity 55% total
            ("DB_GILT", "200000"), ("DB_CORPBOND", "200000"),
            ("DB_SHORTTERM", "200000"), ("DB_BANKPSU", "200000"),          # debt 40%
            ("CH_LIQUID_A", "100000"),                                     # cash 5%
        ],
        "goal": {"goal_type": "education", "name": "Children's education",
                 "target_amount": "4400000", "target_date": date(2034, 8, 21),
                 "annual_contribution": "150000", "priority": 1},
    },
    # ---- Variety: clean portfolios where SEVERITY cannot rank at all -------
    # These are the clients that make the goal layer's case. They breach nothing,
    # so today's queue scores them zero and is silent - yet their goal odds differ
    # enormously.
    {
        "client_code": "DEMO-MOD-04",
        "full_name": "Kavita Joshi",
        "advisor_email": "advisor2@example.com",
        "risk_category": RISK_MODERATE,
        "segment": "mass",
        "age_band": "25-35",
        "investment_objective": "growth",
        "scenario": "Clean portfolio, stretch goal - invisible to severity ranking",
        "expected_rules": [],
        "holdings": [
            ("MF_LARGECAP", "150000"), ("MF_FLEXICAP", "150000"), ("MF_MIDCAP", "100000"),
            ("MF_INTL", "100000"), ("EQ_INFY", "100000"), ("EQ_HINDUNILVR", "40000"),
            ("DB_GILT", "150000"), ("DB_CORPBOND", "100000"), ("DB_SHORTTERM", "70000"),
            ("CH_LIQUID_A", "40000"),
        ],
        "goal": {"goal_type": "house", "name": "Home down payment",
                 "target_amount": "4000000", "target_date": date(2033, 8, 21),
                 "annual_contribution": "120000", "priority": 1},
    },
    {
        "client_code": "DEMO-AGG-01",
        "full_name": "Vikram Rao",
        "advisor_email": "advisor2@example.com",
        "risk_category": RISK_AGGRESSIVE,
        "segment": "hni",
        "age_band": "35-45",
        "investment_objective": "aggressive_growth",
        "scenario": "Clean portfolio, comfortable goal - on track",
        "expected_rules": [],
        "holdings": [
            ("MF_LARGECAP", "700000"), ("MF_FLEXICAP", "700000"), ("MF_MIDCAP", "600000"),
            ("MF_INTL", "600000"), ("EQ_RELIANCE", "500000"), ("EQ_TCS", "500000"),
            ("EQ_LT", "400000"),
            ("DB_CORPBOND", "500000"), ("DB_BANKPSU", "450000"),
            ("CH_LIQUID_A", "250000"),
            ("AL_GOLD", "300000"),
        ],
        "goal": {"goal_type": "wealth", "name": "Wealth accumulation",
                 "target_amount": "40000000", "target_date": date(2046, 8, 21),
                 "annual_contribution": "600000", "priority": 1},
    },
    {
        "client_code": "DEMO-CONS-02",
        "full_name": "Sunil Bhatt",
        "advisor_email": "advisor1@example.com",
        "risk_category": RISK_CONSERVATIVE,
        "segment": "mass",
        "age_band": "55-65",
        "investment_objective": "preservation",
        "scenario": "Clean portfolio, short horizon - quietly at risk",
        "expected_rules": [],
        "holdings": [
            ("MF_LARGECAP", "80000"), ("EQ_HINDUNILVR", "60000"), ("EQ_NTPC", "60000"),
            ("DB_GILT", "75000"), ("DB_CORPBOND", "75000"), ("DB_SHORTTERM", "75000"),
            ("DB_BANKPSU", "75000"), ("DB_DYNAMIC", "75000"), ("DB_TARGETMAT", "75000"),
            ("DB_MEDIUM", "75000"), ("DB_LOWDUR", "75000"),
            ("CH_LIQUID_A", "70000"), ("CH_SAVINGS", "30000"),
        ],
        "goal": {"goal_type": "retirement", "name": "Retirement top-up",
                 "target_amount": "2700000", "target_date": date(2031, 8, 21),
                 "annual_contribution": "180000", "priority": 1},
    },
    {
        "client_code": "DEMO-AGG-02",
        "full_name": "Neha Kulkarni",
        "advisor_email": "advisor2@example.com",
        "risk_category": RISK_AGGRESSIVE,
        "segment": "affluent",
        "age_band": "25-35",
        "investment_objective": "aggressive_growth",
        "scenario": "Clean portfolio, long horizon - comfortably ahead",
        "expected_rules": [],
        "holdings": [
            ("MF_FLEXICAP", "180000"), ("MF_MIDCAP", "180000"), ("MF_INTL", "150000"),
            ("MF_LARGECAP", "150000"), ("EQ_TITAN", "90000"), ("EQ_ULTRACEMCO", "60000"),
            ("DB_SHORTTERM", "100000"), ("DB_BANKPSU", "60000"),
            ("CH_LIQUID_A", "30000"),
        ],
        "goal": {"goal_type": "wealth", "name": "Long-horizon wealth",
                 "target_amount": "20000000", "target_date": date(2051, 8, 21),
                 "annual_contribution": "180000", "priority": 1},
    },
    # ---- Additional clean clients, so the queue reads like a real book -----
    # Built by SCALING the clean templates above. Scaling preserves every
    # percentage-based check (weights, bands, sector and single-holding limits);
    # only the absolute Rs.2L idle-cash floor is scale-sensitive, and each stays
    # under it. Goals differ so the ranking has something to discriminate on.
    {
        "client_code": "DEMO-MOD-05",
        "full_name": "Farhan Qureshi",
        "advisor_email": "advisor1@example.com",
        "risk_category": RISK_MODERATE,
        "segment": "affluent",
        "age_band": "35-45",
        "investment_objective": "growth",
        "scenario": "Clean portfolio, mid-horizon education goal",
        "expected_rules": [],
        "holdings": [
            ("MF_LARGECAP", "375000"), ("MF_FLEXICAP", "375000"), ("MF_MIDCAP", "250000"),
            ("MF_INTL", "250000"), ("EQ_INFY", "250000"), ("EQ_HINDUNILVR", "100000"),
            ("DB_GILT", "375000"), ("DB_CORPBOND", "250000"), ("DB_SHORTTERM", "175000"),
            ("CH_LIQUID_A", "100000"),
        ],
        "goal": {"goal_type": "education", "name": "Postgraduate education fund",
                 "target_amount": "10500000", "target_date": date(2038, 8, 21),
                 "annual_contribution": "200000", "priority": 1},
    },
    {
        "client_code": "DEMO-MOD-06",
        "full_name": "Ritu Agarwal",
        "advisor_email": "advisor2@example.com",
        "risk_category": RISK_MODERATE,
        "segment": "mass",
        "age_band": "25-35",
        "investment_objective": "growth",
        "scenario": "Clean portfolio, very long horizon",
        "expected_rules": [],
        "holdings": [
            ("MF_LARGECAP", "225000"), ("MF_FLEXICAP", "225000"), ("MF_MIDCAP", "150000"),
            ("MF_INTL", "150000"), ("EQ_INFY", "150000"), ("EQ_HINDUNILVR", "60000"),
            ("DB_GILT", "225000"), ("DB_CORPBOND", "150000"), ("DB_SHORTTERM", "105000"),
            ("CH_LIQUID_A", "60000"),
        ],
        "goal": {"goal_type": "retirement", "name": "Early retirement",
                 "target_amount": "25000000", "target_date": date(2055, 8, 21),
                 "annual_contribution": "150000", "priority": 1},
    },
    {
        "client_code": "DEMO-AGG-03",
        "full_name": "Divya Menon",
        "advisor_email": "advisor1@example.com",
        "risk_category": RISK_AGGRESSIVE,
        "segment": "affluent",
        "age_band": "35-45",
        "investment_objective": "aggressive_growth",
        "scenario": "Clean portfolio, ambitious mid-horizon target",
        "expected_rules": [],
        "holdings": [
            ("MF_FLEXICAP", "324000"), ("MF_MIDCAP", "324000"), ("MF_INTL", "270000"),
            ("MF_LARGECAP", "270000"), ("EQ_TITAN", "162000"), ("EQ_ULTRACEMCO", "108000"),
            ("DB_SHORTTERM", "180000"), ("DB_BANKPSU", "108000"),
            ("CH_LIQUID_A", "54000"),
        ],
        "goal": {"goal_type": "house", "name": "Second home",
                 "target_amount": "11500000", "target_date": date(2037, 8, 21),
                 "annual_contribution": "250000", "priority": 1},
    },
    {
        "client_code": "DEMO-CONS-03",
        "full_name": "Prakash Iyer",
        "advisor_email": "advisor2@example.com",
        "risk_category": RISK_CONSERVATIVE,
        "segment": "affluent",
        "age_band": "55-65",
        "investment_objective": "preservation",
        "scenario": "Clean portfolio, near-term goal with little room to recover",
        "expected_rules": [],
        "holdings": [
            ("MF_LARGECAP", "160000"), ("EQ_HINDUNILVR", "120000"), ("EQ_NTPC", "120000"),
            ("DB_GILT", "150000"), ("DB_CORPBOND", "150000"), ("DB_SHORTTERM", "150000"),
            ("DB_BANKPSU", "150000"), ("DB_DYNAMIC", "150000"), ("DB_TARGETMAT", "150000"),
            ("DB_MEDIUM", "150000"), ("DB_LOWDUR", "150000"),
            ("CH_LIQUID_A", "140000"), ("CH_SAVINGS", "60000"),
        ],
        "goal": {"goal_type": "retirement", "name": "Retirement bridge",
                 "target_amount": "3600000", "target_date": date(2030, 8, 21),
                 "annual_contribution": "200000", "priority": 1},
    },
]

DEMO_INVESTORS_BY_CODE = {i["client_code"]: i for i in DEMO_INVESTORS}


# =====================================================================
# Derived helpers - shared by the seed writers AND the tests
# =====================================================================

def portfolio_total(investor: Dict[str, Any]) -> Decimal:
    return sum((Decimal(value) for _, value in investor["holdings"]), Decimal("0"))


def holding_rows(investor: Dict[str, Any]) -> List[Dict[str, Any]]:
    """
    Expand an investor's (instrument, value) pairs into full holding rows.

    Weights are derived from values, and invested value from a fixed cost ratio
    per asset class - deterministic, so a reseed reproduces identical numbers.
    """
    total = portfolio_total(investor)
    rows: List[Dict[str, Any]] = []

    for code, value in investor["holdings"]:
        instrument = INSTRUMENTS_BY_CODE[code]
        current = Decimal(value)
        ratio = _COST_RATIO[instrument["asset_class"]]
        invested = (current / ratio).quantize(Decimal("0.01"))
        weight = ((current / total) * Decimal("100")).quantize(Decimal("0.0001")) if total else Decimal("0")
        gain = current - invested
        rows.append({
            "instrument_code": code,
            "instrument": instrument,
            "current_value": current,
            "invested_value": invested,
            "unrealised_gain": gain,
            "absolute_return_pct": ((gain / invested) * Decimal("100")).quantize(Decimal("0.01")),
            "weight_pct": weight,
            # Priced at a notional Rs.100 NAV so units are a clean derivation.
            "current_price": Decimal("100.00"),
            "units": (current / Decimal("100")).quantize(Decimal("0.0001")),
            "avg_cost_price": (Decimal("100.00") / ratio).quantize(Decimal("0.0001")),
        })

    return rows


def cash_balance(investor: Dict[str, Any]) -> Decimal:
    """Mirrors ingestion_service: the balance is DERIVED from cash holdings."""
    return sum(
        (Decimal(value) for code, value in investor["holdings"]
         if INSTRUMENTS_BY_CODE[code]["asset_class"] == "cash"),
        Decimal("0"),
    )


def asset_class_totals(investor: Dict[str, Any]) -> Dict[str, Decimal]:
    totals: Dict[str, Decimal] = {}
    for code, value in investor["holdings"]:
        ac = INSTRUMENTS_BY_CODE[code]["asset_class"]
        totals[ac] = totals.get(ac, Decimal("0")) + Decimal(value)
    return totals


def resolved_params(risk_category: str, rule_code: str) -> Dict[str, Any]:
    """The params a rule would receive for this risk category."""
    for config in rule_configs():
        if config["rule_code"] == rule_code and config["scope_ref_key"] == risk_category:
            return config["params_json"]
    raise KeyError(f"No seeded config for {rule_code} at risk_category:{risk_category}")
