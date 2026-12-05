from __future__ import annotations

from pathlib import Path

import pytest
from pydantic import ValidationError

from control_center.agents.registry import TOOL_REGISTRY, AgentDefinitionSpec, load_agent_specs

DEFINITIONS = Path(__file__).resolve(
).parents[3] / "packages" / "agent-definitions"


def test_agent_tool_boundaries() -> None:
    specs = {spec.slug: spec for spec in load_agent_specs(DEFINITIONS)}

    planner = specs["project-planner"]
    assert set(planner.allowed_tools) == {
        "project.get_context",
        "project.propose_changeset",
    }
    assert "project.apply_changeset" not in planner.allowed_tools
    assert planner.approval_policy["project.apply_changeset"] == "human"

    reviewer = specs["code-reviewer"]
    assert all(TOOL_REGISTRY[name].access ==
               "read" for name in reviewer.allowed_tools)

    engineer = specs["software-engineer"]
    assert "workspace.write" in engineer.allowed_tools
    assert "huggingface.submit_job" not in engineer.allowed_tools
    assert engineer.approval_policy["github.merge_pull_request"] == "deny"

    experimenter = specs["experimenter"]
    assert experimenter.approval_policy["huggingface.submit_job"] == "human"
    assert "github.open_pull_request" not in experimenter.allowed_tools


def test_unknown_tool_is_rejected() -> None:
    with pytest.raises(ValidationError, match="Unknown tools"):
        AgentDefinitionSpec(
            slug="unsafe-agent",
            name="Unsafe",
            system_prompt="Do things",
            allowed_tools=["shell.unrestricted"],
        )


def test_agent_iteration_limit_defaults_to_unlimited() -> None:
    specs = load_agent_specs(DEFINITIONS)
    assert specs
    assert all(spec.max_iterations == -1 for spec in specs)
    assert (
        AgentDefinitionSpec(
            slug="default-agent",
            name="Default",
            system_prompt="Work carefully",
        ).max_iterations
        == -1
    )
    for invalid in (0, -2):
        with pytest.raises(ValidationError, match="max_iterations"):
            AgentDefinitionSpec(
                slug="invalid-agent",
                name="Invalid",
                system_prompt="Work carefully",
                max_iterations=invalid,
            )
