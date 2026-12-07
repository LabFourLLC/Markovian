from __future__ import annotations

import hashlib
import json
import posixpath
import re
import uuid
from typing import Any, Literal

from pydantic import BaseModel, Field, field_validator, model_validator

SAFE_REF = re.compile(r"^[A-Za-z0-9._/-]+$")
SAFE_BRANCH = re.compile(r"^[A-Za-z0-9._/-]+$")


def _safe_relative_path(value: str) -> str:
    normalized = value.strip().replace("\\", "/")
    if not normalized or normalized.startswith("/"):
        raise ValueError("script_path must be a relative path")
    parts = [part for part in normalized.split("/") if part not in {"", "."}]
    if any(part == ".." for part in parts):
        raise ValueError("script_path cannot contain '..'")
    return "/".join(parts)


class ExperimentSource(BaseModel):
    type: Literal["github", "inline"] = "github"
    repository_id: uuid.UUID | None = None
    ref: str = "main"
    script_path: str = "train.py"
    working_directory: str = ""
    command: list[str] | None = None
    script: str | None = Field(default=None, max_length=200_000)
    commit: bool = True
    branch: str | None = None
    base_branch: str = "main"
    open_pull_request: bool = True
    # Populated by the backend when the spec is approved. Keeping the resolved
    # commit in the approved content prevents a mutable ref from changing the
    # code between approval and execution.
    resolved_commit_sha: str | None = Field(default=None, max_length=100)

    @field_validator("script_path")
    @classmethod
    def validate_script_path(cls, value: str) -> str:
        return _safe_relative_path(value)

    @field_validator("working_directory")
    @classmethod
    def validate_working_directory(cls, value: str) -> str:
        if not value:
            return ""
        return _safe_relative_path(value)

    @field_validator("ref", "base_branch")
    @classmethod
    def validate_ref(cls, value: str) -> str:
        if not value or not SAFE_REF.match(value) or ".." in value:
            raise ValueError("Invalid Git ref")
        return value

    @field_validator("branch")
    @classmethod
    def validate_branch(cls, value: str | None) -> str | None:
        if value is None:
            return None
        if not value or not SAFE_BRANCH.match(value) or ".." in value:
            raise ValueError("Invalid Git branch")
        return value

    @field_validator("command")
    @classmethod
    def validate_command(cls, value: list[str] | None) -> list[str] | None:
        if value is not None and (not value or any(not part for part in value)):
            raise ValueError("command must contain non-empty arguments")
        return value

    @model_validator(mode="after")
    def validate_source(self) -> ExperimentSource:
        if self.type == "inline" and not self.script:
            raise ValueError("Inline experiment sources require script content")
        if self.type == "github" and not self.ref:
            raise ValueError("GitHub experiment sources require a ref")
        return self


class ExperimentRuntime(BaseModel):
    image: str = Field(default="python:3.12", min_length=1, max_length=500)
    flavor: str = Field(default="cpu-basic", min_length=1, max_length=100)
    timeout_seconds: int = Field(default=3600, ge=60, le=7 * 24 * 3600)
    env: dict[str, str] = Field(default_factory=dict)
    needs_hf_token: bool = False

    @field_validator("env")
    @classmethod
    def validate_env(cls, value: dict[str, str]) -> dict[str, str]:
        if len(value) > 50:
            raise ValueError("At most 50 environment variables are allowed")
        for key in value:
            if not re.match(r"^[A-Za-z_][A-Za-z0-9_]*$", key):
                raise ValueError(f"Invalid environment variable name: {key}")
            if key.upper() in {
                "GITHUB_TOKEN",
                "WANDB_API_KEY",
                "HF_TOKEN",
                "HUGGING_FACE_HUB_TOKEN",
            }:
                raise ValueError(f"{key} is reserved for connector-managed secrets")
        return value


