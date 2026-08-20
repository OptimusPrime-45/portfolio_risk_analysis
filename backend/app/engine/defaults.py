"""README section 16 configuration defaults, encoded as importable data.

Nothing here touches a database. A seeding agent imports these tables and turns
them into ``rule_definitions`` / ``rule_configs`` / ``model_portfolios`` /
``severity_bands`` / ``scoring_settings`` rows; the engine's unit tests import
the very same tables so the seeded system and the tested system cannot drift.

Values are stored in JSON-native types (``int`` / ``float`` / ``str`` / ``dict``)
because that is exactly what a JSONB column hands back. ``ResolvedConfig.decimal``
coerces to :class:`~decimal.Decimal` at the point of use, so money maths stays
exact.

Resolved spec ambiguities are called out inline with ``NOTE:``.
"""
from __future__ import annotations

from decimal import Decimal
from typing import Any

from app.core.constants import (
    AssetClass,
    RiskCategory,
    RuleCode,
    ScopeType,
    Severity,
)
from app.engine.contracts import ScoringSettings, SeverityBandDef

__all__ = [
    "GLOBAL_PARAMS",
    "RISK_CATEGORY_PARAMS",
    "MODEL_ALLOCATIONS",
    "DEFAULT_MIN_OPPORTUNITY_AMOUNT",
    "DEFAULT_PRIORITY_WEIGHTS",
    "DEFAULT_SEVERITY_BANDS",
    "DEFAULT_SCORING_WEIGHTS",
    "DEFAULT_SCORING_SETTINGS",
    "RULE_DEFINITIONS",
    "RULE_PARAM_KEYS",
    "default_rule_rows",
    "model_allocation_for",
    "equity_band_for",
]


# ---------------------------------------------------------------------------
# Severity bands (README section 8)
# ---------------------------------------------------------------------------
DEFAULT_SEVERITY_BANDS: tuple[SeverityBandDef, ...] = (
    SeverityBandDef(
        name=Severity.CRITICAL,
        min_score=Decimal("80"),
        max_score=Decimal("100"),
        health_deduction=Decimal("25"),
        colour_token="red",
        sort_order=4,
    ),
    SeverityBandDef(
        name=Severity.HIGH,
        min_score=Decimal("60"),
        max_score=Decimal("79"),
        health_deduction=Decimal("15"),
        colour_token="orange",
        sort_order=3,
    ),
    SeverityBandDef(
        name=Severity.MEDIUM,
        min_score=Decimal("35"),
        max_score=Decimal("59"),
        health_deduction=Decimal("8"),
        colour_token="amber",
        sort_order=2,
    ),
    SeverityBandDef(
        name=Severity.LOW,
        min_score=Decimal("0"),
        max_score=Decimal("34"),
        health_deduction=Decimal("3"),
        colour_token="slate",
        sort_order=1,
    ),
)

#: w_breach / w_amount / w_rule + normalisation cap (README section 16).
DEFAULT_SCORING_WEIGHTS: dict[str, Any] = {
    "weight_breach": "0.40",
    "weight_amount": "0.40",
    "weight_rule": "0.20",
    "amount_normalisation_cap": "1000000",
    "max_rule_priority_weight": 10,
    "health_formula_version": "v1",
}

DEFAULT_SCORING_SETTINGS = ScoringSettings(
    weight_breach=Decimal("0.40"),
    weight_amount=Decimal("0.40"),
    weight_rule=Decimal("0.20"),
    amount_normalisation_cap=Decimal("1000000"),
    max_rule_priority_weight=10,
    health_formula_version="v1",
    bands=DEFAULT_SEVERITY_BANDS,
)


