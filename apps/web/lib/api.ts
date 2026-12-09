export type AuthConfig = {
  mode: "development" | "authenticated";
  local_enabled: boolean;
  oidc_enabled: boolean;
  oidc_display_name: string;
  oidc_login_url: string | null;
  setup_required: boolean;
};

export type AuthUser = {
  id: string;
  email: string;
  display_name: string;
  role: string;
  workspace_id: string;
  is_active: boolean;
  last_login_at: string | null;
};

export type IntegrationConnection = {
  id: string;
  provider: string;
  name: string;
  status: string;
  config: Record<string, unknown>;
  created_at: string;
  updated_at: string;
};

export type GitHubManifest = {
  url: string;
  manifest: Record<string, unknown>;
  state: string;
  webhook_enabled: boolean;
};

export type ExternalResource = {
  id: string;
  connection_id: string;
  provider: string;
  resource_type: string;
  external_id: string;
  name: string;
  url: string;
  resource_metadata: Record<string, unknown>;
  created_at: string;
};

export type ExperimentVolume = {
  type: "model" | "dataset" | "bucket" | "space";
  source: string;
  mode: "input" | "output";
  revision: string;
  resolved_revision: string;
  mount_path: string;
  path: string;
  read_only: boolean;
};

export type ExperimentSpec = {
  name: string;
  description: string;
  source: {
    type: "github" | "inline";
    repository_id?: string | null;
    ref: string;
    script_path: string;
    working_directory: string;
    command?: string[] | null;
    script?: string | null;
    commit: boolean;
    branch?: string | null;
    base_branch: string;
    open_pull_request: boolean;
    resolved_commit_sha?: string | null;
  };
  runtime: {
    image: string;
    flavor: string;
    timeout_seconds: number;
    env: Record<string, string>;
    needs_hf_token: boolean;
  };
  volumes: ExperimentVolume[];
  tracking: {
    enabled: boolean;
    entity: string;
    project: string;
    run_name: string;
    group: string;
    tags: string[];
  };
  budget: { max_cost_usd: number };
};

export type ExternalJob = {
  id: string;
  workspace_id: string;
  project_id: string | null;
  issue_id: string | null;
  run_id: string | null;
  artifact_id: string | null;
  connection_id: string;
  wandb_connection_id: string | null;
  suite_artifact_id: string | null;
  suite_case_key: string;
  suite_spec_hash: string;
  suite_spec_snapshot: Record<string, unknown>;
  case_parameters: Record<string, unknown>;
  provider: string;
  external_id: string;
  provider_url: string;
  namespace: string;
  name: string;
  status: string;
  spec_hash: string;
  spec_snapshot: ExperimentSpec;
  hardware_flavor: string;
  timeout_seconds: number;
  estimated_cost_usd: number;
  actual_cost_usd: number | null;
  cost_source: string;
  logs_tail: string;
  metrics: Record<string, unknown>;
  output_artifacts: Array<Record<string, unknown>>;
  result_summary: string;
  wandb_entity: string;
  wandb_project: string;
  wandb_run_id: string;
  wandb_run_url: string;
  script_repository: string;
  script_branch: string;
  script_path: string;
  script_commit_sha: string;
  script_pr_url: string;
  error: string | null;
  submitted_at: string | null;
  started_at: string | null;
  completed_at: string | null;
  last_synced_at: string | null;
  created_at: string;
  updated_at: string;
};

export type ExperimentSuiteCase = {
  key: string;
  name: string;
  parameters: Record<string, string | number | boolean>;
  env: Record<string, string>;
  command?: string[] | null;
  flavor?: string | null;
  timeout_seconds?: number | null;
};

export type ExperimentSuiteSpec = {
  name: string;
  description: string;
  experiment: ExperimentSpec;
  cases: ExperimentSuiteCase[];
  comparison: {
    metric_key: string;
    direction: "maximize" | "minimize";
  };
  budget: {
    max_total_cost_usd: number;
    max_jobs: number;
  };
};

