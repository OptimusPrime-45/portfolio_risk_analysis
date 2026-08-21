import uuid
from datetime import date, datetime, timezone
from decimal import Decimal
from unittest.mock import AsyncMock, MagicMock, patch
import pytest
from fastapi.testclient import TestClient

from app.main import app
from app.core.security import create_access_token
from app.db.session import get_db
from app.models.instrument import Instrument
from app.models.investor import Investor
from app.models.portfolio import Holding, Portfolio, PortfolioSnapshot
from app.models.user import User

client = TestClient(app)


def test_list_instruments_endpoint():
    user_id = uuid.uuid4()
    mock_user = User(
        id=user_id,
        email="investor@example.com",
        full_name="Investor Demo",
        role="investor",
        is_active=True,
    )
    token = create_access_token(user_id=str(user_id), role="investor")

    mock_inst = Instrument(
        id=uuid.uuid4(),
        name="HDFC Top 100 Fund",
        scheme_code="100033",
        symbol="HDFCTOP100",
        isin="INF179K01BE2",
        instrument_type="mutual_fund",
        asset_class="equity",
        sector="Financials",
        currency="INR",
        is_active=True,
    )

    async def mock_get_db():
        session = AsyncMock()
        user_res = MagicMock()
        user_res.scalar_one_or_none.return_value = mock_user

        count_res = MagicMock()
        count_res.scalar_one.return_value = 1

        inst_res = MagicMock()
        inst_res.scalars.return_value.all.return_value = [mock_inst]

        session.execute = AsyncMock(side_effect=[user_res, count_res, inst_res])
        yield session

    app.dependency_overrides[get_db] = mock_get_db
    try:
        response = client.get(
            "/api/v1/instruments?search=HDFC",
            headers={"Authorization": f"Bearer {token}"},
        )
        assert response.status_code == 200
        data = response.json()
        assert data["total"] == 1
        assert data["items"][0]["name"] == "HDFC Top 100 Fund"
    finally:
        app.dependency_overrides.pop(get_db, None)


def test_create_custom_instrument():
    user_id = uuid.uuid4()
    mock_user = User(
        id=user_id,
        email="investor@example.com",
        full_name="Investor Demo",
        role="investor",
        is_active=True,
    )
    token = create_access_token(user_id=str(user_id), role="investor")

    async def mock_get_db():
        session = AsyncMock()
        user_res = MagicMock()
        user_res.scalar_one_or_none.return_value = mock_user
        session.execute = AsyncMock(return_value=user_res)
        session.commit = AsyncMock()
        session.refresh = AsyncMock()
        yield session

    app.dependency_overrides[get_db] = mock_get_db
    try:
        response = client.post(
            "/api/v1/instruments",
            headers={"Authorization": f"Bearer {token}"},
            json={
                "name": "Custom Gold ETF",
                "symbol": "GOLDBEES",
                "instrument_type": "etf",
                "asset_class": "commodity",
                "sector": "Commodities",
            },
        )
        assert response.status_code == 201
        data = response.json()
        assert data["name"] == "Custom Gold ETF"
        assert data["asset_class"] == "commodity"
    finally:
        app.dependency_overrides.pop(get_db, None)


@patch("app.services.portfolio_service.PortfolioService.update_portfolio_holdings")
def test_put_portfolio_holdings(mock_update_holdings):
    user_id = uuid.uuid4()
    mock_user = User(
        id=user_id,
        email="investor@example.com",
        full_name="Investor Demo",
        role="investor",
        is_active=True,
    )
    token = create_access_token(user_id=str(user_id), role="investor")

    portfolio_id = uuid.uuid4()
    investor_id = uuid.uuid4()
    mock_investor = Investor(
        id=investor_id,
        email="investor@example.com",
        full_name="Investor Demo",
        client_code="DEMO-01",
        is_active=True,
    )
    mock_portfolio = Portfolio(
        id=portfolio_id,
        investor_id=investor_id,
        name="Primary Portfolio",
        is_primary=True,
        investor=mock_investor,
    )

    from app.schemas.portfolio import PortfolioEditResponse

    mock_update_holdings.return_value = PortfolioEditResponse(
        message="Portfolio updated and re-evaluated successfully",
        portfolio_id=portfolio_id,
        snapshot_id=uuid.uuid4(),
        analysis_run_id=uuid.uuid4(),
        total_invested_value=Decimal("500000.00"),
        total_current_value=Decimal("600000.00"),
        total_unrealised_gain=Decimal("100000.00"),
        cash_balance=Decimal("50000.00"),
        holdings_count=2,
        health_score=Decimal("85.00"),
    )

    async def mock_get_db():
        session = AsyncMock()
        user_res = MagicMock()
        user_res.scalar_one_or_none.return_value = mock_user

        pf_res = MagicMock()
        pf_res.scalar_one_or_none.return_value = mock_portfolio

        inv_res = MagicMock()
        inv_res.scalar_one_or_none.return_value = mock_investor

        session.execute = AsyncMock(side_effect=[user_res, pf_res, inv_res, user_res])
        yield session

    app.dependency_overrides[get_db] = mock_get_db
    try:
        response = client.put(
            f"/api/v1/portfolios/{portfolio_id}/holdings",
            headers={"Authorization": f"Bearer {token}"},
            json={
                "holdings": [
                    {
                        "name": "Nifty 50 Index Fund",
                        "scheme_code": "100033",
                        "asset_class": "equity",
                        "units": 1000,
                        "avg_cost_price": 200,
                        "current_price": 250,
                    }
                ],
                "cash_balance": 50000,
            },
        )
        assert response.status_code == 200
        data = response.json()
        assert data["message"] == "Portfolio updated and re-evaluated successfully"
        assert float(data["total_current_value"]) == 600000.0
    finally:
        app.dependency_overrides.pop(get_db, None)
