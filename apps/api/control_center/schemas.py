from __future__ import annotations

import uuid
from datetime import date, datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator


class ORMModel(BaseModel):
    model_config = ConfigDict(from_attributes=True)


class ProjectCreate(BaseModel):
    key: str = Field(min_length=2, max_length=12, pattern=r"^[A-Z][A-Z0-9]+$")
    name: str = Field(min_length=1, max_length=240)
    description: str = ""

    @field_validator("key")
    @classmethod
    def uppercase_key(cls, value: str) -> str:
        return value.upper()


class ProjectUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=240)
    description: str | None = None
    status: Literal["active", "paused", "completed", "archived"] | None = None


class ProjectRead(ORMModel):
    id: uuid.UUID
    workspace_id: uuid.UUID
    key: str
    name: str
    description: str
    status: str
    created_at: datetime
    updated_at: datetime


class MilestoneCreate(BaseModel):
    title: str = Field(min_length=1, max_length=240)
    description: str = ""
    due_date: date | None = None
    position: int = 0


class MilestoneUpdate(BaseModel):
    title: str | None = Field(default=None, min_length=1, max_length=240)
    description: str | None = None
    status: Literal["planned", "in_progress", "completed", "cancelled"] | None = None
    due_date: date | None = None
    position: int | None = None


class MilestoneRead(ORMModel):
    id: uuid.UUID
    project_id: uuid.UUID
    title: str
    description: str
    status: str
    due_date: date | None
    position: int
    created_at: datetime
    updated_at: datetime


class DeliverableCreate(BaseModel):
    title: str = Field(min_length=1, max_length=240)
    description: str = ""
    acceptance_criteria: str = ""
    milestone_id: uuid.UUID | None = None
    position: int = 0


class DeliverableUpdate(BaseModel):
    title: str | None = Field(default=None, min_length=1, max_length=240)
    description: str | None = None
    acceptance_criteria: str | None = None
    status: Literal["planned", "in_progress", "completed", "cancelled"] | None = None
    milestone_id: uuid.UUID | None = None
    position: int | None = None


class DeliverableRead(ORMModel):
    id: uuid.UUID
    project_id: uuid.UUID
    milestone_id: uuid.UUID | None
    title: str
    description: str
    acceptance_criteria: str
    status: str
    position: int
    created_at: datetime
    updated_at: datetime


class WorkflowStateRead(ORMModel):
    id: uuid.UUID
    name: str
    category: str
    color: str
    position: int


class IssueCreate(BaseModel):
    title: str = Field(min_length=1, max_length=300)
    description: str = ""
    state_id: uuid.UUID | None = None
    milestone_id: uuid.UUID | None = None
    deliverable_id: uuid.UUID | None = None
    priority: Literal["none", "urgent", "high", "medium", "low"] = "none"
    estimate: int | None = Field(default=None, ge=0, le=1000)


class IssueUpdate(BaseModel):
    title: str | None = Field(default=None, min_length=1, max_length=300)
    description: str | None = None
    state_id: uuid.UUID | None = None
    milestone_id: uuid.UUID | None = None
    deliverable_id: uuid.UUID | None = None
    priority: Literal["none", "urgent", "high", "medium", "low"] | None = None
    estimate: int | None = Field(default=None, ge=0, le=1000)
    rank: float | None = None


class IssueRead(ORMModel):
    id: uuid.UUID
    project_id: uuid.UUID
    milestone_id: uuid.UUID | None
    deliverable_id: uuid.UUID | None
    state_id: uuid.UUID
    assignee_id: uuid.UUID | None
    number: int
    title: str
    description: str
    priority: str
    estimate: int | None
    rank: float
    created_at: datetime
    updated_at: datetime


class IssuePullRequestSummary(BaseModel):
    issue_id: uuid.UUID
    id: uuid.UUID
    number: int
    url: str
    state: str
    is_draft: bool
    merged: bool
    checks_status: str
    review_status: str


class BoardRead(BaseModel):
    project: ProjectRead
    states: list[WorkflowStateRead]
    issues: list[IssueRead]
    pull_requests: list[IssuePullRequestSummary] = Field(default_factory=list)


class AgentDefinitionRead(ORMModel):
    id: uuid.UUID
    slug: str
    revision: int
    name: str
    description: str
    model_profile: str | None
    model_override: str | None
    allowed_tools: list[str]
    skills: list[str]
    max_iterations: int
    approval_policy: dict[str, Any]
    is_active: bool


