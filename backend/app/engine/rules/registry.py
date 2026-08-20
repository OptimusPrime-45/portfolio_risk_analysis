from typing import Dict, Type

from app.engine.rules.base import BaseRule


# In-memory dictionary holding all registered rule classes mapped by their code
_RULE_REGISTRY: Dict[str, Type[BaseRule]] = {}


def register_rule(cls: Type[BaseRule]) -> Type[BaseRule]:
    """
    Decorator to register a rule class into the global rule catalogue.
    
    Usage:
        @register_rule
        class SectorConcentrationRule(BaseRule):
            ...
    """
    if not issubclass(cls, BaseRule):
        raise TypeError(f"Cannot register {cls.__name__}: Must inherit from BaseRule")
    
    if not hasattr(cls, 'code') or not cls.code:
        raise ValueError(f"Cannot register {cls.__name__}: Missing 'code' attribute")
        
    if cls.code in _RULE_REGISTRY:
        raise ValueError(f"Rule code collision: '{cls.code}' is already registered.")

    _RULE_REGISTRY[cls.code] = cls
    return cls


def get_rule_class(rule_code: str) -> Type[BaseRule]:
    """
    Retrieves the rule class for a given code.
    Raises KeyError if the rule is not found in the codebase.
    """
    rule_cls = _RULE_REGISTRY.get(rule_code)
    if not rule_cls:
        raise KeyError(f"Rule plugin '{rule_code}' not found in registry. Has it been imported?")
    return rule_cls


def get_all_rules() -> Dict[str, Type[BaseRule]]:
    """Returns a copy of the entire registry."""
    return _RULE_REGISTRY.copy()