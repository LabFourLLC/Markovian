"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  CheckCircle2,
  FlaskConical,
  Github,
  Link2,
  PlugZap,
  RefreshCw,
  Trash2,
} from "lucide-react";
import { useEffect, useState } from "react";
import {
  createHuggingFaceConnection,
  createWandbConnection,
  deleteIntegration,
  getGitHubManifest,
  getIntegrations,
  getProjects,
  getRepositories,
  linkProjectResource,
  testIntegration,
  type ExternalResource,
  type IntegrationConnection,
} from "@/lib/api";
import { useAuth } from "./auth-provider";
import { Modal } from "./modal";
import { Sidebar } from "./sidebar";

function submitManifest(url: string, manifest: Record<string, unknown>, state: string) {
  const form = document.createElement("form");
  form.method = "POST";
  form.action = url;
  const manifestInput = document.createElement("input");
  manifestInput.type = "hidden";
  manifestInput.name = "manifest";
  manifestInput.value = JSON.stringify(manifest);
  const stateInput = document.createElement("input");
  stateInput.type = "hidden";
  stateInput.name = "state";
  stateInput.value = state;
  form.append(manifestInput, stateInput);
  document.body.appendChild(form);
  form.submit();
}

export function IntegrationsSettings() {
  const { user } = useAuth();
  const [showDialog, setShowDialog] = useState(false);
  const [showHfDialog, setShowHfDialog] = useState(false);
  const [showWandbDialog, setShowWandbDialog] = useState(false);
  const canManage = user?.role === "owner" || user?.role === "admin";
  const integrations = useQuery({ queryKey: ["integrations"], queryFn: getIntegrations });
  const projects = useQuery({ queryKey: ["projects"], queryFn: getProjects });
  const params =
    typeof window !== "undefined"
      ? new URLSearchParams(window.location.search)
      : new URLSearchParams();
  const error = params.get("github_error");
  const connected = params.get("github_connected");

  return (
    <div className="app-shell">
      <Sidebar />
      <main className="main-content">
        <header className="topbar">
          <div className="breadcrumbs">Settings / Integrations</div>
          {canManage ? (
            <div className="topbar-actions">
              <button className="button secondary" onClick={() => setShowHfDialog(true)}>
                <FlaskConical size={16} /> Hugging Face
              </button>
              <button className="button secondary" onClick={() => setShowWandbDialog(true)}>
                <FlaskConical size={16} /> W&B
              </button>
              <button className="button primary" onClick={() => setShowDialog(true)}>
                <Github size={16} /> Connect GitHub
              </button>
            </div>
          ) : null}
        </header>
        <div className="page-container narrow">
          <div className="section-heading">
            <div>
              <p className="eyebrow">Connected execution</p>
              <h2>Integrations</h2>
              <p className="section-copy">
                Connect source control and execution providers. Agents receive only the
                narrow tools and resources granted to each run.
              </p>
            </div>
          </div>

          {error ? <div className="auth-error">{error}</div> : null}
          {connected ? (
            <div className="notice">GitHub App installed. Load repositories to link one to a project.</div>
          ) : null}

          {integrations.isLoading ? <div className="empty-card">Loading integrations…</div> : null}
          {integrations.data?.length === 0 ? (
            <div className="empty-card">
              <PlugZap size={28} />
              <h3>Connect your first provider</h3>
              <p>Install the GitHub App to let agents inspect repositories and prepare pull requests.</p>
              {canManage ? (
                <button className="button primary" onClick={() => setShowDialog(true)}>
                  Connect GitHub
                </button>
              ) : null}
            </div>
          ) : null}

          <div className="integration-list">
            {integrations.data?.map((connection) => (
              <ConnectionCard
                key={connection.id}
                connection={connection}
                projects={projects.data ?? []}
                canManage={canManage}
              />
            ))}
          </div>
        </div>
      </main>
      {showDialog ? (
        <GitHubConnectDialog onClose={() => setShowDialog(false)} />
      ) : null}
      {showHfDialog ? (
        <HuggingFaceDialog onClose={() => setShowHfDialog(false)} />
      ) : null}
      {showWandbDialog ? (
        <WandbDialog onClose={() => setShowWandbDialog(false)} />
      ) : null}
    </div>
  );
}