export type ExperimentSuiteComparison = {
  suite: {
    id: string;
    name: string;
    approval_status: string;
    spec_hash: string;
    case_count: number;
    max_total_cost_usd: number;
    max_jobs: number;
    approval: Record<string, unknown> | null;
  };
  metric_key: string;
  direction: "maximize" | "minimize";
  jobs: Array<{
    job_id: string;
    case_key: string;
    name: string;
    status: string;
    parameters: Record<string, unknown>;
    metric_key: string;
    metric_value: number | null;
    hardware_flavor: string;
    duration_seconds: number | null;
    estimated_cost_usd: number;
    actual_cost_usd: number | null;
    cost_source: string;
    external_id: string;
    provider_url: string;
    wandb_run_url: string;
    script_repository: string;
    script_commit_sha: string;
    error: string | null;
    result_summary: string;
    promotions: Array<{
      artifact_id: string;
      deliverable_id: string | null;
      name: string;
    }>;
  }>;
  best_job_id: string | null;
  totals: {
    jobs: number;
    completed: number;
    failed: number;
    running: number;
    estimated_cost_usd: number;
    actual_cost_usd: number | null;
  };
};

export type ProjectResourceLink = {
  id: string;
  project_id: string;
  resource: ExternalResource;
  role: string;
  created_at: string;
};

export type ModelProfile = {
  id: string;
  name: string;
  provider: string;
  model: string;
  base_url: string | null;
  billing_organization: string | null;
  api_mode: string;
  headers: Record<string, unknown>;
  generation: Record<string, unknown>;
  is_default: boolean;
  is_active: boolean;
  has_api_key: boolean;
  created_at: string;
  updated_at: string;
};

export type ModelProviderPreset = {
  id: string;
  name: string;
  provider: string;
  base_url: string | null;
  api_mode: string;
  description: string;
  model_placeholder: string;
};

export type ModelProfileTest = {
  ok: boolean;
  models: string[];
  error: string | null;
};

export type TeamMember = {
  id: string;
  email: string;
  display_name: string;
  is_active: boolean;
  last_login_at: string | null;
  created_at: string;
  role: string;
};

export type Project = {
  id: string;
  workspace_id: string;
  key: string;
  name: string;
  description: string;
  status: string;
  created_at: string;
  updated_at: string;
};

export type Milestone = {
  id: string;
  project_id: string;
  title: string;
  description: string;
  status: string;
  due_date: string | null;
  position: number;
};

export type Deliverable = {
  id: string;
  project_id: string;
  milestone_id: string | null;
  title: string;
  description: string;
  acceptance_criteria: string;
  status: string;
  position: number;
};

export type WorkflowState = {
  id: string;
  name: string;
  category: string;
  color: string;
  position: number;
};

export type Issue = {
  id: string;
  project_id: string;
  milestone_id: string | null;
  deliverable_id: string | null;
  state_id: string;
  assignee_id: string | null;
  number: number;
  title: string;
  description: string;
  priority: "none" | "urgent" | "high" | "medium" | "low";
  estimate: number | null;
  rank: number;
  created_at: string;
  updated_at: string;
};

export type IssuePullRequestSummary = {
  issue_id: string;
  id: string;
  number: number;
  url: string;
  state: string;
  is_draft: boolean;
  merged: boolean;
  checks_status: string;
  review_status: string;
};

export type Board = {
  project: Project;
  states: WorkflowState[];
  issues: Issue[];
  pull_requests: IssuePullRequestSummary[];
};

export type AgentDefinition = {
  id: string;
  slug: string;
  revision: number;
  name: string;
  description: string;
  model_profile: string | null;
  model_override: string | null;
  allowed_tools: string[];
  skills: string[];
  max_iterations: number;
  approval_policy: Record<string, string>;
  is_active: boolean;
};

export type AgentRun = {
  id: string;
  workspace_id: string;
  project_id: string | null;
  issue_id: string | null;
  agent_definition_id: string;
  agent_slug: string;
  mode: string;
  status: string;
  prompt: string;
  response: string;
  error: string | null;
  pyagent_run_id: string | null;
  source_artifact_id: string | null;
  approval_artifact_id: string | null;
  pull_request_id: string | null;
  parent_run_id: string | null;
  retry_of_run_id: string | null;
  cancel_requested_at: string | null;
  usage: Record<string, unknown>;
  budget: { max_total_tokens?: number; max_cost_usd?: number };
  created_at: string;
  started_at: string | null;
  completed_at: string | null;
};

export type AgentRunPage = {
  items: AgentRun[];
  next_cursor: string | null;
};

