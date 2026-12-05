from __future__ import annotations

from typing import Any

import httpx
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from control_center.config import get_settings
from control_center.models import ModelProfile
from control_center.schemas import ModelProfileRead, ModelProviderPreset
from control_center.services.crypto import decrypt_secret

PRESETS = [
    ModelProviderPreset(
        id="huggingface",
        name="Hugging Face Inference Providers",
        provider="huggingface",
        base_url="https://router.huggingface.co/v1",
        api_mode="chat_completions",
        description="OpenAI-compatible access to Hugging Face routed inference providers.",
        model_placeholder="Qwen/Qwen2.5-Coder-32B-Instruct",
    ),
    ModelProviderPreset(
        id="openai",
        name="OpenAI",
        provider="openai",
        base_url="https://api.openai.com/v1",
        api_mode="responses",
        description="OpenAI Responses or Chat Completions API.",
        model_placeholder="gpt-4.1-mini",
    ),
    ModelProviderPreset(
        id="ollama",
        name="Ollama",
        provider="ollama",
        base_url="http://host.docker.internal:11434",
        api_mode="chat_completions",
        description="Native Ollama endpoint reachable from the PyAgent runtime.",
        model_placeholder="qwen2.5-coder:7b",
    ),
    ModelProviderPreset(
        id="custom",
        name="OpenAI-compatible / vLLM",
        provider="openai_compatible",
        base_url="",
        api_mode="chat_completions",
        description="Any OpenAI-compatible endpoint, including vLLM and private gateways.",
        model_placeholder="model-name",
    ),
]


def explain_provider_error(message: str) -> str:
    if "402" not in message:
        return message
    return (
        message + "\n\nThe model provider returned 402 Payment Required. Check the "
        "account's inference credits/billing. For Hugging Face, if your "
        "organization pays for inference, set the profile's Billing "
        "organization (sent as X-HF-Bill-To)."
    )


def profile_to_read(profile: ModelProfile) -> ModelProfileRead:
    return ModelProfileRead(
        id=profile.id,
        name=profile.name,
        provider=profile.provider,
        model=profile.model,
        base_url=profile.base_url,
        billing_organization=profile.billing_organization,
        api_mode=profile.api_mode,
        headers=profile.headers,
        generation=profile.generation,
        is_default=profile.is_default,
        is_active=profile.is_active,
        has_api_key=bool(profile.api_key_ciphertext),
        created_at=profile.created_at,
        updated_at=profile.updated_at,
    )


def pyagent_profile_payload(profile: ModelProfile) -> dict[str, Any]:
    provider = profile.provider
    if provider == "huggingface":
        provider = "openai_compatible"
    headers = dict(profile.headers)
    if profile.billing_organization:
        headers["X-HF-Bill-To"] = profile.billing_organization
    payload: dict[str, Any] = {
        "name": profile.name,
        "provider": provider,
        "model": profile.model,
        "api_mode": profile.api_mode,
        "headers": headers,
        "generation": profile.generation,
    }
    if profile.base_url:
        payload["base_url"] = profile.base_url
    payload["api_key"] = (
        decrypt_secret(
            profile.api_key_ciphertext) if profile.api_key_ciphertext else None
    )
    return payload


def pyagent_update_payload(profile: ModelProfile) -> dict[str, Any]:
    """Build a PyAgent ProfileUpdateRequest body.

    PyAgent forbids the profile name on update and treats headers as a complete
    replacement mapping. The name belongs only in the create payload.
    """
    return {key: value for key, value in pyagent_profile_payload(profile).items() if key != "name"}


async def sync_profile_to_pyagent(
    profile: ModelProfile,
    *,
    base_url: str | None = None,
) -> dict[str, Any]:
    settings = get_settings()
    target = (base_url or settings.pyagent_base_url).rstrip("/")
    payload = pyagent_profile_payload(profile)
    async with httpx.AsyncClient(base_url=target, timeout=30) as client:
        existing = await client.get(f"/profiles/{profile.name}")
        if existing.status_code == 404:
            response = await client.post(
                "/profiles",
                json={**payload, "make_default": profile.is_default},
            )
        elif existing.status_code == 200:
            response = await client.put(
                f"/profiles/{profile.name}",
                json=pyagent_update_payload(profile),
            )
        else:
            existing.raise_for_status()
            raise RuntimeError("Unexpected PyAgent profile response")
        if response.status_code >= 400:
            raise RuntimeError(
                f"PyAgent profile sync failed ({response.status_code}): {response.text[:1000]}"
            )
        if profile.is_default:
            default_response = await client.post(
                f"/profiles/{profile.name}/default",
                json={},
            )
            default_response.raise_for_status()
        return response.json()


async def delete_pyagent_profile(
    profile: ModelProfile,
    *,
    base_url: str | None = None,
) -> None:
    settings = get_settings()
    target = (base_url or settings.pyagent_base_url).rstrip("/")
    async with httpx.AsyncClient(base_url=target, timeout=30) as client:
        listing = await client.get("/profiles")
        if listing.status_code >= 400:
            return
        payload = listing.json()
        names = [
            item.get("name")
            for item in payload.get("profiles", [])
            if item.get("name") != profile.name
        ]
        if payload.get("default_profile") == profile.name:
            if not names:
                return
            await client.post(f"/profiles/{names[0]}/default", json={})
        response = await client.delete(f"/profiles/{profile.name}")
        if response.status_code not in {200, 404}:
            response.raise_for_status()


async def discover_profile_models(
    profile: ModelProfile,
    *,
    base_url: str | None = None,
) -> list[str]:
    await sync_profile_to_pyagent(profile, base_url=base_url)
    settings = get_settings()
    target = (base_url or settings.pyagent_base_url).rstrip("/")
    async with httpx.AsyncClient(base_url=target, timeout=60) as client:
        response = await client.get(f"/profiles/{profile.name}/models")
        if response.status_code >= 400:
            raise RuntimeError(
                explain_provider_error(
                    f"Model discovery failed ({response.status_code}): {response.text[:1000]}"
                )
            )
        payload = response.json()
    models = payload.get(
        "models", payload if isinstance(payload, list) else [])
    names: list[str] = []
    for item in models:
        if isinstance(item, str):
            names.append(item)
        elif isinstance(item, dict) and item.get("id"):
            names.append(str(item["id"]))
    return names


async def get_profile_by_name(
    session: AsyncSession,
    workspace_id,
    name: str,
) -> ModelProfile | None:
    return await session.scalar(
        select(ModelProfile).where(
            ModelProfile.workspace_id == workspace_id,
            ModelProfile.name == name,
        )
    )
