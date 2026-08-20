"""Every ORM model, imported once so ``Base.metadata`` is always complete.

Import order matters only for readability - relationships resolve lazily by
class name - but keeping identity first mirrors the dependency direction.
"""
from __future__ import annotations

from app.db.base import Base, BaseModel
from app.models.analysis import AnalysisRun, PortfolioMetric
from app.models.audit import AuditLog
from app.models.batch import BatchRun, IngestionJob
from app.models.bonus import OverlapResult, Report, Simulation
from app.models.config import (
    ModelAllocation,
    ModelPortfolio,
    RuleConfig,
    RuleDefinition,
    ScoringSettings,
    SeverityBand,
)
from app.models.insight import Insight, InsightAction, InsightHolding
from app.models.instrument import FundHolding, Instrument
from app.models.investor import Investor
from app.models.portfolio import Holding, Portfolio, PortfolioSnapshot, Transaction
from app.models.user import AdvisorProfile, User

__all__ = [
    "Base",
    "BaseModel",
    # identity & governance
    "User",
    "AdvisorProfile",
    "AuditLog",
    # client & portfolio
    "Investor",
    "Portfolio",
    "PortfolioSnapshot",
    "Holding",
    "Transaction",
    "Instrument",
    "FundHolding",
    "IngestionJob",
    # configuration
    "ModelPortfolio",
    "ModelAllocation",
    "RuleDefinition",
    "RuleConfig",
    "SeverityBand",
    "ScoringSettings",
    # analysis & output
    "AnalysisRun",
    "PortfolioMetric",
    "Insight",
    "InsightHolding",
    "InsightAction",
    "BatchRun",
    # bonus features
    "OverlapResult",
    "Simulation",
    "Report",
]
