from __future__ import annotations

import hashlib
import hmac
import json
import secrets
import time
import uuid
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any
from urllib.parse import urlencode

import httpx
import jwt
from itsdangerous import BadSignature, URLSafeSerializer

from control_center.config import get_settings
from control_center.models import IntegrationConnection
from control_center.services.crypto import decrypt_secret, encrypt_secret

GITHUB_COM_API = "https://api.github.com"
GITHUB_COM_HTML = "https://github.com"


@dataclass(frozen=True, slots=True)
class GitHubAppCredentials:
    app_id: str
    private_key: str
    webhook_secret: str
    client_id: str | None = None
    client_secret: str | None = None


def _state_serializer() -> URLSafeSerializer:
    return URLSafeSerializer(get_settings().secret_key, salt="github-manifest-state")


def new_state() -> str:
    return secrets.token_urlsafe(24)


def encode_manifest_state(payload: dict[str, Any]) -> str:
    return _state_serializer().dumps(payload)


def decode_manifest_state(state: str) -> dict[str, Any]:
    try:
        value = _state_serializer().loads(state)
    except BadSignature as exc:
        raise ValueError("Invalid GitHub manifest state") from exc
    if not isinstance(value, dict):
        raise ValueError("Invalid GitHub manifest state")
    return value


def manifest_payload(
    *,
    workspace_slug: str,
    state: str,
) -> tuple[str, dict[str, Any]]:
    settings = get_settings()
    callback_base = (settings.public_api_url or "http://localhost:18000").rstrip("/")
    webhook_url = settings.github_webhook_url
    public_api = settings.public_api_url or ""
    public_api_is_local = any(
        marker in public_api for marker in ("localhost", "127.0.0.1", "0.0.0.0")
    )
    if (
        not webhook_url
        and settings.github_webhooks_enabled
        and public_api
        and not public_api_is_local
    ):
        webhook_url = f"{callback_base}/api/v1/integrations/github/webhook"
    suffix = secrets.token_hex(3)
    manifest = {
        "name": f"Control Center {workspace_slug} {suffix}",
        "url": settings.frontend_base_url,
        "hook_attributes": {
            # GitHub requires a URL even when deliveries are disabled. Use a
            # harmless placeholder for local installations without ingress.
            "url": webhook_url or "https://example.com/control-center-webhooks-disabled",
            "active": bool(webhook_url),
        },
        "redirect_url": f"{callback_base}/api/v1/integrations/github/manifest/callback",
        "setup_url": f"{callback_base}/api/v1/integrations/github/setup",
        "setup_on_update": True,
        "public": False,
        "default_permissions": {
            "metadata": "read",
            "contents": "write",
            "issues": "read",
            "pull_requests": "write",
            "checks": "read",
        },
        "default_events": [
            "push",
            "pull_request",
            "check_suite",
            "check_run",
            "issues",
            "issue_comment",
            "pull_request_review",
            "pull_request_review_comment",
            "installation_repositories",
        ],
    }
    return state, manifest, bool(webhook_url)


def manifest_url(html_url: str, organization: str | None, state: str = "") -> str:
    base = html_url.rstrip("/")
    if organization:
        url = f"{base}/organizations/{organization}/settings/apps/new"
    else:
        url = f"{base}/settings/apps/new"
    # GitHub's manifest flow expects the CSRF state as a query parameter on
    # the form action. Sending it only as a POST field loses it across login.
    return f"{url}?{urlencode({'state': state})}" if state else url


def encrypt_app_secrets(
    *,
    private_key: str,
    webhook_secret: str,
    client_secret: str | None,
) -> str:
    return encrypt_secret(
        json.dumps(
            {
                "private_key": private_key,
                "webhook_secret": webhook_secret,
                "client_secret": client_secret,
            }
        )
    )


def connection_credentials(connection: IntegrationConnection) -> GitHubAppCredentials:
    if not connection.secret_ciphertext:
        raise ValueError("GitHub App credentials are missing")
    secrets_payload = json.loads(decrypt_secret(connection.secret_ciphertext))
    return GitHubAppCredentials(
        app_id=str(connection.config["app_id"]),
        private_key=secrets_payload["private_key"],
        webhook_secret=secrets_payload["webhook_secret"],
        client_id=connection.config.get("client_id"),
        client_secret=secrets_payload.get("client_secret"),
    )


