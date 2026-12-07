from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any, Literal

import yaml
from pydantic import BaseModel, Field, field_validator

Access = Literal["read", "write", "execute"]


@dataclass(frozen=True, slots=True)
class ToolSpec:
    name: str
    description: str
    access: Access
    runtime_tools: tuple[str, ...] = ()
    gateway: bool = False


TOOL_REGISTRY: dict[str, ToolSpec] = {
    spec.name: spec
    for spec in [
        ToolSpec("project.get_context",
                 "Read scoped project context.", "read", gateway=True),
        ToolSpec(
            "project.propose_changeset",
            "Create a structured project proposal.",
            "write",
            gateway=True,
        ),
        ToolSpec("project.apply_changeset",
                 "Apply an approved project proposal.", "write"),
        ToolSpec(
            "workspace.read",
            "Read files inside the run workspace.",
            "read",
            ("read_file", "list_files", "find_files"),
        ),
        ToolSpec(
            "workspace.search",
            "Search files inside the run workspace.",
            "read",
            ("search_text",),
        ),
        ToolSpec(
            "workspace.write",
            "Write files inside the run workspace.",
            "write",
            ("write_file", "edit_file"),
        ),
        ToolSpec(
            "workspace.run_tests",
            "Run approved commands in the isolated workspace.",
            "execute",
            ("bash",),
        ),
        ToolSpec(
            "github.read_repository", "Read linked GitHub repository data.", "read", gateway=True
        ),
        ToolSpec("github.create_branch",
                 "Create an agent-owned branch.", "write", gateway=True),
        ToolSpec("github.open_pull_request",
                 "Open a draft pull request.", "write", gateway=True),
        ToolSpec("github.get_checks",
                 "Read commit and pull-request checks.", "read", gateway=True),
        ToolSpec("github.merge_pull_request",
                 "Merge a pull request.", "write", gateway=True),
        ToolSpec(
            "github.push_protected_branch", "Push to a protected branch.", "write", gateway=True
        ),
        ToolSpec(
            "experiment.propose_spec",
            "Create a reviewable experiment specification with script provenance, "
            "dataset/model volumes, and optional job script.",
            "write",
            gateway=True,
        ),
        ToolSpec(
            "huggingface.inspect_resource",
            "Read Hugging Face resource metadata.",
            "read",
            gateway=True,
        ),
        ToolSpec("huggingface.submit_job",
                 "Submit a Hugging Face Job.", "execute", gateway=True),
        ToolSpec(
            "huggingface.get_job", "Read Hugging Face Job state and logs.", "read", gateway=True
        ),
        ToolSpec(
            "huggingface.delete_resource", "Delete a Hugging Face resource.", "write", gateway=True
        ),
        ToolSpec("huggingface.deploy", "Deploy a model or Space.",
                 "execute", gateway=True),
        ToolSpec("wandb.query_runs",
                 "Query W&B runs and summary metrics.", "read", gateway=True),
        ToolSpec("wandb.get_run_summary",
                 "Read one W&B run summary.", "read", gateway=True),
        ToolSpec(
            "artifact.write",
            "Write an artifact to scoped object storage.",
            "write",
            gateway=True,
        ),
    ]
}


class AgentDefinitionSpec(BaseModel):
    slug: str = Field(pattern=r"^[a-z][a-z0-9-]{1,98}[a-z0-9]$")
    revision: int = Field(default=1, ge=1)
    name: str = Field(min_length=1, max_length=200)
    description: str = ""
    system_prompt: str = Field(min_length=1)
    model_profile: str | None = None
    max_iterations: int = -1
    skills: list[str] = Field(default_factory=list)
    allowed_tools: list[str] = Field(default_factory=list)
    approval_policy: dict[str, str] = Field(default_factory=dict)
    is_active: bool = True

    @field_validator("max_iterations")
    @classmethod
    def iterations_must_be_positive_or_unlimited(cls, value: int) -> int:
        if value == -1:
            return value
        if value < 1:
            raise ValueError(
                "max_iterations must be -1 (unlimited) or at least 1")
        return value

    @field_validator("allowed_tools")
    @classmethod
    def tools_must_be_known_and_unique(cls, value: list[str]) -> list[str]:
        unknown = sorted(set(value) - TOOL_REGISTRY.keys())
        if unknown:
            raise ValueError(f"Unknown tools: {', '.join(unknown)}")
        if len(value) != len(set(value)):
            raise ValueError("allowed_tools cannot contain duplicates")
        return value

    @field_validator("approval_policy")
    @classmethod
    def policy_must_be_known(cls, value: dict[str, str]) -> dict[str, str]:
        unknown = sorted(set(value) - TOOL_REGISTRY.keys())
        if unknown:
            raise ValueError(
                f"Approval policy references unknown tools: {', '.join(unknown)}")
        invalid = sorted(set(value.values()) - {"human", "auto", "deny"})
        if invalid:
            raise ValueError(
                f"Invalid approval policy values: {', '.join(invalid)}")
        return value

    def runtime_tools(self, *, include_gateway: bool = False) -> list[str]:
        """Map application capabilities to tools exposed by a PyAgent runtime."""
        names: set[str] = set()
        for tool_name in self.allowed_tools:
            spec = TOOL_REGISTRY[tool_name]
            names.update(spec.runtime_tools)
            if include_gateway and spec.gateway:
                names.add(
                    f"mcp__control_center__{tool_name.replace('.', '_')}")
        return sorted(names)


def load_agent_specs(directory: Path) -> list[AgentDefinitionSpec]:
    specs: list[AgentDefinitionSpec] = []
    for path in sorted(directory.glob("*.yaml")):
        with path.open(encoding="utf-8") as handle:
            raw: Any = yaml.safe_load(handle)
        specs.append(AgentDefinitionSpec.model_validate(raw))
    slugs = [spec.slug for spec in specs]
    if len(slugs) != len(set(slugs)):
        raise ValueError("Agent definition slugs must be unique")
    return specs