# ---------------------------------------------------------------------------
# Model portfolios (README section 16, "Model allocations")
# ---------------------------------------------------------------------------
#: risk_category -> asset_class -> {"min", "target", "max"} in percent.
MODEL_ALLOCATIONS: dict[str, dict[str, dict[str, float]]] = {
    RiskCategory.CONSERVATIVE.value: {
        AssetClass.EQUITY.value: {"min": 20, "target": 25, "max": 35},
        AssetClass.DEBT.value: {"min": 50, "target": 60, "max": 70},
        AssetClass.CASH.value: {"min": 5, "target": 10, "max": 15},
        AssetClass.ALTERNATE.value: {"min": 0, "target": 5, "max": 10},
    },
    RiskCategory.MODERATE.value: {
        AssetClass.EQUITY.value: {"min": 40, "target": 55, "max": 65},
        AssetClass.DEBT.value: {"min": 25, "target": 35, "max": 45},
        AssetClass.CASH.value: {"min": 3, "target": 7, "max": 12},
        AssetClass.ALTERNATE.value: {"min": 0, "target": 3, "max": 8},
    },
    RiskCategory.AGGRESSIVE.value: {
        AssetClass.EQUITY.value: {"min": 65, "target": 75, "max": 85},
        AssetClass.DEBT.value: {"min": 10, "target": 18, "max": 28},
        AssetClass.CASH.value: {"min": 2, "target": 5, "max": 8},
        AssetClass.ALTERNATE.value: {"min": 0, "target": 2, "max": 7},
    },
}

MODEL_PORTFOLIO_NAMES: dict[str, str] = {
    RiskCategory.CONSERVATIVE.value: "Conservative",
    RiskCategory.MODERATE.value: "Moderate",
    RiskCategory.AGGRESSIVE.value: "Aggressive",
}


def model_allocation_for(risk_category: str) -> dict[str, dict[str, float]]:
    """Model bands for a risk category, falling back to moderate."""
    key = str(risk_category)
    return MODEL_ALLOCATIONS.get(key, MODEL_ALLOCATIONS[RiskCategory.MODERATE.value])


def equity_band_for(risk_category: str) -> dict[str, float]:
    """``profile_equity_band`` for a risk category (README `equity_band` row)."""
    band = model_allocation_for(risk_category)[AssetClass.EQUITY.value]
    return {"min": band["min"], "max": band["max"]}


# ---------------------------------------------------------------------------
# Threshold tables (README section 16, main parameter grid)
# ---------------------------------------------------------------------------
DEFAULT_MIN_OPPORTUNITY_AMOUNT = "25000"

#: Scope ``global`` — the fallback every rule inherits from.
GLOBAL_PARAMS: dict[str, dict[str, Any]] = {
    RuleCode.SINGLE_STOCK_CONCENTRATION.value: {"max_single_instrument_pct": 15},
    RuleCode.SECTOR_CONCENTRATION.value: {"max_sector_pct": 30},
    RuleCode.ASSET_ALLOCATION_MISMATCH.value: {
        "drift_tolerance_pp": 7,
        "model_allocation": MODEL_ALLOCATIONS[RiskCategory.MODERATE.value],
    },
    # idle_cash_amount is global per README; idle_cash_pct varies by risk category.
    RuleCode.IDLE_CASH.value: {"idle_cash_amount": 200000, "idle_cash_pct": 8},
    RuleCode.RISK_PROFILE_MISMATCH.value: {
        "profile_equity_band": equity_band_for(RiskCategory.MODERATE.value),
    },
    # NOTE: README lists `min_holdings` per risk category but never gives a
    # `max_hhi` default. 0.15 -> ~6.7 effective holdings, the point at which a
    # nominally diversified book is really a handful of positions.
    RuleCode.LOW_DIVERSIFICATION.value: {"min_holdings": 10, "max_hhi": 0.15},
    RuleCode.AMC_CONCENTRATION.value: {"max_amc_pct": 35},
    # NOTE: README tags max_overlap_pct scope=global yet still prints 30/35/40
    # per risk category. Both are honoured: 30 is the global fallback and the
    # risk-category rows below carry the per-profile values.
    RuleCode.FUND_OVERLAP.value: {"max_overlap_pct": 30},
    RuleCode.UNDERPERFORMING_HOLDING.value: {
        "underperf_threshold_pct": -10,
        "min_holding_period_days": 365,
    },
    # NOTE: min_cluttered_count is not in README 16. Without it a single ₹500
    # odd-lot would raise a "consolidation opportunity"; 3 is the smallest count
    # that reads as clutter rather than noise.
    RuleCode.SMALL_HOLDING_CLUTTER.value: {
        "min_holding_weight_pct": 1.0,
        "min_cluttered_count": 3,
    },
}

