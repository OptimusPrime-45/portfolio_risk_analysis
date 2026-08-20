"""Metric build: dimension slices and concentration indices."""
from __future__ import annotations

from app.engine.metrics.aggregator import attach_metrics, build_metrics, flatten
from app.engine.metrics.indices import effective_holdings, hhi

__all__ = ["build_metrics", "attach_metrics", "flatten", "hhi", "effective_holdings"]
