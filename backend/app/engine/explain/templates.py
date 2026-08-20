"""Default explanation and action templates, one pair per rule (README 6.1 step 7).

Templates are plain ``str.format`` strings. The renderer hydrates them with
already-formatted values (rupees in Indian numbering, percentages, pp deltas) so
the screen, the PDF and the API all read the identical sentence.

Product framing guardrail (README section 17): every action is a *conversation
prompt* -- "Discuss...", "Review...", "Consider discussing..." -- never a
directive such as "Sell" or "Buy". :func:`assert_conversational` enforces it and
is exercised by the unit tests.
"""
from __future__ import annotations

from app.core.constants import RuleCode

__all__ = [
    "EXPLANATION_TEMPLATES",
    "ACTION_TEMPLATES",
    "WHY_TEMPLATES",
    "TITLE_TEMPLATES",
    "DIRECTIVE_OPENERS",
    "CONVERSATIONAL_OPENERS",
    "assert_conversational",
    "template_pair",
]


EXPLANATION_TEMPLATES: dict[str, str] = {
    RuleCode.SECTOR_CONCENTRATION.value: (
        "{dimension_value} makes up {observed_pct} of the portfolio ({observed_amount}) "
        "against the configured {threshold_pct} sector concentration limit for a "
        "{risk_category} risk profile. Excess exposure: {breach_pp} ≈ {affected_amount}."
    ),
    RuleCode.SINGLE_STOCK_CONCENTRATION.value: (
        "{dimension_value} is {observed_pct} of the portfolio ({observed_amount}), above the "
        "{threshold_pct} single-holding limit for a {risk_category} risk profile. "
        "Excess exposure: {breach_pp} ≈ {affected_amount}."
    ),
    RuleCode.ASSET_ALLOCATION_MISMATCH.value: (
        "{asset_class_label} is {observed_pct} of the portfolio ({observed_amount}) against the "
        "{model_name} model band of {band_min}–{band_max} (drift tolerance {drift_pp}). "
        "Rebalancing amount to the nearest band edge: {affected_amount}."
    ),
    RuleCode.IDLE_CASH.value: (
        "Cash and liquid holdings total {observed_amount} ({observed_pct} of the portfolio) "
        "against an idle-cash threshold of {threshold_amount}. "
        "Deployable surplus: {affected_amount}."
    ),
    RuleCode.RISK_PROFILE_MISMATCH.value: (
        "Equity is {observed_pct} of the portfolio ({observed_amount}) against the "
        "{band_min}–{band_max} equity band for a {risk_category} risk profile. "
        "The portfolio sits {direction} the band by {breach_pp} ≈ {affected_amount}."
    ),
    RuleCode.LOW_DIVERSIFICATION.value: (
        "The portfolio behaves like {effective_holdings} effective holdings across "
        "{holdings_count} positions, against a configured minimum of {threshold_count} "
        "(concentration index {hhi}). Value exposed to that concentration: {affected_amount}."
    ),
    RuleCode.AMC_CONCENTRATION.value: (
        "{dimension_value} manages {observed_pct} of the portfolio ({observed_amount}) against "
        "the configured {threshold_pct} fund-house limit for a {risk_category} risk profile. "
        "Excess exposure: {breach_pp} ≈ {affected_amount}."
    ),
    RuleCode.FUND_OVERLAP.value: (
        "{fund_a} and {fund_b} overlap on {observed_pct} of their underlying holdings, above "
        "the configured {threshold_pct} limit. Duplicated exposure: {affected_amount}."
    ),
    RuleCode.UNDERPERFORMING_HOLDING.value: (
        "{dimension_value} has returned {observed_pct} over {holding_period_days} days held, "
        "below the {threshold_pct} review threshold. Position value: {observed_amount}."
    ),
    RuleCode.SMALL_HOLDING_CLUTTER.value: (
        "{small_holdings_count} positions each sit below {min_weight_pct} of the portfolio and "
        "together are worth {affected_amount}, adding admin without moving the outcome."
    ),
}