#: Scope ``risk_category`` — only the keys README varies by profile.
RISK_CATEGORY_PARAMS: dict[str, dict[str, dict[str, Any]]] = {
    RiskCategory.CONSERVATIVE.value: {
        RuleCode.SINGLE_STOCK_CONCENTRATION.value: {"max_single_instrument_pct": 10},
        RuleCode.SECTOR_CONCENTRATION.value: {"max_sector_pct": 25},
        RuleCode.AMC_CONCENTRATION.value: {"max_amc_pct": 30},
        RuleCode.IDLE_CASH.value: {"idle_cash_pct": 10},
        RuleCode.LOW_DIVERSIFICATION.value: {"min_holdings": 8},
        RuleCode.ASSET_ALLOCATION_MISMATCH.value: {
            "drift_tolerance_pp": 5,
            "model_allocation": MODEL_ALLOCATIONS[RiskCategory.CONSERVATIVE.value],
        },
        RuleCode.RISK_PROFILE_MISMATCH.value: {
            "profile_equity_band": equity_band_for(RiskCategory.CONSERVATIVE.value),
        },
        RuleCode.FUND_OVERLAP.value: {"max_overlap_pct": 30},
    },
    RiskCategory.MODERATE.value: {
        RuleCode.SINGLE_STOCK_CONCENTRATION.value: {"max_single_instrument_pct": 15},
        RuleCode.SECTOR_CONCENTRATION.value: {"max_sector_pct": 30},
        RuleCode.AMC_CONCENTRATION.value: {"max_amc_pct": 35},
        RuleCode.IDLE_CASH.value: {"idle_cash_pct": 8},
        RuleCode.LOW_DIVERSIFICATION.value: {"min_holdings": 10},
        RuleCode.ASSET_ALLOCATION_MISMATCH.value: {
            "drift_tolerance_pp": 7,
            "model_allocation": MODEL_ALLOCATIONS[RiskCategory.MODERATE.value],
        },
        RuleCode.RISK_PROFILE_MISMATCH.value: {
            "profile_equity_band": equity_band_for(RiskCategory.MODERATE.value),
        },
        RuleCode.FUND_OVERLAP.value: {"max_overlap_pct": 35},
    },
    RiskCategory.AGGRESSIVE.value: {
        RuleCode.SINGLE_STOCK_CONCENTRATION.value: {"max_single_instrument_pct": 20},
        RuleCode.SECTOR_CONCENTRATION.value: {"max_sector_pct": 35},
        RuleCode.AMC_CONCENTRATION.value: {"max_amc_pct": 40},
        RuleCode.IDLE_CASH.value: {"idle_cash_pct": 5},
        RuleCode.LOW_DIVERSIFICATION.value: {"min_holdings": 12},
        RuleCode.ASSET_ALLOCATION_MISMATCH.value: {
            "drift_tolerance_pp": 10,
            "model_allocation": MODEL_ALLOCATIONS[RiskCategory.AGGRESSIVE.value],
        },
        RuleCode.RISK_PROFILE_MISMATCH.value: {
            "profile_equity_band": equity_band_for(RiskCategory.AGGRESSIVE.value),
        },
        RuleCode.FUND_OVERLAP.value: {"max_overlap_pct": 40},
    },
}

#: Business weight behind each rule; feeds ``rule_norm`` in the priority score.
DEFAULT_PRIORITY_WEIGHTS: dict[str, int] = {
    RuleCode.RISK_PROFILE_MISMATCH.value: 10,
    RuleCode.SINGLE_STOCK_CONCENTRATION.value: 9,
    RuleCode.ASSET_ALLOCATION_MISMATCH.value: 9,
    RuleCode.SECTOR_CONCENTRATION.value: 8,
    RuleCode.IDLE_CASH.value: 7,
    RuleCode.LOW_DIVERSIFICATION.value: 6,
    RuleCode.AMC_CONCENTRATION.value: 5,
    RuleCode.UNDERPERFORMING_HOLDING.value: 5,
    RuleCode.FUND_OVERLAP.value: 4,
    RuleCode.SMALL_HOLDING_CLUTTER.value: 3,
}


