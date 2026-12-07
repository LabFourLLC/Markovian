from __future__ import annotations

import asyncio
import json
import logging
import uuid
from contextlib import asynccontextmanager
from datetime import UTC, datetime, timedelta
from typing import Any

import docker
from docker.errors import NotFound
from fastapi import FastAPI, Header, HTTPException
from pydantic import BaseModel, Field, field_validator

from control_center.config import get_settings

logger = logging.getLogger(__name__)
RUN_LABEL = "control-center.agent-run"


class ExecutorRunRequest(BaseModel):
    run_id: uuid.UUID
    capability_token: str = Field(min_length=20)
    repository_url: str | None = None
    clone_token: str | None = None
    clone_branch: str | None = None
    branch: str | None = Field(default=None, pattern=r"^[A-Za-z0-9._/-]+$")
    resume_branch: bool = False

    @field_validator("branch")
    @classmethod
    def branch_must_be_safe(cls, value: str | None) -> str | None:
        if value is not None and (".." in value or value.startswith("/") or value.endswith("/")):
            raise ValueError("Invalid branch name")
        return value


class ExecutorPushRequest(BaseModel):
    token: str = Field(min_length=1)
    branch: str = Field(pattern=r"^[A-Za-z0-9._/-]+$")

    @field_validator("branch")
    @classmethod
    def branch_must_be_safe(cls, value: str) -> str:
        if ".." in value or value.startswith("/") or value.endswith("/"):
            raise ValueError("Invalid branch name")
        return value


class ExecutorArtifactsRequest(BaseModel):
    base_branch: str = Field(default="main", pattern=r"^[A-Za-z0-9._/-]+$")


class ExecutorRunResponse(BaseModel):
    run_id: uuid.UUID
    container_id: str
    base_url: str
    status: str


