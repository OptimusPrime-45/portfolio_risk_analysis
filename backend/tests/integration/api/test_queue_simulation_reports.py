"""Action queue, what-if simulator, overlap, batch and reports."""
from __future__ import annotations

from decimal import Decimal

import pytest

from tests.conftest import auth, upload

FILE = "moderate-01-sector-concentration.csv"


async def analyse(client, token, portfolio_id: str) -> dict:
    response = await client.post(
        f"/portfolios/{portfolio_id}/analyse?wait=true", headers=auth(token)
    )
    assert response.status_code == 202, response.text
    return response.json()


@pytest.fixture
async def analysed(client, fx, advisor_token):
    accepted = await upload(client, advisor_token, fx.investor.id, FILE)
    run = await analyse(client, advisor_token, accepted["portfolio_id"])
    assert run["status"] == "success", run
    return accepted, run


# ---------------------------------------------------------------------------
# Action queue
# ---------------------------------------------------------------------------
async def test_action_queue_groups_by_investor_and_orders_by_severity(
    client, fx, advisor_token, analysed
):
    response = await client.get("/action-queue", headers=auth(advisor_token))
    assert response.status_code == 200, response.text
    body = response.json()

    assert body["total_open_insights"] > 0
    assert body["groups"], "the queue must roll up per investor"
    group = [g for g in body["groups"] if g["investor_id"] == str(fx.investor.id)]
    assert group, body["groups"]
    group = group[0]
    assert group["client_code"] == fx.investor.client_code
    assert group["open_insights_count"] > 0
    assert Decimal(group["total_affected_amount"]) > 0
    assert group["headline"].startswith("Call ")
    assert "affected" in group["headline"]
    assert len(group["insight_ids"]) == group["open_insights_count"]

    # severity_rank DESC, priority_score DESC, affected_amount DESC
    keys = [
        (
            -item["severity_rank"],
            -Decimal(item["priority_score"]),
            -Decimal(item["affected_amount"]),
        )
        for item in body["items"]
    ]
    assert keys == sorted(keys)
    assert all(item["status"] == "open" for item in body["items"])
    assert "not investment advice" in body["disclaimer"].lower()


async def test_action_queue_excludes_acknowledged_insights(
    client, fx, advisor_token, analysed
):
    before = await client.get("/action-queue", headers=auth(advisor_token))
    first = before.json()["items"][0]
    await client.post(
        f"/insights/{first['id']}/actions",
        headers=auth(advisor_token),
        json={"action_type": "acknowledge"},
    )
    after = await client.get("/action-queue", headers=auth(advisor_token))
    assert first["id"] not in {i["id"] for i in after.json()["items"]}
    assert after.json()["total_open_insights"] == before.json()["total_open_insights"] - 1


async def test_action_queue_is_scoped_to_the_book(
    client, fx, other_advisor_token, analysed
):
    response = await client.get("/action-queue", headers=auth(other_advisor_token))
    assert response.status_code == 200
    assert str(fx.investor.id) not in {g["investor_id"] for g in response.json()["groups"]}


# ---------------------------------------------------------------------------
# Simulator
# ---------------------------------------------------------------------------
async def test_simulation_is_not_persisted_unless_saved(client, fx, advisor_token, analysed):
    accepted, _run = analysed
    holdings = await client.get(
        f"/portfolios/{accepted['portfolio_id']}/holdings",
        headers=auth(advisor_token),
        params={"page_size": 100},
    )
    biggest = holdings.json()["items"][0]

    response = await client.post(
        "/simulations",
        headers=auth(advisor_token),
        json={
            "portfolio_id": accepted["portfolio_id"],
            "name": "Trim the biggest position",
            "is_saved": False,
            "changes": [
                {
                    "action": "sell",
                    "holding_id": biggest["id"],
                    "amount": "200000",
                }
            ],
        },
    )
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["id"] is None, "an unsaved what-if must not create a row"
    assert body["insights_before"] and body["deltas"]
    assert body["health_score_before"] is not None
    assert body["health_score_after"] is not None
    assert body["summary"]

    # The live snapshot is untouched: the engine mutated a copy.
    unchanged = await client.get(
        f"/portfolios/{accepted['portfolio_id']}/holdings",
        headers=auth(advisor_token),
        params={"page_size": 100},
    )
    assert unchanged.json()["items"][0]["current_value"] == biggest["current_value"]


async def test_saved_simulation_round_trips(client, fx, advisor_token, analysed):
    accepted, _run = analysed
    holdings = await client.get(
        f"/portfolios/{accepted['portfolio_id']}/holdings",
        headers=auth(advisor_token),
        params={"page_size": 100},
    )
    biggest = holdings.json()["items"][0]
    created = await client.post(
        "/simulations",
        headers=auth(advisor_token),
        json={
            "portfolio_id": accepted["portfolio_id"],
            "name": "Saved what-if",
            "is_saved": True,
            "changes": [{"action": "sell", "holding_id": biggest["id"], "amount": "all"}],
        },
    )
    assert created.status_code == 200, created.text
    simulation_id = created.json()["id"]
    assert simulation_id

    fetched = await client.get(f"/simulations/{simulation_id}", headers=auth(advisor_token))
    assert fetched.status_code == 200, fetched.text
    assert fetched.json()["name"] == "Saved what-if"
    assert fetched.json()["is_saved"] is True


