"""Unit tests for the ingestion parser (pure: bytes in, report out)."""
from __future__ import annotations

from datetime import date
from decimal import Decimal
from pathlib import Path

import pytest

from app.core.constants import FileType
from app.services.ingestion_service import parse

DATA_DIR = Path(__file__).resolve().parents[4] / "data" / "synthetic"
AS_OF = date(2026, 8, 20)


def load(name: str) -> bytes:
    return (DATA_DIR / name).read_bytes()


@pytest.fixture
def broken():
    return parse(load("validation-errors-demo.csv"), FileType.CSV, as_of=AS_OF)


def test_every_documented_rejection_is_reported(broken):
    reasons = {(e["name"], e["code"]) for e in broken.errors}
    assert ("Infosys Ltd", "non_positive_units") in reasons
    assert ("Reliance Industries Ltd", "non_positive_units") in reasons
    assert ("Tata Consultancy Services Ltd", "type_error") in reasons
    assert ("Sun Pharmaceutical Industries Ltd", "date_format") in reasons
    assert ("Newly Listed Manufacturing Co Ltd", "unknown_asset_class") in reasons
    assert len(broken.errors) == 5


def test_duplicate_isins_aggregate_units(broken):
    hdfc = [r for r in broken.rows if r["name"] == "HDFC Bank Ltd"]
    assert len(hdfc) == 1, "one position, not two"
    assert hdfc[0]["units"] == Decimal("250")
    assert broken.duplicate_rows_aggregated == 1


def test_valid_rows_survive_and_are_counted(broken):
    names = {r["name"] for r in broken.rows}
    assert names == {
        "HDFC Bank Ltd",
        "Unknown Structured Product 2029",
        "ICICI Bank Ltd",
        "ICICI Prudential Corporate Bond Fund - Growth",
        "Savings Account Balance",
    }
    assert broken.total_rows == 11


def test_warnings_flag_quality_without_rejecting(broken):
    codes = {(w["name"], w["code"]) for w in broken.warnings}
    assert ("ICICI Bank Ltd", "missing_cost_basis") in codes
    assert ("ICICI Prudential Corporate Bond Fund - Growth", "stale_price") in codes
    assert ("Unknown Structured Product 2029", "unmapped_instrument") in codes


def test_a_clean_file_produces_no_errors():
    result = parse(
        load("moderate-01-sector-concentration.csv"), FileType.CSV, as_of=AS_OF
    )
    assert result.errors == []
    assert len(result.rows) == 10
    total = sum(r["units"] * r["current_price"] for r in result.rows)
    assert total == Decimal("2000000.0000")


def test_missing_required_columns_fail_schema_validation():
    result = parse(b"isin,name\nINE1,Foo\n", FileType.CSV, as_of=AS_OF)
    assert result.missing_columns
    assert result.rows == []
    assert result.errors[0]["code"] == "missing_column"


def test_json_uploads_use_the_same_contract():
    payload = (
        b'[{"name":"Test Equity","instrument_type":"equity","asset_class":"equity",'
        b'"units":"10","current_price":"100","price_date":"2026-08-19"},'
        b'{"name":"Bad Row","instrument_type":"equity","asset_class":"equity",'
        b'"units":"-1","current_price":"100","price_date":"2026-08-19"}]'
    )
    result = parse(payload, FileType.JSON, as_of=AS_OF)
    assert len(result.rows) == 1
    assert result.errors[0]["code"] == "non_positive_units"


def test_an_empty_data_file_is_reported_not_crashed():
    result = parse(
        b"name,units,current_price,price_date\n", FileType.CSV, as_of=AS_OF
    )
    assert result.rows == []
    assert result.errors[0]["code"] == "empty_file"
