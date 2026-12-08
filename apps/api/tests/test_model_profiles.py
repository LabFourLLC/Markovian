from __future__ import annotations

import json
import uuid
from pathlib import Path

import httpx
import pytest

from control_center.agents.runtime import PyAgentRuntime
from control_center.models import AgentDefinition, ModelProfile
from control_center.services.crypto import decrypt_secret, encrypt_secret
from control_center.services.model_profiles import (
    pyagent_profile_payload,
    pyagent_update_payload,
)


def test_secret_encryption_round_trip() -> None:
    ciphertext = encrypt_secret("hf_test_token")
    assert ciphertext != "hf_test_token"
    assert decrypt_secret(ciphertext) == "hf_test_token"


@pytest.mark.asyncio
async def test_model_profile_crud_and_agent_assignment(client, session_factory) -> None:
    presets = (await client.get("/api/v1/model-providers/presets")).json()
    assert any(preset["id"] == "huggingface" for preset in presets)

    created_response = await client.post(
        "/api/v1/model-profiles",
        json={
            "name": "hf-inference",
            "provider": "huggingface",
            "model": "Qwen/Qwen2.5-Coder-32B-Instruct",
            "base_url": "https://router.huggingface.co/v1",
            "billing_organization": "my-org",
            "api_mode": "chat_completions",
            "api_key": "hf_secret_token",
            "is_default": True,
        },
    )
    assert created_response.status_code == 201, created_response.text
    created = created_response.json()
    assert created["has_api_key"] is True
    assert created["billing_organization"] == "my-org"
    assert "api_key" not in created
    assert "hf_secret_token" not in created_response.text

    async with session_factory() as session:
        stored = await session.get(ModelProfile, uuid.UUID(created["id"]))
        payload = pyagent_profile_payload(stored)
        assert payload["headers"]["X-HF-Bill-To"] == "my-org"
        update_payload = pyagent_update_payload(stored)
        assert "name" not in update_payload
        assert update_payload["headers"]["X-HF-Bill-To"] == "my-org"

    assigned = await client.put(
        "/api/v1/agents/project-planner/model-profile",
        json={"profile_name": "hf-inference"},
    )
    assert assigned.status_code == 200
    agent = (await client.get("/api/v1/agents/project-planner")).json()
    assert agent["model_profile"] == "hf-inference"

    updated_response = await client.patch(
        f"/api/v1/model-profiles/{created['id']}",
        json={"api_key": None},
    )
    assert updated_response.status_code == 200
    assert updated_response.json()["has_api_key"] is False

    deleted = await client.delete(f"/api/v1/model-profiles/{created['id']}")
    assert deleted.status_code == 204
    agent_after_delete = (await client.get("/api/v1/agents/project-planner")).json()
    assert agent_after_delete["model_profile"] is None
    assert agent_after_delete["model_override"] is None


@pytest.mark.asyncio
async def test_multiple_profiles_can_share_a_provider(client) -> None:
    base = {
        "provider": "huggingface",
        "model": "Qwen/Qwen2.5-Coder-32B-Instruct",
        "base_url": "https://router.huggingface.co/v1",
        "api_mode": "chat_completions",
        "api_key": "hf_secret_token",
        "is_default": True,
    }
    first = await client.post("/api/v1/model-profiles", json={**base, "name": "hf-inference"})
    assert first.status_code == 201, first.text

    second = await client.post(
        "/api/v1/model-profiles",
        json={**base, "name": "hf-inference-2", "model": "Qwen/Qwen2.5-Coder-7B-Instruct"},
    )
    assert second.status_code == 201, second.text
    assert second.json()["provider"] == "huggingface"

    duplicate = await client.post("/api/v1/model-profiles", json={**base, "name": "hf-inference"})
    assert duplicate.status_code == 409
    assert duplicate.json()["detail"] == "Profile name already exists"

    invalid = await client.post("/api/v1/model-profiles", json={**base, "name": "HF Inference 2"})
    assert invalid.status_code == 422
    assert any(item.get("loc", [])[-1] == "name" for item in invalid.json()["detail"])


@pytest.mark.asyncio
async def test_agent_model_override_assignment_and_cleanup(client) -> None:
    created = await client.post(
        "/api/v1/model-profiles",
        json={
            "name": "hf-inference",
            "provider": "huggingface",
            "model": "Qwen/Qwen2.5-Coder-32B-Instruct",
            "base_url": "https://router.huggingface.co/v1",
            "api_mode": "chat_completions",
            "api_key": "hf_secret_token",
            "is_default": True,
        },
    )
    assert created.status_code == 201, created.text

    assigned = await client.put(
        "/api/v1/agents/software-engineer/model-profile",
        json={
            "profile_name": "hf-inference",
            "model_override": "Qwen/Qwen2.5-Coder-7B-Instruct",
        },
    )
    assert assigned.status_code == 200, assigned.text
    assert assigned.json() == {
        "profile_name": "hf-inference",
        "model_override": "Qwen/Qwen2.5-Coder-7B-Instruct",
    }

    agent = (await client.get("/api/v1/agents/software-engineer")).json()
    assert agent["model_profile"] == "hf-inference"
    assert agent["model_override"] == "Qwen/Qwen2.5-Coder-7B-Instruct"

    blank = await client.put(
        "/api/v1/agents/software-engineer/model-profile",
        json={"profile_name": "hf-inference", "model_override": "   "},
    )
    assert blank.status_code == 200
    assert blank.json()["model_override"] is None

    await client.put(
        "/api/v1/agents/software-engineer/model-profile",
        json={
            "profile_name": "hf-inference",
            "model_override": "Qwen/Qwen2.5-Coder-7B-Instruct",
        },
    )
    deleted = await client.delete(f"/api/v1/model-profiles/{created.json()['id']}")
    assert deleted.status_code == 204

    after_delete = (await client.get("/api/v1/agents/software-engineer")).json()
    assert after_delete["model_profile"] is None
    assert after_delete["model_override"] is None


@pytest.mark.asyncio
async def test_pyagent_agent_payload_includes_model_override() -> None:
    captured: dict = {}

    def handler(request: httpx.Request) -> httpx.Response:
        if request.method == "GET":
            return httpx.Response(404, json={"detail": "not found"})
        captured.update(json.loads(request.content))
        return httpx.Response(201, json={"revision": 1})

    transport = httpx.MockTransport(handler)
    async with httpx.AsyncClient(transport=transport, base_url="http://pyagent") as client:
        runtime = PyAgentRuntime(base_url="http://pyagent")
        definition = AgentDefinition(
            slug="software-engineer",
            revision=1,
            name="Software Engineer",
            description="",
            system_prompt="Implement approved plans.",
            model_profile="hf-inference",
            model_override="Qwen/Qwen2.5-Coder-7B-Instruct",
            allowed_tools=[],
            skills=[],
            max_iterations=-1,
            approval_policy={},
            is_active=True,
        )
        revision = await runtime._ensure_agent(client, definition, Path("/tmp"))

    assert revision == 1
    assert captured["profile"] == "hf-inference"
    assert captured["model"] == "Qwen/Qwen2.5-Coder-7B-Instruct"
