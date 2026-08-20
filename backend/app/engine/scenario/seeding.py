"""
Deterministic seed derivation.

PRD metric M4 requires that the same (snapshot, resolved config) always produces
the same probability - an unreproducible number is not an explainable number, and
explainability is the product's entire claim.

Deriving the seed from (snapshot_id, config_fingerprint) also means a change to
any assumption or threshold produces a DIFFERENT draw, so a re-run after an admin
edit is genuinely a new run rather than the old one with new labels.
"""

import hashlib


def derive_seed(snapshot_id: str, config_fingerprint: str) -> int:
    """
    Stable 64-bit seed from the inputs that define a run.

    Uses SHA-256 (same hash the config resolver already fingerprints with),
    takes the leading 8 bytes, and masks to 63 bits.

    THE MASK IS NOT COSMETIC. The seed is persisted on goal_projections as
    BigInteger, which is a SIGNED int64 - max 2**63-1. An unmasked 8-byte digest
    is unsigned and overflows it roughly half the time, which asyncpg rejects
    with "value out of int64 range". 63 bits is far more entropy than a seed
    needs, and it keeps the value storable.

    NEVER use this with np.random.seed - that mutates legacy global state and
    goes flaky the moment tests run in parallel. Pass it to
    np.random.default_rng(seed) at each call site instead.
    """
    payload = f"{snapshot_id}:{config_fingerprint}".encode("utf-8")
    digest = hashlib.sha256(payload).digest()
    return int.from_bytes(digest[:8], "big") & 0x7FFF_FFFF_FFFF_FFFF
