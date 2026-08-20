"""Auth, role and ownership enforcement at the API boundary."""
from __future__ import annotations

import pytest

from tests.conftest import PASSWORD, auth


async def test_login_issues_a_jwt_pair(client, fx):
    response = await client.post(
        "/auth/login", json={"email": fx.advisor.email, "password": PASSWORD}
    )
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["token_type"] == "bearer"
    assert body["access_token"] and body["refresh_token"]
    assert body["access_token"].count(".") == 2  # a real JWT, not a stub
    assert body["user"]["email"] == fx.advisor.email
    assert body["user"]["role"] == "advisor"


async def test_login_rejects_a_wrong_password(client, fx):
    response = await client.post(
        "/auth/login", json={"email": fx.advisor.email, "password": "nope"}
    )
    assert response.status_code == 401
    # The message must not distinguish "no such user" from "wrong password".
    assert "Incorrect email or password" in response.json()["error"]["message"]


async def test_me_reflects_the_role_and_delegation_flag(client, fx, advisor_token, admin_token):
    advisor = await client.get("/auth/me", headers=auth(advisor_token))
    assert advisor.status_code == 200, advisor.text
    body = advisor.json()
    assert body["role"] == "advisor"
    assert body["user"]["id"] == str(fx.advisor.id)
    assert body["can_override_thresholds"] is True  # fixture grants delegation
    assert body["user"]["advisor_profile"]["employee_code"]

    admin = await client.get("/auth/me", headers=auth(admin_token))
    assert admin.status_code == 200
    assert admin.json()["role"] == "admin"
    assert admin.json()["can_override_thresholds"] is True


async def test_me_requires_authentication(client, fx):
    assert (await client.get("/auth/me")).status_code == 401


async def test_refresh_rotates_the_pair(client, fx):
    login = await client.post(
        "/auth/login", json={"email": fx.advisor.email, "password": PASSWORD}
    )
    refresh_token = login.json()["refresh_token"]
    response = await client.post("/auth/refresh", json={"refresh_token": refresh_token})
    assert response.status_code == 200, response.text
    assert response.json()["refresh_token"]
    assert response.json()["user"]["id"] == str(fx.advisor.id)


async def test_an_access_token_cannot_be_used_to_refresh(client, fx, advisor_token):
    response = await client.post("/auth/refresh", json={"refresh_token": advisor_token})
    assert response.status_code == 401


async def test_advisor_sees_only_their_own_book(client, fx, advisor_token):
    response = await client.get("/investors", headers=auth(advisor_token))
    assert response.status_code == 200, response.text
    ids = {row["id"] for row in response.json()["items"]}
    assert str(fx.investor.id) in ids
    assert str(fx.other_investor.id) not in ids


async def test_foreign_investor_is_404_not_403(client, fx, advisor_token):
    """docs/architecture.md 4.7: a 403 would confirm the client code exists."""
    response = await client.get(
        f"/investors/{fx.other_investor.id}", headers=auth(advisor_token)
    )
    assert response.status_code == 404, response.text
    assert response.json()["error"]["code"] == "not_found"


async def test_admin_reads_across_the_firm(client, fx, admin_token):
    response = await client.get(
        f"/investors/{fx.other_investor.id}", headers=auth(admin_token)
    )
    assert response.status_code == 200, response.text


async def test_advisor_is_403_on_an_admin_only_route(client, fx, advisor_token):
    response = await client.get("/admin/rules", headers=auth(advisor_token))
    assert response.status_code == 403, response.text
    assert response.json()["error"]["code"] == "permission_denied"


async def test_advisor_cannot_file_a_client_into_another_book(client, fx, advisor_token):
    response = await client.post(
        "/investors",
        headers=auth(advisor_token),
        json={
            "client_code": f"X-{fx.investor.client_code}",
            "full_name": "Someone Else",
            "age_band": "30-45",
            "risk_category": "moderate",
            "segment": "mass",
            "advisor_id": str(fx.other_advisor.id),
        },
    )
    assert response.status_code == 422, response.text


async def test_create_and_patch_an_investor(client, fx, advisor_token):
    created = await client.post(
        "/investors",
        headers=auth(advisor_token),
        json={
            "client_code": f"NEW-{fx.investor.client_code}",
            "full_name": "Priya New",
            "age_band": "30-45",
            "risk_category": "conservative",
            "segment": "mass",
        },
    )
    assert created.status_code == 201, created.text
    investor_id = created.json()["id"]
    fx.investor_ids.append(__import__("uuid").UUID(investor_id))

    patched = await client.patch(
        f"/investors/{investor_id}",
        headers=auth(advisor_token),
        json={"risk_category": "aggressive", "segment": "HNI"},
    )
    assert patched.status_code == 200, patched.text
    assert patched.json()["risk_category"] == "aggressive"
    assert patched.json()["segment"] == "HNI"
