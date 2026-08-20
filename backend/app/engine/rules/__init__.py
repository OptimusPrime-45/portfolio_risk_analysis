"""Rule package: importing it registers every rule.

``pkgutil`` walks this directory and imports each module, so ``@register`` runs
for all of them and ``all_rules()`` is complete without a hand-maintained list.
"""
from __future__ import annotations

import importlib
import pkgutil

from app.engine.rules.base import BaseRule
from app.engine.rules.registry import (
    all_rules,
    clear_registry,
    get_rule,
    iter_enabled,
    register,
    rule_codes,
)

__all__ = [
    "BaseRule",
    "register",
    "get_rule",
    "all_rules",
    "rule_codes",
    "iter_enabled",
    "clear_registry",
    "load_rules",
]

_INFRA = {"base", "registry"}


def load_rules() -> None:
    """Import every rule module in this package (idempotent)."""
    for module in pkgutil.iter_modules(__path__):
        if module.name.startswith("_") or module.name in _INFRA:
            continue
        importlib.import_module(f"{__name__}.{module.name}")


load_rules()
