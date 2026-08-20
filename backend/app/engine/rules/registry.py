"""Rule registry: ``@register``, ``get_rule``, ``all_rules``, ``iter_enabled``.

Importing :mod:`app.engine.rules` auto-imports every module in the package, so
a new rule file registers itself simply by existing.
"""
from __future__ import annotations

from typing import Iterator, TypeVar

from app.engine.contracts import EngineConfig, ResolvedConfig
from app.engine.rules.base import BaseRule

__all__ = ["register", "get_rule", "all_rules", "rule_codes", "iter_enabled", "clear_registry"]

_REGISTRY: dict[str, BaseRule] = {}

T = TypeVar("T", bound=type[BaseRule])


def register(cls: T) -> T:
    """Class decorator: instantiate once and index by ``code``."""
    if not getattr(cls, "code", ""):
        raise ValueError(f"{cls.__name__} must define a non-empty `code`")
    instance = cls()  # type: ignore[call-arg]
    existing = _REGISTRY.get(instance.code)
    if existing is not None and type(existing) is not cls:
        raise ValueError(
            f"duplicate rule code {instance.code!r}: "
            f"{type(existing).__name__} vs {cls.__name__}"
        )
    _REGISTRY[instance.code] = instance
    return cls


def get_rule(code: str) -> BaseRule:
    try:
        return _REGISTRY[str(code)]
    except KeyError:  # pragma: no cover - defensive
        raise KeyError(f"no rule registered for code {code!r}") from None


def all_rules() -> list[BaseRule]:
    """Every registered rule, ordered by code so runs are reproducible."""
    return [_REGISTRY[code] for code in sorted(_REGISTRY)]


def rule_codes() -> list[str]:
    return sorted(_REGISTRY)


def iter_enabled(config: EngineConfig) -> Iterator[tuple[BaseRule, ResolvedConfig]]:
    """Yield ``(rule, resolved_config)`` for every enabled, configured rule.

    A rule with no resolved config is skipped: the engine only ever runs what an
    admin has actually configured, so an un-seeded rule cannot fire silently.
    """
    for code in sorted(config.rules):
        cfg = config.rules[code]
        if not cfg.is_enabled:
            continue
        rule = _REGISTRY.get(code)
        if rule is None:
            continue
        yield rule, cfg


def clear_registry() -> None:  # pragma: no cover - test utility
    _REGISTRY.clear()