ACTION_TEMPLATES: dict[str, str] = {
    RuleCode.SECTOR_CONCENTRATION.value: (
        "Discuss trimming ~{affected_compact} of {sector_label}-sector exposure and "
        "redeploying into under-weight sectors."
    ),
    RuleCode.SINGLE_STOCK_CONCENTRATION.value: (
        "Review the {dimension_value} position with the client and discuss staging "
        "~{affected_compact} into more diversified holdings."
    ),
    RuleCode.ASSET_ALLOCATION_MISMATCH.value: (
        "Discuss rebalancing ~{affected_compact} to bring {asset_class_label} back inside the "
        "{model_name} model band."
    ),
    RuleCode.IDLE_CASH.value: (
        "Discuss staged deployment of {affected_compact} in line with the client's plan."
    ),
    RuleCode.RISK_PROFILE_MISMATCH.value: (
        "Review whether the {risk_category} risk profile still reflects the client's goals, or "
        "discuss realigning ~{affected_compact} of equity exposure."
    ),
    RuleCode.LOW_DIVERSIFICATION.value: (
        "Discuss broadening the portfolio beyond {holdings_count} positions before adding "
        "further to the existing ones."
    ),
    RuleCode.AMC_CONCENTRATION.value: (
        "Discuss spreading ~{affected_compact} across other fund houses to reduce "
        "single-AMC dependence."
    ),
    RuleCode.FUND_OVERLAP.value: (
        "Review whether {fund_a} and {fund_b} both still earn their place, and discuss "
        "consolidating ~{affected_compact} of duplicated exposure."
    ),
    RuleCode.UNDERPERFORMING_HOLDING.value: (
        "Review {dimension_value} with the client and discuss whether it still fits the plan."
    ),
    RuleCode.SMALL_HOLDING_CLUTTER.value: (
        "Consider discussing consolidation of {small_holdings_count} sub-scale positions "
        "worth ~{affected_compact}."
    ),
}


#: The one-line ``why`` stored in the evidence payload (README 7.4).
WHY_TEMPLATES: dict[str, str] = {
    RuleCode.SECTOR_CONCENTRATION.value: (
        "Sector weight exceeds the configured limit for this risk profile."
    ),
    RuleCode.SINGLE_STOCK_CONCENTRATION.value: (
        "A single instrument exceeds the configured weight limit for this risk profile."
    ),
    RuleCode.ASSET_ALLOCATION_MISMATCH.value: (
        "Asset-class weight sits outside the assigned model band plus drift tolerance."
    ),
    RuleCode.IDLE_CASH.value: (
        "Cash and liquid holdings exceed the configured idle-cash threshold."
    ),
    RuleCode.RISK_PROFILE_MISMATCH.value: (
        "Portfolio equity share sits outside the band for the stated risk category."
    ),
    RuleCode.LOW_DIVERSIFICATION.value: (
        "Effective position count is below the configured diversification minimum."
    ),
    RuleCode.AMC_CONCENTRATION.value: (
        "A single fund house exceeds the configured share of portfolio value."
    ),
    RuleCode.FUND_OVERLAP.value: (
        "Two funds hold the same underlying names above the configured overlap limit."
    ),
    RuleCode.UNDERPERFORMING_HOLDING.value: (
        "Absolute return is below the review threshold after the minimum holding period."
    ),
    RuleCode.SMALL_HOLDING_CLUTTER.value: (
        "Several positions are too small to influence the outcome."
    ),
}


TITLE_TEMPLATES: dict[str, str] = {
    RuleCode.SECTOR_CONCENTRATION.value: "{dimension_value} concentration",
    RuleCode.SINGLE_STOCK_CONCENTRATION.value: "{dimension_value} dominates the portfolio",
    RuleCode.ASSET_ALLOCATION_MISMATCH.value: "{asset_class_label} outside the model band",
    RuleCode.IDLE_CASH.value: "Idle cash of {observed_amount}",
    RuleCode.RISK_PROFILE_MISMATCH.value: "Equity {observed_pct} vs {risk_category} profile",
    RuleCode.LOW_DIVERSIFICATION.value: "Only {holdings_count} positions held",
    RuleCode.AMC_CONCENTRATION.value: "{dimension_value} fund-house concentration",
    RuleCode.FUND_OVERLAP.value: "{fund_a} and {fund_b} overlap {observed_pct}",
    RuleCode.UNDERPERFORMING_HOLDING.value: "{dimension_value} down {observed_pct}",
    RuleCode.SMALL_HOLDING_CLUTTER.value: "{small_holdings_count} sub-scale positions",
}


#: Words that would turn an advisor prompt into investment advice.
DIRECTIVE_OPENERS: frozenset[str] = frozenset(
    {"sell", "buy", "switch", "redeem", "exit", "liquidate", "purchase", "invest", "dump"}
)

CONVERSATIONAL_OPENERS: tuple[str, ...] = ("discuss", "review", "consider")


def assert_conversational(action_text: str) -> None:
    """Raise if an action reads as a directive rather than a conversation prompt."""
    stripped = action_text.strip()
    first_word = stripped.split(" ", 1)[0].strip(",.:;").lower() if stripped else ""
    if first_word in DIRECTIVE_OPENERS:
        raise ValueError(
            f"suggested action must be a conversation prompt, not a directive: {action_text!r}"
        )
    if first_word not in CONVERSATIONAL_OPENERS:
        raise ValueError(
            "suggested action must open with Discuss / Review / Consider, got "
            f"{first_word!r} in {action_text!r}"
        )


def template_pair(rule_code: str) -> tuple[str, str]:
    """(explanation_template, action_template) for a rule code."""
    return (
        EXPLANATION_TEMPLATES.get(rule_code, "{dimension_value}: {observed_value}."),
        ACTION_TEMPLATES.get(rule_code, "Review this finding with the client."),
    )