class RunBudget(BaseModel):
    max_total_tokens: int = Field(default=0, ge=0)
    max_cost_usd: float = Field(default=0, ge=0)


class AgentRunCreate(BaseModel):
    agent_slug: str = "project-planner"
    prompt: str = Field(min_length=1, max_length=20_000)
    project_id: uuid.UUID | None = None
    issue_id: uuid.UUID | None = None
    plan_artifact_id: uuid.UUID | None = None
    mode: Literal["ask", "plan", "execute", "review"] = "plan"
    budget: RunBudget | None = None


class AgentRunRead(ORMModel):
    id: uuid.UUID
    workspace_id: uuid.UUID
    project_id: uuid.UUID | None
    issue_id: uuid.UUID | None
    agent_definition_id: uuid.UUID
    agent_slug: str
    mode: str
    status: str
    prompt: str
    response: str
    error: str | None
    pyagent_run_id: str | None
    source_artifact_id: uuid.UUID | None
    approval_artifact_id: uuid.UUID | None
    pull_request_id: uuid.UUID | None
    parent_run_id: uuid.UUID | None
    retry_of_run_id: uuid.UUID | None
    cancel_requested_at: datetime | None
    usage: dict[str, Any]
    budget: dict[str, Any]
    created_at: datetime
    started_at: datetime | None
    completed_at: datetime | None


class AgentRunPage(BaseModel):
    items: list[AgentRunRead]
    next_cursor: str | None = None


class RunUsageEventRead(ORMModel):
    id: uuid.UUID
    run_id: uuid.UUID
    sequence: int
    provider: str
    model: str
    prompt_tokens: int
    completion_tokens: int
    total_tokens: int
    reasoning_tokens: int
    estimated_cost_usd: float
    created_at: datetime


class RunEventRead(ORMModel):
    id: uuid.UUID
    run_id: uuid.UUID
    sequence: int
    type: str
    payload: dict[str, Any]
    created_at: datetime


class AgentRunTrace(BaseModel):
    run_id: uuid.UUID
    messages: list[dict[str, Any]]
    thinking: str


class IntegrationConnectionRead(ORMModel):
    id: uuid.UUID
    provider: str
    name: str
    status: str
    config: dict[str, Any]
    created_at: datetime
    updated_at: datetime


class HuggingFaceConnectionCreate(BaseModel):
    name: str = Field(default="Hugging Face", min_length=1, max_length=200)
    token: str = Field(min_length=1, max_length=5000)
    namespace: str = Field(default="", max_length=200)


class WandbConnectionCreate(BaseModel):
    name: str = Field(default="Weights & Biases", min_length=1, max_length=200)
    api_key: str = Field(min_length=1, max_length=5000)
    entity: str = Field(default="", max_length=200)
    base_url: str = Field(default="", max_length=500)


class IntegrationConnectionTestRead(BaseModel):
    ok: bool
    name: str = ""
    error: str | None = None


class GitHubManifestRead(BaseModel):
    url: str
    manifest: dict[str, Any]
    state: str
    webhook_enabled: bool


class ExternalResourceRead(ORMModel):
    id: uuid.UUID
    connection_id: uuid.UUID
    provider: str
    resource_type: str
    external_id: str
    name: str
    url: str
    resource_metadata: dict[str, Any]
    created_at: datetime


class ProjectResourceLinkCreate(BaseModel):
    resource_id: uuid.UUID
    role: str = "primary"


class ProjectResourceLinkRead(BaseModel):
    id: uuid.UUID
    project_id: uuid.UUID
    resource: ExternalResourceRead
    role: str
    created_at: datetime


class ModelProfileCreate(BaseModel):
    name: str = Field(min_length=2, max_length=100, pattern=r"^[a-z][a-z0-9-]+$")
    provider: Literal[
        "huggingface",
        "openai",
        "openai_compatible",
        "ollama",
        "vllm",
    ]
    model: str = Field(min_length=1, max_length=300)
    base_url: str | None = Field(default=None, max_length=500)
    billing_organization: str | None = Field(default=None, max_length=200)
    api_mode: Literal["chat_completions", "responses"] = "chat_completions"
    api_key: str | None = Field(default=None, max_length=2000)
    headers: dict[str, str] = Field(default_factory=dict)
    generation: dict[str, Any] = Field(default_factory=dict)
    is_default: bool = False


