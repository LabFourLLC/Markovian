from __future__ import annotations

import asyncio
import hashlib
import logging
import uuid
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from sqlalchemy import select

from control_center.agents.runtime import AgentRuntime, PyAgentRuntime, get_runtime
from control_center.config import get_settings
from control_center.db import SessionLocal
from control_center.experiments.service import (
    TERMINAL_JOB_STATES,
    create_experiment_spec_artifact,
    sync_external_job,
)
from control_center.experiments.spec import extract_json_object, parse_experiment_spec
from control_center.models import (
    AgentDefinition,
    AgentRun,
    Artifact,
    ExternalJob,
    ExternalPullRequest,
    Issue,
    ModelProfile,
    Proposal,
    RunEvent,
    RunUsageEvent,
    ToolInvocation,
    WebhookDelivery,
)
from control_center.services.capabilities import (
    issue_run_capability,
    revoke_run_capability,
)
from control_center.services.changesets import parse_agent_plan
from control_center.services.context import build_run_prompt
from control_center.services.executor_client import get_executor_client
from control_center.services.git_providers import get_git_connector
from control_center.services.model_profiles import explain_provider_error
from control_center.services.pull_requests import (
    apply_pull_request_payload,
    process_webhook_delivery,
    pull_request_ids_due_for_sync,
    sync_pull_request,
    upsert_pull_request,
)
from control_center.services.resources import get_linked_repository
from control_center.services.retention import prune_retention

logger = logging.getLogger(__name__)
TERMINAL_STATUSES = {"succeeded", "failed", "cancelled", "timed_out"}