export type ExternalPullRequest = {
  id: string;
  workspace_id: string;
  project_id: string | null;
  issue_id: string | null;
  run_id: string | null;
  connection_id: string;
  repository_id: string;
  provider: string;
  number: number;
  url: string;
  title: string;
  state: string;
  is_draft: boolean;
  merged: boolean;
  head_branch: string;
  base_branch: string;
  head_sha: string;
  review_status: string;
  checks_status: string;
  checks_summary: Record<string, number>;
  provider_created_at: string | null;
  provider_updated_at: string | null;
  last_synced_at: string | null;
  created_at: string;
  updated_at: string;
};

export type PullRequestCheck = {
  id: string;
  pull_request_id: string;
  external_id: string;
  name: string;
  status: string;
  conclusion: string | null;
  url: string;
  started_at: string | null;
  completed_at: string | null;
  updated_at: string;
};

export type PullRequestFeedback = {
  id: string;
  workspace_id: string;
  pull_request_id: string;
  kind: string;
  external_id: string;
  author: string;
  body: string;
  url: string;
  path: string | null;
  line: number | null;
  state: string;
  provider_created_at: string | null;
  provider_updated_at: string | null;
  created_at: string;
};

export type PullRequestContinuation = {
  run: AgentRun;
  approval_artifact: Artifact;
};

export type InboxItem = {
  id: string;
  kind: string;
  title: string;
  description: string;
  severity: "info" | "warning" | "error" | "success";
  created_at: string;
  project_id: string | null;
  issue_id: string | null;
  run_id: string | null;
  artifact_id: string | null;
  proposal_id: string | null;
  pull_request_id: string | null;
  action_url: string;
};

export type Artifact = {
  id: string;
  run_id: string | null;
  issue_id: string | null;
  deliverable_id: string | null;
  external_job_id: string | null;
  kind: string;
  name: string;
  uri: string;
  content: string;
  approval_status: string;
  approved_by: string | null;
  approved_at: string | null;
  artifact_metadata: Record<string, unknown>;
  created_at: string;
};

export type RunEvent = {
  id: string;
  run_id: string;
  sequence: number;
  type: string;
  payload: Record<string, unknown>;
  created_at: string;
};

export type AgentRunTrace = {
  run_id: string;
  messages: Array<Record<string, unknown>>;
  thinking: string;
};

export type RunUsageEvent = {
  id: string;
  run_id: string;
  sequence: number;
  provider: string;
  model: string;
  prompt_tokens: number;
  completion_tokens: number;
  total_tokens: number;
  reasoning_tokens: number;
  estimated_cost_usd: number;
  created_at: string;
};

export type ToolInvocation = {
  id: string;
  run_id: string;
  tool_name: string;
  arguments: Record<string, unknown>;
  status: string;
  result: Record<string, unknown>;
  error: string | null;
  external_ref: string | null;
  started_at: string;
  completed_at: string | null;
};

export type Proposal = {
  id: string;
  run_id: string;
  project_id: string;
  summary: string;
  operations: Array<Record<string, unknown>>;
  status: string;
  created_at: string;
  decided_at: string | null;
};

export class ApiError extends Error {
  status: number;

  constructor(status: number, message: string) {
    super(message);
    this.status = status;
  }
}

async function api<T>(path: string, init?: RequestInit): Promise<T> {
  const response = await fetch(path, {
    ...init,
    cache: "no-store",
    credentials: "same-origin",
    headers: {
      "Content-Type": "application/json",
      ...(init?.headers ?? {}),
    },
  });
  if (!response.ok) {
    let message = `${response.status} ${response.statusText}`;
    try {
      const body = await response.json();
      if (typeof body.detail === "string") {
        message = body.detail;
      } else if (Array.isArray(body.detail)) {
        const details = body.detail
          .map((item: unknown) => {
            if (typeof item === "string") return item;
            if (!item || typeof item !== "object") return null;
            const record = item as { loc?: unknown[]; msg?: unknown };
            const field = Array.isArray(record.loc)
              ? record.loc.filter((part) => part !== "body").join(".")
              : "";
            const detail = typeof record.msg === "string" ? record.msg : JSON.stringify(item);
            return field ? `${field}: ${detail}` : detail;
          })
          .filter((item: string | null): item is string => Boolean(item));
        if (details.length) message = details.join("; ");
      }
    } catch {
      // Keep the HTTP status when the response is not JSON.
    }
    throw new ApiError(response.status, message);
  }
  if (response.status === 204) return undefined as T;
  return response.json() as Promise<T>;
}

