from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta

import pytest

from control_center.agents.runtime import FakeAgentRuntime
from control_center.config import get_settings
from control_center.models import AuthSession, WebhookDelivery
from control_center.rate_limit import SlidingWindowLimiter, rate_limit_for_path
from control_center.services.retention import prune_retention
from control_center.worker import RunWorker


@pytest.mark.asyncio
async def test_run_usage_is_aggregated_and_exposed(client, session_factory) -> None:
    project = (
        await client.post(
            "/api/v1/projects",
            json={"key": "USE", "name": "Usage", "description": ""},
        )
    ).json()
    run = (
        await client.post(
            "/api/v1/agent-runs",
            json={
                "agent_slug": "project-planner",
                "project_id": project["id"],
                "mode": "plan",
                "prompt": "Measure usage.",
            },
        )
    ).json()
    assert run["budget"] == {"max_total_tokens": 0, "max_cost_usd": 0}

    worker = RunWorker(runtime=FakeAgentRuntime(), session_factory=session_factory)
    await worker.execute(uuid.UUID(run["id"]))

    completed = (await client.get(f"/api/v1/agent-runs/{run['id']}")).json()
    assert completed["status"] == "succeeded"
    assert completed["usage"]["total_tokens"] == 165
    assert completed["usage"]["llm_calls"] == 1

    usage = (await client.get(f"/api/v1/agent-runs/{run['id']}/usage")).json()
    assert len(usage) == 1
    assert usage[0]["prompt_tokens"] == 120
    assert usage[0]["completion_tokens"] == 45


@pytest.mark.asyncio
async def test_run_usage_records_agent_model_override(client, session_factory) -> None:
    profile = (
        await client.post(
            "/api/v1/model-profiles",
            json={
                "name": "usage-profile",
                "provider": "huggingface",
                "model": "profile-default-model",
                "base_url": "https://router.huggingface.co/v1",
                "api_mode": "chat_completions",
                "api_key": "hf_test_token",
                "is_default": True,
            },
        )
    ).json()
    assigned = await client.put(
        "/api/v1/agents/project-planner/model-profile",
        json={
            "profile_name": profile["name"],
            "model_override": "agent-override-model",
        },
    )
    assert assigned.status_code == 200, assigned.text

    project = (
        await client.post(
            "/api/v1/projects",
            json={"key": "OVR", "name": "Override", "description": ""},
        )
    ).json()
    run = (
        await client.post(
            "/api/v1/agent-runs",
            json={
                "agent_slug": "project-planner",
                "project_id": project["id"],
                "mode": "plan",
                "prompt": "Measure the overridden model.",
            },
        )
    ).json()

    worker = RunWorker(runtime=FakeAgentRuntime(), session_factory=session_factory)
    await worker.execute(uuid.UUID(run["id"]))

    usage = (await client.get(f"/api/v1/agent-runs/{run['id']}/usage")).json()
    assert len(usage) == 1
    assert usage[0]["model"] == "agent-override-model"


@pytest.mark.asyncio
async def test_run_budget_stops_execution_and_preserves_usage(client, session_factory) -> None:
    project = (
        await client.post(
            "/api/v1/projects",
            json={"key": "BUD", "name": "Budget", "description": ""},
        )
    ).json()
    run = (
        await client.post(
            "/api/v1/agent-runs",
            json={
                "agent_slug": "project-planner",
                "project_id": project["id"],
                "mode": "plan",
                "prompt": "Stop over budget.",
                "budget": {"max_total_tokens": 100},
            },
        )
    ).json()
    worker = RunWorker(runtime=FakeAgentRuntime(), session_factory=session_factory)
    await worker.execute(uuid.UUID(run["id"]))

    completed = (await client.get(f"/api/v1/agent-runs/{run['id']}")).json()
    assert completed["status"] == "failed"
    assert "budget exceeded" in completed["error"]
    assert completed["usage"]["total_tokens"] == 165


@pytest.mark.asyncio
async def test_sliding_window_rate_limiter() -> None:
    now = 100.0
    limiter = SlidingWindowLimiter(clock=lambda: now)
    assert await limiter.allow("client", limit=2)
    assert await limiter.allow("client", limit=2)
    assert not await limiter.allow("client", limit=2)
    now += 61
    assert await limiter.allow("client", limit=2)


def test_session_reads_do_not_use_the_login_rate_limit() -> None:
    settings = get_settings()
    assert rate_limit_for_path("/api/v1/auth/login", settings) == (
        "auth",
        settings.rate_limit_auth_per_minute,
    )
    assert rate_limit_for_path("/api/v1/auth/oidc/callback", settings) == (
        "auth",
        settings.rate_limit_auth_per_minute,
    )
    assert rate_limit_for_path("/api/v1/auth/me", settings) == (
        "api",
        settings.rate_limit_api_per_minute,
    )
    assert rate_limit_for_path("/api/v1/auth/config", settings) == (
        "api",
        settings.rate_limit_api_per_minute,
    )


@pytest.mark.asyncio
async def test_retention_prunes_expired_records(session_factory) -> None:
    old = datetime.now(UTC) - timedelta(days=365)
    async with session_factory() as session:
        session.add(
            WebhookDelivery(
                provider="github",
                delivery_id=f"old-{uuid.uuid4()}",
                event="push",
                status="processed",
                received_at=old,
            )
        )
        session.add(
            AuthSession(
                user_id=uuid.uuid4(),
                token_hash=uuid.uuid4().hex * 2,
                expires_at=old,
            )
        )
        await session.commit()
        removed = await prune_retention(session, now=datetime.now(UTC))
        await session.commit()
        assert removed["webhook_deliveries"] >= 1
        assert removed["expired_sessions"] >= 1
