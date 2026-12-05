from __future__ import annotations

import asyncio
import uuid
from dataclasses import dataclass

import httpx

from control_center.config import get_settings


@dataclass(frozen=True, slots=True)
class ExecutorRun:
    run_id: uuid.UUID
    container_id: str
    base_url: str
    status: str


class ExecutorClient:
    def __init__(self, base_url: str, shared_secret: str) -> None:
        self.base_url = base_url.rstrip("/")
        self.headers = {"X-Executor-Token": shared_secret}

    async def start_run(
        self,
        run_id: uuid.UUID,
        capability_token: str,
        *,
        repository_url: str | None = None,
        clone_token: str | None = None,
        clone_branch: str | None = None,
        branch: str | None = None,
        resume_branch: bool = False,
    ) -> ExecutorRun:
        async with httpx.AsyncClient(base_url=self.base_url, timeout=60) as client:
            response = await client.post(
                "/runs",
                headers=self.headers,
                json={
                    "run_id": str(run_id),
                    "capability_token": capability_token,
                    "repository_url": repository_url,
                    "clone_token": clone_token,
                    "clone_branch": clone_branch,
                    "branch": branch,
                    "resume_branch": resume_branch,
                },
            )
            response.raise_for_status()
            return ExecutorRun(**response.json())

    async def collect_artifacts(
        self,
        run_id: uuid.UUID,
        *,
        base_branch: str = "main",
    ) -> dict:
        async with httpx.AsyncClient(base_url=self.base_url, timeout=60) as client:
            response = await client.post(
                f"/runs/{run_id}/artifacts",
                headers=self.headers,
                json={"base_branch": base_branch},
            )
            response.raise_for_status()
            return response.json()

    async def push_branch(
        self,
        run_id: uuid.UUID,
        *,
        token: str,
        branch: str,
    ) -> dict:
        async with httpx.AsyncClient(base_url=self.base_url, timeout=120) as client:
            response = await client.post(
                f"/runs/{run_id}/push",
                headers=self.headers,
                json={"token": token, "branch": branch},
            )
            if response.status_code >= 400:
                raise RuntimeError(
                    f"Executor push failed ({response.status_code}): {response.text[:1000]}"
                )
            return response.json()

    async def stop_run(self, run_id: uuid.UUID) -> None:
        async with httpx.AsyncClient(base_url=self.base_url, timeout=30) as client:
            response = await client.delete(f"/runs/{run_id}", headers=self.headers)
            if response.status_code not in {204, 404}:
                response.raise_for_status()

    async def wait_until_ready(self, base_url: str, timeout: float = 90) -> None:
        deadline = asyncio.get_running_loop().time() + timeout
        async with httpx.AsyncClient(timeout=3) as client:
            while True:
                try:
                    response = await client.get(f"{base_url}/health")
                    if response.status_code == 200:
                        return
                except httpx.HTTPError:
                    pass
                if asyncio.get_running_loop().time() >= deadline:
                    raise TimeoutError("Agent runtime did not become ready")
                await asyncio.sleep(0.5)


def get_executor_client() -> ExecutorClient | None:
    settings = get_settings()
    if not settings.executor_url:
        return None
    return ExecutorClient(settings.executor_url, settings.executor_shared_secret)