export const getAuthConfig = () => api<AuthConfig>("/api/v1/auth/config");
export const getMe = () => api<AuthUser>("/api/v1/auth/me");
export const login = (email: string, password: string) =>
  api<AuthUser>("/api/v1/auth/login", {
    method: "POST",
    body: JSON.stringify({ email, password }),
  });
export const setupOwner = (payload: {
  email: string;
  password: string;
  display_name: string;
}) =>
  api<AuthUser>("/api/v1/auth/setup", {
    method: "POST",
    body: JSON.stringify(payload),
  });
export const logout = () => api<void>("/api/v1/auth/logout", { method: "POST" });
export const changePassword = (currentPassword: string, newPassword: string) =>
  api<void>("/api/v1/auth/change-password", {
    method: "POST",
    body: JSON.stringify({
      current_password: currentPassword,
      new_password: newPassword,
    }),
  });
export const getIntegrations = () =>
  api<IntegrationConnection[]>("/api/v1/integrations");

export const deleteIntegration = (connectionId: string) =>
  api<void>(`/api/v1/integrations/${connectionId}`, { method: "DELETE" });

export const createHuggingFaceConnection = (payload: {
  name: string;
  token: string;
  namespace: string;
}) =>
  api<IntegrationConnection>("/api/v1/integrations/huggingface", {
    method: "POST",
    body: JSON.stringify(payload),
  });

export const createWandbConnection = (payload: {
  name: string;
  api_key: string;
  entity: string;
  base_url: string;
}) =>
  api<IntegrationConnection>("/api/v1/integrations/wandb", {
    method: "POST",
    body: JSON.stringify(payload),
  });

export const testIntegration = (connectionId: string) =>
  api<{ ok: boolean; name: string; error: string | null }>(
    `/api/v1/integrations/${connectionId}/test`,
    { method: "POST" },
  );

export const getHfHardware = (connectionId: string) =>
  api<Array<Record<string, unknown>>>(`/api/v1/integrations/${connectionId}/hf-hardware`);

export const getWandbRuns = (
  connectionId: string,
  entity: string,
  project: string,
) =>
  api<Array<Record<string, unknown>>>(
    `/api/v1/integrations/${connectionId}/wandb/runs?entity=${encodeURIComponent(entity)}&project=${encodeURIComponent(project)}`,
  );
export const getGitHubManifest = (organization?: string) =>
  api<GitHubManifest>(
    `/api/v1/integrations/github/manifest${organization ? `?organization=${encodeURIComponent(organization)}` : ""}`,
  );
export const getRepositories = (connectionId: string) =>
  api<ExternalResource[]>(`/api/v1/integrations/${connectionId}/repositories`);
export const getProjectResources = (projectId: string) =>
  api<ProjectResourceLink[]>(`/api/v1/projects/${projectId}/resources`);
export const linkProjectResource = (
  projectId: string,
  resourceId: string,
  role = "primary",
) =>
  api<ProjectResourceLink>(`/api/v1/projects/${projectId}/resources`, {
    method: "POST",
    body: JSON.stringify({ resource_id: resourceId, role }),
  });
export const unlinkProjectResource = (projectId: string, linkId: string) =>
  api<void>(`/api/v1/projects/${projectId}/resources/${linkId}`, {
    method: "DELETE",
  });

export const getModelProfiles = () => api<ModelProfile[]>("/api/v1/model-profiles");
export const getModelPresets = () =>
  api<ModelProviderPreset[]>("/api/v1/model-providers/presets");
export const createModelProfile = (payload: Record<string, unknown>) =>
  api<ModelProfile>("/api/v1/model-profiles", {
    method: "POST",
    body: JSON.stringify(payload),
  });
export const updateModelProfile = (profileId: string, payload: Record<string, unknown>) =>
  api<ModelProfile>(`/api/v1/model-profiles/${profileId}`, {
    method: "PATCH",
    body: JSON.stringify(payload),
  });
export const deleteModelProfile = (profileId: string) =>
  api<void>(`/api/v1/model-profiles/${profileId}`, { method: "DELETE" });
export const setDefaultModelProfile = (profileId: string) =>
  api<ModelProfile>(`/api/v1/model-profiles/${profileId}/default`, { method: "POST" });
export const testModelProfile = (profileId: string) =>
  api<ModelProfileTest>(`/api/v1/model-profiles/${profileId}/test`, { method: "POST" });
