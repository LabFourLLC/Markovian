from __future__ import annotations

from dataclasses import dataclass
from typing import Annotated

from fastapi import Depends, HTTPException, Request
from sqlalchemy.ext.asyncio import AsyncSession

from control_center.config import get_settings
from control_center.db import get_session
from control_center.models import User
from control_center.services.auth import get_primary_membership, get_user_for_token
from control_center.services.tenancy import RequestContext, get_request_context

SessionDep = Annotated[AsyncSession, Depends(get_session)]


@dataclass(frozen=True, slots=True)
class CurrentAuth:
    user: User
    context: RequestContext


async def current_auth(request: Request, session: SessionDep) -> CurrentAuth:
    settings = get_settings()
    if settings.auth_mode == "development":
        context = await get_request_context(session)
        user = await session.get(User, context.user_id)
        if user is None:
            raise HTTPException(status_code=401, detail="Not authenticated")
        return CurrentAuth(user=user, context=context)

    token = request.cookies.get(settings.session_cookie_name)
    if not token:
        raise HTTPException(status_code=401, detail="Not authenticated")
    user = await get_user_for_token(session, token)
    if user is None:
        raise HTTPException(status_code=401, detail="Not authenticated")
    membership = await get_primary_membership(session, user.id)
    if membership is None:
        raise HTTPException(
            status_code=403, detail="User has no workspace membership")
    member, workspace = membership
    return CurrentAuth(
        user=user,
        context=RequestContext(
            workspace_id=workspace.id,
            user_id=user.id,
            role=member.role,
        ),
    )


async def request_context(auth: CurrentAuthDep) -> RequestContext:
    return auth.context


CurrentAuthDep = Annotated[CurrentAuth, Depends(current_auth)]
ContextDep = Annotated[RequestContext, Depends(request_context)]


def require_roles(*roles: str):
    async def dependency(context: ContextDep) -> RequestContext:
        if context.role not in roles:
            raise HTTPException(
                status_code=403, detail="Insufficient permissions")
        return context

    return dependency
