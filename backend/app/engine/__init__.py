"""Pure intelligence engine: dataclasses in, dataclasses out.

No SQLAlchemy, no FastAPI, no I/O, no clock inside rule logic. Everything the
engine needs arrives on ``PortfolioContext`` / ``InvestorContext`` /
``EngineConfig`` and everything it produces lands on ``EngineResult``.
"""
from __future__ import annotations

from app.engine.config_resolver import resolve_config
from app.engine.pipeline import run_pipeline
from app.engine.simulator.whatif import apply_changes, simulate

__all__ = ["resolve_config", "run_pipeline", "simulate", "apply_changes"]