async def test_simulation_rejects_a_holding_the_portfolio_does_not_hold(
    client, fx, advisor_token, analysed
):
    import uuid as _uuid

    accepted, _run = analysed
    response = await client.post(
        "/simulations",
        headers=auth(advisor_token),
        json={
            "portfolio_id": accepted["portfolio_id"],
            "changes": [
                {"action": "sell", "holding_id": str(_uuid.uuid4()), "amount": "1000"}
            ],
        },
    )
    assert response.status_code == 422, response.text


async def test_simulation_on_a_foreign_portfolio_is_404(
    client, fx, other_advisor_token, analysed
):
    accepted, _run = analysed
    response = await client.post(
        "/simulations",
        headers=auth(other_advisor_token),
        json={"portfolio_id": accepted["portfolio_id"], "changes": []},
    )
    assert response.status_code == 404, response.text


# ---------------------------------------------------------------------------
# Overlap
# ---------------------------------------------------------------------------
async def test_overlap_endpoint_responds_without_lookthrough_data(
    client, fx, advisor_token, analysed
):
    accepted, _run = analysed
    response = await client.get(
        f"/portfolios/{accepted['portfolio_id']}/overlap", headers=auth(advisor_token)
    )
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["portfolio_id"] == accepted["portfolio_id"]
    assert isinstance(body["pairs"], list)


# ---------------------------------------------------------------------------
# Portfolio summary
# ---------------------------------------------------------------------------
async def test_summary_exposes_allocation_views_and_model_bands(
    client, fx, advisor_token, analysed
):
    accepted, run = analysed
    response = await client.get(
        f"/portfolios/{accepted['portfolio_id']}/summary", headers=auth(advisor_token)
    )
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["totals"]["total_current_value"] == "2000000.00"
    assert body["latest_analysis_run_id"] == run["run_id"]
    assert body["health_score"] is not None
    for dimension in ("asset_class", "sector", "instrument", "sub_category", "amc"):
        assert dimension in body["allocation"]
    assert body["allocation"]["asset_class"], "metrics are persisted by the run"
    equity = [
        s for s in body["allocation"]["asset_class"] if s["dimension_value"] == "equity"
    ]
    assert equity and equity[0]["model_target_pct"] is not None
    assert equity[0]["drift_pp"] is not None


# ---------------------------------------------------------------------------
# Batch
# ---------------------------------------------------------------------------
async def test_batch_analyses_the_book_and_rolls_up(client, fx, advisor_token, analysed):
    response = await client.post(
        "/batch/analyse", headers=auth(advisor_token), json={"scope": "my_book"}
    )
    assert response.status_code == 202, response.text
    batch_id = response.json()["id"]
    assert response.json()["investor_count"] >= 1

    rollup = await client.get(f"/batch/{batch_id}", headers=auth(advisor_token))
    assert rollup.status_code == 200, rollup.text
    body = rollup.json()
    assert body["status"] in {"queued", "running", "success", "partial", "failed"}
    assert body["summary"]["headline"]
    assert isinstance(body["clients"], list)


async def test_advisor_cannot_run_a_firm_wide_batch(client, fx, advisor_token):
    response = await client.post(
        "/batch/analyse", headers=auth(advisor_token), json={"scope": "firm"}
    )
    assert response.status_code == 403, response.text


async def test_batch_of_another_advisor_is_404(client, fx, advisor_token, other_advisor_token):
    created = await client.post(
        "/batch/analyse", headers=auth(advisor_token), json={"scope": "my_book"}
    )
    batch_id = created.json()["id"]
    response = await client.get(f"/batch/{batch_id}", headers=auth(other_advisor_token))
    assert response.status_code == 404, response.text


# ---------------------------------------------------------------------------
# Reports
# ---------------------------------------------------------------------------
async def test_report_reuses_the_insight_text_verbatim(client, fx, advisor_token, analysed):
    _accepted, run = analysed
    insights = await client.get(
        "/insights", headers=auth(advisor_token), params={"analysis_run_id": run["run_id"]}
    )
    explanation = insights.json()["items"][0]["explanation_text"]

    created = await client.post(
        "/reports",
        headers=auth(advisor_token),
        json={
            "investor_id": str(fx.investor.id),
            "report_type": "client_summary",
            "analysis_run_id": run["run_id"],
        },
    )
    assert created.status_code == 201, created.text
    body = created.json()
    assert body["status"] == "ready"
    assert body["file_name"].endswith(".html")

    status = await client.get(f"/reports/{body['id']}", headers=auth(advisor_token))
    assert status.status_code == 200
    assert status.json()["status"] == "ready"

    download = await client.get(
        f"/reports/{body['id']}", headers=auth(advisor_token), params={"download": True}
    )
    assert download.status_code == 200, download.text
    assert download.headers["content-type"].startswith("text/html")
    import html as _html

    document = download.text
    assert _html.escape(explanation) in document, "the PDF and the screen must not drift"
    assert "not investment advice" in document.lower()
    assert fx.investor.client_code in document


async def test_report_for_a_foreign_client_is_404(client, fx, advisor_token):
    response = await client.post(
        "/reports",
        headers=auth(advisor_token),
        json={"investor_id": str(fx.other_investor.id), "report_type": "client_summary"},
    )
    assert response.status_code == 404, response.text
