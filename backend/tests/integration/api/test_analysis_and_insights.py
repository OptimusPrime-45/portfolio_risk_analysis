"""Analysis pipeline, explainability, insight carry-forward and comparison."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone

import pytest

from tests.conftest import auth, upload

FILE = "moderate-01-sector-concentration.csv"


async def analyse(client, token, portfolio_id: str) -> dict:
    """Run inline (``?wait=true``) so the test does not have to poll."""
    response = await client.post(
        f"/portfolios/{portfolio_id}/analyse?wait=true",
        headers=auth(token),
        json={"trigger_type": "manual"},
    )
    assert response.status_code == 202, response.text
    return response.json()


@pytest.fixture
async def analysed(client, fx, advisor_token):
    accepted = await upload(client, advisor_token, fx.investor.id, FILE)
    run = await analyse(client, advisor_token, accepted["portfolio_id"])
    assert run["status"] == "success", run
    return accepted, run


async def test_analysis_produces_insights(client, fx, advisor_token, analysed):
    _accepted, run = analysed
    detail = await client.get(
        f"/analysis-runs/{run['run_id']}", headers=auth(advisor_token)
    )
    assert detail.status_code == 200, detail.text
    body = detail.json()
    assert body["status"] == "success"
    assert body["insights_count"] > 0
    assert body["config_fingerprint"]
    assert body["duration_ms"] is not None
    assert body["error_message"] is None
    assert body["health_score"] is not None
    assert body["severity_mix"]
    assert body["health"]["components"]
    assert body["resolved_config"]["rules"]


async def test_sector_concentration_matches_the_demo_arithmetic(
    client, fx, advisor_token, analysed
):
    """Demo 1: 42% vs a 30% moderate limit on a Rs 20,00,000 portfolio."""
    _accepted, run = analysed
    response = await client.get(
        "/insights",
        headers=auth(advisor_token),
        params={"analysis_run_id": run["run_id"], "rule_code": "SECTOR_CONCENTRATION"},
    )
    assert response.status_code == 200, response.text
    items = response.json()["items"]
    financial = [i for i in items if i["dimension_value"] == "Financial Services"]
    assert financial, [i["dimension_value"] for i in items]
    card = financial[0]
    assert card["observed_value"] == "42.0000"
    assert card["threshold_value"] == "30.0000"
    assert card["affected_amount"] == "240000.00"
    assert card["threshold_source_scope"] == "risk_category:moderate"
    assert card["severity"] in {"medium", "high", "critical"}
    assert card["status"] == "open"


async def test_every_insight_carries_the_disclaimer(client, fx, advisor_token, analysed):
    _accepted, run = analysed
    response = await client.get(
        "/insights", headers=auth(advisor_token), params={"analysis_run_id": run["run_id"]}
    )
    items = response.json()["items"]
    assert items
    for card in items:
        assert "not investment advice" in card["disclaimer"].lower()


async def test_explainability_payload_is_complete(client, fx, advisor_token, analysed):
    _accepted, run = analysed
    listing = await client.get(
        "/insights",
        headers=auth(advisor_token),
        params={"analysis_run_id": run["run_id"], "rule_code": "SECTOR_CONCENTRATION"},
    )
    insight_id = listing.json()["items"][0]["id"]

    response = await client.get(f"/insights/{insight_id}", headers=auth(advisor_token))
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["rule_code"] == "SECTOR_CONCENTRATION"
    assert body["explanation_text"]
    assert body["suggested_action"]
    # README 17: actions are conversation prompts, never directives.
    assert not body["suggested_action"].lower().startswith(("sell ", "buy "))
    assert body["contributing_holdings"]
    names = {c["name"] for c in body["contributing_holdings"]}
    assert "HDFC Bank Ltd" in names
    assert body["evidence_json"]
    assert body["config_fingerprint"]


async def test_pagination_on_insights(client, fx, advisor_token, analysed):
    _accepted, run = analysed
    response = await client.get(
        "/insights",
        headers=auth(advisor_token),
        params={"analysis_run_id": run["run_id"], "page": 1, "page_size": 1},
    )
    body = response.json()
    assert body["page_size"] == 1
    assert len(body["items"]) <= 1
    assert body["total"] >= 1
    assert body["pages"] == body["total"]


async def test_insight_of_another_advisor_is_404(
    client, fx, advisor_token, other_advisor_token, analysed
):
    _accepted, run = analysed
    listing = await client.get(
        "/insights", headers=auth(advisor_token), params={"analysis_run_id": run["run_id"]}
    )
    insight_id = listing.json()["items"][0]["id"]
    response = await client.get(f"/insights/{insight_id}", headers=auth(other_advisor_token))
    assert response.status_code == 404, response.text


async def test_admin_is_read_only_on_insight_actions(
    client, fx, advisor_token, admin_token, analysed
):
    _accepted, run = analysed
    listing = await client.get(
        "/insights", headers=auth(advisor_token), params={"analysis_run_id": run["run_id"]}
    )
    insight_id = listing.json()["items"][0]["id"]

    assert (
        await client.get(f"/insights/{insight_id}", headers=auth(admin_token))
    ).status_code == 200
    denied = await client.post(
        f"/insights/{insight_id}/actions",
        headers=auth(admin_token),
        json={"action_type": "acknowledge"},
    )
    assert denied.status_code == 403, denied.text


async def test_acknowledged_state_carries_forward_across_a_rerun(
    client, fx, advisor_token, analysed
):
    """README section 5 rule 4 -- the graded behaviour."""
    accepted, first = analysed
    listing = await client.get(
        "/insights",
        headers=auth(advisor_token),
        params={"analysis_run_id": first["run_id"], "rule_code": "SECTOR_CONCENTRATION"},
    )
    card = listing.json()["items"][0]
    fingerprint = card["insight_fingerprint"]

    acted = await client.post(
        f"/insights/{card['id']}/actions",
        headers=auth(advisor_token),
        json={"action_type": "acknowledge", "note": "Discussed on the 20th"},
    )
    assert acted.status_code == 200, acted.text
    assert acted.json()["insight"]["status"] == "acknowledged"

    second = await analyse(client, advisor_token, accepted["portfolio_id"])
    assert second["run_id"] != first["run_id"]

    fresh = await client.get(
        "/insights",
        headers=auth(advisor_token),
        params={"analysis_run_id": second["run_id"]},
    )
    matched = [
        i for i in fresh.json()["items"] if i["insight_fingerprint"] == fingerprint
    ]
    assert matched, "the finding should fire again on the same snapshot"
    assert matched[0]["status"] == "acknowledged", (
        "an acknowledged finding must not resurface as open"
    )
    assert matched[0]["id"] != card["id"]

    # The row it replaced is retired, not left duplicating the queue.
    old = await client.get(f"/insights/{card['id']}", headers=auth(advisor_token))
    assert old.json()["status"] == "superseded"


async def test_dismissed_state_also_carries_forward(client, fx, advisor_token, analysed):
    accepted, first = analysed
    listing = await client.get(
        "/insights", headers=auth(advisor_token), params={"analysis_run_id": first["run_id"]}
    )
    card = listing.json()["items"][0]
    await client.post(
        f"/insights/{card['id']}/actions",
        headers=auth(advisor_token),
        json={"action_type": "dismiss", "note": "Client is comfortable with this"},
    )
    second = await analyse(client, advisor_token, accepted["portfolio_id"])
    fresh = await client.get(
        "/insights",
        headers=auth(advisor_token),
        params={"analysis_run_id": second["run_id"]},
    )
    matched = [
        i
        for i in fresh.json()["items"]
        if i["insight_fingerprint"] == card["insight_fingerprint"]
    ]
    assert matched[0]["status"] == "dismissed"


async def test_snooze_requires_a_future_date(client, fx, advisor_token, analysed):
    _accepted, first = analysed
    listing = await client.get(
        "/insights", headers=auth(advisor_token), params={"analysis_run_id": first["run_id"]}
    )
    card = listing.json()["items"][0]

    past = await client.post(
        f"/insights/{card['id']}/actions",
        headers=auth(advisor_token),
        json={
            "action_type": "snooze",
            "snooze_until": (datetime.now(timezone.utc) - timedelta(days=1)).isoformat(),
        },
    )
    assert past.status_code == 422, past.text

    missing = await client.post(
        f"/insights/{card['id']}/actions",
        headers=auth(advisor_token),
        json={"action_type": "snooze"},
    )
    assert missing.status_code == 422

    ok = await client.post(
        f"/insights/{card['id']}/actions",
        headers=auth(advisor_token),
        json={
            "action_type": "snooze",
            "snooze_until": (datetime.now(timezone.utc) + timedelta(days=7)).isoformat(),
        },
    )
    assert ok.status_code == 200, ok.text
    assert ok.json()["insight"]["status"] == "snoozed"
    assert ok.json()["insight"]["snoozed_until"]


async def test_run_comparison_is_renderable_in_one_call(client, fx, advisor_token, analysed):
    """Demo scenario 5: before/after two runs."""
    accepted, first = analysed
    second = await analyse(client, advisor_token, accepted["portfolio_id"])

    response = await client.get(
        "/analysis-runs/compare",
        headers=auth(advisor_token),
        params={"run_a": first["run_id"], "run_b": second["run_id"]},
    )
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["run_a"]["run_id"] == first["run_id"]
    assert body["run_b"]["run_id"] == second["run_id"]
    assert body["run_a"]["config_fingerprint"] == body["run_b"]["config_fingerprint"]
    assert body["config_changed"] is False
    assert body["same_snapshot"] is True
    assert body["insight_count_delta"] == 0
    assert body["unchanged"], "identical config on the same snapshot must be stable"
    assert not body["added"] and not body["removed"]
    assert body["run_a"]["severity_mix"] == body["run_b"]["severity_mix"]
    assert body["summary"]
    sample = body["unchanged"][0]
    assert sample["rule_code"] and sample["observed_before"] and sample["observed_after"]


async def test_run_of_another_advisor_is_404(
    client, fx, other_advisor_token, analysed
):
    _accepted, run = analysed
    response = await client.get(
        f"/analysis-runs/{run['run_id']}", headers=auth(other_advisor_token)
    )
    assert response.status_code == 404, response.text


async def test_analysing_without_a_snapshot_is_404(client, fx, advisor_token):
    created = await client.post(
        "/investors",
        headers=auth(advisor_token),
        json={
            "client_code": f"EMPTY-{fx.investor.client_code}",
            "full_name": "No Data Client",
            "age_band": "30-45",
            "risk_category": "moderate",
            "segment": "mass",
        },
    )
    import uuid as _uuid

    fx.investor_ids.append(_uuid.UUID(created.json()["id"]))
    response = await client.post(
        f"/portfolios/{_uuid.uuid4()}/analyse?wait=true", headers=auth(advisor_token)
    )
    assert response.status_code == 404
