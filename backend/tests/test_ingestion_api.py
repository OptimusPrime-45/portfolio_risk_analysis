import io
import json
import uuid
from datetime import datetime, timezone
from decimal import Decimal
from unittest.mock import AsyncMock, MagicMock, patch
import pytest
from fastapi.testclient import TestClient

from app.main import app
from app.core.dependencies import get_db, require_investor_access
from app.core.security import create_access_token
from app.models.batch import IngestionJob
from app.models.investor import Investor
from app.models.portfolio import Portfolio, PortfolioSnapshot
from app.models.user import User

client = TestClient(app)


def test_upload_cas_unauthenticated():
    investor_id = uuid.uuid4()
    response = client.post(
        f"/api/v1/investors/{investor_id}/portfolios/upload",
        files={"file": ("holdings.csv", b"name,units,current_price\nHDFC Bank,100,1600\n", "text/csv")},
    )
    assert response.status_code == 401
    assert response.json()["detail"] == "Not authenticated"


def test_upload_cas_csv_success():
    advisor_id = uuid.uuid4()
    mock_advisor = User(
        id=advisor_id,
        email="advisor@example.com",
        full_name="Advisor Test",
        role="advisor",
        is_active=True,
    )
    token = create_access_token(user_id=str(advisor_id), role="advisor")

    investor_id = uuid.uuid4()
    mock_investor = Investor(
        id=investor_id,
        advisor_id=advisor_id,
        client_code="INV-100",
        full_name="Rajesh Sharma",
        risk_category="moderate",
        segment="affluent",
        is_active=True,
    )

    csv_content = (
        "ISIN,scheme_name,units,current_price,avg_cost_price,asset_class,sector\n"
        "INE040A01034,HDFC Bank Ltd,250,1680.00,1400.00,equity,Financial Services\n"
        "INE002A01018,Reliance Industries Ltd,100,2950.00,2600.00,equity,Energy\n"
    ).encode("utf-8")

    job_id = uuid.uuid4()
    snapshot_id = uuid.uuid4()

    mock_job = IngestionJob(
        id=job_id,
        uploaded_by=advisor_id,
        investor_id=investor_id,
        file_name="holdings.csv",
        file_type="csv",
        storage_path="memory://holdings.csv",
        status="success",
        total_rows=2,
        valid_rows=2,
        error_rows=0,
        error_report_json={},
    )
    mock_snapshot = PortfolioSnapshot(
        id=snapshot_id,
        portfolio_id=uuid.uuid4(),
        as_of_date=datetime.now(timezone.utc).date(),
        total_invested_value=Decimal("610000.00"),
        total_current_value=Decimal("715000.00"),
        total_unrealised_gain=Decimal("105000.00"),
        cash_balance=Decimal("0.00"),
        holdings_count=2,
        is_latest=True,
    )

    async def mock_get_db():
        session = AsyncMock()
        mock_user_res = MagicMock()
        mock_user_res.scalar_one_or_none.return_value = mock_advisor
        session.execute = AsyncMock(return_value=mock_user_res)
        yield session

    async def mock_require_investor():
        return mock_investor

    app.dependency_overrides[get_db] = mock_get_db
    app.dependency_overrides[require_investor_access] = mock_require_investor

    try:
        with patch("app.services.ingestion_service.IngestionService.process_cas_upload", new_callable=AsyncMock) as mock_upload:
            mock_upload.return_value = (mock_job, mock_snapshot)

            response = client.post(
                f"/api/v1/investors/{investor_id}/portfolios/upload",
                headers={"Authorization": f"Bearer {token}"},
                files={"file": ("holdings.csv", csv_content, "text/csv")},
            )

            assert response.status_code == 202
            data = response.json()
            assert data["job_id"] == str(job_id)
            assert data["snapshot_id"] == str(snapshot_id)
            assert data["status"] == "success"
            assert data["total_rows"] == 2
            assert data["valid_rows"] == 2
            assert data["error_rows"] == 0
            assert data["errors"] == []
    finally:
        app.dependency_overrides.clear()