class DockerRunManager:
    def __init__(self) -> None:
        self.settings = get_settings()
        self._client = None

    @property
    def client(self):
        if self._client is None:
            self._client = docker.from_env()
        return self._client

    def _name(self, run_id: uuid.UUID) -> str:
        return f"cc-agent-{run_id}"

    def _volume_name(self, run_id: uuid.UUID) -> str:
        return f"cc-agent-workspace-{run_id}"

    def create_run(self, payload: ExecutorRunRequest) -> ExecutorRunResponse:
        settings = self.settings
        name = self._name(payload.run_id)
        volume_name = self._volume_name(payload.run_id)
        mcp_config = {
            "mcpServers": {
                "control_center": {
                    "url": settings.tool_gateway_url,
                    "headers": {
                        "Authorization": f"Bearer {payload.capability_token}",
                    },
                }
            }
        }
        environment = {
            "HOME": "/data/pyagent",
            "PYAGENT_USER_DIR": "/data/pyagent",
            "PYAGENT_PROVIDER": settings.pyagent_provider,
            "PYAGENT_MODEL": settings.pyagent_model,
            "PYAGENT_API_MODE": settings.pyagent_api_mode,
            "PYAGENT_MAX_ITERATIONS": str(settings.pyagent_max_iterations),
            "PYAGENT_API_KEY_ENV": "OPENAI_API_KEY",
            "PYAGENT_API_KEY": settings.pyagent_api_key,
            "PYAGENT_BASE_URL": settings.pyagent_provider_base_url or "",
            "OPENAI_API_KEY": settings.openai_api_key,
            "MCP_CONFIG_JSON": json.dumps(mcp_config),
            "CLONE_URL": payload.repository_url or "",
            "CLONE_TOKEN": payload.clone_token or "",
            "CLONE_BRANCH": payload.clone_branch or "",
            "CHECKOUT_BRANCH": payload.branch or "",
            "RESUME_BRANCH": "true" if payload.resume_branch else "false",
            # Git executes credential helpers through a shell. Supplying the
            # helper through config avoids writing an executable token helper
            # into the noexec /tmp tmpfs used by isolated containers.
            "GIT_CONFIG_COUNT": "2",
            "GIT_CONFIG_KEY_0": "credential.helper",
            "GIT_CONFIG_VALUE_0": "",
            "GIT_CONFIG_KEY_1": "credential.helper",
            "GIT_CONFIG_VALUE_1": (
                '!f() { echo username=x-access-token; echo "password=$CLONE_TOKEN"; }; f'
            ),
            "PYAGENT_LOGGING": "off",
            "HTTP_PROXY": settings.agent_http_proxy if settings.agent_egress_network else "",
            "HTTPS_PROXY": settings.agent_http_proxy if settings.agent_egress_network else "",
            "http_proxy": settings.agent_http_proxy if settings.agent_egress_network else "",
            "https_proxy": settings.agent_http_proxy if settings.agent_egress_network else "",
            "NO_PROXY": "tool-gateway,localhost,127.0.0.1",
            "no_proxy": "tool-gateway,localhost,127.0.0.1",
            "GIT_AUTHOR_NAME": "Control Center Agent",
            "GIT_AUTHOR_EMAIL": "agent@control-center.local",
            "GIT_COMMITTER_NAME": "Control Center Agent",
            "GIT_COMMITTER_EMAIL": "agent@control-center.local",
        }
        command = (
            "mkdir -p /data/pyagent && "
            "printf '%s' \"$MCP_CONFIG_JSON\" > /data/pyagent/mcp.json && "
            'if [ -n "$CLONE_URL" ]; then '
            'if [ -n "$CLONE_BRANCH" ]; then BRANCH_ARG="--branch $CLONE_BRANCH"; '
            "else BRANCH_ARG=''; fi && "
            "GIT_TERMINAL_PROMPT=0 "
            'git clone --depth 50 $BRANCH_ARG "$CLONE_URL" /work/repo && '
            'if [ -n "$CHECKOUT_BRANCH" ]; then '
            'if [ "$RESUME_BRANCH" = "true" ]; then '
            'git -C /work/repo fetch origin "$CHECKOUT_BRANCH" && '
            'git -C /work/repo checkout -B "$CHECKOUT_BRANCH" FETCH_HEAD; '
            'else git -C /work/repo checkout -b "$CHECKOUT_BRANCH"; fi; fi && '
            "unset CLONE_TOKEN CLONE_URL CLONE_BRANCH CHECKOUT_BRANCH RESUME_BRANCH "
            "GIT_CONFIG_COUNT GIT_CONFIG_KEY_0 GIT_CONFIG_VALUE_0 "
            "GIT_CONFIG_KEY_1 GIT_CONFIG_VALUE_1; "
            "fi && "
            "unset MCP_CONFIG_JSON && "
            "exec pyagent serve --host 0.0.0.0 --port 8001"
        )
        try:
            self.client.volumes.get(volume_name)
        except NotFound:
            self.client.volumes.create(name=volume_name)

        try:
            run_kwargs = {
                "command": ["sh", "-c", command],
                "name": name,
                "network": settings.agent_egress_network or settings.executor_network,
                "environment": environment,
                "volumes": {volume_name: {"bind": "/work", "mode": "rw"}},
                "working_dir": "/work",
                "user": "10001:10001",
                "read_only": True,
                "tmpfs": {
                    "/tmp": "size=512m,mode=1777,noexec,nosuid,nodev",
                    "/data/pyagent": "size=64m,mode=1777,noexec,nosuid,nodev",
                },
                "cap_drop": ["ALL"],
                "security_opt": ["no-new-privileges:true"],
                "mem_limit": settings.agent_run_memory,
                "nano_cpus": int(settings.agent_run_cpus * 1_000_000_000),
                "pids_limit": settings.agent_run_pids_limit,
                "labels": {RUN_LABEL: str(payload.run_id)},
            }
            if settings.agent_egress_network:
                container = self.client.containers.create(
                    settings.agent_runner_image,
                    **run_kwargs,
                )
                if settings.agent_tool_network:
                    self.client.networks.get(settings.agent_tool_network).connect(container)
                container.start()
            else:
                container = self.client.containers.run(
                    settings.agent_runner_image,
                    detach=True,
                    **run_kwargs,
                )
        except Exception:
            try:
                self.client.volumes.get(volume_name).remove(force=True)
            except Exception:
                pass
            raise
        return ExecutorRunResponse(
            run_id=payload.run_id,
            container_id=container.id,
            base_url=f"http://{name}:8001",
            status="starting",
        )

    def get_run(self, run_id: uuid.UUID) -> ExecutorRunResponse:
        try:
            container = self.client.containers.get(self._name(run_id))
        except NotFound as exc:
            raise KeyError(str(run_id)) from exc
        return ExecutorRunResponse(
            run_id=run_id,
            container_id=container.id,
            base_url=f"http://{self._name(run_id)}:8001",
            status=container.status,
        )

    def collect_artifacts(
        self,
        run_id: uuid.UUID,
        *,
        base_branch: str = "main",
    ) -> dict[str, Any]:
        try:
            container = self.client.containers.get(self._name(run_id))
        except NotFound as exc:
            raise KeyError(str(run_id)) from exc
        container.exec_run(["git", "-C", "/work/repo", "add", "-A"])
        committed_diff = container.exec_run(
            [
                "git",
                "-C",
                "/work/repo",
                "diff",
                f"origin/{base_branch}...HEAD",
                "--no-ext-diff",
            ]
        )
        worktree_diff = container.exec_run(
            ["git", "-C", "/work/repo", "diff", "HEAD", "--no-ext-diff"]
        )
        status_result = container.exec_run(["git", "-C", "/work/repo", "status", "--porcelain"])
        commits_result = container.exec_run(
            [
                "git",
                "-C",
                "/work/repo",
                "rev-list",
                "--count",
                "HEAD",
                "--not",
                "--remotes=origin",
            ]
        )
        committed = committed_diff.output.decode("utf-8", errors="replace")
        worktree = worktree_diff.output.decode("utf-8", errors="replace")
        status = status_result.output.decode("utf-8", errors="replace")
        commits_ahead = int(commits_result.output.decode().strip() or "0")
        return {
            "diff": "\n".join(part for part in (committed, worktree) if part),
            "status": status,
            "commits_ahead": commits_ahead,
            "has_changes": bool(status.strip()) or commits_ahead > 0,
        }

    def push_branch(
        self,
        run_id: uuid.UUID,
        *,
        token: str,
        branch: str,
    ) -> dict[str, Any]:
        if ".." in branch:
            raise ValueError("Invalid branch name")
        try:
            container = self.client.containers.get(self._name(run_id))
        except NotFound as exc:
            raise KeyError(str(run_id)) from exc
        script = (
            "git -C /work/repo add -A && "
            "(git -C /work/repo commit -m 'Agent execution changes' || true) && "
            "GIT_TERMINAL_PROMPT=0 git -c credential.helper= -c "
            '"credential.helper=!f() { echo username=x-access-token; '
            'echo password=\\$GIT_TOKEN; }; f" '
            f"-C /work/repo push origin {branch}"
        )
        result = container.exec_run(
            ["sh", "-c", script],
            environment={"GIT_TOKEN": token},
        )
        output = result.output.decode("utf-8", errors="replace")
        if result.exit_code != 0:
            raise RuntimeError(f"git push failed: {output[:2000]}")
        return {"output": output[-4000:]}

    def delete_run(self, run_id: uuid.UUID) -> None:
        name = self._name(run_id)
        try:
            container = self.client.containers.get(name)
            container.stop(timeout=10)
            container.remove(force=True)
        except NotFound:
            pass
        try:
            self.client.volumes.get(self._volume_name(run_id)).remove(force=True)
        except NotFound:
            pass

    def reap_stale(self) -> int:
        settings = self.settings
        cutoff = datetime.now(UTC) - timedelta(seconds=settings.agent_run_timeout_seconds + 900)
        removed = 0
        for container in self.client.containers.list(
            all=True,
            filters={"label": RUN_LABEL},
        ):
            created_raw = container.attrs.get("Created", "")
            try:
                created = datetime.fromisoformat(created_raw.replace("Z", "+00:00"))
            except ValueError:
                continue
            if created < cutoff:
                run_id = container.attrs.get("Config", {}).get("Labels", {}).get(RUN_LABEL)
                container.remove(force=True)
                if run_id:
                    try:
                        self.client.volumes.get(self._volume_name(uuid.UUID(run_id))).remove(
                            force=True
                        )
                    except (NotFound, ValueError):
                        pass
                removed += 1
        return removed


