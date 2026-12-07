from __future__ import annotations

import asyncio
import json
from dataclasses import asdict, is_dataclass
from typing import Any, Protocol

from control_center.models import IntegrationConnection
from control_center.services.crypto import decrypt_secret


class HFJobsConnector(Protocol):
    async def validate(self) -> dict[str, Any]: ...

    async def list_hardware(self) -> list[dict[str, Any]]: ...

    async def submit_job(self, payload: dict[str, Any]) -> dict[str, Any]: ...

    async def get_job(self, job_id: str) -> dict[str, Any]: ...

    async def get_logs(self, job_id: str, *, tail: int = 200) -> str: ...

    async def get_metrics(self, job_id: str) -> dict[str, Any]: ...

    async def resolve_repo_revision(
        self, repo_type: str, repo_id: str, revision: str
    ) -> str: ...

    async def list_bucket_files(
        self, bucket_id: str, *, prefix: str = "", limit: int = 200
    ) -> list[dict[str, Any]]: ...

    async def cancel_job(self, job_id: str) -> None: ...


class WandbConnector(Protocol):
    async def validate(self) -> dict[str, Any]: ...

    async def query_runs(
        self,
        *,
        entity: str,
        project: str,
        filters: dict[str, Any] | None = None,
        limit: int = 20,
    ) -> list[dict[str, Any]]: ...

    async def get_run_summary(
        self, *, entity: str, project: str, run_id: str
    ) -> dict[str, Any]: ...


def _secret_payload(connection: IntegrationConnection) -> dict[str, Any]:
    if not connection.secret_ciphertext:
        return {}
    value = json.loads(decrypt_secret(connection.secret_ciphertext))
    return value if isinstance(value, dict) else {}


def _json_value(value: Any) -> Any:
    if is_dataclass(value):
        return asdict(value)
    if isinstance(value, dict):
        return {key: _json_value(item) for key, item in value.items()}
    if isinstance(value, list | tuple):
        return [_json_value(item) for item in value]
    if hasattr(value, "value"):
        return value.value
    if hasattr(value, "isoformat"):
        return value.isoformat()
    return value


def _job_dict(job: Any) -> dict[str, Any]:
    payload = _json_value(job)
    if not isinstance(payload, dict):
        return {"id": str(job)}
    status = payload.get("status") or {}
    if isinstance(status, dict):
        payload["stage"] = status.get("stage")
        payload["status_message"] = status.get("message")
    return payload


class HuggingFaceJobsConnector:
    def __init__(self, *, token: str, namespace: str = "") -> None:
        self.token = token
        self.namespace = namespace

    def _api(self):
        from huggingface_hub import HfApi

        return HfApi(token=self.token)

    async def validate(self) -> dict[str, Any]:
        def call():
            info = self._api().whoami()
            return {
                "name": info.get("name") or info.get("fullname") or "huggingface",
                "type": info.get("type"),
                "namespace": self.namespace,
            }

        return await asyncio.to_thread(call)

    async def list_hardware(self) -> list[dict[str, Any]]:
        def call():
            return [_json_value(item) for item in self._api().list_jobs_hardware()]

        return await asyncio.to_thread(call)

    async def submit_job(self, payload: dict[str, Any]) -> dict[str, Any]:
        def call():
            from huggingface_hub import Volume

            request = dict(payload)
            volumes = [Volume(**item) for item in request.pop("volumes", [])]
            job = self._api().run_job(
                **request,
                volumes=volumes or None,
                namespace=self.namespace or None,
            )
            return _job_dict(job)

        return await asyncio.to_thread(call)

    async def get_job(self, job_id: str) -> dict[str, Any]:
        def call():
            return _job_dict(
                self._api().inspect_job(
                    job_id=job_id,
                    namespace=self.namespace or None,
                )
            )

        return await asyncio.to_thread(call)

    async def get_logs(self, job_id: str, *, tail: int = 200) -> str:
        def call():
            lines = self._api().fetch_job_logs(
                job_id=job_id,
                namespace=self.namespace or None,
                follow=False,
                tail=tail,
            )
            return "\n".join(str(line) for line in lines)

        return await asyncio.to_thread(call)

    async def get_metrics(self, job_id: str) -> dict[str, Any]:
        def call():
            metrics = list(
                self._api().fetch_job_metrics(
                    job_id=job_id,
                    namespace=self.namespace or None,
                )
            )
            return _json_value(metrics[-1]) if metrics else {}

        return await asyncio.to_thread(call)

    async def resolve_repo_revision(
        self, repo_type: str, repo_id: str, revision: str
    ) -> str:
        def call():
            api = self._api()
            if repo_type == "model":
                info = api.model_info(repo_id=repo_id, revision=revision)
            elif repo_type == "dataset":
                info = api.dataset_info(repo_id=repo_id, revision=revision)
            elif repo_type == "space":
                info = api.space_info(repo_id=repo_id, revision=revision)
            else:
                raise ValueError(f"Unsupported repository volume type: {repo_type}")
            return str(getattr(info, "sha", "") or "")

        return await asyncio.to_thread(call)

    async def list_bucket_files(
        self, bucket_id: str, *, prefix: str = "", limit: int = 200
    ) -> list[dict[str, Any]]:
        def call():
            entries = self._api().list_bucket_tree(
                bucket_id=bucket_id,
                prefix=prefix or None,
                recursive=True,
            )
            results: list[dict[str, Any]] = []
            for entry in entries:
                payload = _json_value(entry)
                if isinstance(payload, dict):
                    results.append(payload)
                if len(results) >= limit:
                    break
            return results

        return await asyncio.to_thread(call)

    async def cancel_job(self, job_id: str) -> None:
        def call():
            self._api().cancel_job(
                job_id=job_id,
                namespace=self.namespace or None,
            )

        await asyncio.to_thread(call)


