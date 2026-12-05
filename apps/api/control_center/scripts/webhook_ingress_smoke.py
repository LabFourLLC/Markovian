from __future__ import annotations

import asyncio
import hashlib
import hmac
import json
import os
import sys
import uuid

import httpx
from sqlalchemy import select

from control_center.db import SessionLocal
from control_center.models import ExternalPullRequest, IntegrationConnection, WebhookDelivery
from control_center.services.github import connection_credentials


async def main() -> None:
    public_base = (
        os.environ.get("WEBHOOK_PUBLIC_BASE_URL") or (sys.argv[1] if len(sys.argv) > 1 else "")
    ).rstrip("/")
    if not public_base:
        raise SystemExit("Set WEBHOOK_PUBLIC_BASE_URL or pass the public base URL")
    if not public_base.startswith("https://") and not os.environ.get(
        "ALLOW_INSECURE_WEBHOOK_SMOKE"
    ):
        raise SystemExit("Public webhook smoke tests require an HTTPS tunnel")

    async with SessionLocal() as session:
        connection = await session.scalar(
            select(IntegrationConnection)
            .where(
                IntegrationConnection.provider == "github",
                IntegrationConnection.status == "active",
            )
            .limit(1)
        )
        if connection is None:
            raise SystemExit("No active GitHub connection is configured")
        installation_id = str(connection.config.get("installation_id") or "")
        if not installation_id:
            raise SystemExit("GitHub connection has no installation ID")
        webhook_secret = connection_credentials(connection).webhook_secret

    number = int(os.environ.get("WEBHOOK_TEST_PR_NUMBER", "900001"))
    delivery_id = str(uuid.uuid4())
    payload = {
        "action": "opened",
        "installation": {"id": int(installation_id)},
        "repository": {
            "id": int(os.environ.get("WEBHOOK_TEST_REPOSITORY_ID", "1484635367")),
            "full_name": os.environ.get("WEBHOOK_TEST_REPOSITORY", "jacobrenn/TestRepo"),
            "html_url": "https://github.com/jacobrenn/TestRepo",
        },
        "pull_request": {
            "id": 980000000 + number,
            "number": number,
            "html_url": f"https://github.com/jacobrenn/TestRepo/pull/{number}",
            "title": "Signed ingress smoke test",
            "state": "open",
            "draft": True,
            "head": {"ref": "smoke/ingress", "sha": "0" * 40},
            "base": {"ref": "main"},
        },
    }
    body = json.dumps(payload, separators=(",", ":")).encode()
    signature = "sha256=" + hmac.new(webhook_secret.encode(), body, hashlib.sha256).hexdigest()
    headers = {
        "Content-Type": "application/json",
        "X-GitHub-Event": "pull_request",
        "X-GitHub-Delivery": delivery_id,
        "X-Hub-Signature-256": signature,
    }
    url = f"{public_base}/api/v1/integrations/github/webhook"
    async with httpx.AsyncClient(timeout=30) as client:
        response = await client.post(url, content=body, headers=headers)
        if response.status_code != 200:
            raise RuntimeError(
                f"Webhook ingress returned {response.status_code}: {response.text[:500]}"
            )
        duplicate = await client.post(url, content=body, headers=headers)
        if duplicate.status_code != 200 or duplicate.json().get("status") != "duplicate":
            raise RuntimeError("Duplicate delivery was not deduplicated")

    try:
        for _ in range(30):
            async with SessionLocal() as session:
                delivery = await session.scalar(
                    select(WebhookDelivery).where(WebhookDelivery.delivery_id == delivery_id)
                )
                if delivery is not None and delivery.status == "processed":
                    print(
                        json.dumps(
                            {
                                "delivery_id": delivery_id,
                                "status": delivery.status,
                                "event": delivery.event,
                            }
                        )
                    )
                    return
            await asyncio.sleep(1)
        raise RuntimeError("Webhook was accepted but not processed within 30 seconds")
    finally:
        async with SessionLocal() as session:
            delivery = await session.scalar(
                select(WebhookDelivery).where(WebhookDelivery.delivery_id == delivery_id)
            )
            if delivery is not None:
                await session.delete(delivery)
            pull_request = await session.scalar(
                select(ExternalPullRequest).where(
                    ExternalPullRequest.number == number,
                    ExternalPullRequest.head_branch == "smoke/ingress",
                )
            )
            if pull_request is not None:
                await session.delete(pull_request)
            await session.commit()


if __name__ == "__main__":
    asyncio.run(main())
