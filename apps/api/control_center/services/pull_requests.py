from __future__ import annotations

import re
import uuid
from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from control_center.models import (
    Artifact,
    ExternalPullRequest,
    ExternalPullRequestCheck,
    ExternalResource,
    IntegrationConnection,
    Issue,
    ProjectResourceLink,
    PullRequestFeedback,
    WebhookDelivery,
)
from control_center.services.git_providers import get_git_connector
from control_center.services.github import (
    repository_external_id,
    repository_name,
    repository_url,
)

TERMINAL_CHECK_CONCLUSIONS = {"success", "neutral", "skipped"}


def parse_provider_datetime(value: Any) -> datetime | None:
    if not value:
        return None
    try:
        return datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    except ValueError:
        return None


def _repository_payload(payload: dict[str, Any]) -> dict[str, Any]:
    repository = payload.get("repository")
    if isinstance(repository, dict):
        return repository
    pull_request = payload.get("pull_request")
    if isinstance(pull_request, dict):
        base = pull_request.get("base") or {}
        repo = base.get("repo")
        if isinstance(repo, dict):
            return repo
    return {}


async def find_repository(
    session: AsyncSession,
    connection: IntegrationConnection,
    payload: dict[str, Any],
) -> ExternalResource | None:
    repository = _repository_payload(payload)
    if not repository or repository.get("id") is None:
        return None
    external_id = repository_external_id(repository)
    resource = await session.scalar(
        select(ExternalResource).where(
            ExternalResource.connection_id == connection.id,
            ExternalResource.resource_type == "repository",
            ExternalResource.external_id == external_id,
        )
    )
    if resource is None:
        resource = ExternalResource(
            workspace_id=connection.workspace_id,
            connection_id=connection.id,
            provider=connection.provider,
            resource_type="repository",
            external_id=external_id,
            name=repository_name(repository),
            url=repository_url(repository),
            resource_metadata={
                "default_branch": repository.get("default_branch"),
                "private": repository.get("private"),
            },
        )
        session.add(resource)
        await session.flush()
    else:
        resource.name = repository_name(repository)
        resource.url = repository_url(repository)
    return resource


async def _project_for_repository(
    session: AsyncSession, repository_id: uuid.UUID
) -> uuid.UUID | None:
    return await session.scalar(
        select(ProjectResourceLink.project_id)
        .where(ProjectResourceLink.resource_id == repository_id)
        .order_by(ProjectResourceLink.created_at)
        .limit(1)
    )


def apply_pull_request_payload(
    pull_request: ExternalPullRequest,
    payload: dict[str, Any],
) -> ExternalPullRequest:
    head = payload.get("head") or {}
    base = payload.get("base") or {}
    pull_request.external_id = str(payload.get(
        "id") or pull_request.external_id or "")
    pull_request.number = int(payload.get("number") or pull_request.number)
    pull_request.url = str(payload.get("html_url") or pull_request.url or "")
    pull_request.title = str(payload.get(
        "title") or pull_request.title or "")[:500]
    pull_request.state = str(payload.get(
        "state") or pull_request.state or "open")
    pull_request.is_draft = bool(payload.get("draft", pull_request.is_draft))
    pull_request.merged = bool(payload.get(
        "merged", False) or payload.get("merged_at"))
    pull_request.head_branch = str(
        head.get("ref") or pull_request.head_branch or "")
    pull_request.base_branch = str(
        base.get("ref") or pull_request.base_branch or "main")
    pull_request.head_sha = str(head.get("sha") or pull_request.head_sha or "")
    pull_request.provider_created_at = (
        parse_provider_datetime(payload.get(
            "created_at")) or pull_request.provider_created_at
    )
    pull_request.provider_updated_at = (
        parse_provider_datetime(payload.get(
            "updated_at")) or pull_request.provider_updated_at
    )
    return pull_request


async def upsert_pull_request(
    session: AsyncSession,
    *,
    connection: IntegrationConnection,
    repository: ExternalResource,
    payload: dict[str, Any],
    issue_id: uuid.UUID | None = None,
    run_id: uuid.UUID | None = None,
) -> ExternalPullRequest:
    number = int(payload["number"])
    pull_request = await session.scalar(
        select(ExternalPullRequest).where(
            ExternalPullRequest.repository_id == repository.id,
            ExternalPullRequest.number == number,
        )
    )
    if pull_request is None:
        pull_request = ExternalPullRequest(
            workspace_id=connection.workspace_id,
            connection_id=connection.id,
            repository_id=repository.id,
            provider=connection.provider,
            number=number,
            head_branch="",
            project_id=await _project_for_repository(session, repository.id),
        )
        session.add(pull_request)
    if issue_id is not None:
        pull_request.issue_id = issue_id
    if run_id is not None:
        pull_request.run_id = run_id
    apply_pull_request_payload(pull_request, payload)
    pull_request.last_synced_at = datetime.now(UTC)
    await session.flush()
    return pull_request


