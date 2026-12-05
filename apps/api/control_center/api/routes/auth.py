from __future__ import annotations

from urllib.parse import urlencode

from authlib.integrations.starlette_client import OAuth
from fastapi import APIRouter, HTTPException, Request, Response, status
from fastapi.responses import RedirectResponse

from control_center.api.deps import CurrentAuthDep, SessionDep
from control_center.config import get_settings
from control_center.models import User
from control_center.schemas import (
    AuthConfigRead,
    AuthUserRead,
    ChangePasswordRequest,
    LoginRequest,
    SetupRequest,
)
from control_center.services.auth import (
    authenticate_local,
    create_auth_session,
    get_primary_membership,
    get_user_for_token,
    hash_password,
    initialize_owner,
    resolve_oidc_user,
    revoke_token,
    revoke_user_sessions,
    setup_required,
    verify_password,
)

router = APIRouter(prefix="/auth", tags=["auth"])
_oauth: OAuth | None = None


def _oidc_client():
    global _oauth
    settings = get_settings()
    if not settings.oidc_enabled:
        return None
    if _oauth is None:
        if not (
            settings.oidc_client_id
            and settings.oidc_client_secret
            and settings.oidc_server_metadata_url
        ):
            raise HTTPException(
                status_code=500,
                detail="OIDC is enabled but client configuration is incomplete",
            )
        _oauth = OAuth()
        _oauth.register(
            name="oidc",
            client_id=settings.oidc_client_id,
            client_secret=settings.oidc_client_secret,
            server_metadata_url=settings.oidc_server_metadata_url,
            client_kwargs={"scope": settings.oidc_scopes},
        )
    return _oauth.oidc


def _set_session_cookie(response: Response, token: str) -> None:
    settings = get_settings()
    response.set_cookie(
        settings.session_cookie_name,
        token,
        max_age=settings.session_ttl_hours * 3600,
        httponly=True,
        secure=settings.session_cookie_secure,
        samesite="lax",
        path="/",
    )


def _clear_session_cookie(response: Response) -> None:
    settings = get_settings()
    response.delete_cookie(settings.session_cookie_name, path="/")


async def _user_response(session: SessionDep, user: User) -> AuthUserRead:
    membership = await get_primary_membership(session, user.id)
    if membership is None:
        raise HTTPException(
            status_code=403, detail="User has no workspace membership")
    member, workspace = membership
    return AuthUserRead(
        id=user.id,
        email=user.email,
        display_name=user.display_name,
        role=member.role,
        workspace_id=workspace.id,
        is_active=user.is_active,
        last_login_at=user.last_login_at,
    )


def _safe_return_to(value: str | None) -> str:
    if value and value.startswith("/") and not value.startswith("//"):
        return value
    return "/"


@router.get("/config", response_model=AuthConfigRead)
async def auth_config(session: SessionDep) -> AuthConfigRead:
    settings = get_settings()
    return AuthConfigRead(
        mode=settings.auth_mode,
        local_enabled=settings.local_auth_enabled,
        oidc_enabled=settings.oidc_enabled,
        oidc_display_name=settings.oidc_display_name,
        oidc_login_url=(
            "/api/v1/auth/oidc/login" if settings.oidc_enabled else None),
        setup_required=(settings.auth_mode == "authenticated" and await setup_required(session)),
    )


@router.post("/setup", response_model=AuthUserRead)
async def setup_owner(
    payload: SetupRequest,
    request: Request,
    response: Response,
    session: SessionDep,
) -> AuthUserRead:
    settings = get_settings()
    if settings.auth_mode != "authenticated" or not settings.local_auth_enabled:
        raise HTTPException(
            status_code=409, detail="Local setup is not enabled")
    if not await setup_required(session):
        raise HTTPException(
            status_code=409, detail="The workspace is already initialized")
    try:
        user = await initialize_owner(
            session,
            email=payload.email,
            password=payload.password,
            display_name=payload.display_name,
        )
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    token = await create_auth_session(
        session,
        user=user,
        user_agent=request.headers.get("user-agent", ""),
        ip_address=request.client.host if request.client else "",
    )
    await session.commit()
    _set_session_cookie(response, token)
    return await _user_response(session, user)


