from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from control_center.api.deps import ContextDep, SessionDep, require_roles
from control_center.models import AgentDefinition, ModelProfile
from control_center.schemas import (
    AgentModelAssignment,
    ModelProfileCreate,
    ModelProfileRead,
    ModelProfileTestRead,
    ModelProfileUpdate,
    ModelProviderPreset,
)
from control_center.services.crypto import encrypt_secret
from control_center.services.model_profiles import (
    PRESETS,
    delete_pyagent_profile,
    discover_profile_models,
    profile_to_read,
    sync_profile_to_pyagent,
)

router = APIRouter(tags=["model-providers"])
write_access = [Depends(require_roles("owner", "admin"))]


async def _get_profile(
    session: SessionDep,
    workspace_id: uuid.UUID,
    profile_id: uuid.UUID,
) -> ModelProfile:
    profile = await session.scalar(
        select(ModelProfile).where(
            ModelProfile.id == profile_id,
            ModelProfile.workspace_id == workspace_id,
        )
    )
    if profile is None:
        raise HTTPException(status_code=404, detail="Model profile not found")
    return profile


async def _clear_default(session: SessionDep, workspace_id: uuid.UUID) -> None:
    profiles = (
        await session.scalars(
            select(ModelProfile).where(
                ModelProfile.workspace_id == workspace_id,
                ModelProfile.is_default.is_(True),
            )
        )
    ).all()
    for profile in profiles:
        profile.is_default = False


@router.get("/model-providers/presets", response_model=list[ModelProviderPreset])
async def list_presets() -> list[ModelProviderPreset]:
    return PRESETS


@router.get("/model-profiles", response_model=list[ModelProfileRead])
async def list_profiles(
    session: SessionDep,
    context: ContextDep,
) -> list[ModelProfileRead]:
    profiles = (
        await session.scalars(
            select(ModelProfile)
            .where(ModelProfile.workspace_id == context.workspace_id)
            .order_by(ModelProfile.created_at)
        )
    ).all()
    return [profile_to_read(profile) for profile in profiles]


@router.post(
    "/model-profiles",
    response_model=ModelProfileRead,
    status_code=status.HTTP_201_CREATED,
    dependencies=write_access,
)
async def create_profile(
    payload: ModelProfileCreate,
    session: SessionDep,
    context: ContextDep,
) -> ModelProfileRead:
    if payload.is_default:
        await _clear_default(session, context.workspace_id)
    profile = ModelProfile(
        workspace_id=context.workspace_id,
        name=payload.name,
        provider=payload.provider,
        model=payload.model,
        base_url=payload.base_url,
        billing_organization=payload.billing_organization,
        api_mode=payload.api_mode,
        api_key_ciphertext=encrypt_secret(
            payload.api_key) if payload.api_key else None,
        headers=payload.headers,
        generation=payload.generation,
        is_default=payload.is_default,
    )
    session.add(profile)
    try:
        await session.commit()
    except IntegrityError as exc:
        await session.rollback()
        raise HTTPException(
            status_code=409, detail="Profile name already exists") from exc
    await session.refresh(profile)
    return profile_to_read(profile)


@router.patch(
    "/model-profiles/{profile_id}",
    response_model=ModelProfileRead,
    dependencies=write_access,
)
async def update_profile(
    profile_id: uuid.UUID,
    payload: ModelProfileUpdate,
    session: SessionDep,
    context: ContextDep,
) -> ModelProfileRead:
    profile = await _get_profile(session, context.workspace_id, profile_id)
    changes = payload.model_dump(exclude_unset=True)
    if changes.get("is_default") is True:
        await _clear_default(session, context.workspace_id)
    if "api_key" in changes:
        api_key = changes.pop("api_key")
        profile.api_key_ciphertext = encrypt_secret(
            api_key) if api_key else None
    for key, value in changes.items():
        setattr(profile, key, value)
    await session.commit()
    await session.refresh(profile)
    return profile_to_read(profile)


@router.delete(
    "/model-profiles/{profile_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    dependencies=write_access,
)
async def delete_profile(
    profile_id: uuid.UUID,
    session: SessionDep,
    context: ContextDep,
) -> None:
    profile = await _get_profile(session, context.workspace_id, profile_id)
    assignments = (
        await session.scalars(
            select(AgentDefinition).where(
                AgentDefinition.workspace_id == context.workspace_id,
                AgentDefinition.model_profile == profile.name,
            )
        )
    ).all()
    for definition in assignments:
        definition.model_profile = None
        definition.model_override = None
    await session.delete(profile)
    await session.commit()
    try:
        await delete_pyagent_profile(profile)
    except Exception:
        # The application profile is already deleted. A stale runtime profile
        # will be updated or replaced if the same name is created again.
        pass


@router.post(
    "/model-profiles/{profile_id}/default",
    response_model=ModelProfileRead,
    dependencies=write_access,
)
async def make_default(
    profile_id: uuid.UUID,
    session: SessionDep,
    context: ContextDep,
) -> ModelProfileRead:
    profile = await _get_profile(session, context.workspace_id, profile_id)
    await _clear_default(session, context.workspace_id)
    profile.is_default = True
    await session.commit()
    await session.refresh(profile)
    return profile_to_read(profile)


@router.post(
    "/model-profiles/{profile_id}/test",
    response_model=ModelProfileTestRead,
    dependencies=write_access,
)
async def test_profile(
    profile_id: uuid.UUID,
    session: SessionDep,
    context: ContextDep,
) -> ModelProfileTestRead:
    profile = await _get_profile(session, context.workspace_id, profile_id)
    try:
        models = await discover_profile_models(profile)
        return ModelProfileTestRead(ok=True, models=models)
    except Exception as exc:
        return ModelProfileTestRead(ok=False, error=str(exc)[:2000])


@router.post(
    "/model-profiles/{profile_id}/sync",
    response_model=ModelProfileTestRead,
    dependencies=write_access,
)
async def sync_profile(
    profile_id: uuid.UUID,
    session: SessionDep,
    context: ContextDep,
) -> ModelProfileTestRead:
    profile = await _get_profile(session, context.workspace_id, profile_id)
    try:
        await sync_profile_to_pyagent(profile)
        return ModelProfileTestRead(ok=True)
    except Exception as exc:
        return ModelProfileTestRead(ok=False, error=str(exc)[:2000])


@router.put(
    "/agents/{slug}/model-profile",
    response_model=AgentModelAssignment,
    dependencies=write_access,
)
async def assign_agent_model(
    slug: str,
    payload: AgentModelAssignment,
    session: SessionDep,
    context: ContextDep,
) -> AgentModelAssignment:
    definition = await session.scalar(
        select(AgentDefinition)
        .where(
            AgentDefinition.workspace_id == context.workspace_id,
            AgentDefinition.slug == slug,
        )
        .order_by(AgentDefinition.revision.desc())
        .limit(1)
    )
    if definition is None:
        raise HTTPException(status_code=404, detail="Agent not found")
    if payload.profile_name is not None:
        profile = await session.scalar(
            select(ModelProfile).where(
                ModelProfile.workspace_id == context.workspace_id,
                ModelProfile.name == payload.profile_name,
            )
        )
        if profile is None:
            raise HTTPException(
                status_code=404, detail="Model profile not found")
    definition.model_profile = payload.profile_name
    definition.model_override = payload.model_override
    await session.commit()
    return AgentModelAssignment(
        profile_name=definition.model_profile,
        model_override=definition.model_override,
    )
