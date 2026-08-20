"""What-if simulator: mutate a copy of the context and re-run in memory."""
from __future__ import annotations

from app.engine.simulator.whatif import apply_changes, simulate

__all__ = ["apply_changes", "simulate"]
