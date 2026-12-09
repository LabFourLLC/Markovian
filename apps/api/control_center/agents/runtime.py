from __future__ import annotations

import asyncio
import json
from collections.abc import AsyncIterator
from pathlib import Path
from typing import Any, Protocol
from uuid import UUID

import httpx

from control_center.agents.registry import TOOL_REGISTRY
from control_center.config import get_settings
from control_center.models import AgentDefinition, AgentRun, ModelProfile
from control_center.services.model_profiles import sync_profile_to_pyagent


class AgentRuntime(Protocol):
    async def stream(
        self,
        *,
        run: AgentRun,
        definition: AgentDefinition,
        prompt: str,
        capability_token: str | None = None,
        model_profile: ModelProfile | None = None,
    ) -> AsyncIterator[dict[str, Any]]:
        pass


def runtime_tool_names(
    definition: AgentDefinition,
    *,
    include_gateway: bool = False,
) -> list[str]:
    names: set[str] = set()
    for tool_name in definition.allowed_tools:
        spec = TOOL_REGISTRY.get(tool_name)
        if spec is not None:
            names.update(spec.runtime_tools)
            if include_gateway and spec.gateway:
                names.add(f"mcp__control_center__{tool_name.replace('.', '_')}")
    return sorted(names)


class PyAgentRuntime:
    """Private HTTP adapter for PyAgent.

    PyAgent is never exposed to browsers. The application persists its own
    durable run state and treats PyAgent events as runtime input.
    """

    def __init__(
        self,
        base_url: str | None = None,
        *,
        workspace_root: Path | None = None,
        isolated_workspace: bool = False,
        include_gateway_tools: bool = False,
    ) -> None:
        settings = get_settings()
        self.base_url = (base_url or settings.pyagent_base_url).rstrip("/")
        self.workspace_root = workspace_root or settings.agent_workspace_root
        self.isolated_workspace = isolated_workspace
        self.include_gateway_tools = include_gateway_tools

    async def _ensure_agent(
        self,
        client: httpx.AsyncClient,
        definition: AgentDefinition,
        workspace: Path,
    ) -> int | None:
        desired = {
            "description": definition.description,
            "tools": runtime_tool_names(
                definition,
                include_gateway=self.include_gateway_tools,
            ),
            "workspace": str(workspace),
            "max_iterations": definition.max_iterations,
            "skills": definition.skills,
            "labels": {"application": "control-center"},
            "capabilities": [],
            "profile": definition.model_profile,
            "model": definition.model_override,
            "prompt": None,
            "generation": None,
        }
        response = await client.get(f"/agents/{definition.slug}")
        if response.status_code == 200:
            existing = response.json()
            changed = any(existing.get(key) != value for key, value in desired.items())
            if not changed:
                return existing.get("revision")
            updated = await client.put(f"/agents/{definition.slug}", json=desired)
            updated.raise_for_status()
            return updated.json().get("revision")
        if response.status_code != 404:
            response.raise_for_status()

        created = await client.post(
            "/agents",
            json={"name": definition.slug, **desired},
        )
        created.raise_for_status()
        return created.json().get("revision")

    async def stream(
        self,
        *,
        run: AgentRun,
        definition: AgentDefinition,
        prompt: str,
        capability_token: str | None = None,
        model_profile: ModelProfile | None = None,
    ) -> AsyncIterator[dict[str, Any]]:
        workspace = (
            self.workspace_root if self.isolated_workspace else self.workspace_root / str(run.id)
        )
        workspace.mkdir(parents=True, exist_ok=True)
        timeout = httpx.Timeout(connect=10.0, read=None, write=30.0, pool=30.0)
        async with httpx.AsyncClient(base_url=self.base_url, timeout=timeout) as client:
            if model_profile is not None:
                await sync_profile_to_pyagent(model_profile, base_url=self.base_url)
            agent_revision = await self._ensure_agent(client, definition, workspace)
            yield {
                "type": "agent.synchronized",
                "agent": definition.slug,
                "revision": agent_revision,
            }
            payload = {
                "message": prompt,
                "messages": run.messages,
                "cwd": str(workspace),
                "revision": agent_revision,
            }
            async with client.stream(
                "POST",
                f"/agents/{definition.slug}/run/stream",
                params={"include_debug": "true"},
                json=payload,
            ) as response:
                if response.status_code >= 400:
                    body = (await response.aread()).decode("utf-8", errors="replace")
                    raise RuntimeError(f"PyAgent returned {response.status_code}: {body[:2000]}")
                data_lines: list[str] = []
                async for line in response.aiter_lines():
                    if line == "":
                        if data_lines:
                            raw = "\n".join(data_lines)
                            data_lines = []
                            if raw.strip() and raw.strip() != "[DONE]":
                                yield json.loads(raw)
                        continue
                    if line.startswith(":"):
                        continue
                    if line.startswith("data:"):
                        data_lines.append(line[5:].lstrip())
                if data_lines:
                    yield json.loads("\n".join(data_lines))


class FakeAgentRuntime:
    """Deterministic runtime used by tests and offline UI development."""

    async def stream(
        self,
        *,
        run: AgentRun,
        definition: AgentDefinition,
        prompt: str,
        capability_token: str | None = None,
        model_profile: ModelProfile | None = None,
    ) -> AsyncIterator[dict[str, Any]]:
        await asyncio.sleep(0.05)
        yield {"type": "start", "run_id": f"fake-{run.id}", "model": "fake-planner"}
        plan = {
            "summary": "A thin foundation slice followed by the first end-to-end workflow.",
            "operations": [
                {
                    "type": "create_milestone",
                    "ref": "foundation",
                    "title": "Foundation and first workflow",
                    "description": (
                        "Establish the work graph and prove one agent-assisted workflow."
                    ),
                },
                {
                    "type": "create_deliverable",
                    "ref": "planner",
                    "milestone_ref": "foundation",
                    "title": "Reviewable project plan",
                    "description": "An agent proposes a plan and a human applies it.",
                    "acceptance_criteria": (
                        "The proposal is visible before changes; approval creates all records; "
                        "rejection creates none."
                    ),
                },
                {
                    "type": "create_issue",
                    "milestone_ref": "foundation",
                    "deliverable_ref": "planner",
                    "title": "Implement proposal review and approval",
                    "description": f"Derived from the request: {run.prompt[:500]}",
                    "priority": "high",
                    "estimate": 3,
                },
            ],
        }
        text = json.dumps(plan)
        midpoint = len(text) // 2
        yield {"type": "content_delta", "delta": text[:midpoint]}
        await asyncio.sleep(0.05)
        yield {"type": "content_delta", "delta": text[midpoint:]}
        yield {
            "type": "debug",
            "label": "llm_chunk",
            "data": {
                "usage": {
                    "prompt_tokens": 120,
                    "completion_tokens": 45,
                    "total_tokens": 165,
                    "reasoning_tokens": 0,
                }
            },
        }
        yield {
            "type": "done",
            "response": text,
            "messages": [
                {"role": "user", "content": prompt},
                {"role": "assistant", "content": text},
            ],
            "run_id": f"fake-{run.id}",
        }


def get_runtime() -> AgentRuntime:
    settings = get_settings()
    if settings.agent_runtime == "fake":
        return FakeAgentRuntime()
    if settings.agent_runtime == "pyagent":
        return PyAgentRuntime()
    raise ValueError(f"Unsupported AGENT_RUNTIME: {settings.agent_runtime}")


def runtime_identity(run_id: UUID) -> str:
    return str(run_id)