manager = DockerRunManager()


async def _reaper() -> None:
    while True:
        await asyncio.sleep(300)
        try:
            removed = await asyncio.to_thread(manager.reap_stale)
            if removed:
                logger.warning("Reaped %d stale agent containers", removed)
        except Exception as exc:
            logger.warning("Agent reaper failed: %s", exc)


@asynccontextmanager
async def lifespan(_: FastAPI):
    task = asyncio.create_task(_reaper())
    yield
    task.cancel()


app = FastAPI(
    title="Control Center Executor",
    lifespan=lifespan,
    telemetry={"logs": False},
)


def _authorize(token: str | None) -> None:
    if token != get_settings().executor_shared_secret:
        raise HTTPException(status_code=401, detail="Invalid executor token")


@app.get("/health")
async def health() -> dict[str, str]:
    return {"status": "ok", "service": "executor"}


@app.post("/runs", response_model=ExecutorRunResponse, status_code=201)
async def create_run(
    payload: ExecutorRunRequest,
    x_executor_token: str | None = Header(default=None),
) -> ExecutorRunResponse:
    _authorize(x_executor_token)
    try:
        return await asyncio.to_thread(manager.create_run, payload)
    except Exception as exc:
        logger.exception("Failed to create agent run container")
        raise HTTPException(status_code=500, detail=str(exc)) from exc