function HuggingFaceDialog({ onClose }: { onClose: () => void }) {
  const queryClient = useQueryClient();
  const [name, setName] = useState("Hugging Face Jobs");
  const [token, setToken] = useState("");
  const [namespace, setNamespace] = useState("");
  const mutation = useMutation({
    mutationFn: () => createHuggingFaceConnection({ name, token, namespace }),
    onSuccess: async () => {
      await queryClient.invalidateQueries({ queryKey: ["integrations"] });
      onClose();
    },
  });
  return (
    <Modal title="Connect Hugging Face Jobs" onClose={onClose}>
      <div className="form">
        <p className="auth-subtitle">
          Use a token with permission to run Jobs in the selected user or organization
          namespace. The token is encrypted and never returned by the API.
        </p>
        <label>Name<input value={name} onChange={(event) => setName(event.target.value)} /></label>
        <label>Token<input type="password" value={token} onChange={(event) => setToken(event.target.value)} /></label>
        <label>Namespace (optional)<input value={namespace} onChange={(event) => setNamespace(event.target.value)} placeholder="user or organization" /></label>
        {mutation.error ? <p className="error-text">{mutation.error.message}</p> : null}
        <footer className="form-actions">
          <button className="button secondary" onClick={onClose}>Cancel</button>
          <button className="button primary" onClick={() => mutation.mutate()} disabled={!token || mutation.isPending}>
            {mutation.isPending ? "Saving…" : "Save connection"}
          </button>
        </footer>
      </div>
    </Modal>
  );
}

function WandbDialog({ onClose }: { onClose: () => void }) {
  const queryClient = useQueryClient();
  const [name, setName] = useState("Weights & Biases");
  const [apiKey, setApiKey] = useState("");
  const [entity, setEntity] = useState("");
  const [baseUrl, setBaseUrl] = useState("");
  const mutation = useMutation({
    mutationFn: () =>
      createWandbConnection({ name, api_key: apiKey, entity, base_url: baseUrl }),
    onSuccess: async () => {
      await queryClient.invalidateQueries({ queryKey: ["integrations"] });
      onClose();
    },
  });
  return (
    <Modal title="Connect Weights & Biases" onClose={onClose}>
      <div className="form">
        <p className="auth-subtitle">
          The API key is stored encrypted and injected into approved jobs as the
          WANDB_API_KEY secret. It is never included in experiment specs or run events.
        </p>
        <label>Name<input value={name} onChange={(event) => setName(event.target.value)} /></label>
        <label>API key<input type="password" value={apiKey} onChange={(event) => setApiKey(event.target.value)} /></label>
        <label>Entity (optional)<input value={entity} onChange={(event) => setEntity(event.target.value)} placeholder="team or username" /></label>
        <label>Base URL (optional)<input value={baseUrl} onChange={(event) => setBaseUrl(event.target.value)} placeholder="https://wandb.ai" /></label>
        {mutation.error ? <p className="error-text">{mutation.error.message}</p> : null}
        <footer className="form-actions">
          <button className="button secondary" onClick={onClose}>Cancel</button>
          <button className="button primary" onClick={() => mutation.mutate()} disabled={!apiKey || mutation.isPending}>
            {mutation.isPending ? "Saving…" : "Save connection"}
          </button>
        </footer>
      </div>
    </Modal>
  );
}

function GitHubConnectDialog({ onClose }: { onClose: () => void }) {
  const [organization, setOrganization] = useState("");
  const mutation = useMutation({
    mutationFn: () => getGitHubManifest(organization.trim() || undefined),
    onSuccess: (data) => {
      if (!data.webhook_enabled) {
        const proceed = window.confirm(
          "No public webhook URL is configured, so GitHub webhooks will be disabled. " +
            "Repository discovery and manual sync will still work. You can enable " +
            "webhooks later by setting PUBLIC_API_URL and GITHUB_WEBHOOKS_ENABLED=true. " +
            "Continue to GitHub?",
        );
        if (!proceed) return;
      }
      submitManifest(data.url, data.manifest, data.state);
    },
  });
  return (
    <Modal title="Connect GitHub" onClose={onClose}>
      <div className="form">
        <p className="auth-subtitle">
          Create a private GitHub App for this control center. You can install it on your
          personal account or an organization. For GitHub Enterprise, the same flow will
          use your instance URL.
        </p>
        <label>
          Organization (optional)
          <input
            value={organization}
            onChange={(event) => setOrganization(event.target.value)}
            placeholder="Leave blank for your personal account"
          />
        </label>
        <div className="permission-note">
          <CheckCircle2 size={16} />
          <span>
            The app requests repository contents and pull-request write permissions so it
            can create branches and draft PRs later. Planning runs remain read-only.
          </span>
        </div>
        {mutation.error ? <p className="error-text">{mutation.error.message}</p> : null}
        <footer className="form-actions">
          <button className="button secondary" onClick={onClose}>Cancel</button>
          <button
            className="button primary"
            onClick={() => mutation.mutate()}
            disabled={mutation.isPending}
          >
            <Github size={15} /> {mutation.isPending ? "Preparing…" : "Continue to GitHub"}
          </button>
        </footer>
      </div>
    </Modal>
  );
}

