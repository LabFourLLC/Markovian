from __future__ import annotations

import os
from collections.abc import AsyncIterator

import pytest
import pytest_asyncio
from httpx import ASGITransport, AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.pool import StaticPool

from control_center.config import get_settings
from control_center.db import get_session
from control_center.main import app
from control_center.models import Base
from control_center.services.tenancy import ensure_seed_data


@pytest_asyncio.fixture
async def auth_client() -> AsyncIterator[AsyncClient]:
    os.environ["AUTH_MODE"] = "authenticated"
    get_settings.cache_clear()
    engine = create_async_engine(
        "sqlite+aiosqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    async with engine.begin() as connection:
        await connection.run_sync(Base.metadata.create_all)
    factory = async_sessionmaker(
        engine, expire_on_commit=False, class_=AsyncSession)
    async with factory() as session:
        await ensure_seed_data(session)

    async def override_session() -> AsyncIterator[AsyncSession]:
        async with factory() as session:
            yield session

    app.dependency_overrides[get_session] = override_session
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        yield client
    app.dependency_overrides.clear()
    await engine.dispose()
    os.environ["AUTH_MODE"] = "development"
    get_settings.cache_clear()


@pytest.mark.asyncio
async def test_local_setup_login_logout_and_team_user(auth_client) -> None:
    config = (await auth_client.get("/api/v1/auth/config")).json()
    assert config["mode"] == "authenticated"
    assert config["setup_required"] is True
    assert config["local_enabled"] is True

    setup = await auth_client.post(
        "/api/v1/auth/setup",
        json={
            "email": "Owner@Example.com",
            "password": "a-secure-password",
            "display_name": "Workspace Owner",
        },
    )
    assert setup.status_code == 200, setup.text
    assert setup.json()["email"] == "owner@example.com"
    assert setup.json()["role"] == "owner"

    me = await auth_client.get("/api/v1/auth/me")
    assert me.status_code == 200
    assert me.json()["display_name"] == "Workspace Owner"

    created = await auth_client.post(
        "/api/v1/users",
        json={
            "email": "member@example.com",
            "password": "another-secure-password",
            "display_name": "Team Member",
            "role": "member",
        },
    )
    assert created.status_code == 201, created.text
    assert created.json()["role"] == "member"

    logout = await auth_client.post("/api/v1/auth/logout")
    assert logout.status_code == 204
    assert (await auth_client.get("/api/v1/auth/me")).status_code == 401

    bad_login = await auth_client.post(
        "/api/v1/auth/login",
        json={"email": "member@example.com", "password": "wrong-password"},
    )
    assert bad_login.status_code == 401

    login = await auth_client.post(
        "/api/v1/auth/login",
        json={"email": "member@example.com",
              "password": "another-secure-password"},
    )
    assert login.status_code == 200, login.text
    assert login.json()["role"] == "member"

    forbidden = await auth_client.get("/api/v1/users")
    assert forbidden.status_code == 403


@pytest.mark.asyncio
async def test_password_change_revokes_other_sessions(auth_client) -> None:
    await auth_client.post(
        "/api/v1/auth/setup",
        json={
            "email": "owner@example.com",
            "password": "original-secure-password",
            "display_name": "Owner",
        },
    )
    changed = await auth_client.post(
        "/api/v1/auth/change-password",
        json={
            "current_password": "original-secure-password",
            "new_password": "new-secure-password",
        },
    )
    assert changed.status_code == 204, changed.text

    await auth_client.post("/api/v1/auth/logout")
    old_login = await auth_client.post(
        "/api/v1/auth/login",
        json={"email": "owner@example.com",
              "password": "original-secure-password"},
    )
    assert old_login.status_code == 401
    new_login = await auth_client.post(
        "/api/v1/auth/login",
        json={"email": "owner@example.com", "password": "new-secure-password"},
    )
    assert new_login.status_code == 200
