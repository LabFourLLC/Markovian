from __future__ import annotations

import uuid

import pytest

from control_center.models import ModelProfile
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