function ConnectionCard({
  connection,
  projects,
  canManage,
}: {
  connection: IntegrationConnection;
  projects: Array<{ id: string; key: string; name: string }>;
  canManage: boolean;
}) {
  const queryClient = useQueryClient();
  const [showRepos, setShowRepos] = useState(false);
  const [confirmingDelete, setConfirmingDelete] = useState(false);
  const [projectId, setProjectId] = useState(projects[0]?.id ?? "");
  useEffect(() => {
    if (!projectId && projects[0]) setProjectId(projects[0].id);
  }, [projectId, projects]);
  const repositories = useQuery({
    queryKey: ["repositories", connection.id],
    queryFn: () => getRepositories(connection.id),
    enabled: showRepos && connection.status === "active",
  });
  const link = useMutation({
    mutationFn: (resource: ExternalResource) =>
      linkProjectResource(projectId, resource.id),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ["project-resources", projectId] });
    },
  });
  const test = useMutation({
    mutationFn: () => testIntegration(connection.id),
  });
  const remove = useMutation({
    mutationFn: () => deleteIntegration(connection.id),
    onSuccess: async () => {
      await Promise.all([
        queryClient.invalidateQueries({ queryKey: ["integrations"] }),
        queryClient.invalidateQueries({ queryKey: ["project-resources"] }),
        queryClient.invalidateQueries({ queryKey: ["repositories"] }),
      ]);
      setConfirmingDelete(false);
    },
  });
  const isGitHub = connection.provider === "github";

  return (
    <article className="integration-card">
      <div className="integration-card-header">
        <span className="integration-icon">
          {isGitHub ? <Github size={21} /> : <FlaskConical size={21} />}
        </span>
        <div>
          <strong>{connection.name}</strong>
          <small>
            {connection.provider} · {String(connection.config.slug ?? connection.config.namespace ?? connection.config.entity ?? "Connected")}
          </small>
        </div>
        <span className={`connection-status ${connection.status}`}>
          {connection.status.replaceAll("_", " ")}
        </span>
      </div>
      {connection.status === "active" ? (
        <>
          {!isGitHub ? (
            <div className="integration-actions">
              <button
                className="button secondary"
                onClick={() => test.mutate()}
                disabled={test.isPending}
              >
                <RefreshCw size={14} /> {test.isPending ? "Testing…" : "Test connection"}
              </button>
              {test.data?.ok ? <span className="profile-test ok">Connected as {test.data.name}</span> : null}
              {test.data && !test.data.ok ? <span className="profile-test error">{test.data.error}</span> : null}
            </div>
          ) : null}
          {isGitHub ? <div className="integration-actions">
            <button className="button secondary" onClick={() => setShowRepos((value) => !value)}>
              <RefreshCw size={14} /> {showRepos ? "Hide repositories" : "Load repositories"}
            </button>
            <select value={projectId} onChange={(event) => setProjectId(event.target.value)}>
              <option value="">Select project…</option>
              {projects.map((project) => (
                <option value={project.id} key={project.id}>
                  {project.key} · {project.name}
                </option>
              ))}
            </select>
          </div> : null}
          {isGitHub && showRepos ? (
            <div className="repository-list">
              {repositories.isLoading ? <p>Loading repositories…</p> : null}
              {repositories.error ? <p className="error-text">{repositories.error.message}</p> : null}
              {repositories.data?.map((repository) => (
                <div className="repository-row" key={repository.id}>
                  <div>
                    <strong>{repository.name}</strong>
                    <small>
                      {repository.resource_metadata.private ? "Private" : "Public"} ·
                      {" "}{String(repository.resource_metadata.default_branch ?? "main")}
                    </small>
                  </div>
                  {canManage ? (
                    <button
                      className="text-button"
                      disabled={!projectId || link.isPending}
                      onClick={() => link.mutate(repository)}
                    >
                      <Link2 size={13} /> Link to project
                    </button>
                  ) : null}
                </div>
              ))}
              {repositories.data?.length === 0 ? <p>No repositories available.</p> : null}
            </div>
          ) : null}
          {isGitHub && link.isSuccess ? <p className="profile-test ok">Repository linked.</p> : null}
          {isGitHub && link.error ? <p className="error-text">{link.error.message}</p> : null}
        </>
      ) : (
        <p className="integration-pending">
          Finish configuring this provider to activate the connection.
        </p>
      )}
      {isGitHub && canManage ? (
        <div className="integration-delete-row">
          <button
            className="text-button danger"
            onClick={() => setConfirmingDelete(true)}
          >
            <Trash2 size={13} /> Delete connection
          </button>
        </div>
      ) : null}
      {confirmingDelete ? (
        <Modal title="Delete GitHub connection" onClose={() => setConfirmingDelete(false)}>
          <div className="form">
            <p className="auth-subtitle">
              Delete <strong>{connection.name}</strong>? This removes its repository
              links and synchronized pull-request records from the control center.
              It does not uninstall the GitHub App from GitHub.
            </p>
            {remove.error ? <p className="error-text">{remove.error.message}</p> : null}
            <footer className="form-actions">
              <button
                type="button"
                className="button secondary"
                onClick={() => setConfirmingDelete(false)}
              >
                Cancel
              </button>
              <button
                type="button"
                className="button danger-button"
                onClick={() => remove.mutate()}
                disabled={remove.isPending}
              >
                <Trash2 size={14} />
                {remove.isPending ? "Deleting…" : "Delete connection"}
              </button>
            </footer>
          </div>
        </Modal>
      ) : null}
    </article>
  );
}