class ModelProfileUpdate(BaseModel):
    model: str | None = Field(default=None, min_length=1, max_length=300)
    base_url: str | None = Field(default=None, max_length=500)
    billing_organization: str | None = Field(default=None, max_length=200)
    api_mode: Literal["chat_completions", "responses"] | None = None
    api_key: str | None = Field(default=None, max_length=2000)
    headers: dict[str, str] | None = None
    generation: dict[str, Any] | None = None
    is_default: bool | None = None
    is_active: bool | None = None


class ModelProfileRead(ORMModel):
    id: uuid.UUID
    name: str
    provider: str
    model: str
    base_url: str | None
    billing_organization: str | None
    api_mode: str
    headers: dict[str, Any]
    generation: dict[str, Any]
    is_default: bool
    is_active: bool
    has_api_key: bool
    created_at: datetime
    updated_at: datetime


class ModelProviderPreset(BaseModel):
    id: str
    name: str
    provider: str
    base_url: str | None
    api_mode: str
    description: str
    model_placeholder: str


class ModelProfileTestRead(BaseModel):
    ok: bool
    models: list[str] = Field(default_factory=list)
    error: str | None = None


class AgentModelAssignment(BaseModel):
    profile_name: str | None = None
    model_override: str | None = Field(default=None, max_length=300)

    @field_validator("model_override")
    @classmethod
    def normalize_model_override(cls, value: str | None) -> str | None:
        if value is None:
            return None
        return value.strip() or None


class ArtifactRead(ORMModel):
    id: uuid.UUID
    run_id: uuid.UUID | None
    issue_id: uuid.UUID | None
    deliverable_id: uuid.UUID | None
    external_job_id: uuid.UUID | None
    kind: str
    name: str
    uri: str
    content: str
    approval_status: str
    approved_by: uuid.UUID | None
    approved_at: datetime | None
    artifact_metadata: dict[str, Any]
    created_at: datetime


class ArtifactUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=300)
    content: str | None = None


class PlanRevisionCreate(BaseModel):
    feedback: str = Field(min_length=1, max_length=20_000)


class ArtifactDecision(BaseModel):
    decision: Literal["approve", "reject"]
    note: str = ""
    hf_connection_id: uuid.UUID | None = None


class ExternalPullRequestRead(ORMModel):
    id: uuid.UUID
    workspace_id: uuid.UUID
    project_id: uuid.UUID | None
    issue_id: uuid.UUID | None
    run_id: uuid.UUID | None
    connection_id: uuid.UUID
    repository_id: uuid.UUID
    provider: str
    number: int
    url: str
    title: str
    state: str
    is_draft: bool
    merged: bool
    head_branch: str
    base_branch: str
    head_sha: str
    review_status: str
    checks_status: str
    checks_summary: dict[str, Any]
    provider_created_at: datetime | None
    provider_updated_at: datetime | None
    last_synced_at: datetime | None
    created_at: datetime
    updated_at: datetime


class PullRequestCheckRead(ORMModel):
    id: uuid.UUID
    pull_request_id: uuid.UUID
    external_id: str
    name: str
    status: str
    conclusion: str | None
    url: str
    started_at: datetime | None
    completed_at: datetime | None
    updated_at: datetime


class PullRequestFeedbackRead(ORMModel):
    id: uuid.UUID
    workspace_id: uuid.UUID
    pull_request_id: uuid.UUID
    kind: str
    external_id: str
    author: str
    body: str
    url: str
    path: str | None
    line: int | None
    state: str
    provider_created_at: datetime | None
    provider_updated_at: datetime | None
    created_at: datetime


class PullRequestContinuationCreate(BaseModel):
    feedback_ids: list[uuid.UUID] = Field(default_factory=list, max_length=30)
    prompt: str = Field(
        default="Address the selected pull-request feedback.",
        min_length=1,
        max_length=20_000,
    )


class PullRequestContinuationRead(BaseModel):
    run: AgentRunRead
    approval_artifact: ArtifactRead


class InboxItem(BaseModel):
    id: str
    kind: str
    title: str
    description: str
    severity: Literal["info", "warning", "error", "success"] = "info"
    created_at: datetime
    project_id: uuid.UUID | None = None
    issue_id: uuid.UUID | None = None
    run_id: uuid.UUID | None = None
    artifact_id: uuid.UUID | None = None
    proposal_id: uuid.UUID | None = None
    pull_request_id: uuid.UUID | None = None
    action_url: str


class ExperimentSpecCreate(BaseModel):
    issue_id: uuid.UUID
    name: str = Field(min_length=1, max_length=300)
    spec: dict[str, Any]


class ExternalJobSubmit(BaseModel):
    artifact_id: uuid.UUID
    hf_connection_id: uuid.UUID | None = None
    wandb_connection_id: uuid.UUID | None = None


