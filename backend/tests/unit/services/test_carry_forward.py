"""Unit tests for the carry-forward decision (no database, no app).

``carry_forward_status`` is the whole of README section 5 rule 4 in one pure
function, so it is worth pinning down without a round trip.
"""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

import pytest

from app.core.constants import CARRY_FORWARD_STATUSES, InsightStatus
from app.services.insight_service import carry_forward_status

NOW = datetime(2026, 8, 20, 10, 0, tzinfo=timezone.utc)


def prior(status: InsightStatus, snoozed_until=None) -> SimpleNamespace:
    return SimpleNamespace(
        id="prior-1", status=status, snoozed_until=snoozed_until
    )


def test_a_finding_with_no_history_is_open():
    status, until, reason = carry_forward_status(None, now=NOW)
    assert status is InsightStatus.OPEN
    assert until is None
    assert reason == "new"


@pytest.mark.parametrize("status", list(CARRY_FORWARD_STATUSES))
def test_actioned_statuses_survive_a_rerun(status):
    snoozed = NOW + timedelta(days=3) if status is InsightStatus.SNOOZED else None
    carried, until, reason = carry_forward_status(prior(status, snoozed), now=NOW)
    assert carried is status
    assert reason == "carried_forward"
    if status is InsightStatus.SNOOZED:
        assert until == snoozed


def test_an_open_prior_stays_open():
    status, _until, reason = carry_forward_status(prior(InsightStatus.OPEN), now=NOW)
    assert status is InsightStatus.OPEN
    assert reason == "prior_not_actioned"


def test_a_resolved_prior_does_not_suppress_a_fresh_finding():
    status, _until, reason = carry_forward_status(prior(InsightStatus.RESOLVED), now=NOW)
    assert status is InsightStatus.OPEN
    assert reason == "prior_not_actioned"


def test_an_expired_snooze_reopens():
    status, until, reason = carry_forward_status(
        prior(InsightStatus.SNOOZED, NOW - timedelta(minutes=1)), now=NOW
    )
    assert status is InsightStatus.OPEN
    assert until is None
    assert reason == "snooze_expired"


def test_a_naive_snooze_timestamp_is_treated_as_utc():
    """Postgres hands back tz-aware values, but a fixture may not."""
    naive = (NOW - timedelta(days=1)).replace(tzinfo=None)
    status, _until, reason = carry_forward_status(
        prior(InsightStatus.SNOOZED, naive), now=NOW
    )
    assert status is InsightStatus.OPEN
    assert reason == "snooze_expired"


def test_a_snooze_with_no_end_date_keeps_snoozing():
    status, until, reason = carry_forward_status(
        prior(InsightStatus.SNOOZED, None), now=NOW
    )
    assert status is InsightStatus.SNOOZED
    assert until is None
    assert reason == "carried_forward"
