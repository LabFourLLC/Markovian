from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, HTTPException, Response, status
from sqlalchemy import func, select

from control_center.api.deps import ContextDep, SessionDep, require_roles
from control_center.models import Membership, User
from control_center.schemas import (
    PasswordResetRequest,
    TeamMemberRead,
    UserCreateRequest,
    UserUpdateRequest,
)
from control_center.services.auth import (
    create_local_user,
    hash_password,
    revoke_user_sessions,
)

router = APIRouter(
    prefix="/users",
    tags=["users"],
    dependencies=[Depends(require_roles("owner", "admin"))],
)


async def _member_read(session: SessionDep, user: User, membership: Membership) -> TeamMemberRead:
    return TeamMemberRead(
        id=user.id,
        email=user.email,
        display_name=user.display_name,
        is_active=user.is_active,
        last_login_at=user.last_login_at,
        created_at=user.created_at,
        role=membership.role,
    )


async def _get_member(
    session: SessionDep,
    workspace_id: uuid.UUID,
    user_id: uuid.UUID,
) -> tuple[User, Membership]:
    row = await session.execute(
        select(User, Membership)
        .join(Membership, Membership.user_id == User.id)
        .where(
            User.id == user_id,
            Membership.workspace_id == workspace_id,
        )
    )
    result = row.first()
    if result is None:
        raise HTTPException(status_code=404, detail="User not found")
    return result[0], result[1]


async def _owner_count(session: SessionDep, workspace_id: uuid.UUID) -> int:
    return int(
        await session.scalar(
            select(func.count(Membership.id)).where(
                Membership.workspace_id == workspace_id,
                Membership.role == "owner",
            )
        )
        or 0
    )


@router.get("", response_model=list[TeamMemberRead])
async def list_users(session: SessionDep, context: ContextDep) -> list[TeamMemberRead]:
    rows = await session.execute(
        select(User, Membership)
        .join(Membership, Membership.user_id == User.id)
        .where(Membership.workspace_id == context.workspace_id)
        .order_by(User.created_at)
    )
    return [await _member_read(session, user, membership) for user, membership in rows.all()]


@router.post("", response_model=TeamMemberRead, status_code=status.HTTP_201_CREATED)
async def create_user(
    payload: UserCreateRequest,
    session: SessionDep,
    context: ContextDep,
) -> TeamMemberRead:
    if payload.role in {"admin", "owner"} and context.role != "owner":
        raise HTTPException(
            status_code=403, detail="Only an owner can create admins")
    try:
        user = await create_local_user(
            session,
            email=payload.email,
            password=payload.password,
            display_name=payload.display_name,
            role=payload.role,
            workspace_id=context.workspace_id,
        )
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    await session.commit()
    _, membership = await _get_member(session, context.workspace_id, user.id)
    return await _member_read(session, user, membership)


@router.patch("/{user_id}", response_model=TeamMemberRead)
async def update_user(
    user_id: uuid.UUID,
    payload: UserUpdateRequest,
    session: SessionDep,
    context: ContextDep,
) -> TeamMemberRead:
    user, membership = await _get_member(session, context.workspace_id, user_id)
    if membership.role == "owner" and context.role != "owner":
        raise HTTPException(
            status_code=403, detail="Only an owner can modify an owner")
    if payload.role in {"admin", "owner"} and context.role != "owner":
        raise HTTPException(
            status_code=403, detail="Only an owner can grant this role")

    changes = payload.model_dump(exclude_unset=True)
    removes_owner = membership.role == "owner" and (
        changes.get("role", "owner") != "owner" or changes.get(
            "is_active") is False
    )
    if removes_owner and await _owner_count(session, context.workspace_id) <= 1:
        raise HTTPException(
            status_code=409, detail="The last owner cannot be removed")

    for key, value in changes.items():
        setattr(user if key in {"display_name",
                "is_active"} else membership, key, value)
    await session.commit()
    return await _member_read(session, user, membership)


@router.post("/{user_id}/reset-password", status_code=status.HTTP_204_NO_CONTENT)
async def reset_password(
    user_id: uuid.UUID,
    payload: PasswordResetRequest,
    session: SessionDep,
    context: ContextDep,
) -> Response:
    user, membership = await _get_member(session, context.workspace_id, user_id)
    if membership.role == "owner" and context.role != "owner":
        raise HTTPException(
            status_code=403, detail="Only an owner can reset an owner password")
    try:
        user.password_hash = hash_password(payload.new_password)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    await revoke_user_sessions(session, user.id)
    await session.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)