async def upsert_check(
    session: AsyncSession,
    pull_request: ExternalPullRequest,
    payload: dict[str, Any],
) -> ExternalPullRequestCheck:
    external_id = str(payload.get("id") or payload.get(
        "node_id") or payload.get("name") or "")
    check = await session.scalar(
        select(ExternalPullRequestCheck).where(
            ExternalPullRequestCheck.pull_request_id == pull_request.id,
            ExternalPullRequestCheck.external_id == external_id,
        )
    )
    if check is None:
        check = ExternalPullRequestCheck(
            pull_request_id=pull_request.id,
            external_id=external_id,
            name=str(payload.get("name") or "check")[:300],
        )
        session.add(check)
    check.name = str(payload.get("name") or check.name)[:300]
    check.status = str(payload.get("status") or check.status)
    check.conclusion = payload.get("conclusion") or None
    check.url = str(payload.get("html_url") or payload.get(
        "details_url") or check.url or "")
    check.started_at = parse_provider_datetime(
        payload.get("started_at")) or check.started_at
    check.completed_at = parse_provider_datetime(
        payload.get("completed_at")) or check.completed_at
    await session.flush()
    return check


async def refresh_check_summary(
    session: AsyncSession, pull_request: ExternalPullRequest
) -> dict[str, Any]:
    checks = list(
        (
            await session.scalars(
                select(ExternalPullRequestCheck).where(
                    ExternalPullRequestCheck.pull_request_id == pull_request.id
                )
            )
        ).all()
    )
    passing = 0
    failing = 0
    pending = 0
    for check in checks:
        if check.status != "completed":
            pending += 1
        elif (check.conclusion or "").lower() in TERMINAL_CHECK_CONCLUSIONS:
            passing += 1
        else:
            failing += 1
    if not checks:
        aggregate = "unknown"
    elif failing:
        aggregate = "failing"
    elif pending:
        aggregate = "pending"
    else:
        aggregate = "passing"
    summary = {
        "total": len(checks),
        "passing": passing,
        "failing": failing,
        "pending": pending,
    }
    pull_request.checks_status = aggregate
    pull_request.checks_summary = summary
    await session.flush()
    return summary


async def upsert_feedback(
    session: AsyncSession,
    pull_request: ExternalPullRequest,
    *,
    kind: str,
    payload: dict[str, Any],
) -> PullRequestFeedback | None:
    external_id = str(payload.get("id") or payload.get("node_id") or "")
    if not external_id:
        return None
    feedback = await session.scalar(
        select(PullRequestFeedback).where(
            PullRequestFeedback.pull_request_id == pull_request.id,
            PullRequestFeedback.kind == kind,
            PullRequestFeedback.external_id == external_id,
        )
    )
    if feedback is None:
        feedback = PullRequestFeedback(
            workspace_id=pull_request.workspace_id,
            pull_request_id=pull_request.id,
            kind=kind,
            external_id=external_id,
        )
        session.add(feedback)
    user = payload.get("user") or {}
    feedback.author = str(user.get("login") or payload.get(
        "author") or feedback.author or "")
    feedback.body = str(payload.get(
        "body") or payload.get("content") or "")[:50_000]
    feedback.url = str(payload.get("html_url")
                       or payload.get("url") or feedback.url or "")
    feedback.path = payload.get("path") or feedback.path
    feedback.line = payload.get("line") or payload.get(
        "original_line") or feedback.line
    feedback.state = str(payload.get(
        "state") or feedback.state or "open").lower()
    feedback.payload = {
        key: payload.get(key)
        for key in ("commit_id", "diff_hunk", "position", "side", "submitted_at")
        if payload.get(key) is not None
    }
    feedback.provider_created_at = (
        parse_provider_datetime(payload.get(
            "created_at") or payload.get("submitted_at"))
        or feedback.provider_created_at
    )
    feedback.provider_updated_at = (
        parse_provider_datetime(payload.get(
            "updated_at") or payload.get("submitted_at"))
        or feedback.provider_updated_at
    )
    await session.flush()
    return feedback


def aggregate_reviews(reviews: list[dict[str, Any]]) -> str:
    latest: dict[str, str] = {}
    for review in sorted(reviews, key=lambda item: str(item.get("submitted_at") or "")):
        login = str((review.get("user") or {}).get(
            "login") or review.get("id") or "")
        state = str(review.get("state") or "").upper()
        if state in {"APPROVED", "CHANGES_REQUESTED", "DISMISSED"}:
            latest[login] = state
    states = set(latest.values())
    if "CHANGES_REQUESTED" in states:
        return "changes_requested"
    if "APPROVED" in states:
        return "approved"
    return "pending"