export const assignAgentModel = (
  slug: string,
  profileName: string | null,
  modelOverride: string | null,
) =>
  api<{ profile_name: string | null; model_override: string | null }>(
    `/api/v1/agents/${slug}/model-profile`,
    {
      method: "PUT",
      body: JSON.stringify({
        profile_name: profileName,
        model_override: modelOverride,
      }),
    },
  );

export const getUsers = () => api<TeamMember[]>("/api/v1/users");
export const createUser = (payload: {
  email: string;
  password: string;
  display_name: string;
  role: string;
}) => api<TeamMember>("/api/v1/users", { method: "POST", body: JSON.stringify(payload) });
export const updateUser = (userId: string, payload: Record<string, unknown>) =>
  api<TeamMember>(`/api/v1/users/${userId}`, {
    method: "PATCH",
    body: JSON.stringify(payload),
  });
export const resetUserPassword = (userId: string, newPassword: string) =>
  api<void>(`/api/v1/users/${userId}/reset-password`, {
    method: "POST",
    body: JSON.stringify({ new_password: newPassword }),
  });

export const getProjects = () => api<Project[]>("/api/v1/projects");

export const createProject = (payload: {
  key: string;
  name: string;
  description: string;
}) => api<Project>("/api/v1/projects", { method: "POST", body: JSON.stringify(payload) });

export const updateProject = (
  projectId: string,
  payload: { name?: string; description?: string; status?: string },
) =>
  api<Project>(`/api/v1/projects/${projectId}`, {
    method: "PATCH",
    body: JSON.stringify(payload),
  });

export const deleteProject = (projectId: string) =>
  api<void>(`/api/v1/projects/${projectId}`, { method: "DELETE" });

export const getBoard = (projectId: string) =>
  api<Board>(`/api/v1/projects/${projectId}/board`);

export const getMilestones = (projectId: string) =>
  api<Milestone[]>(`/api/v1/projects/${projectId}/milestones`);

export const createMilestone = (
  projectId: string,
  payload: {
    title: string;
    description: string;
    due_date: string | null;
    position: number;
  },
) =>
  api<Milestone>(`/api/v1/projects/${projectId}/milestones`, {
    method: "POST",
    body: JSON.stringify(payload),
  });

export const updateMilestone = (
  projectId: string,
  milestoneId: string,
  payload: {
    title?: string;
    description?: string;
    status?: string;
    due_date?: string | null;
    position?: number;
  },
) =>
  api<Milestone>(`/api/v1/projects/${projectId}/milestones/${milestoneId}`, {
    method: "PATCH",
    body: JSON.stringify(payload),
  });

export const getDeliverables = (projectId: string) =>
  api<Deliverable[]>(`/api/v1/projects/${projectId}/deliverables`);

export const createDeliverable = (
  projectId: string,
  payload: {
    title: string;
    description: string;
    acceptance_criteria: string;
    milestone_id: string | null;
    position: number;
  },
) =>
  api<Deliverable>(`/api/v1/projects/${projectId}/deliverables`, {
    method: "POST",
    body: JSON.stringify(payload),
  });

export const updateDeliverable = (
  projectId: string,
  deliverableId: string,
  payload: {
    title?: string;
    description?: string;
    acceptance_criteria?: string;
    status?: string;
    milestone_id?: string | null;
    position?: number;
  },
) =>
  api<Deliverable>(
    `/api/v1/projects/${projectId}/deliverables/${deliverableId}`,
    {
      method: "PATCH",
      body: JSON.stringify(payload),
    },
  );

export const createIssue = (
  projectId: string,
  payload: {
    title: string;
    description: string;
    state_id?: string;
    milestone_id?: string | null;
    deliverable_id?: string | null;
    priority: string;
    estimate: number | null;
  },
) =>
  api<Issue>(`/api/v1/projects/${projectId}/issues`, {
    method: "POST",
    body: JSON.stringify(payload),
  });

export const getIssue = (issueId: string) =>
  api<Issue>(`/api/v1/issues/${issueId}`);

export const getIssueArtifacts = (issueId: string) =>
  api<Artifact[]>(`/api/v1/issues/${issueId}/artifacts`);

export const updateArtifact = (
  artifactId: string,
  payload: { name?: string; content?: string },
) =>
  api<Artifact>(`/api/v1/artifacts/${artifactId}`, {
    method: "PATCH",
    body: JSON.stringify(payload),
  });