class ExperimentVolume(BaseModel):
    type: Literal["model", "dataset", "bucket", "space"]
    source: str = Field(min_length=1, max_length=300)
    mode: Literal["input", "output"] = "input"
    revision: str = Field(default="", max_length=200)
    # Backend-resolved immutable repository revision. Bucket outputs do not
    # have Git revisions and use an empty value.
    resolved_revision: str = Field(default="", max_length=200)
    mount_path: str = Field(min_length=1, max_length=300)
    path: str = Field(default="", max_length=500)
    read_only: bool = True

    @field_validator("source")
    @classmethod
    def validate_source(cls, value: str) -> str:
        normalized = value.strip()
        if not re.match(
            r"^[A-Za-z0-9][A-Za-z0-9._-]*(?:/[A-Za-z0-9][A-Za-z0-9._-]*)?$",
            normalized,
        ):
            raise ValueError("Volume source must be a Hugging Face repository identifier")
        return normalized

    @field_validator("revision", "resolved_revision")
    @classmethod
    def validate_revision(cls, value: str) -> str:
        if not value:
            return ""
        if not SAFE_REF.match(value) or ".." in value:
            raise ValueError("Invalid volume revision")
        return value

    @field_validator("mount_path")
    @classmethod
    def validate_mount_path(cls, value: str) -> str:
        normalized = posixpath.normpath(value.strip())
        if not normalized.startswith("/") or normalized == "/":
            raise ValueError("mount_path must be an absolute, non-root path")
        if normalized == "/workspace" or normalized.startswith("/workspace/"):
            raise ValueError("mount_path cannot overlap the experiment source workspace")
        if normalized in {"/tmp", "/root", "/etc", "/proc", "/sys", "/dev"}:
            raise ValueError("mount_path targets a reserved container directory")
        return normalized

    @field_validator("path")
    @classmethod
    def validate_prefix(cls, value: str) -> str:
        if not value:
            return ""
        return _safe_relative_path(value)

    @model_validator(mode="after")
    def validate_volume(self) -> ExperimentVolume:
        if self.type in {"model", "dataset", "space"} and not self.revision:
            self.revision = "main"
        if self.mode == "output":
            if self.type != "bucket":
                raise ValueError("Only bucket volumes can be writable outputs")
            self.read_only = False
        elif self.type in {"model", "dataset", "space"}:
            self.read_only = True
        if self.mode == "input" and self.type == "bucket" and not self.read_only:
            raise ValueError("Input bucket volumes must be read-only")
        return self


class ExperimentTracking(BaseModel):
    enabled: bool = True
    entity: str = Field(default="", max_length=200)
    project: str = Field(default="", max_length=200)
    run_name: str = Field(default="", max_length=200)
    group: str = Field(default="", max_length=200)
    tags: list[str] = Field(default_factory=list, max_length=20)


class ExperimentBudget(BaseModel):
    max_cost_usd: float = Field(default=0, ge=0)


class ExperimentSpec(BaseModel):
    name: str = Field(min_length=1, max_length=200)
    description: str = Field(default="", max_length=5000)
    source: ExperimentSource
    runtime: ExperimentRuntime = Field(default_factory=ExperimentRuntime)
    volumes: list[ExperimentVolume] = Field(default_factory=list, max_length=12)
    tracking: ExperimentTracking = Field(default_factory=ExperimentTracking)
    budget: ExperimentBudget = Field(default_factory=ExperimentBudget)

    @field_validator("volumes")
    @classmethod
    def validate_volumes(cls, value: list[ExperimentVolume]) -> list[ExperimentVolume]:
        mounts = [volume.mount_path for volume in value]
        if len(mounts) != len(set(mounts)):
            raise ValueError("Experiment volumes must have unique mount paths")
        outputs = [volume for volume in value if volume.mode == "output"]
        if len(outputs) > 3:
            raise ValueError("At most three output volumes are allowed")
        return value

    def canonical_json(self) -> str:
        return json.dumps(self.model_dump(mode="json"), sort_keys=True, separators=(",", ":"))

    def spec_hash(self) -> str:
        return hashlib.sha256(self.canonical_json().encode("utf-8")).hexdigest()


