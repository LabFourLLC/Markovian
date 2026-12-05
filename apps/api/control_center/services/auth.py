from __future__ import annotations

import hashlib
import secrets
import uuid
from datetime import UTC, datetime, timedelta
from typing import Any

from pwdlib import PasswordHash
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from control_center.config import get_settings
from control_center.models import AuthSession, Membership, User, Workspace

_password_hash = PasswordHash.recommended()
_dummy_hash: str | None = None
MAX_FAILED_ATTEMPTS = 5
LOCKOUT_MINUTES = 15


def normalize_email(email: str) -> str:
    return email.strip().lower()


def validate_password(password: str) -> None:
    if len(password) < 12:
        raise ValueError("Password must be at least 12 characters")
    if len(password) > 128:
        raise ValueError("Password must be at most 128 characters")


def hash_password(password: str) -> str:
    validate_password(password)
    return _password_hash.hash(password)


def verify_password(password: str, encoded: str) -> bool:
    try:
        return _password_hash.verify(password, encoded)
    except Exception:
        return False


def _verify_dummy(password: str) -> None:
    global _dummy_hash
    if _dummy_hash is None:
        _dummy_hash = _password_hash.hash("not-the-password-for-this-account")
    verify_password(password, _dummy_hash)


def token_digest(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def _as_utc(value: datetime) -> datetime:
    return value.replace(tzinfo=UTC) if value.tzinfo is None else value.astimezone(UTC)


async def get_user_by_email(session: AsyncSession, email: str) -> User | None:
    return await session.scalar(select(User).where(User.email == normalize_email(email)))


async def get_primary_membership(
    session: AsyncSession, user_id: uuid.UUID
) -> tuple[Membership, Workspace] | None:
    row = await session.execute(
        select(Membership, Workspace)
        .join(Workspace, Workspace.id == Membership.workspace_id)
        .where(Membership.user_id == user_id)
        .order_by(Membership.created_at)
        .limit(1)
    )
    result = row.first()
    return (result[0], result[1]) if result is not None else None


async def create_local_user(
    session: AsyncSession,
    *,
    email: str,
    password: str,
    display_name: str,
    role: str = "member",
    workspace_id: uuid.UUID | None = None,
) -> User:
    email = normalize_email(email)
    if await get_user_by_email(session, email) is not None:
        raise ValueError("A user with that email already exists")
    user = User(
        email=email,
        display_name=display_name.strip() or email,
        password_hash=hash_password(password),
        is_active=True,
    )
    session.add(user)
    await session.flush()

    if workspace_id is None:
        workspace = await session.scalar(select(Workspace).order_by(Workspace.created_at).limit(1))
        if workspace is None:
            raise ValueError("Workspace has not been initialized")
        workspace_id = workspace.id
    session.add(Membership(workspace_id=workspace_id,
                user_id=user.id, role=role))
    await session.flush()
    return user


async def authenticate_local(
    session: AsyncSession,
    *,
    email: str,
    password: str,
) -> User | None:
    user = await get_user_by_email(session, email)
    if user is None or not user.is_active or not user.password_hash:
        _verify_dummy(password)
        return None

    now = datetime.now(UTC)
    if user.locked_until is not None and _as_utc(user.locked_until) > now:
        _verify_dummy(password)
        return None

    if not verify_password(password, user.password_hash):
        user.failed_login_attempts += 1
        if user.failed_login_attempts >= MAX_FAILED_ATTEMPTS:
            user.locked_until = now + timedelta(minutes=LOCKOUT_MINUTES)
            user.failed_login_attempts = 0
        await session.commit()
        return None

    user.failed_login_attempts = 0
    user.locked_until = None
    user.last_login_at = now
    await session.flush()
    return user


async def create_auth_session(
    session: AsyncSession,
    *,
    user: User,
    user_agent: str = "",
    ip_address: str = "",
) -> str:
    settings = get_settings()
    raw_token = secrets.token_urlsafe(32)
    auth_session = AuthSession(
        user_id=user.id,
        token_hash=token_digest(raw_token),
        expires_at=datetime.now(
            UTC) + timedelta(hours=settings.session_ttl_hours),
        user_agent=user_agent[:500],
        ip_address=ip_address[:100],
    )
    session.add(auth_session)
    await session.flush()
    return raw_token


async def get_user_for_token(session: AsyncSession, token: str) -> User | None:
    auth_session = await session.scalar(
        select(AuthSession).where(
            AuthSession.token_hash == token_digest(token))
    )
    if auth_session is None:
        return None
    now = datetime.now(UTC)
    if _as_utc(auth_session.expires_at) <= now:
        await session.delete(auth_session)
        await session.commit()
        return None
    user = await session.get(User, auth_session.user_id)
    if user is None or not user.is_active:
        return None
    if _as_utc(auth_session.last_seen_at) < now - timedelta(minutes=5):
        auth_session.last_seen_at = now
        await session.commit()
    return user


async def revoke_token(session: AsyncSession, token: str) -> None:
    auth_session = await session.scalar(
        select(AuthSession).where(
            AuthSession.token_hash == token_digest(token))
    )
    if auth_session is not None:
        await session.delete(auth_session)
        await session.commit()


async def revoke_user_sessions(
    session: AsyncSession,
    user_id: uuid.UUID,
    *,
    except_token: str | None = None,
) -> None:
    sessions = (
        await session.scalars(select(AuthSession).where(AuthSession.user_id == user_id))
    ).all()
    keep_hash = token_digest(except_token) if except_token else None
    for auth_session in sessions:
        if auth_session.token_hash != keep_hash:
            await session.delete(auth_session)
    await session.flush()


async def authenticated_user_count(session: AsyncSession) -> int:
    return int(
        await session.scalar(
            select(func.count(User.id)).where(
                (User.password_hash.is_not(None)) | (
                    User.oidc_subject.is_not(None))
            )
        )
        or 0
    )


async def setup_required(session: AsyncSession) -> bool:
    return await authenticated_user_count(session) == 0


async def initialize_owner(
    session: AsyncSession,
    *,
    email: str,
    password: str,
    display_name: str,
) -> User:
    """Create or claim the first usable owner account.

    This also provides a safe upgrade path from the old development-only
    seeded user, which has neither a password nor an OIDC identity.
    """
    if not await setup_required(session):
        raise ValueError("The workspace is already initialized")
    email = normalize_email(email)
    user = await get_user_by_email(session, email)
    if user is None:
        user = await create_local_user(
            session,
            email=email,
            password=password,
            display_name=display_name,
            role="owner",
        )
    else:
        user.password_hash = hash_password(password)
        user.display_name = display_name.strip() or user.display_name
        user.is_active = True
        membership = await get_primary_membership(session, user.id)
        if membership is not None:
            membership[0].role = "owner"
        await session.flush()

    others = (
        await session.scalars(
            select(User).where(
                User.id != user.id,
                User.password_hash.is_(None),
                User.oidc_subject.is_(None),
            )
        )
    ).all()
    for other in others:
        other.is_active = False
    await session.flush()
    return user


async def bootstrap_owner_from_environment(session: AsyncSession) -> User | None:
    settings = get_settings()
    if not settings.local_auth_enabled:
        return None
    if not settings.bootstrap_owner_email or not settings.bootstrap_owner_password:
        return None
    if not await setup_required(session):
        return None
    return await initialize_owner(
        session,
        email=settings.bootstrap_owner_email,
        password=settings.bootstrap_owner_password,
        display_name=settings.bootstrap_owner_name,
    )


def oidc_domain_allowed(email: str) -> bool:
    settings = get_settings()
    if not settings.oidc_allowed_domains:
        return True
    domain = normalize_email(email).rpartition("@")[2]
    return domain in {item.lower().lstrip("@") for item in settings.oidc_allowed_domains}


async def resolve_oidc_user(
    session: AsyncSession,
    claims: dict[str, Any],
) -> User:
    settings = get_settings()
    subject = str(claims.get("sub") or "")
    email = normalize_email(str(claims.get("email") or ""))
    if not subject or not email:
        raise ValueError("OIDC identity is missing subject or email")
    if claims.get("email_verified") is not True:
        raise ValueError("OIDC email address is not verified")
    if not oidc_domain_allowed(email):
        raise PermissionError("OIDC account domain is not allowed")

    user = await session.scalar(select(User).where(User.oidc_subject == subject))
    if user is not None:
        if not user.is_active:
            raise PermissionError("User account is disabled")
        user.last_login_at = datetime.now(UTC)
        return user

    user = await get_user_by_email(session, email)
    if user is not None:
        user.oidc_subject = subject
        user.last_login_at = datetime.now(UTC)
        await session.flush()
        return user

    user_count = await authenticated_user_count(session)
    if user_count > 0 and not settings.oidc_auto_provision:
        raise PermissionError("This OIDC account has not been provisioned")
    if user_count > 0 and not settings.oidc_allowed_domains:
        raise PermissionError(
            "OIDC auto-provisioning requires OIDC_ALLOWED_DOMAINS to be configured"
        )

    workspace = await session.scalar(select(Workspace).order_by(Workspace.created_at).limit(1))
    if workspace is None:
        raise ValueError("Workspace has not been initialized")
    user = User(
        email=email,
        display_name=str(claims.get("name") or claims.get(
            "preferred_username") or email),
        oidc_subject=subject,
        is_active=True,
        last_login_at=datetime.now(UTC),
    )
    session.add(user)
    await session.flush()
    session.add(
        Membership(
            workspace_id=workspace.id,
            user_id=user.id,
            role="owner" if user_count == 0 else "member",
        )
    )
    await session.flush()
    return user