export const decideArtifact = (
  artifactId: string,
  decision: "approve" | "reject",
  note = "",
  hfConnectionId?: string,
) =>
  api<Artifact>(`/api/v1/artifacts/${artifactId}/decision`, {
    method: "POST",
    body: JSON.stringify({
      decision,
      note,
      hf_connection_id: hfConnectionId || null,
    }),
  });

export const revisePlan = (artifactId: string, feedback: string) =>
  api<AgentRun>(`/api/v1/artifacts/${artifactId}/revisions`, {
    method: "POST",
    body: JSON.stringify({ feedback }),
  });

export const updateIssue = (issueId: string, payload: Record<string, unknown>) =>
  api<Issue>(`/api/v1/issues/${issueId}`, {
    method: "PATCH",
    body: JSON.stringify(payload),
  });

export const deleteIssue = (issueId: string) =>
  api<void>(`/api/v1/issues/${issueId}`, { method: "DELETE" });

export const getAgents = () => api<AgentDefinition[]>("/api/v1/agents");

export const getAgentRuns = (projectId?: string) =>
  api<AgentRun[]>(`/api/v1/agent-runs${projectId ? `?project_id=${projectId}` : ""}`);

export const getAgentRunPage = (params: {
  projectId?: string;
  issueId?: string;
  status?: string;
  mode?: string;
  agentSlug?: string;
  cursor?: string;
  limit?: number;
}) => {
  const search = new URLSearchParams();
  if (params.projectId) search.set("project_id", params.projectId);
  if (params.issueId) search.set("issue_id", params.issueId);
  if (params.status) search.set("status_filter", params.status);
  if (params.mode) search.set("mode", params.mode);
  if (params.agentSlug) search.set("agent_slug", params.agentSlug);
  if (params.cursor) search.set("cursor", params.cursor);
  if (params.limit) search.set("limit", String(params.limit));
  return api<AgentRunPage>(`/api/v1/agent-runs/page?${search.toString()}`);
};

export const getInbox = () => api<InboxItem[]>("/api/v1/inbox");

export const getAgentRun = (runId: string) =>
  api<AgentRun>(`/api/v1/agent-runs/${runId}`);

export const createAgentRun = (payload: {
  agent_slug: string;
  prompt: string;
  project_id?: string;
  issue_id?: string;
  plan_artifact_id?: string;
  mode: string;
}) =>
  api<AgentRun>("/api/v1/agent-runs", {
    method: "POST",
    body: JSON.stringify(payload),
  });

export const cancelAgentRun = (runId: string) =>
  api<AgentRun>(`/api/v1/agent-runs/${runId}/cancel`, { method: "POST" });

export const retryAgentRun = (runId: string) =>
  api<AgentRun>(`/api/v1/agent-runs/${runId}/retry`, { method: "POST" });

export const getRunArtifacts = (runId: string) =>
  api<Artifact[]>(`/api/v1/agent-runs/${runId}/artifacts`);

export const getIssuePullRequests = (issueId: string) =>
  api<ExternalPullRequest[]>(`/api/v1/issues/${issueId}/pull-requests`);

export const getPullRequest = (pullRequestId: string) =>
  api<ExternalPullRequest>(`/api/v1/pull-requests/${pullRequestId}`);

export const getPullRequestChecks = (pullRequestId: string) =>
  api<PullRequestCheck[]>(`/api/v1/pull-requests/${pullRequestId}/checks`);

export const getPullRequestFeedback = (pullRequestId: string) =>
  api<PullRequestFeedback[]>(`/api/v1/pull-requests/${pullRequestId}/feedback`);

export const syncPullRequest = (pullRequestId: string) =>
  api<ExternalPullRequest>(`/api/v1/pull-requests/${pullRequestId}/sync`, { method: "POST" });

export const createPullRequestContinuation = (
  pullRequestId: string,
  feedbackIds: string[],
  prompt: string,
) =>
  api<PullRequestContinuation>(`/api/v1/pull-requests/${pullRequestId}/continuations`, {
    method: "POST",
    body: JSON.stringify({ feedback_ids: feedbackIds, prompt }),
  });

export const createExperimentSpec = (
  issueId: string,
  name: string,
  spec: ExperimentSpec,
) =>
  api<Artifact>("/api/v1/experiment-specs", {
    method: "POST",
    body: JSON.stringify({ issue_id: issueId, name, spec }),
  });