class ExperimentSuiteCreate(BaseModel):
    issue_id: uuid.UUID
    name: str = Field(min_length=1, max_length=300)
    spec: dict[str, Any]


class ExperimentSuiteSubmit(BaseModel):
    hf_connection_id: uuid.UUID | None = None
    wandb_connection_id: uuid.UUID | None = None
    retry_failed: bool = False


class ExperimentResultPromotionCreate(BaseModel):
    job_id: uuid.UUID
    deliverable_id: uuid.UUID
    note: str = Field(default="", max_length=2000)


class ExternalJobRead(ORMModel):
    id: uuid.UUID
    workspace_id: uuid.UUID
    project_id: uuid.UUID | None
    issue_id: uuid.UUID | None
    run_id: uuid.UUID | None
    artifact_id: uuid.UUID | None
    connection_id: uuid.UUID
    wandb_connection_id: uuid.UUID | None
    suite_artifact_id: uuid.UUID | None
    suite_case_key: str
    suite_spec_hash: str
    suite_spec_snapshot: dict[str, Any]
    case_parameters: dict[str, Any]
    provider: str
    external_id: str
    provider_url: str
    namespace: str
    name: str
    status: str
    spec_hash: str
    spec_snapshot: dict[str, Any]
    hardware_flavor: str
    timeout_seconds: int
    estimated_cost_usd: float
    actual_cost_usd: float | None
    cost_source: str
    logs_tail: str
    metrics: dict[str, Any]
    output_artifacts: list[dict[str, Any]]
    result_summary: str
    wandb_entity: str
    wandb_project: str
    wandb_run_id: str
    wandb_run_url: str
    script_repository: str
    script_branch: str
    script_path: str
    script_commit_sha: str
    script_pr_url: str
    error: str | None
    submitted_at: datetime | None
    started_at: datetime | None
    completed_at: datetime | None
    last_synced_at: datetime | None
    created_at: datetime
    updated_at: datetime


class ToolInvocationRead(ORMModel):
    id: uuid.UUID
    run_id: uuid.UUID
    tool_name: str
    arguments: dict[str, Any]
    status: str
    # Tools may return either objects or arrays (for example repository
    # listings), so the audit payload must preserve any JSON value.
    result: Any
    error: str | None
    external_ref: str | None
    started_at: datetime
    completed_at: datetime | None


class ProposalRead(ORMModel):
    id: uuid.UUID
    run_id: uuid.UUID
    project_id: uuid.UUID
    summary: str
    operations: list[dict[str, Any]]
    status: str
    created_at: datetime
    decided_at: datetime | None


class ProposalDecision(BaseModel):
    decision: Literal["approve", "reject"]
    reason: str = ""


class HealthRead(BaseModel):
    status: str
    version: str
    environment: str


class AuthConfigRead(BaseModel):
    mode: str
    local_enabled: bool
    oidc_enabled: bool
    oidc_display_name: str
    oidc_login_url: str | None
    setup_required: bool


class AuthUserRead(BaseModel):
    id: uuid.UUID
    email: str
    display_name: str
    role: str
    workspace_id: uuid.UUID
    is_active: bool
    last_login_at: datetime | None


class LoginRequest(BaseModel):
    email: str = Field(min_length=3, max_length=320)
    password: str = Field(min_length=1, max_length=128)


class SetupRequest(BaseModel):
    email: str = Field(min_length=3, max_length=320)
    password: str = Field(min_length=12, max_length=128)
    display_name: str = Field(min_length=1, max_length=200)


class ChangePasswordRequest(BaseModel):
    current_password: str = Field(min_length=1, max_length=128)
    new_password: str = Field(min_length=12, max_length=128)


class UserCreateRequest(BaseModel):
    email: str = Field(min_length=3, max_length=320)
    password: str = Field(min_length=12, max_length=128)
    display_name: str = Field(min_length=1, max_length=200)
    role: Literal["admin", "member"] = "member"


class UserUpdateRequest(BaseModel):
    display_name: str | None = Field(default=None, min_length=1, max_length=200)
    role: Literal["owner", "admin", "member"] | None = None
    is_active: bool | None = None


class UserRead(ORMModel):
    id: uuid.UUID
    email: str
    display_name: str
    is_active: bool
    last_login_at: datetime | None
    created_at: datetime


class PasswordResetRequest(BaseModel):
    new_password: str = Field(min_length=12, max_length=128)


class TeamMemberRead(UserRead):
    role: str
