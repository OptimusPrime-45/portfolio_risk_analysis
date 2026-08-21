"""
Rule Plugins Package.
Automatically imports available rule implementations so they register into the RuleRegistry.
"""
from app.engine.rules.base import BaseRule
from app.engine.rules.registry import (
    register_rule,
    get_rule_class,
    get_all_rules,
)

# Import implemented rules to trigger @register_rule decorator
try:
    import app.engine.rules.sector_concentration
    import app.engine.rules.idle_cash
    import app.engine.rules.single_stock_concentration
    import app.engine.rules.asset_allocation_mismatch
    import app.engine.rules.fund_overlap
except ImportError:
    pass

__all__ = [
    "BaseRule",
    "register_rule",
    "get_rule_class",
    "get_all_rules",
]
