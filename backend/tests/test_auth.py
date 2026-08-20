import pytest
import uuid
from unittest.mock import AsyncMock, MagicMock, patch
from fastapi.testclient import TestClient

from app.main import app
from app.core.security import create_access_token, decode_token
from app.schemas.auth import LoginResponse, UserResponse
from app.models.user import User
from app.db.session import get_db

client = TestClient(app)


def test_token_creation_and_decoding():
    user_id = str(uuid.uuid4())
    token = create_access_token(user_id=user_id, role="advisor")
    payload = decode_token(token)

    assert payload["sub"] == user_id
    assert payload["role"] == "advisor"
    assert payload["type"] == "access"


def test_login_response_schema():
    user_data = UserResponse(
        id=uuid.uuid4(),
        email="test@example.com",
        full_name="Test User",
        role="advisor",
    )

    response = LoginResponse(
        user=user_data,
        access_token="mock_token_123",
        token_type="bearer",
    )

    assert response.access_token == "mock_token_123"
    assert response.token_type == "bearer"
    assert response.user.email == "test@example.com"


def test_login_endpoint_returns_access_token():
    mock_user = User(
        id=uuid.uuid4(),
        email="advisor@example.com",
        full_name="Advisor Test",
        role="advisor",
        is_active=True,
    )
    mock_token = "mocked.jwt.token"

    async def mock_get_db():
        yield AsyncMock()

    app.dependency_overrides[get_db] = mock_get_db

    try:
        with patch("app.services.auth_service.AuthService.authenticate", new_callable=AsyncMock) as mock_auth:
            mock_auth.return_value = (mock_user, mock_token)

            response = client.post(
                "/api/v1/auth/login",
                json={"email": "advisor@example.com", "password": "Password123!"},
            )

            assert response.status_code == 200
            data = response.json()
            assert "access_token" in data
            assert data["access_token"] == mock_token
            assert data["token_type"] == "bearer"
            assert data["user"]["email"] == "advisor@example.com"
    finally:
        app.dependency_overrides.clear()


def test_me_endpoint_authenticated():
    mock_user = User(
        id=uuid.uuid4(),
        email="advisor@example.com",
        full_name="Advisor Test",
        role="advisor",
        is_active=True,
    )
    token = create_access_token(user_id=str(mock_user.id), role="advisor")

    async def mock_get_db():
        session = AsyncMock()
        mock_result = MagicMock()
        mock_result.scalar_one_or_none.return_value = mock_user
        session.execute = AsyncMock(return_value=mock_result)
        yield session

    app.dependency_overrides[get_db] = mock_get_db
    try:
        response = client.get(
            "/api/v1/auth/me",
            headers={"Authorization": f"Bearer {token}"},
        )
        assert response.status_code == 200
        data = response.json()
        assert data["email"] == "advisor@example.com"
        assert data["role"] == "advisor"
        assert data["full_name"] == "Advisor Test"
    finally:
        app.dependency_overrides.clear()