class ExperimentSuiteCase(BaseModel):
    key: str = Field(pattern=r"^[a-z0-9][a-z0-9_-]{0,49}$")
    name: str = Field(default="", max_length=200)
    parameters: dict[str, str | int | float | bool] = Field(default_factory=dict)
    env: dict[str, str] = Field(default_factory=dict)
    command: list[str] | None = None
    flavor: str | None = Field(default=None, max_length=100)
    timeout_seconds: int | None = Field(default=None, ge=60, le=7 * 24 * 3600)

    @field_validator("parameters")
    @classmethod
    def validate_parameters(
        cls, value: dict[str, str | int | float | bool]
    ) -> dict[str, str | int | float | bool]:
        if len(value) > 50:
            raise ValueError("At most 50 case parameters are allowed")
        for key in value:
            if not re.match(r"^[A-Za-z_][A-Za-z0-9_]*$", key):
                raise ValueError(f"Invalid parameter name: {key}")
        return value

    @field_validator("env")
    @classmethod
    def validate_env(cls, value: dict[str, str]) -> dict[str, str]:
        return ExperimentRuntime.validate_env(value)

    @field_validator("command")
    @classmethod
    def validate_command(cls, value: list[str] | None) -> list[str] | None:
        if value is not None and (not value or any(not part for part in value)):
            raise ValueError("command must contain non-empty arguments")
        return value

    @property
    def display_name(self) -> str:
        return self.name or self.key


class ExperimentComparison(BaseModel):
    metric_key: str = Field(default="", max_length=200)
    direction: Literal["maximize", "minimize"] = "maximize"


class ExperimentSuiteBudget(BaseModel):
    max_total_cost_usd: float = Field(default=0, ge=0)
    max_jobs: int = Field(default=10, ge=1, le=50)


class ExperimentSuiteSpec(BaseModel):
    name: str = Field(min_length=1, max_length=200)
    description: str = Field(default="", max_length=5000)
    experiment: ExperimentSpec
    cases: list[ExperimentSuiteCase] = Field(min_length=1, max_length=50)
    comparison: ExperimentComparison = Field(default_factory=ExperimentComparison)
    budget: ExperimentSuiteBudget = Field(default_factory=ExperimentSuiteBudget)

    @model_validator(mode="after")
    def validate_suite(self) -> ExperimentSuiteSpec:
        keys = [case.key for case in self.cases]
        if len(keys) != len(set(keys)):
            raise ValueError("Experiment suite case keys must be unique")
        if len(self.cases) > self.budget.max_jobs:
            raise ValueError("Experiment suite contains more cases than max_jobs")
        return self

    def spec_for_case(self, case: ExperimentSuiteCase) -> ExperimentSpec:
        payload = self.experiment.model_dump(mode="json")
        spec = ExperimentSpec.model_validate(payload)
        case_name = case.display_name
        spec.name = f"{self.name} / {case_name}"[:200]
        spec.runtime.env = {
            **spec.runtime.env,
            **case.env,
            "CONTROL_CENTER_CASE_KEY": case.key,
            "CONTROL_CENTER_PARAMETERS": json.dumps(
                case.parameters, sort_keys=True, separators=(",", ":")
            ),
        }
        if case.command is not None:
            spec.source.command = case.command
        if case.flavor:
            spec.runtime.flavor = case.flavor
        if case.timeout_seconds is not None:
            spec.runtime.timeout_seconds = case.timeout_seconds
        spec.tracking.run_name = case_name
        if not spec.tracking.group:
            spec.tracking.group = self.name[:200]
        return spec

    def canonical_json(self) -> str:
        return json.dumps(self.model_dump(mode="json"), sort_keys=True, separators=(",", ":"))

    def spec_hash(self) -> str:
        return hashlib.sha256(self.canonical_json().encode("utf-8")).hexdigest()


def parse_experiment_spec(content: str | dict[str, Any]) -> ExperimentSpec:
    if isinstance(content, str):
        return ExperimentSpec.model_validate_json(content)
    return ExperimentSpec.model_validate(content)


def parse_experiment_suite(content: str | dict[str, Any]) -> ExperimentSuiteSpec:
    if isinstance(content, str):
        return ExperimentSuiteSpec.model_validate_json(content)
    return ExperimentSuiteSpec.model_validate(content)


def extract_json_object(text: str) -> dict[str, Any]:
    stripped = text.strip()
    if stripped.startswith("```"):
        lines = stripped.splitlines()
        if lines and lines[0].startswith("```"):
            lines = lines[1:]
        if lines and lines[-1].strip() == "```":
            lines = lines[:-1]
        stripped = "\n".join(lines).strip()
    try:
        payload = json.loads(stripped)
    except json.JSONDecodeError:
        start = stripped.find("{")
        end = stripped.rfind("}")
        if start < 0 or end <= start:
            raise
        payload = json.loads(stripped[start : end + 1])
    if not isinstance(payload, dict):
        raise ValueError("Experiment specification must be a JSON object")
    return payload