@app.get("/runs/{run_id}", response_model=ExecutorRunResponse)
async def get_run(
    run_id: uuid.UUID,
    x_executor_token: str | None = Header(default=None),
) -> ExecutorRunResponse:
    _authorize(x_executor_token)
    try:
        return await asyncio.to_thread(manager.get_run, run_id)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail="Run container not found") from exc


@app.post("/runs/{run_id}/artifacts")
async def collect_run_artifacts(
    run_id: uuid.UUID,
    payload: ExecutorArtifactsRequest,
    x_executor_token: str | None = Header(default=None),
) -> dict[str, Any]:
    _authorize(x_executor_token)
    try:
        return await asyncio.to_thread(
            manager.collect_artifacts,
            run_id,
            base_branch=payload.base_branch,
        )
    except KeyError as exc:
        raise HTTPException(status_code=404, detail="Run container not found") from exc


@app.post("/runs/{run_id}/push")
async def push_run_branch(
    run_id: uuid.UUID,
    payload: ExecutorPushRequest,
    x_executor_token: str | None = Header(default=None),
) -> dict[str, Any]:
    _authorize(x_executor_token)
    try:
        return await asyncio.to_thread(
            manager.push_branch,
            run_id,
            token=payload.token,
            branch=payload.branch,
        )
    except KeyError as exc:
        raise HTTPException(status_code=404, detail="Run container not found") from exc
    except Exception as exc:
        raise HTTPException(status_code=500, detail=str(exc)) from exc


@app.delete("/runs/{run_id}", status_code=204)
async def delete_run(
    run_id: uuid.UUID,
    x_executor_token: str | None = Header(default=None),
) -> None:
    _authorize(x_executor_token)
    await asyncio.to_thread(manager.delete_run, run_id)
