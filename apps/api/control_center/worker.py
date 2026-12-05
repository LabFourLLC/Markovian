from __future__ import annotations

import asyncio
import logging
import uuid
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from sqlalchemy import select

from control_center.agents.runtime import AgentRuntime, PyAgentRuntime, get_runtime
from control_center.config import get_settings
from control_center.db import SessionLocal
from control_center.models import (
    AgentDefinition,
    AgentRun,
    Artifact,
    Issue,
    ModelProfile,
    Proposal,
    RunEvent,
    ToolInvocation,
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
from control_center.services.resources import get_linked_repository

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

            try:
                prompt, context = await build_run_prompt(session, run, definition)
                capability_token = await issue_run_capability(session, run, definition)
            except Exception as exc:
                await session.rollback()
                await self._fail_run(run_id, f"Run preparation failed: {exc}")
                return
            run.context = context
            run.status = "running"
            sequence = 0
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
                        if run.mode == "execute" and run.tool_scope.get("branch")
                        else None
                    )
                    executor_run = await executor.start_run(
                        run.id,
                        capability_token,
                        repository_url=repository_url,
                        clone_token=clone_token,
                        clone_branch=str(clone_branch) if clone_branch else None,
                        branch=branch,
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
                        if run.status == "cancelled":
                            return

                        event_type = str(event.get("type", "runtime.event"))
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
                            if run.mode == "plan" and definition.slug != "project-planner":
                                artifact = Artifact(
                                    workspace_id=run.workspace_id,
                                    run_id=run.id,
                                    issue_id=run.issue_id,
                                    kind="implementation_plan",
                                    name="Implementation plan",
                                    uri="",
                                    content=response,
                                    artifact_metadata={"agent": definition.slug},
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
                                run.mode == "execute"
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
            "---\nDraft PR created by Control Center after an approved agent run."
        )
        connector = get_git_connector(connection.provider)
        pr = await connector.request(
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
        pr_artifact = Artifact(
            workspace_id=run.workspace_id,
            run_id=run.id,
            issue_id=run.issue_id,
            kind="pull_request",
            name=f"Draft PR: {title}",
            uri=str(pr.get("html_url", "")),
            content=body,
            artifact_metadata={
                "number": pr.get("number"),
                "branch": branch,
                "base": base_branch,
                "url": pr.get("html_url"),
            },
        )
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
                tool_name="github.open_pull_request",
                arguments={"title": title, "head": branch, "base": base_branch},
                status="succeeded",
                result={"number": pr.get("number"), "url": pr.get("html_url")},
                external_ref=str(pr.get("html_url", "")),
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
        while True:
            run_id = await self.claim_next_run()
            if run_id is None:
                await asyncio.sleep(1.0)
                continue
            await self.execute(run_id)


async def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    worker = RunWorker()
    await worker.run_forever()


if __name__ == "__main__":
    asyncio.run(main())
