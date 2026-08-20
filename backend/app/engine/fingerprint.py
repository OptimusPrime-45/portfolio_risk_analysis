"""
Run fingerprint composition.

WHY THIS MATTERS MORE THAN IT LOOKS
-----------------------------------
The fingerprint is what makes an assumption edit produce a NEW, diffable
analysis run rather than silently reinterpreting an old one. Demo Scenario 15 -
lower the equity return, re-run, show before/after - only works because the
fingerprint changes when the assumptions change.

It is also half of the reproducibility contract (PRD M4): the Monte Carlo seed is
derived from (snapshot_id, config_fingerprint), so a fingerprint that ignored the
assumptions would let two runs with different return expectations share a seed
and look identical.

Pure: no ORM, no I/O. The caller supplies plain dicts.
"""

import hashlib
import json
from typing import Any, Dict, Iterable, Optional


def _canonical(payload: Any) -> str:
    """
    Deterministic JSON: sorted keys, no incidental whitespace.

    Dict ordering must never affect the hash - two runs with identical
    assumptions written in a different order are the same run.
    """
    return json.dumps(payload, sort_keys=True, separators=(",", ":"), default=str)


def compose_run_fingerprint(
    config_fingerprints: Iterable[str],
    assumption_payload: Optional[Dict[str, Any]] = None,
    goal_payload: Optional[Dict[str, Any]] = None,
) -> str:
    """
    SHA-256 over the resolved rule configs, the assumption set, and the goal.

    The rule-config portion is composed exactly as before (sorted concatenation)
    so that a run with no goal and no assumptions produces a fingerprint driven
    by the same inputs it always was - the existing path is unchanged in
    behaviour, only extended.

    Args:
        config_fingerprints: per-rule fingerprints from ConfigResolver
        assumption_payload:  AssumptionService.fingerprint_payload(), or None
        goal_payload:        goal_fingerprint_payload(), or None
    """
    parts = ["configs:" + "".join(sorted(config_fingerprints))]

    if assumption_payload is not None:
        parts.append("assumptions:" + _canonical(assumption_payload))
    if goal_payload is not None:
        parts.append("goal:" + _canonical(goal_payload))

    return hashlib.sha256("|".join(parts).encode("utf-8")).hexdigest()


def goal_fingerprint_payload(
    goal_id: str,
    target_amount: Any,
    target_date: Any,
    annual_contribution: Any,
    horizon_years: int,
) -> Dict[str, Any]:
    """
    The goal inputs that change a projection.

    Deliberately excludes name, notes and priority: editing a goal's label must
    not invalidate a run, because none of those change the number.
    """
    return {
        "goal_id": str(goal_id),
        "target_amount": str(target_amount),
        "target_date": str(target_date),
        "annual_contribution": str(annual_contribution),
        "horizon_years": int(horizon_years),
    }