export const getExperimentSpec = (artifactId: string) =>
  api<Artifact>(`/api/v1/experiment-specs/${artifactId}`);

export const createExperimentSuite = (
  issueId: string,
  name: string,
  spec: ExperimentSuiteSpec,
) =>
  api<Artifact>("/api/v1/experiment-suites", {
    method: "POST",
    body: JSON.stringify({ issue_id: issueId, name, spec }),
  });

export const getExperimentSuites = (issueId?: string) =>
  api<Artifact[]>(
    `/api/v1/experiment-suites${issueId ? `?issue_id=${encodeURIComponent(issueId)}` : ""}`,
  );

export const submitExperimentSuite = (
  suiteArtifactId: string,
  hfConnectionId?: string,
  wandbConnectionId?: string,
  retryFailed = false,
) =>
  api<ExternalJob[]>(`/api/v1/experiment-suites/${suiteArtifactId}/submit`, {
    method: "POST",
    body: JSON.stringify({
      hf_connection_id: hfConnectionId,
      wandb_connection_id: wandbConnectionId,
      retry_failed: retryFailed,
    }),
  });

export const getExperimentSuiteComparison = (
  suiteArtifactId: string,
  metricKey?: string,
) =>
  api<ExperimentSuiteComparison>(
    `/api/v1/experiment-suites/${suiteArtifactId}/comparison${
      metricKey ? `?metric_key=${encodeURIComponent(metricKey)}` : ""
    }`,
  );

export const promoteExperimentResult = (
  suiteArtifactId: string,
  payload: { job_id: string; deliverable_id: string; note?: string },
) =>
  api<Artifact>(`/api/v1/experiment-suites/${suiteArtifactId}/promote`, {
    method: "POST",
    body: JSON.stringify(payload),
  });

export const getDeliverableArtifacts = (deliverableId: string) =>
  api<Artifact[]>(`/api/v1/deliverables/${deliverableId}/artifacts`);

export const getExternalJobs = (issueId?: string) =>
  api<ExternalJob[]>(
    `/api/v1/external-jobs${issueId ? `?issue_id=${encodeURIComponent(issueId)}` : ""}`,
  );

export const submitExternalJob = (
  artifactId: string,
  hfConnectionId?: string,
  wandbConnectionId?: string,
) =>
  api<ExternalJob>("/api/v1/external-jobs", {
    method: "POST",
    body: JSON.stringify({
      artifact_id: artifactId,
      hf_connection_id: hfConnectionId,
      wandb_connection_id: wandbConnectionId,
    }),
  });

export const syncExternalJob = (jobId: string) =>
  api<ExternalJob>(`/api/v1/external-jobs/${jobId}/sync`, { method: "POST" });

export const cancelExternalJob = (jobId: string) =>
  api<ExternalJob>(`/api/v1/external-jobs/${jobId}/cancel`, { method: "POST" });

export const retryExternalJob = (jobId: string) =>
  api<ExternalJob>(`/api/v1/external-jobs/${jobId}/retry`, { method: "POST" });

export const getExternalJobLogs = (jobId: string) =>
  api<{ logs: string }>(`/api/v1/external-jobs/${jobId}/logs`);

export const getRunEvents = (runId: string, after = 0) =>
  api<RunEvent[]>(`/api/v1/agent-runs/${runId}/events?after=${after}`);

export const getRunTrace = (runId: string) =>
  api<AgentRunTrace>(`/api/v1/agent-runs/${runId}/trace`);

export const getRunToolInvocations = (runId: string) =>
  api<ToolInvocation[]>(`/api/v1/agent-runs/${runId}/tool-invocations`);

export const getRunUsage = (runId: string) =>
  api<RunUsageEvent[]>(`/api/v1/agent-runs/${runId}/usage`);

export const getProposals = (projectId?: string, status = "pending") => {
  const params = new URLSearchParams({ status });
  if (projectId) params.set("project_id", projectId);
  return api<Proposal[]>(`/api/v1/proposals?${params.toString()}`);
};

export const getProposal = (proposalId: string) =>
  api<Proposal>(`/api/v1/proposals/${proposalId}`);

export const decideProposal = (
  proposalId: string,
  decision: "approve" | "reject",
  reason = "",
) =>
  api<Proposal>(`/api/v1/proposals/${proposalId}/decision`, {
    method: "POST",
    body: JSON.stringify({ decision, reason }),
  });