# ---------------------------------------------------------------------------
# Param schemas — drive the admin threshold form
# ---------------------------------------------------------------------------
def _pct(label: str, help_: str, *, lo: float = 0, hi: float = 100, step: float = 0.5) -> dict:
    return {"type": "percent", "label": label, "min": lo, "max": hi, "step": step, "help": help_}


def _money(label: str, help_: str, *, lo: float = 0, hi: float = 100000000, step: float = 5000) -> dict:
    return {"type": "currency", "label": label, "min": lo, "max": hi, "step": step, "help": help_}


def _int(label: str, help_: str, *, lo: float = 0, hi: float = 1000, step: float = 1) -> dict:
    return {"type": "integer", "label": label, "min": lo, "max": hi, "step": step, "help": help_}


def _num(label: str, help_: str, *, lo: float, hi: float, step: float) -> dict:
    return {"type": "number", "label": label, "min": lo, "max": hi, "step": step, "help": help_}


def _band(label: str, help_: str) -> dict:
    return {"type": "band", "label": label, "min": 0, "max": 100, "step": 1, "help": help_}


# ---------------------------------------------------------------------------
# Rule definitions — one entry per README 7.2 row
# ---------------------------------------------------------------------------
RULE_DEFINITIONS: dict[str, dict[str, Any]] = {
    RuleCode.SINGLE_STOCK_CONCENTRATION.value: {
        "code": RuleCode.SINGLE_STOCK_CONCENTRATION.value,
        "name": "Single-stock concentration",
        "insight_type": "risk",
        "dimension": "instrument",
        "description": "One holding dominates the portfolio.",
        "default_priority_weight": DEFAULT_PRIORITY_WEIGHTS[
            RuleCode.SINGLE_STOCK_CONCENTRATION.value
        ],
        "required_params": ["max_single_instrument_pct"],
        "default_params_json": GLOBAL_PARAMS[RuleCode.SINGLE_STOCK_CONCENTRATION.value],
        "param_schema_json": {
            "max_single_instrument_pct": _pct(
                "Max single instrument weight",
                "Flag any one instrument above this share of portfolio value.",
                hi=100,
            ),
        },
    },
    RuleCode.SECTOR_CONCENTRATION.value: {
        "code": RuleCode.SECTOR_CONCENTRATION.value,
        "name": "Sector concentration",
        "insight_type": "risk",
        "dimension": "sector",
        "description": "Sector exposure exceeds the diversification limit.",
        "default_priority_weight": DEFAULT_PRIORITY_WEIGHTS[RuleCode.SECTOR_CONCENTRATION.value],
        "required_params": ["max_sector_pct"],
        "default_params_json": GLOBAL_PARAMS[RuleCode.SECTOR_CONCENTRATION.value],
        "param_schema_json": {
            "max_sector_pct": _pct(
                "Max sector weight",
                "Flag any sector above this share of portfolio value (look-through applied).",
            ),
        },
    },
    RuleCode.ASSET_ALLOCATION_MISMATCH.value: {
        "code": RuleCode.ASSET_ALLOCATION_MISMATCH.value,
        "name": "Asset allocation mismatch",
        "insight_type": "risk",
        "dimension": "asset_class",
        "description": "Allocation drifted outside the model band.",
        "default_priority_weight": DEFAULT_PRIORITY_WEIGHTS[
            RuleCode.ASSET_ALLOCATION_MISMATCH.value
        ],
        "required_params": ["drift_tolerance_pp"],
        "default_params_json": GLOBAL_PARAMS[RuleCode.ASSET_ALLOCATION_MISMATCH.value],
        "param_schema_json": {
            "drift_tolerance_pp": _num(
                "Drift tolerance",
                "Percentage points of slack either side of the model band before flagging.",
                lo=0,
                hi=25,
                step=0.5,
            ),
            "model_allocation": _band(
                "Model allocation bands",
                "Per asset class min / target / max. Overridden by the investor's model portfolio.",
            ),
        },
    },
    RuleCode.IDLE_CASH.value: {
        "code": RuleCode.IDLE_CASH.value,
        "name": "Idle cash",
        "insight_type": "opportunity",
        "dimension": "cash",
        "description": "Un-deployed cash earning a sub-optimal return.",
        "default_priority_weight": DEFAULT_PRIORITY_WEIGHTS[RuleCode.IDLE_CASH.value],
        "required_params": ["idle_cash_amount", "idle_cash_pct"],
        "default_params_json": GLOBAL_PARAMS[RuleCode.IDLE_CASH.value],
        "param_schema_json": {
            "idle_cash_amount": _money(
                "Idle cash amount",
                "Absolute rupee level above which cash and liquid funds count as idle.",
                hi=50000000,
                step=25000,
            ),
            "idle_cash_pct": _pct(
                "Idle cash share",
                "Portfolio share above which cash and liquid funds count as idle.",
                hi=50,
            ),
        },
    },
    RuleCode.RISK_PROFILE_MISMATCH.value: {
        "code": RuleCode.RISK_PROFILE_MISMATCH.value,
        "name": "Risk profile mismatch",
        "insight_type": "risk",
        "dimension": "asset_class",
        "description": "Portfolio aggressiveness does not match the stated risk category.",
        "default_priority_weight": DEFAULT_PRIORITY_WEIGHTS[RuleCode.RISK_PROFILE_MISMATCH.value],
        "required_params": ["profile_equity_band"],
        "default_params_json": GLOBAL_PARAMS[RuleCode.RISK_PROFILE_MISMATCH.value],
        "param_schema_json": {
            "profile_equity_band": _band(
                "Equity band for the risk profile",
                "Min / max equity share tolerated for this risk category.",
            ),
        },
    },
    RuleCode.LOW_DIVERSIFICATION.value: {
        "code": RuleCode.LOW_DIVERSIFICATION.value,
        "name": "Low diversification",
        "insight_type": "risk",
        "dimension": "portfolio",
        "description": "Too few effective positions.",
        "default_priority_weight": DEFAULT_PRIORITY_WEIGHTS[RuleCode.LOW_DIVERSIFICATION.value],
        "required_params": ["min_holdings"],
        "default_params_json": GLOBAL_PARAMS[RuleCode.LOW_DIVERSIFICATION.value],
        "param_schema_json": {
            "min_holdings": _int(
                "Minimum holdings",
                "Flag portfolios with fewer distinct non-cash positions than this.",
                hi=100,
            ),
            "max_hhi": _num(
                "Max HHI",
                "Herfindahl index ceiling; 1 / HHI is the effective number of holdings.",
                lo=0.01,
                hi=1,
                step=0.01,
            ),
        },
    },
    RuleCode.AMC_CONCENTRATION.value: {
        "code": RuleCode.AMC_CONCENTRATION.value,
        "name": "AMC concentration",
        "insight_type": "risk",
        "dimension": "portfolio",
        "description": "A single fund house dominates the portfolio.",
        "default_priority_weight": DEFAULT_PRIORITY_WEIGHTS[RuleCode.AMC_CONCENTRATION.value],
        "required_params": ["max_amc_pct"],
        "default_params_json": GLOBAL_PARAMS[RuleCode.AMC_CONCENTRATION.value],
        "param_schema_json": {
            "max_amc_pct": _pct(
                "Max fund-house weight",
                "Flag any AMC or issuer above this share of portfolio value.",
            ),
        },
    },
    RuleCode.FUND_OVERLAP.value: {
        "code": RuleCode.FUND_OVERLAP.value,
        "name": "Fund overlap",
        "insight_type": "risk",
        "dimension": "fund_pair",
        "description": "Two funds hold the same underlying stocks.",
        "default_priority_weight": DEFAULT_PRIORITY_WEIGHTS[RuleCode.FUND_OVERLAP.value],
        "required_params": ["max_overlap_pct"],
        "default_params_json": GLOBAL_PARAMS[RuleCode.FUND_OVERLAP.value],
        "param_schema_json": {
            "max_overlap_pct": _pct(
                "Max pairwise overlap",
                "Weight-intersection ceiling between any two funds held together.",
            ),
        },
    },
    RuleCode.UNDERPERFORMING_HOLDING.value: {
        "code": RuleCode.UNDERPERFORMING_HOLDING.value,
        "name": "Underperforming holding",
        "insight_type": "opportunity",
        "dimension": "instrument",
        "description": "Review candidate: long-held position with a weak absolute return.",
        "default_priority_weight": DEFAULT_PRIORITY_WEIGHTS[
            RuleCode.UNDERPERFORMING_HOLDING.value
        ],
        "required_params": ["underperf_threshold_pct", "min_holding_period_days"],
        "default_params_json": GLOBAL_PARAMS[RuleCode.UNDERPERFORMING_HOLDING.value],
        "param_schema_json": {
            "underperf_threshold_pct": _num(
                "Underperformance threshold",
                "Absolute return below this percentage flags the holding for review.",
                lo=-100,
                hi=100,
                step=0.5,
            ),
            "min_holding_period_days": _int(
                "Minimum holding period",
                "Days a position must be held before its return is judged.",
                hi=3650,
                step=30,
            ),
        },
    },
    RuleCode.SMALL_HOLDING_CLUTTER.value: {
        "code": RuleCode.SMALL_HOLDING_CLUTTER.value,
        "name": "Small holding clutter",
        "insight_type": "opportunity",
        "dimension": "portfolio",
        "description": "Consolidation opportunity across sub-scale positions.",
        "default_priority_weight": DEFAULT_PRIORITY_WEIGHTS[RuleCode.SMALL_HOLDING_CLUTTER.value],
        "required_params": ["min_holding_weight_pct"],
        "default_params_json": GLOBAL_PARAMS[RuleCode.SMALL_HOLDING_CLUTTER.value],
        "param_schema_json": {
            "min_holding_weight_pct": _pct(
                "Minimum meaningful weight",
                "Positions below this share of the portfolio count as clutter.",
                hi=20,
                step=0.1,
            ),
            "min_cluttered_count": _int(
                "Minimum cluttered positions",
                "How many sub-scale positions must exist before raising the insight.",
                hi=50,
            ),
        },
    },
}

