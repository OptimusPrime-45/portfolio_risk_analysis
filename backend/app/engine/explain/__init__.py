"""Explainability: templates plus the renderer that hydrates them."""
from __future__ import annotations

from app.engine.explain.renderer import build_evidence, render

__all__ = ["render", "build_evidence"]
