"""Deterministic hashing helpers (config fingerprints, insight fingerprints)."""
from __future__ import annotations

import hashlib
import json
from decimal import Decimal
from typing import Any
from uuid import UUID


def _canonical(value: Any) -> Any:
    """Coerce to a JSON-stable shape so the same config always hashes alike."""
    if isinstance(value, Decimal):
        return format(value.normalize(), "f")
    if isinstance(value, UUID):
        return str(value)
    if isinstance(value, dict):
        return {str(k): _canonical(v) for k, v in sorted(value.items(), key=lambda kv: str(kv[0]))}
    if isinstance(value, (list, tuple)):
        return [_canonical(v) for v in value]
    if isinstance(value, bool):
        return value
    if isinstance(value, float):
        # Keep 0.30000000000000004-style drift out of the fingerprint.
        return format(Decimal(str(value)).normalize(), "f")
    return value


def stable_hash(payload: Any) -> str:
    """SHA-256 of a canonicalised payload."""
    blob = json.dumps(_canonical(payload), sort_keys=True, separators=(",", ":"), default=str)
    return hashlib.sha256(blob.encode("utf-8")).hexdigest()


def insight_fingerprint(rule_code: str, dimension: str, dimension_value: str | None) -> str:
    """Stable identity of a finding across runs: rule:dimension:value."""
    return f"{rule_code}:{dimension}:{(dimension_value or '*').strip().lower()}"