#: rule_code -> the param keys that rule understands.
RULE_PARAM_KEYS: dict[str, tuple[str, ...]] = {
    code: tuple(definition["param_schema_json"].keys())
    for code, definition in RULE_DEFINITIONS.items()
}


# ---------------------------------------------------------------------------
# Row builders — the ``rule_rows`` shape consumed by ``resolve_config``
# ---------------------------------------------------------------------------
def default_rule_rows(
    *,
    include_risk_categories: bool = True,
    min_opportunity_amount: str = DEFAULT_MIN_OPPORTUNITY_AMOUNT,
) -> list[dict[str, Any]]:
    """Build the ``global`` (+ ``risk_category``) config rows README 16 describes.

    The shape matches :func:`app.engine.config_resolver.resolve_config` exactly,
    so a seeder can persist these verbatim and the engine can consume them
    without a database.
    """
    rows: list[dict[str, Any]] = []
    for code, definition in RULE_DEFINITIONS.items():
        rows.append(
            {
                "rule_code": code,
                "rule_definition_id": f"def-{code.lower()}",
                "rule_config_id": f"cfg-global-{code.lower()}",
                "scope_type": ScopeType.GLOBAL.value,
                "scope_ref_key": None,
                "scope_ref_id": None,
                "params": dict(definition["default_params_json"]),
                "priority_weight": definition["default_priority_weight"],
                "min_opportunity_amount": min_opportunity_amount,
                "is_enabled": True,
                "version": 1,
            }
        )
    if not include_risk_categories:
        return rows

    for risk_category, per_rule in RISK_CATEGORY_PARAMS.items():
        for code, params in per_rule.items():
            rows.append(
                {
                    "rule_code": code,
                    "rule_definition_id": f"def-{code.lower()}",
                    "rule_config_id": f"cfg-{risk_category}-{code.lower()}",
                    "scope_type": ScopeType.RISK_CATEGORY.value,
                    "scope_ref_key": risk_category,
                    "scope_ref_id": None,
                    "params": dict(params),
                    "priority_weight": None,
                    "min_opportunity_amount": None,
                    "is_enabled": None,
                    "version": 1,
                }
            )
    return rows
