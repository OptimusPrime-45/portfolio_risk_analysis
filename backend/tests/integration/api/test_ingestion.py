"""Ingestion guardrails, proven against ``validation-errors-demo.csv``.

``data/synthetic/README.md`` section 6 documents the expected handling row by
row. Every assertion below is that table, not an invention.
"""
from __future__ import annotations

import pytest

from tests.conftest import auth, upload

FILE = "validation-errors-demo.csv"


def errors_for(report: dict, name: str) -> list[dict]:
    return [e for e in report["errors"] if (e.get("name") or "") == name]


def warnings_for(report: dict, name: str) -> list[dict]:
    return [w for w in report["warnings"] if (w.get("name") or "") == name]


@pytest.fixture
async def report(client, fx, advisor_token):
    accepted = await upload(client, advisor_token, fx.investor.id, FILE)
    response = await client.get(
        f"/ingestion/{accepted['job_id']}", headers=auth(advisor_token)
    )
    assert response.status_code == 200, response.text
    return accepted, response.json()


async def test_job_row_exists_and_is_partial(report):
    accepted, body = report
    assert body["file_name"] == FILE
    assert body["file_type"] == "csv"
    # 11 data rows: 6 accepted (5 written + 1 merged away), 5 rejected.
    assert body["total_rows"] == 11
    assert body["error_rows"] == 5
    assert body["valid_rows"] == 6
    assert body["total_rows"] == body["valid_rows"] + body["error_rows"]
    assert body["status"] == "partial"
    assert accepted["snapshot_id"]


async def test_duplicate_isin_rows_are_aggregated_not_double_counted(report):
    _accepted, body = report
    assert body["duplicate_rows_aggregated"] == 1
    merged = [a for a in body["aggregated"] if a["name"] == "HDFC Bank Ltd"]
    assert len(merged) == 1
    assert merged[0]["rows_merged"] == 2
    # 100 + 150, not two separate 100/150 positions.
    assert str(merged[0]["total_units"]).startswith("250")
    assert sorted(merged[0]["row_numbers"]) == [2, 3]


@pytest.mark.parametrize(
    "name,column,code",
    [
        ("Infosys Ltd", "units", "non_positive_units"),
        ("Reliance Industries Ltd", "units", "non_positive_units"),
        ("Tata Consultancy Services Ltd", "current_price", "type_error"),
        ("Sun Pharmaceutical Industries Ltd", "price_date", "date_format"),
        ("Newly Listed Manufacturing Co Ltd", "asset_class", "unknown_asset_class"),
    ],
)
async def test_bad_rows_are_reported_never_silently_dropped(report, name, column, code):
    _accepted, body = report
    rows = errors_for(body, name)
    assert rows, f"{name} should have been rejected with a row-level error"
    row = rows[0]
    assert row["column"] == column
    assert row["code"] == code
    assert row["row_number"] > 0
    assert row["reason"]  # a human-readable why, not just a flag
    assert row["value"] is not None


async def test_unknown_asset_class_is_never_read_as_equity(report):
    """README 17: an unknown class is rejected, not quietly bucketed as equity."""
    _accepted, body = report
    reason = errors_for(body, "Newly Listed Manufacturing Co Ltd")[0]["reason"]
    assert "unobtainium" in reason
    assert "Unknown asset class" in reason


async def test_missing_cost_basis_is_a_warning_not_a_rejection(report):
    _accepted, body = report
    warnings = warnings_for(body, "ICICI Bank Ltd")
    assert any(w["code"] == "missing_cost_basis" for w in warnings)
    assert not errors_for(body, "ICICI Bank Ltd")


async def test_stale_price_raises_a_warning(report):
    _accepted, body = report
    warnings = warnings_for(body, "ICICI Prudential Corporate Bond Fund - Growth")
    assert any(w["code"] == "stale_price" for w in warnings)
    assert not errors_for(body, "ICICI Prudential Corporate Bond Fund - Growth")


async def test_unmapped_instrument_is_bucketed_unclassified(
    client, fx, advisor_token, report
):
    accepted, body = report
    assert any(
        w["code"] == "unmapped_instrument" for w in warnings_for(body, "Unknown Structured Product 2029")
    )

    holdings = await client.get(
        f"/portfolios/{accepted['portfolio_id']}/holdings",
        headers=auth(advisor_token),
        params={"page_size": 100},
    )
    assert holdings.status_code == 200, holdings.text
    rows = {h["instrument"]["name"]: h for h in holdings.json()["items"]}

    unknown = rows["Unknown Structured Product 2029"]
    assert unknown["instrument"]["is_unmapped"] is True
    assert unknown["instrument"]["asset_class"] == "unclassified"

    # And the aggregation is visible in the written holding, not just the report.
    assert str(rows["HDFC Bank Ltd"]["units"]).startswith("250")


async def test_snapshot_totals_and_cash_balance(client, fx, advisor_token, report):
    accepted, _body = report
    summary = await client.get(
        f"/portfolios/{accepted['portfolio_id']}/summary", headers=auth(advisor_token)
    )
    assert summary.status_code == 200, summary.text
    body = summary.json()
    assert body["snapshot"]["holdings_count"] == 5
    # The savings row is both a holding and the snapshot's cash balance.
    assert body["totals"]["cash_balance"] == "120000.00"
    quality = body["data_quality"]
    assert quality["duplicate_rows_aggregated"] == 1
    assert quality["unmapped_instrument_count"] >= 1
    assert quality["missing_cost_basis_count"] >= 1
    assert quality["stale_price_count"] >= 1
    assert quality["has_issues"] is True
    assert any("Unclassified" in n for n in quality["notices"])


async def test_a_second_upload_demotes_the_previous_snapshot(
    client, fx, advisor_token, report
):
    accepted, _body = report
    second = await upload(client, advisor_token, fx.investor.id, FILE)
    snapshots = await client.get(
        f"/portfolios/{accepted['portfolio_id']}/snapshots", headers=auth(advisor_token)
    )
    assert snapshots.status_code == 200, snapshots.text
    rows = snapshots.json()
    latest = [s for s in rows if s["is_latest"]]
    assert len(latest) == 1, "exactly one live snapshot per portfolio"
    assert latest[0]["id"] == second["snapshot_id"]
    assert accepted["snapshot_id"] in {s["id"] for s in rows}


async def test_admin_cannot_upload_for_an_advisors_client(client, fx, admin_token):
    from tests.conftest import csv_bytes

    response = await client.post(
        f"/investors/{fx.investor.id}/portfolios/upload",
        files={"file": (FILE, csv_bytes(FILE), "text/csv")},
        headers=auth(admin_token),
    )
    assert response.status_code == 403, response.text


async def test_upload_to_another_advisors_client_is_404(client, fx, advisor_token):
    from tests.conftest import csv_bytes

    response = await client.post(
        f"/investors/{fx.other_investor.id}/portfolios/upload",
        files={"file": (FILE, csv_bytes(FILE), "text/csv")},
        headers=auth(advisor_token),
    )
    assert response.status_code == 404, response.text
