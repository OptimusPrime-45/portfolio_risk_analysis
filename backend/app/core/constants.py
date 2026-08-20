"""Canonical enums and constants shared by every layer.

Engine, models, schemas and seeds all import from here so a value is spelled
exactly one way across the system.
"""
from __future__ import annotations

from enum import Enum


class StrEnum(str, Enum):
    """str-backed enum: json-serialisable, comparable to plain strings."""

    def __str__(self) -> str:  # pragma: no cover - trivial
        return self.value


# --------------------------------------------------------------------------
# Identity & governance
# --------------------------------------------------------------------------
class Role(StrEnum):
    ADVISOR = "advisor"
    ADMIN = "admin"


class Segment(StrEnum):
    MASS = "mass"
    AFFLUENT = "affluent"
    HNI = "HNI"


class RiskCategory(StrEnum):
    CONSERVATIVE = "conservative"
    MODERATE = "moderate"
    AGGRESSIVE = "aggressive"


class AgeBand(StrEnum):
    UNDER_30 = "<30"
    B30_45 = "30-45"
    B45_60 = "45-60"
    OVER_60 = "60+"


class InvestmentObjective(StrEnum):
    GROWTH = "growth"
    INCOME = "income"
    PRESERVATION = "preservation"
    TAX_SAVING = "tax_saving"


class KycStatus(StrEnum):
    PENDING = "pending"
    VERIFIED = "verified"
    REJECTED = "rejected"


# --------------------------------------------------------------------------
# Instruments & portfolio
# --------------------------------------------------------------------------
class AssetClass(StrEnum):
    EQUITY = "equity"
    DEBT = "debt"
    HYBRID = "hybrid"
    CASH = "cash"
    COMMODITY = "commodity"
    ALTERNATE = "alternate"
    UNCLASSIFIED = "unclassified"


class InstrumentType(StrEnum):
    EQUITY = "equity"
    MUTUAL_FUND = "mutual_fund"
    ETF = "etf"
    BOND = "bond"
    FD = "fd"
    CASH = "cash"


class PortfolioSource(StrEnum):
    CAS_UPLOAD = "cas_upload"
    MANUAL = "manual"
    API = "api"
    SEED = "seed"


class TxnType(StrEnum):
    BUY = "buy"
    SELL = "sell"
    SIP = "sip"
    DIVIDEND = "dividend"
    SWITCH_IN = "switch_in"
    SWITCH_OUT = "switch_out"
    REDEMPTION = "redemption"


class FileType(StrEnum):
    CSV = "csv"
    JSON = "json"
    XLSX = "xlsx"


class IngestionStatus(StrEnum):
    PENDING = "pending"
    VALIDATING = "validating"
    SUCCESS = "success"
    PARTIAL = "partial"
    FAILED = "failed"


# --------------------------------------------------------------------------
# Rules & configuration
# --------------------------------------------------------------------------
class RuleCode(StrEnum):
    SINGLE_STOCK_CONCENTRATION = "SINGLE_STOCK_CONCENTRATION"
    SECTOR_CONCENTRATION = "SECTOR_CONCENTRATION"
    ASSET_ALLOCATION_MISMATCH = "ASSET_ALLOCATION_MISMATCH"
    IDLE_CASH = "IDLE_CASH"
    RISK_PROFILE_MISMATCH = "RISK_PROFILE_MISMATCH"
    LOW_DIVERSIFICATION = "LOW_DIVERSIFICATION"
    AMC_CONCENTRATION = "AMC_CONCENTRATION"
    FUND_OVERLAP = "FUND_OVERLAP"
    UNDERPERFORMING_HOLDING = "UNDERPERFORMING_HOLDING"
    SMALL_HOLDING_CLUTTER = "SMALL_HOLDING_CLUTTER"


#: The five rules that make up the MVP critical path (README section 7.2).
MVP_RULE_CODES = (
    RuleCode.SINGLE_STOCK_CONCENTRATION,
    RuleCode.SECTOR_CONCENTRATION,
    RuleCode.ASSET_ALLOCATION_MISMATCH,
    RuleCode.IDLE_CASH,
    RuleCode.RISK_PROFILE_MISMATCH,
)


class InsightType(StrEnum):
    RISK = "risk"
    OPPORTUNITY = "opportunity"


class Dimension(StrEnum):
    INSTRUMENT = "instrument"
    SECTOR = "sector"
    ASSET_CLASS = "asset_class"
    CASH = "cash"
    PORTFOLIO = "portfolio"
    FUND_PAIR = "fund_pair"


class ScopeType(StrEnum):
    """Config scope, ordered least → most specific (README section 7.3)."""

    GLOBAL = "global"
    RISK_CATEGORY = "risk_category"
    SEGMENT = "segment"
    ADVISOR = "advisor"
    INVESTOR = "investor"


