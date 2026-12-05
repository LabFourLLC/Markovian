from __future__ import annotations

import hashlib
import json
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
    tracking: ExperimentTracking = Field(default_factory=ExperimentTracking)
    budget: ExperimentBudget = Field(default_factory=ExperimentBudget)

    def canonical_json(self) -> str:
        return json.dumps(self.model_dump(mode="json"), sort_keys=True, separators=(",", ":"))

    def spec_hash(self) -> str:
        return hashlib.sha256(self.canonical_json().encode("utf-8")).hexdigest()


def parse_experiment_spec(content: str | dict[str, Any]) -> ExperimentSpec:
    if isinstance(content, str):
        return ExperimentSpec.model_validate_json(content)
    return ExperimentSpec.model_validate(content)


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