@router.post("/login", response_model=AuthUserRead)
async def login(
    payload: LoginRequest,
    request: Request,
    response: Response,
    session: SessionDep,
) -> AuthUserRead:
    settings = get_settings()
    if settings.auth_mode != "authenticated" or not settings.local_auth_enabled:
        raise HTTPException(
            status_code=404, detail="Local login is not enabled")
    user = await authenticate_local(
        session,
        email=payload.email,
        password=payload.password,
    )
    if user is None:
        raise HTTPException(
            status_code=401, detail="Invalid email or password")
    token = await create_auth_session(
        session,
        user=user,
        user_agent=request.headers.get("user-agent", ""),
        ip_address=request.client.host if request.client else "",
    )
    await session.commit()
    _set_session_cookie(response, token)
    return await _user_response(session, user)


@router.post("/logout", status_code=status.HTTP_204_NO_CONTENT)
async def logout(request: Request, response: Response, session: SessionDep) -> Response:
    settings = get_settings()
    token = request.cookies.get(settings.session_cookie_name)
    if token:
        await revoke_token(session, token)
    _clear_session_cookie(response)
    response.status_code = status.HTTP_204_NO_CONTENT
    return response


@router.get("/me", response_model=AuthUserRead)
async def me(auth: CurrentAuthDep, session: SessionDep) -> AuthUserRead:
    return await _user_response(session, auth.user)


@router.post("/change-password", status_code=status.HTTP_204_NO_CONTENT)
async def change_password(
    payload: ChangePasswordRequest,
    request: Request,
    response: Response,
    auth: CurrentAuthDep,
    session: SessionDep,
) -> Response:
    settings = get_settings()
    if settings.auth_mode != "authenticated":
        raise HTTPException(
            status_code=409, detail="Password changes require authenticated mode")
    user = auth.user
    if not user.password_hash or not verify_password(payload.current_password, user.password_hash):
        raise HTTPException(
            status_code=400, detail="Current password is incorrect")
    try:
        user.password_hash = hash_password(payload.new_password)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    token = request.cookies.get(settings.session_cookie_name)
    await revoke_user_sessions(session, user.id, except_token=token)
    await session.commit()
    response.status_code = status.HTTP_204_NO_CONTENT
    return response


@router.get("/oidc/login")
async def oidc_login(request: Request, return_to: str = "/") -> Response:
    client = _oidc_client()
    if client is None:
        raise HTTPException(status_code=404, detail="OIDC is not enabled")
    settings = get_settings()
    request.session["oidc_return_to"] = _safe_return_to(return_to)
    return await client.authorize_redirect(request, settings.oidc_redirect_uri)


@router.get("/oidc/callback")
async def oidc_callback(request: Request, session: SessionDep) -> Response:
    client = _oidc_client()
    if client is None:
        raise HTTPException(status_code=404, detail="OIDC is not enabled")
    settings = get_settings()
    try:
        token = await client.authorize_access_token(request)
        claims = token.get("userinfo")
        if claims is None:
            claims = await client.userinfo(token=token)
        user = await resolve_oidc_user(session, dict(claims))
        raw_token = await create_auth_session(
            session,
            user=user,
            user_agent=request.headers.get("user-agent", ""),
            ip_address=request.client.host if request.client else "",
        )
        await session.commit()
    except Exception as exc:
        await session.rollback()
        query = urlencode({"auth_error": str(exc)[:300]})
        return RedirectResponse(f"{settings.frontend_base_url}/?{query}")

    return_to = _safe_return_to(request.session.pop("oidc_return_to", "/"))
    response = RedirectResponse(f"{settings.frontend_base_url}{return_to}")
    _set_session_cookie(response, raw_token)
    return response


@router.get("/session", response_model=AuthUserRead)
async def session_user(request: Request, session: SessionDep) -> AuthUserRead:
    """Return the current user without raising for anonymous callers."""
    settings = get_settings()
    token = request.cookies.get(settings.session_cookie_name)
    if not token:
        raise HTTPException(status_code=401, detail="Not authenticated")
    user = await get_user_for_token(session, token)
    if user is None:
        raise HTTPException(status_code=401, detail="Not authenticated")
    return await _user_response(session, user)