async def _list_paginated(
    connection: IntegrationConnection,
    path: str,
    *,
    result_key: str | None = None,
) -> list[dict[str, Any]]:
    connector = get_git_connector(connection.provider)
    results: list[dict[str, Any]] = []
    for page in range(1, 11):
        separator = "&" if "?" in path else "?"
        payload = await connector.request(
            connection,
            "GET",
            f"{path}{separator}per_page=100&page={page}",
        )
        batch = payload.get(result_key, []) if result_key else payload
        if not isinstance(batch, list):
            break
        results.extend(batch)
        if len(batch) < 100:
            break
    return results


async def sync_pull_request(
    session: AsyncSession,
    pull_request: ExternalPullRequest,
) -> ExternalPullRequest:
    connection = await session.get(IntegrationConnection, pull_request.connection_id)
    repository = await session.get(ExternalResource, pull_request.repository_id)
    if connection is None or repository is None:
        raise ValueError(
            "Pull-request connection or repository no longer exists")
    connector = get_git_connector(connection.provider)
    repo_path = f"/repos/{repository.name}"
    payload = await connector.request(connection, "GET", f"{repo_path}/pulls/{pull_request.number}")
    apply_pull_request_payload(pull_request, payload)

    checks_payload = await connector.request(
        connection,
        "GET",
        f"{repo_path}/commits/{pull_request.head_sha}/check-runs?per_page=100",
    )
    for check_payload in checks_payload.get("check_runs", []):
        await upsert_check(session, pull_request, check_payload)
    await refresh_check_summary(session, pull_request)

    reviews = await _list_paginated(connection, f"{repo_path}/pulls/{pull_request.number}/reviews")
    pull_request.review_status = aggregate_reviews(reviews)
    for review in reviews:
        if review.get("body") or str(review.get("state") or "").upper() in {
            "APPROVED",
            "CHANGES_REQUESTED",
        }:
            await upsert_feedback(session, pull_request, kind="review", payload=review)
    review_comments = await _list_paginated(
        connection, f"{repo_path}/pulls/{pull_request.number}/comments"
    )
    for comment in review_comments:
        await upsert_feedback(session, pull_request, kind="review_comment", payload=comment)
    issue_comments = await _list_paginated(
        connection, f"{repo_path}/issues/{pull_request.number}/comments"
    )
    for comment in issue_comments:
        await upsert_feedback(session, pull_request, kind="comment", payload=comment)
    pull_request.last_synced_at = datetime.now(UTC)
    await session.flush()
    return pull_request


async def adopt_legacy_pull_request_artifacts(
    session: AsyncSession,
    *,
    workspace_id: uuid.UUID,
    issue_id: uuid.UUID,
) -> None:
    """Backfill normalized PR rows from artifacts created by earlier versions."""
    existing = await session.scalar(
        select(ExternalPullRequest.id).where(
            ExternalPullRequest.issue_id == issue_id).limit(1)
    )
    if existing is not None:
        return
    artifacts = (
        await session.scalars(
            select(Artifact)
            .where(
                Artifact.workspace_id == workspace_id,
                Artifact.issue_id == issue_id,
                Artifact.kind == "pull_request",
            )
            .order_by(Artifact.created_at.desc())
        )
    ).all()
    if not artifacts:
        return
    issue = await session.get(Issue, issue_id)
    if issue is None:
        return
    resources = (
        await session.scalars(
            select(ExternalResource)
            .join(
                ProjectResourceLink,
                ProjectResourceLink.resource_id == ExternalResource.id,
            )
            .where(ProjectResourceLink.project_id == issue.project_id)
        )
    ).all()
    for artifact in artifacts:
        url = artifact.uri or str(artifact.artifact_metadata.get("url") or "")
        match = re.search(r"/pull/(\d+)(?:$|[?#])", url)
        if match is None:
            continue
        repository = next(
            (
                resource
                for resource in resources
                if resource.url and url.startswith(resource.url.rstrip("/") + "/")
            ),
            None,
        )
        if repository is None:
            continue
        number = int(match.group(1))
        duplicate = await session.scalar(
            select(ExternalPullRequest).where(
                ExternalPullRequest.repository_id == repository.id,
                ExternalPullRequest.number == number,
            )
        )
        if duplicate is not None:
            duplicate.issue_id = issue_id
            if duplicate.run_id is None:
                duplicate.run_id = artifact.run_id
            continue
        session.add(
            ExternalPullRequest(
                workspace_id=workspace_id,
                project_id=issue.project_id,
                issue_id=issue_id,
                run_id=artifact.run_id,
                connection_id=repository.connection_id,
                repository_id=repository.id,
                provider=repository.provider,
                number=number,
                url=url,
                title=artifact.name.removeprefix("Draft PR: "),
                state="open",
                is_draft=True,
                merged=False,
                head_branch=str(
                    artifact.artifact_metadata.get("branch") or ""),
                base_branch=str(
                    artifact.artifact_metadata.get("base") or "main"),
                checks_status="unknown",
                review_status="pending",
                checks_summary={},
            )
        )
    await session.flush()