async def exchange_manifest_code(api_url: str, code: str) -> dict[str, Any]:
    async with httpx.AsyncClient(timeout=30) as client:
        response = await client.post(
            f"{api_url.rstrip('/')}/app-manifests/{code}/conversions",
            headers={"Accept": "application/vnd.github+json"},
        )
        if response.status_code >= 400:
            raise RuntimeError(
                f"GitHub manifest exchange failed ({response.status_code}): {response.text[:1000]}"
            )
        return response.json()


def create_app_jwt(credentials: GitHubAppCredentials) -> str:
    now = int(time.time())
    payload = {
        "iat": now - 60,
        "exp": now + 9 * 60,
        "iss": credentials.app_id,
    }
    return jwt.encode(payload, credentials.private_key, algorithm="RS256")


_token_cache: dict[str, tuple[str, datetime]] = {}


def invalidate_installation_token(connection_id: uuid.UUID | str) -> None:
    _token_cache.pop(str(connection_id), None)


async def installation_token(
    connection: IntegrationConnection,
    *,
    force_refresh: bool = False,
) -> str:
    cache_key = str(connection.id)
    cached = _token_cache.get(cache_key)
    if cached and not force_refresh:
        token, expires_at = cached
        if expires_at > datetime.now(UTC) + timedelta(minutes=2):
            return token

    credentials = connection_credentials(connection)
    installation_id = connection.config.get("installation_id")
    if not installation_id:
        raise ValueError("GitHub App installation is not configured")
    api_url = str(connection.config.get("api_url") or GITHUB_COM_API)
    app_jwt = create_app_jwt(credentials)
    async with httpx.AsyncClient(timeout=30) as client:
        response = await client.post(
            f"{api_url}/app/installations/{installation_id}/access_tokens",
            headers={
                "Authorization": f"Bearer {app_jwt}",
                "Accept": "application/vnd.github+json",
            },
        )
        if response.status_code >= 400:
            raise RuntimeError(
                f"GitHub installation token failed ({response.status_code}): {response.text[:1000]}"
            )
        payload = response.json()
    token = str(payload["token"])
    expires_at = datetime.fromisoformat(str(payload["expires_at"]).replace("Z", "+00:00"))
    _token_cache[cache_key] = (token, expires_at)
    return token


async def github_request(
    connection: IntegrationConnection,
    method: str,
    path: str,
    **kwargs,
) -> Any:
    token = await installation_token(connection)
    api_url = str(connection.config.get("api_url") or GITHUB_COM_API)
    headers = {
        "Authorization": f"Bearer {token}",
        "Accept": "application/vnd.github+json",
        "X-GitHub-Api-Version": "2022-11-28",
        **kwargs.pop("headers", {}),
    }
    async with httpx.AsyncClient(timeout=60) as client:
        response = await client.request(
            method,
            f"{api_url}{path}",
            headers=headers,
            **kwargs,
        )
        if response.status_code >= 400:
            raise RuntimeError(
                f"GitHub API {method} {path} failed ({response.status_code}): "
                f"{response.text[:1000]}"
            )
        if response.status_code == 204 or not response.content:
            return None
        return response.json()


async def list_installation_repositories(
    connection: IntegrationConnection,
) -> list[dict[str, Any]]:
    # Repository selection may have changed since the cached token was issued.
    # Refresh once so newly granted repositories become visible immediately.
    await installation_token(connection, force_refresh=True)
    repositories: list[dict[str, Any]] = []
    page = 1
    while True:
        payload = await github_request(
            connection,
            "GET",
            f"/installation/repositories?per_page=100&page={page}",
        )
        batch = payload.get("repositories", [])
        repositories.extend(batch)
        if len(batch) < 100:
            break
        page += 1
    return repositories


def verify_webhook_signature(
    secret: str,
    body: bytes,
    signature_header: str | None,
) -> bool:
    if not signature_header or not signature_header.startswith("sha256="):
        return False
    expected = (
        "sha256="
        + hmac.new(
            secret.encode("utf-8"),
            body,
            hashlib.sha256,
        ).hexdigest()
    )
    return hmac.compare_digest(expected, signature_header)


def repository_external_id(repository: dict[str, Any]) -> str:
    return str(repository["id"])


def repository_name(repository: dict[str, Any]) -> str:
    return str(repository.get("full_name") or repository.get("name") or "repository")


def repository_url(repository: dict[str, Any]) -> str:
    return str(repository.get("html_url") or "")


def new_connection_name(prefix: str = "GitHub") -> str:
    return f"{prefix} {uuid.uuid4().hex[:6]}"