def test_upload_cas_json_success():
    advisor_id = uuid.uuid4()
    mock_advisor = User(
        id=advisor_id,
        email="advisor@example.com",
        full_name="Advisor Test",
        role="advisor",
        is_active=True,
    )
    token = create_access_token(user_id=str(advisor_id), role="advisor")

    investor_id = uuid.uuid4()
    mock_investor = Investor(
        id=investor_id,
        advisor_id=advisor_id,
        client_code="INV-100",
        full_name="Rajesh Sharma",
        risk_category="moderate",
        segment="affluent",
        is_active=True,
    )

    json_payload = [
        {
            "isin": "INE040A01034",
            "name": "HDFC Bank Ltd",
            "units": 250,
            "current_price": 1680.00,
            "avg_cost_price": 1400.00,
            "asset_class": "equity",
            "sector": "Financial Services"
        }
    ]
    json_bytes = json.dumps(json_payload).encode("utf-8")

    job_id = uuid.uuid4()
    snapshot_id = uuid.uuid4()

    mock_job = IngestionJob(
        id=job_id,
        uploaded_by=advisor_id,
        investor_id=investor_id,
        file_name="holdings.json",
        file_type="json",
        storage_path="memory://holdings.json",
        status="success",
        total_rows=1,
        valid_rows=1,
        error_rows=0,
        error_report_json={},
    )
    mock_snapshot = PortfolioSnapshot(
        id=snapshot_id,
        portfolio_id=uuid.uuid4(),
        as_of_date=datetime.now(timezone.utc).date(),
        total_invested_value=Decimal("350000.00"),
        total_current_value=Decimal("420000.00"),
        total_unrealised_gain=Decimal("70000.00"),
        cash_balance=Decimal("0.00"),
        holdings_count=1,
        is_latest=True,
    )

    async def mock_get_db():
        session = AsyncMock()
        mock_user_res = MagicMock()
        mock_user_res.scalar_one_or_none.return_value = mock_advisor
        session.execute = AsyncMock(return_value=mock_user_res)
        yield session

    async def mock_require_investor():
        return mock_investor

    app.dependency_overrides[get_db] = mock_get_db
    app.dependency_overrides[require_investor_access] = mock_require_investor

    try:
        with patch("app.services.ingestion_service.IngestionService.process_cas_upload", new_callable=AsyncMock) as mock_upload:
            mock_upload.return_value = (mock_job, mock_snapshot)

            response = client.post(
                f"/api/v1/investors/{investor_id}/portfolios/upload",
                headers={"Authorization": f"Bearer {token}"},
                files={"file": ("holdings.json", json_bytes, "application/json")},
            )

            assert response.status_code == 202
            data = response.json()
            assert data["job_id"] == str(job_id)
            assert data["snapshot_id"] == str(snapshot_id)
            assert data["status"] == "success"
            assert data["total_rows"] == 1
    finally:
        app.dependency_overrides.clear()


def test_ingestion_service_validate_row_and_decimal_cleaning():
    from app.services.ingestion_service import IngestionService

    # 1. Valid row with currency formatting & commas
    valid_row = {
        "isin": "INE040A01034",
        "scheme_name": "HDFC Bank Ltd",
        "units": "250.00",
        "current_price": "₹ 1,680.00",
        "avg_cost_price": "1,400.00",
        "asset_class": "equity",
        "sector": "Financial Services",
    }
    is_valid, data, err = IngestionService._validate_row(valid_row)
    assert is_valid is True
    assert data["units"] == Decimal("250.00")
    assert data["current_price"] == Decimal("1680.00")
    assert data["invested_value"] == Decimal("350000.00")
    assert data["current_value"] == Decimal("420000.00")

    # 2. Invalid row with missing name
    invalid_name_row = {"units": "100", "current_price": "50"}
    is_valid, _, err = IngestionService._validate_row(invalid_name_row)
    assert is_valid is False
    assert "name" in err.lower()

    # 3. Invalid row with negative units
    invalid_units_row = {"scheme_name": "Test", "units": "-5", "current_price": "100"}
    is_valid, _, err = IngestionService._validate_row(invalid_units_row)
    assert is_valid is False
    assert "greater than zero" in err.lower()