async def pull_request_ids_due_for_sync(
    session: AsyncSession,
    *,
    older_than_seconds: int = 60,
    limit: int = 10,
) -> list[uuid.UUID]:
    cutoff = datetime.now(UTC) - timedelta(seconds=older_than_seconds)
    result = await session.scalars(
        select(ExternalPullRequest.id)
        .where(
            ExternalPullRequest.state == "open",
            (
                (ExternalPullRequest.last_synced_at.is_(None))
                | (ExternalPullRequest.last_synced_at < cutoff)
            ),
        )
        .order_by(ExternalPullRequest.last_synced_at)
        .limit(limit)
    )
    return list(result.all())


async def _find_tracked_pull_request(
    session: AsyncSession,
    repository: ExternalResource,
    number: int,
) -> ExternalPullRequest | None:
    return await session.scalar(
        select(ExternalPullRequest).where(
            ExternalPullRequest.repository_id == repository.id,
            ExternalPullRequest.number == number,
        )
    )


async def process_webhook_delivery(
    session: AsyncSession,
    delivery: WebhookDelivery,
) -> None:
    if delivery.connection_id is None:
        delivery.status = "ignored"
        delivery.processed_at = datetime.now(UTC)
        return
    connection = await session.get(IntegrationConnection, delivery.connection_id)
    if connection is None:
        delivery.status = "ignored"
        delivery.processed_at = datetime.now(UTC)
        return

    payload = delivery.payload
    event = delivery.event
    if event == "installation":
        if payload.get("action") in {"deleted", "suspend"}:
            connection.status = "disconnected"
        delivery.status = "processed"
        delivery.processed_at = datetime.now(UTC)
        return

    repository = await find_repository(session, connection, payload)
    if repository is None:
        delivery.status = "ignored"
        delivery.processed_at = datetime.now(UTC)
        return

    pull_request: ExternalPullRequest | None = None
    pr_payload = payload.get("pull_request")
    if isinstance(pr_payload, dict) and pr_payload.get("number") is not None:
        pull_request = await upsert_pull_request(
            session,
            connection=connection,
            repository=repository,
            payload=pr_payload,
        )

    if event == "pull_request" and pull_request is not None:
        pass
    elif event == "pull_request_review" and pull_request is not None:
        review = payload.get("review") or {}
        review_state = str(review.get("state") or "").upper()
        if review_state == "CHANGES_REQUESTED":
            pull_request.review_status = "changes_requested"
        elif review_state == "APPROVED" and pull_request.review_status != "changes_requested":
            pull_request.review_status = "approved"
        await upsert_feedback(session, pull_request, kind="review", payload=review)
    elif event == "pull_request_review_comment" and pull_request is not None:
        await upsert_feedback(
            session,
            pull_request,
            kind="review_comment",
            payload=payload.get("comment") or {},
        )
    elif event == "issue_comment":
        issue = payload.get("issue") or {}
        if not issue.get("pull_request"):
            delivery.status = "ignored"
            delivery.processed_at = datetime.now(UTC)
            return
        pull_request = await _find_tracked_pull_request(session, repository, int(issue["number"]))
        if pull_request is not None:
            await upsert_feedback(
                session, pull_request, kind="comment", payload=payload.get("comment") or {}
            )
    elif event in {"check_run", "check_suite"}:
        body = payload.get(event) or {}
        numbers = [
            int(item["number"])
            for item in body.get("pull_requests", [])
            if item.get("number") is not None
        ]
        head_sha = str(body.get("head_sha") or "")
        if not numbers and head_sha:
            tracked = await session.scalar(
                select(ExternalPullRequest).where(
                    ExternalPullRequest.repository_id == repository.id,
                    ExternalPullRequest.head_sha == head_sha,
                )
            )
            if tracked is not None:
                pull_request = tracked
        for number in numbers:
            pull_request = await _find_tracked_pull_request(session, repository, number)
            if pull_request is None:
                connector = get_git_connector(connection.provider)
                pr_payload = await connector.request(
                    connection,
                    "GET",
                    f"/repos/{repository.name}/pulls/{number}",
                )
                pull_request = await upsert_pull_request(
                    session,
                    connection=connection,
                    repository=repository,
                    payload=pr_payload,
                )
            if pull_request is not None:
                break
        if pull_request is not None and event == "check_run":
            await upsert_check(session, pull_request, body)
            await refresh_check_summary(session, pull_request)

    delivery.status = "processed"
    delivery.processing_error = None
    delivery.processed_at = datetime.now(UTC)
    await session.flush()