#: Precedence order used by the config resolver: later entries win.
SCOPE_PRECEDENCE = (
    ScopeType.GLOBAL,
    ScopeType.RISK_CATEGORY,
    ScopeType.SEGMENT,
    ScopeType.ADVISOR,
    ScopeType.INVESTOR,
)


class Operator(StrEnum):
    GT = ">"
    LT = "<"
    OUTSIDE_BAND = "outside_band"


class ObservedUnit(StrEnum):
    PCT = "pct"
    AMOUNT = "amount"
    COUNT = "count"
    RATIO = "ratio"


class MetricDimension(StrEnum):
    ASSET_CLASS = "asset_class"
    SECTOR = "sector"
    INSTRUMENT = "instrument"
    SUB_CATEGORY = "sub_category"
    AMC = "amc"


# --------------------------------------------------------------------------
# Analysis & output
# --------------------------------------------------------------------------
class Severity(StrEnum):
    LOW = "low"
    MEDIUM = "medium"
    HIGH = "high"
    CRITICAL = "critical"


#: Higher rank sorts first in the action queue.
SEVERITY_RANK = {
    Severity.LOW: 1,
    Severity.MEDIUM: 2,
    Severity.HIGH: 3,
    Severity.CRITICAL: 4,
}


class RunStatus(StrEnum):
    QUEUED = "queued"
    RUNNING = "running"
    SUCCESS = "success"
    FAILED = "failed"


class BatchStatus(StrEnum):
    QUEUED = "queued"
    RUNNING = "running"
    SUCCESS = "success"
    PARTIAL = "partial"
    FAILED = "failed"


class TriggerType(StrEnum):
    MANUAL = "manual"
    INGESTION = "ingestion"
    CONFIG_CHANGE = "config_change"
    BATCH = "batch"
    SIMULATION = "simulation"


class InsightStatus(StrEnum):
    OPEN = "open"
    ACKNOWLEDGED = "acknowledged"
    SNOOZED = "snoozed"
    DISMISSED = "dismissed"
    RESOLVED = "resolved"
    SUPERSEDED = "superseded"


#: Statuses whose advisor decision survives a re-run (README section 5 rule 4).
CARRY_FORWARD_STATUSES = (
    InsightStatus.ACKNOWLEDGED,
    InsightStatus.SNOOZED,
    InsightStatus.DISMISSED,
)


class ActionType(StrEnum):
    ACKNOWLEDGE = "acknowledge"
    SNOOZE = "snooze"
    DISMISS = "dismiss"
    MARK_DISCUSSED = "mark_discussed"
    REOPEN = "reopen"


class BatchScope(StrEnum):
    MY_BOOK = "my_book"
    FIRM = "firm"
    SEGMENT = "segment"


class ReportType(StrEnum):
    CLIENT_SUMMARY = "client_summary"
    ADVISOR_ACTION_PACK = "advisor_action_pack"
    BATCH_ROLLUP = "batch_rollup"


class ReportStatus(StrEnum):
    GENERATING = "generating"
    READY = "ready"
    FAILED = "failed"


class AuditAction(StrEnum):
    RULE_CONFIG_UPDATED = "RULE_CONFIG_UPDATED"
    RULE_DEFINITION_CREATED = "RULE_DEFINITION_CREATED"
    RULE_DEFINITION_UPDATED = "RULE_DEFINITION_UPDATED"
    MODEL_PORTFOLIO_UPDATED = "MODEL_PORTFOLIO_UPDATED"
    SCORING_SETTINGS_UPDATED = "SCORING_SETTINGS_UPDATED"
    SEVERITY_BANDS_UPDATED = "SEVERITY_BANDS_UPDATED"
    USER_CREATED = "USER_CREATED"
    USER_UPDATED = "USER_UPDATED"
    INVESTOR_ASSIGNED = "INVESTOR_ASSIGNED"
    INSIGHT_ACKNOWLEDGED = "INSIGHT_ACKNOWLEDGED"
    INSIGHT_DISMISSED = "INSIGHT_DISMISSED"
    INSIGHT_SNOOZED = "INSIGHT_SNOOZED"
    INSIGHT_REOPENED = "INSIGHT_REOPENED"
    INSIGHT_MARKED_DISCUSSED = "INSIGHT_MARKED_DISCUSSED"
    ANALYSIS_TRIGGERED = "ANALYSIS_TRIGGERED"
    INGESTION_COMPLETED = "INGESTION_COMPLETED"


#: Product framing guardrail (README section 17) — rendered on every card.
DISCLAIMER = (
    "Rule-based analysis for advisor discussion. Not investment advice; "
    "no forecast of returns is implied."
)

#: Prices older than this many days raise a staleness warning on the summary.
STALE_PRICE_DAYS = 7