class WandbSdkConnector:
    def __init__(self, *, api_key: str, base_url: str = "") -> None:
        self.api_key = api_key
        self.base_url = base_url

    def _api(self):
        import wandb

        overrides = {"base_url": self.base_url} if self.base_url else None
        return wandb.Api(api_key=self.api_key, overrides=overrides)

    async def validate(self) -> dict[str, Any]:
        def call():
            viewer = self._api().viewer
            return {
                "name": getattr(viewer, "username", "wandb"),
                "entity": getattr(viewer, "entity", ""),
            }

        return await asyncio.to_thread(call)

    async def query_runs(
        self,
        *,
        entity: str,
        project: str,
        filters: dict[str, Any] | None = None,
        limit: int = 20,
    ) -> list[dict[str, Any]]:
        def call():
            path = f"{entity}/{project}" if entity else project
            runs = self._api().runs(
                path,
                filters=filters or {},
                per_page=min(max(limit, 1), 100),
            )
            results = []
            for run in runs:
                results.append(
                    {
                        "id": str(run.id),
                        "name": str(run.name),
                        "state": str(run.state),
                        "url": str(run.url),
                        "entity": str(run.entity),
                        "project": str(run.project),
                        "summary": _json_value(dict(run.summary)),
                        "config": _json_value(dict(run.config)),
                        "created_at": str(getattr(run, "created_at", "")),
                    }
                )
                if len(results) >= limit:
                    break
            return results

        return await asyncio.to_thread(call)

    async def get_run_summary(self, *, entity: str, project: str, run_id: str) -> dict[str, Any]:
        def call():
            path = f"{entity}/{project}/{run_id}" if entity else f"{project}/{run_id}"
            run = self._api().run(path)
            summary = {
                key: _json_value(value)
                for key, value in dict(run.summary).items()
                if not key.startswith("_")
            }
            if not summary:
                # Some W&B deployments expose logged metrics through history
                # before (or instead of) the public summary mapping.
                history = run.history(samples=1, pandas=False)
                if history:
                    summary = {
                        key: _json_value(value)
                        for key, value in history[-1].items()
                        if not key.startswith("_")
                    }
            return {
                "id": str(run.id),
                "name": str(run.name),
                "state": str(run.state),
                "url": str(run.url),
                "summary": summary,
                "config": _json_value(dict(run.config)),
            }

        return await asyncio.to_thread(call)


def hf_jobs_connector_for(connection: IntegrationConnection) -> HFJobsConnector:
    payload = _secret_payload(connection)
    return HuggingFaceJobsConnector(
        token=str(payload.get("token") or ""),
        namespace=str(connection.config.get("namespace") or ""),
    )


def wandb_connector_for(connection: IntegrationConnection) -> WandbConnector:
    payload = _secret_payload(connection)
    return WandbSdkConnector(
        api_key=str(payload.get("api_key") or ""),
        base_url=str(connection.config.get("base_url") or ""),
    )