class RunWorker:
    def __init__(
        self,
        runtime: AgentRuntime | None = None,
        *,
        session_factory=SessionLocal,
    ) -> None:
        self.runtime = runtime or get_runtime()
        self.settings = get_settings()
        self.session_factory = session_factory

    async def claim_next_run(self) -> uuid.UUID | None:
        async with self.session_factory() as session, session.begin():
            run = await session.scalar(
                select(AgentRun)
                .where(AgentRun.status == "queued")
                .order_by(AgentRun.created_at)
                .with_for_update(skip_locked=True)
                .limit(1)
            )
            if run is None:
                return None
            run.status = "preparing"
            run.started_at = datetime.now(UTC)
            return run.id

    async def execute(self, run_id: uuid.UUID) -> None:
        async with self.session_factory() as session:
            run = await session.get(AgentRun, run_id)
            if run is None:
                return
            definition = await session.get(AgentDefinition, run.agent_definition_id)
            if definition is None:
                run.status = "failed"
                run.error = "Agent definition no longer exists"
                run.completed_at = datetime.now(UTC)
                await session.commit()
                return

            model_profile = None
            if definition.model_profile:
                model_profile = await session.scalar(
                    select(ModelProfile).where(
                        ModelProfile.workspace_id == run.workspace_id,
                        ModelProfile.name == definition.model_profile,
                        ModelProfile.is_active.is_(True),
                    )
                )
                if model_profile is None:
                    run.status = "failed"
                    run.error = f"Model profile '{definition.model_profile}' is unavailable"
                    run.completed_at = datetime.now(UTC)
                    await session.commit()
                    return
            else:
                model_profile = await session.scalar(
                    select(ModelProfile).where(
                        ModelProfile.workspace_id == run.workspace_id,
                        ModelProfile.is_default.is_(True),
                        ModelProfile.is_active.is_(True),
                    )
                )

            effective_model = (
                (definition.model_override or model_profile.model)
                if model_profile is not None
                else (definition.model_override or "")
            )

            if run.status == "cancelled" or run.cancel_requested_at is not None:
                return
            if run.mode in {"execute", "revise"}:
                plan = (
                    await session.get(Artifact, run.source_artifact_id)
                    if run.source_artifact_id is not None
                    else None
                )
                if plan is None or plan.approval_status != "approved":
                    await session.rollback()
                    await self._fail_run(run_id, "The source implementation plan is not approved")
                    return
                current_hash = hashlib.sha256(plan.content.encode("utf-8")).hexdigest()
                if run.plan_content_hash and current_hash != run.plan_content_hash:
                    await session.rollback()
                    await self._fail_run(
                        run_id,
                        "The approved implementation plan changed after this run was authorized",
                    )
                    return
                if run.plan_snapshot and plan.content != run.plan_snapshot:
                    await session.rollback()
                    await self._fail_run(
                        run_id,
                        "The approved implementation plan no longer matches its execution snapshot",
                    )
                    return
                if not run.plan_snapshot:
                    run.plan_snapshot = plan.content
                    run.plan_content_hash = current_hash

            try:
                prompt, context = await build_run_prompt(session, run, definition)
                capability_token = await issue_run_capability(session, run, definition)
            except Exception as exc:
                await session.rollback()
                await self._fail_run(run_id, f"Run preparation failed: {exc}")
                return
            run.context = context
            run.status = "running"
            sequence = int(
                await session.scalar(
                    select(RunEvent.sequence)
                    .where(RunEvent.run_id == run.id)
                    .order_by(RunEvent.sequence.desc())
                    .limit(1)
                )
                or 0
            )
            runtime = self.runtime
            executor = get_executor_client()
            executor_run = None
            linked = None
            clone_token = None
            clone_branch = None
            if (
                executor is not None
                and self.settings.agent_runtime != "fake"
                and definition.slug in self.settings.isolated_agent_slugs
            ):
                try:
                    repository_url = None
                    workspace_root = Path("/work")
                    linked = (
                        await get_linked_repository(session, run.project_id)
                        if run.project_id is not None
                        else None
                    )
                    if linked is not None:
                        resource, connection = linked
                        clone_token = await get_git_connector(connection.provider).get_access_token(
                            connection
                        )
                        if resource.url.startswith("https://"):
                            repository_url = (
                                "https://x-access-token@"
                                + resource.url.removeprefix("https://")
                                + ".git"
                            )
                        clone_branch = resource.resource_metadata.get("default_branch")
                        workspace_root = Path("/work/repo")
                    elif definition.slug in {"software-engineer", "code-reviewer"}:
                        raise RuntimeError("This agent requires a linked repository")
                    branch = (
                        str(run.tool_scope.get("branch"))
                        if run.mode in {"execute", "revise"} and run.tool_scope.get("branch")
                        else None
                    )
                    executor_run = await executor.start_run(
                        run.id,
                        capability_token,
                        repository_url=repository_url,
                        clone_token=clone_token,
                        clone_branch=str(clone_branch) if clone_branch else None,
                        branch=branch,
                        resume_branch=run.mode == "revise",
                    )
                    await executor.wait_until_ready(executor_run.base_url)
                    runtime = PyAgentRuntime(
                        executor_run.base_url,
                        workspace_root=workspace_root,
                        isolated_workspace=True,
                        include_gateway_tools=True,
                    )
                except Exception as exc:
                    if executor_run is not None:
                        await executor.stop_run(run.id)
                    # The outer session has an uncommitted status update. Roll
                    # it back before using a separate session to record failure;
                    # otherwise the failure update waits on our own row lock.
                    await session.rollback()
                    await self._fail_run(run_id, f"Executor startup failed: {exc}")
                    return

            async def emit(event_type: str, payload: dict[str, Any]) -> None:
                nonlocal sequence
                sequence += 1
                session.add(
                    RunEvent(
                        run_id=run.id,
                        sequence=sequence,
                        type=event_type,
                        payload=payload,
                    )
                )
                await session.flush()

            await emit("run.started", {"agent": definition.slug, "mode": run.mode})
            await session.commit()
            content_buffer = ""
            terminal = False
            usage_sequence = 0

            try:
                async with asyncio.timeout(self.settings.agent_run_timeout_seconds):
                    async for event in runtime.stream(
                        run=run,
                        definition=definition,
                        prompt=prompt,
                        capability_token=capability_token,
                        model_profile=model_profile,
                    ):
                        await session.refresh(run)
                        if run.status == "cancelled" or run.cancel_requested_at is not None:
                            return

                        event_type = str(event.get("type", "runtime.event"))
                        if event_type == "debug" and event.get("label") == "llm_chunk":
                            data = event.get("data") or {}
                            raw_usage = data.get("usage") if isinstance(data, dict) else None
                            if isinstance(raw_usage, dict):
                                usage_sequence += 1
                                prompt_tokens = int(raw_usage.get("prompt_tokens") or 0)
                                completion_tokens = int(raw_usage.get("completion_tokens") or 0)
                                total_tokens = int(
                                    raw_usage.get("total_tokens")
                                    or prompt_tokens + completion_tokens
                                )
                                reasoning_tokens = int(raw_usage.get("reasoning_tokens") or 0)
                                cost = (
                                    prompt_tokens
                                    * self.settings.agent_input_cost_per_million_tokens
                                    + completion_tokens
                                    * self.settings.agent_output_cost_per_million_tokens
                                ) / 1_000_000
                                session.add(
                                    RunUsageEvent(
                                        workspace_id=run.workspace_id,
                                        run_id=run.id,
                                        sequence=usage_sequence,
                                        provider=model_profile.provider
                                        if model_profile is not None
                                        else "",
                                        model=effective_model,
                                        prompt_tokens=prompt_tokens,
                                        completion_tokens=completion_tokens,
                                        total_tokens=total_tokens,
                                        reasoning_tokens=reasoning_tokens,
                                        estimated_cost_usd=cost,
                                    )
                                )
                                aggregate = dict(run.usage or {})
                                aggregate["llm_calls"] = int(aggregate.get("llm_calls", 0)) + 1
                                for key, value in (
                                    ("prompt_tokens", prompt_tokens),
                                    ("completion_tokens", completion_tokens),
                                    ("total_tokens", total_tokens),
                                    ("reasoning_tokens", reasoning_tokens),
                                ):
                                    aggregate[key] = int(aggregate.get(key, 0)) + value
                                aggregate["estimated_cost_usd"] = round(
                                    float(aggregate.get("estimated_cost_usd", 0.0)) + cost,
                                    8,
                                )
                                run.usage = aggregate
                                # Flush before the next runtime event refreshes
                                # the run row, otherwise the aggregate is lost.
                                await session.flush()
                                budget = dict(run.budget or {})
                                token_budget = int(budget.get("max_total_tokens") or 0)
                                cost_budget = float(budget.get("max_cost_usd") or 0)
                                if (
                                    token_budget > 0 and aggregate["total_tokens"] > token_budget
                                ) or (
                                    cost_budget > 0
                                    and aggregate["estimated_cost_usd"] > cost_budget
                                ):
                                    await session.commit()
                                    raise RuntimeError(
                                        "Run budget exceeded: "
                                        f"{aggregate['total_tokens']} tokens, "
                                        f"${aggregate['estimated_cost_usd']:.6f} estimated"
                                    )
                            # Debug chunks can contain raw provider payloads;
                            # use them for metering but do not persist them.
                            continue
                        if event_type == "start":
                            run.pyagent_run_id = event.get("run_id")
                            await emit(
                                "runtime.started",
                                {
                                    "run_id": event.get("run_id"),
                                    "model": event.get("model"),
                                    "provider": event.get("provider"),
                                },
                            )
                        elif event_type == "content_delta":
                            content_buffer += str(event.get("delta", ""))
                            if len(content_buffer) >= 400:
                                await emit(
                                    "assistant.delta",
                                    {"delta": content_buffer},
                                )
                                content_buffer = ""
                        elif event_type == "done":
                            if content_buffer:
                                await emit("assistant.delta", {"delta": content_buffer})
                                content_buffer = ""
                            response = str(event.get("response", ""))
                            run.response = response
                            run.messages = list(event.get("messages") or [])
                            if run.mode == "plan" and definition.slug == "experimenter":
                                existing_spec = await session.scalar(
                                    select(Artifact).where(
                                        Artifact.run_id == run.id,
                                        Artifact.kind == "experiment_spec",
                                    )
                                )
                                if existing_spec is None:
                                    try:
                                        payload = extract_json_object(response)
                                        spec = parse_experiment_spec(payload.get("spec", payload))
                                        display_name = str(
                                            payload.get("name") or spec.name
                                        )
                                        artifact = await create_experiment_spec_artifact(
                                            session,
                                            workspace_id=run.workspace_id,
                                            issue_id=run.issue_id,
                                            spec=spec,
                                            run_id=run.id,
                                            name=(
                                                display_name
                                                if display_name.startswith("Experiment:")
                                                else f"Experiment: {display_name}"
                                            ),
                                        )
                                        await emit(
                                            "artifact.created",
                                            {
                                                "artifact_id": str(artifact.id),
                                                "kind": artifact.kind,
                                                "name": artifact.name,
                                            },
                                        )
                                    except Exception as exc:
                                        await emit(
                                            "experiment_spec.invalid",
                                            {"error": str(exc)[:1000]},
                                        )
                            if run.mode == "plan" and definition.slug not in {
                                "project-planner",
                                "experimenter",
                            }:
                                metadata: dict[str, Any] = {"agent": definition.slug}
                                if run.source_artifact_id is not None:
                                    metadata["revision_of"] = str(run.source_artifact_id)
                                    if run.plan_content_hash:
                                        metadata["base_plan_hash"] = run.plan_content_hash
                                    feedback = run.tool_scope.get("plan_feedback")
                                    if feedback:
                                        metadata["feedback"] = str(feedback)
                                artifact = Artifact(
                                    workspace_id=run.workspace_id,
                                    run_id=run.id,
                                    issue_id=run.issue_id,
                                    kind="implementation_plan",
                                    name="Implementation plan",
                                    uri="",
                                    content=response,
                                    artifact_metadata=metadata,
                                )
                                session.add(artifact)
                                await session.flush()
                                await emit(
                                    "artifact.created",
                                    {
                                        "artifact_id": str(artifact.id),
                                        "kind": artifact.kind,
                                        "name": artifact.name,
                                    },
                                )
                            if definition.slug == "project-planner":
                                proposal = await session.scalar(
                                    select(Proposal).where(Proposal.run_id == run.id)
                                )
                                if proposal is None:
                                    summary, operations = parse_agent_plan(response)
                                    proposal = Proposal(
                                        workspace_id=run.workspace_id,
                                        run_id=run.id,
                                        project_id=run.project_id,
                                        summary=summary,
                                        operations=[
                                            operation.model_dump(mode="json")
                                            for operation in operations
                                        ],
                                    )
                                    session.add(proposal)
                                    await session.flush()
                                await emit(
                                    "proposal.created",
                                    {
                                        "proposal_id": str(proposal.id),
                                        "summary": proposal.summary,
                                        "operation_count": len(proposal.operations),
                                    },
                                )
                            if (
                                run.mode in {"execute", "revise"}
                                and executor is not None
                                and executor_run is not None
                            ):
                                await self._finalize_execution(
                                    session=session,
                                    run=run,
                                    executor=executor,
                                    clone_token=clone_token,
                                    linked=linked,
                                    base_branch=str(clone_branch or "main"),
                                    emit=emit,
                                )
                            run.status = "succeeded"
                            run.completed_at = datetime.now(UTC)
                            await revoke_run_capability(session, run)
                            final_thinking = str(event.get("thinking") or "")
                            if final_thinking:
                                await emit(
                                    "runtime.thinking",
                                    {"content": final_thinking},
                                )
                            await emit("run.completed", {"status": "succeeded"})
                            terminal = True
                        elif event_type == "error":
                            raise RuntimeError(str(event.get("message", "PyAgent run failed")))
                        else:
                            await emit(f"runtime.{event_type}", dict(event))
                        await session.commit()

                if not terminal:
                    await session.refresh(run)
                    if run.status == "cancelled":
                        return
                    raise RuntimeError("Agent runtime ended without a terminal event")
            except TimeoutError:
                await session.rollback()
                await self._fail_run(run_id, "Agent run timed out", timed_out=True)
            except asyncio.CancelledError:
                await session.rollback()
                await self._fail_run(run_id, "Worker stopped", cancelled=True)
                raise
            except Exception as exc:
                logger.exception("Agent run %s failed", run.id)
                await session.rollback()
                await self._fail_run(run_id, str(exc))
            finally:
                if executor_run is not None and executor is not None:
                    try:
                        await executor.stop_run(run_id)
                    except Exception as exc:
                        logger.warning("Failed to stop executor for %s: %s", run_id, exc)

    async def _finalize_execution(
        self,
        *,
        session,
        run: AgentRun,
        executor,
        clone_token: str | None,
        linked,
        base_branch: str,
        emit,
    ) -> None:
        if linked is None or clone_token is None:
            raise RuntimeError("Execution requires a linked repository and credential")
        branch = str(run.tool_scope.get("branch") or "")
        if not branch:
            raise RuntimeError("Execution branch is missing")
        resource, connection = linked
        if run.pull_request_id is not None:
            await self._validate_pull_request_target(
                session=session,
                run=run,
                resource=resource,
                connection=connection,
                branch=branch,
            )

        artifacts = await executor.collect_artifacts(
            run.id,
            base_branch=base_branch,
        )
        if not artifacts.get("has_changes"):
            raise RuntimeError("Execution completed without producing any changes")
        push_token = await get_git_connector(connection.provider).get_access_token(connection)
        await executor.push_branch(run.id, token=push_token, branch=branch)

        issue = await session.get(Issue, run.issue_id) if run.issue_id else None
        title = issue.title if issue is not None else "Agent execution changes"
        body = (
            f"Implemented from approved plan `{run.source_artifact_id}`.\n\n"
            f"{run.response[:5000]}\n\n"
            "---\n"
            + (
                "Updated by Control Center after an approved feedback-continuation run."
                if run.mode == "revise"
                else "Draft PR created by Control Center after an approved agent run."
            )
        )
        pr, created_pr = await self._ensure_pull_request(
            session=session,
            run=run,
            resource=resource,
            connection=connection,
            branch=branch,
            base_branch=base_branch,
            title=title,
            body=body,
        )
        run.pull_request_id = pr.id

        patch_artifact = None
        if artifacts.get("diff"):
            patch_artifact = Artifact(
                workspace_id=run.workspace_id,
                run_id=run.id,
                issue_id=run.issue_id,
                kind="patch",
                name="Execution diff",
                content=str(artifacts["diff"]),
                artifact_metadata={"branch": branch},
            )
            session.add(patch_artifact)
        pr_artifact = await session.scalar(
            select(Artifact).where(
                Artifact.workspace_id == run.workspace_id,
                Artifact.issue_id == run.issue_id,
                Artifact.kind == "pull_request",
                Artifact.uri == pr.url,
            )
        )
        if pr_artifact is None:
            pr_artifact = Artifact(
                workspace_id=run.workspace_id,
                run_id=run.id,
                issue_id=run.issue_id,
                kind="pull_request",
                name=f"Draft PR: {title}",
                uri=pr.url,
                content=body,
                artifact_metadata={
                    "number": pr.number,
                    "branch": branch,
                    "base": base_branch,
                    "url": pr.url,
                },
            )
            session.add(pr_artifact)
        else:
            pr_artifact.artifact_metadata = {
                **pr_artifact.artifact_metadata,
                "branch": branch,
                "base": base_branch,
                "url": pr.url,
            }
        summary_artifact = Artifact(
            workspace_id=run.workspace_id,
            run_id=run.id,
            issue_id=run.issue_id,
            kind="execution_summary",
            name="Execution summary",
            content=run.response,
            artifact_metadata={"branch": branch},
        )
        session.add(pr_artifact)
        session.add(summary_artifact)
        session.add(
            ToolInvocation(
                workspace_id=run.workspace_id,
                run_id=run.id,
                tool_name=(
                    "github.open_pull_request" if created_pr else "github.update_pull_request"
                ),
                arguments={"title": title, "head": branch, "base": base_branch},
                status="succeeded",
                result={"number": pr.number, "url": pr.url},
                external_ref=pr.url,
                completed_at=datetime.now(UTC),
            )
        )
        await session.flush()
        if patch_artifact is not None:
            await emit(
                "artifact.created",
                {
                    "artifact_id": str(patch_artifact.id),
                    "kind": patch_artifact.kind,
                    "name": patch_artifact.name,
                },
            )
        await emit(
            "artifact.created",
            {
                "artifact_id": str(pr_artifact.id),
                "kind": pr_artifact.kind,
                "name": pr_artifact.name,
                "url": pr_artifact.uri,
            },
        )
        await emit(
            "artifact.created",
            {
                "artifact_id": str(summary_artifact.id),
                "kind": summary_artifact.kind,
                "name": summary_artifact.name,
            },
        )
        await emit(
            "pull_request.updated",
            {
                "pull_request_id": str(pr.id),
                "number": pr.number,
                "url": pr.url,
                "created": created_pr,
            },
        )

    async def _validate_pull_request_target(
        self,
        *,
        session,
        run: AgentRun,
        resource,
        connection,
        branch: str,
    ) -> None:
        tracked = await session.get(ExternalPullRequest, run.pull_request_id)
        if tracked is None:
            raise RuntimeError("The continuation pull request no longer exists")
        if tracked.head_branch != branch:
            raise RuntimeError("Continuation branch does not match the tracked pull request")
        connector = get_git_connector(connection.provider)
        payload = await connector.request(
            connection,
            "GET",
            f"/repos/{resource.name}/pulls/{tracked.number}",
        )
        apply_pull_request_payload(tracked, payload)
        if tracked.state != "open" or tracked.merged:
            raise RuntimeError("The pull request is no longer open")
        await session.flush()

    async def _ensure_pull_request(
        self,
        *,
        session,
        run: AgentRun,
        resource,
        connection,
        branch: str,
        base_branch: str,
        title: str,
        body: str,
    ) -> tuple[ExternalPullRequest, bool]:
        connector = get_git_connector(connection.provider)
        if run.pull_request_id is not None:
            tracked = await session.get(ExternalPullRequest, run.pull_request_id)
            if tracked is None:
                raise RuntimeError("The continuation pull request no longer exists")
            if tracked.head_branch != branch:
                raise RuntimeError("Continuation branch does not match the tracked pull request")
            if tracked.state != "open" or tracked.merged:
                raise RuntimeError("The pull request is no longer open")
            payload = await connector.request(
                connection,
                "GET",
                f"/repos/{resource.name}/pulls/{tracked.number}",
            )
            apply_pull_request_payload(tracked, payload)
            return tracked, False

        existing = await session.scalar(
            select(ExternalPullRequest).where(
                ExternalPullRequest.repository_id == resource.id,
                ExternalPullRequest.head_branch == branch,
                ExternalPullRequest.state == "open",
            )
        )
        if existing is not None:
            if existing.issue_id is None:
                existing.issue_id = run.issue_id
            if existing.project_id is None:
                existing.project_id = run.project_id
            if existing.run_id is None:
                existing.run_id = run.id
            run.pull_request_id = existing.id
            return existing, False

        owner = resource.name.split("/", 1)[0]
        candidates = await connector.request(
            connection,
            "GET",
            f"/repos/{resource.name}/pulls",
            params={
                "state": "open",
                "head": f"{owner}:{branch}",
                "base": base_branch,
            },
        )
        created = False
        if candidates:
            payload = candidates[0]
        else:
            payload = await connector.request(
                connection,
                "POST",
                f"/repos/{resource.name}/pulls",
                json={
                    "title": title,
                    "head": branch,
                    "base": base_branch,
                    "body": body,
                    "draft": True,
                },
            )
            created = True
        tracked = await upsert_pull_request(
            session,
            connection=connection,
            repository=resource,
            payload=payload,
            issue_id=run.issue_id,
            run_id=run.id,
        )
        return tracked, created

    async def _fail_run(
        self,
        run_id: uuid.UUID,
        error: str,
        *,
        timed_out: bool = False,
        cancelled: bool = False,
    ) -> None:
        async with self.session_factory() as session:
            run = await session.get(AgentRun, run_id)
            if run is None or run.status in TERMINAL_STATUSES:
                return
            run.status = "timed_out" if timed_out else "cancelled" if cancelled else "failed"
            run.error = explain_provider_error(error)[:4000]
            run.completed_at = datetime.now(UTC)
            run.capability_token_hash = None
            run.capability_expires_at = None
            last_sequence = await session.scalar(
                select(RunEvent.sequence)
                .where(RunEvent.run_id == run_id)
                .order_by(RunEvent.sequence.desc())
                .limit(1)
            )
            session.add(
                RunEvent(
                    run_id=run_id,
                    sequence=int(last_sequence or 0) + 1,
                    type="run.failed",
                    payload={"status": run.status, "error": run.error},
                )
            )
            await session.commit()

    async def process_pending_webhooks(self, *, limit: int = 20) -> int:
        async with self.session_factory() as session:
            delivery_ids = list(
                (
                    await session.scalars(
                        select(WebhookDelivery.id)
                        .where(
                            WebhookDelivery.status.in_(["received", "failed"]),
                            WebhookDelivery.processing_attempts < 5,
                        )
                        .order_by(WebhookDelivery.received_at)
                        .limit(limit)
                    )
                ).all()
            )
        processed = 0
        for delivery_id in delivery_ids:
            async with self.session_factory() as session:
                delivery = await session.get(WebhookDelivery, delivery_id)
                if delivery is None:
                    continue
                delivery.processing_attempts += 1
                attempt = delivery.processing_attempts
                try:
                    await process_webhook_delivery(session, delivery)
                    await session.commit()
                    processed += 1
                except Exception as exc:
                    await session.rollback()
                    failed = await session.get(WebhookDelivery, delivery_id)
                    if failed is not None:
                        failed.status = "failed"
                        failed.processing_attempts = attempt
                        failed.processing_error = str(exc)[:4000]
                        await session.commit()
                    logger.warning("Webhook delivery %s failed: %s", delivery_id, exc)
        return processed

    async def reconcile_pull_requests(self, *, limit: int = 10) -> int:
        async with self.session_factory() as session:
            pull_request_ids = await pull_request_ids_due_for_sync(session, limit=limit)
        reconciled = 0
        for pull_request_id in pull_request_ids:
            async with self.session_factory() as session:
                pull_request = await session.get(ExternalPullRequest, pull_request_id)
                if pull_request is None:
                    continue
                try:
                    await sync_pull_request(session, pull_request)
                    await session.commit()
                    reconciled += 1
                except Exception as exc:
                    await session.rollback()
                    logger.warning(
                        "Pull-request reconciliation %s failed: %s", pull_request_id, exc
                    )
        return reconciled

    async def reconcile_external_jobs(self, *, limit: int = 5) -> int:
        async with self.session_factory() as session:
            job_ids = list(
                (
                    await session.scalars(
                        select(ExternalJob.id)
                        .where(
                            ExternalJob.external_id != "",
                            ExternalJob.status.not_in(TERMINAL_JOB_STATES),
                        )
                        .order_by(ExternalJob.last_synced_at)
                        .limit(limit)
                    )
                ).all()
            )
        reconciled = 0
        for job_id in job_ids:
            async with self.session_factory() as session:
                job = await session.get(ExternalJob, job_id)
                if job is None:
                    continue
                try:
                    await sync_external_job(session, job)
                    await session.commit()
                    reconciled += 1
                except Exception as exc:
                    await session.rollback()
                    logger.warning("External job reconciliation %s failed: %s", job_id, exc)
        return reconciled

    async def apply_retention(self) -> dict[str, int]:
        async with self.session_factory() as session:
            removed = await prune_retention(session)
            await session.commit()
            if any(removed.values()):
                logger.info("Retention removed %s", removed)
            return removed

    async def recover_interrupted_runs(self) -> None:
        """Fail runs left active by a previous worker process.

        The Compose deployment intentionally runs one worker. Multi-worker
        deployments will replace this with leases and heartbeat expiry.
        """
        async with self.session_factory() as session, session.begin():
            result = await session.scalars(
                select(AgentRun).where(AgentRun.status.in_(["preparing", "running"]))
            )
            interrupted = list(result.all())
            for run in interrupted:
                run.status = "failed"
                run.error = "Worker restarted before the run completed"
                run.completed_at = datetime.now(UTC)
                run.capability_token_hash = None
                run.capability_expires_at = None
                last_sequence = await session.scalar(
                    select(RunEvent.sequence)
                    .where(RunEvent.run_id == run.id)
                    .order_by(RunEvent.sequence.desc())
                    .limit(1)
                )
                session.add(
                    RunEvent(
                        run_id=run.id,
                        sequence=int(last_sequence or 0) + 1,
                        type="run.failed",
                        payload={"status": "failed", "error": run.error},
                    )
                )
            if interrupted:
                logger.warning("Recovered %d interrupted agent runs", len(interrupted))

    async def run_forever(self) -> None:
        logger.info("Agent worker started with runtime=%s", type(self.runtime).__name__)
        await self.recover_interrupted_runs()
        loop = asyncio.get_running_loop()
        next_reconcile = 0.0
        next_retention = 0.0
        next_job_reconcile = 0.0
        while True:
            run_id = await self.claim_next_run()
            if run_id is not None:
                try:
                    await self.execute(run_id)
                except Exception as exc:
                    # execute() owns a session that is closed during unwinding.
                    # Record failures here so setup errors cannot strand a run
                    # or terminate the worker loop.
                    logger.exception("Unhandled error executing run %s", run_id)
                    await self._fail_run(run_id, f"Worker execution failed: {exc}")
                continue
            await self.process_pending_webhooks()
            if loop.time() >= next_reconcile:
                await self.reconcile_pull_requests()
                next_reconcile = loop.time() + 60
            if loop.time() >= next_job_reconcile:
                await self.reconcile_external_jobs()
                next_job_reconcile = loop.time() + 30
            if loop.time() >= next_retention:
                await self.apply_retention()
                next_retention = loop.time() + 24 * 60 * 60
            await asyncio.sleep(1.0)


async def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    worker = RunWorker()
    await worker.run_forever()


if __name__ == "__main__":
    asyncio.run(main())
