"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { CheckCircle2, Github, Link2, PlugZap, RefreshCw } from "lucide-react";
import { useEffect, useState } from "react";
import {
  getGitHubManifest,
  getIntegrations,
  getProjects,
  getRepositories,
  linkProjectResource,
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
            <button className="button primary" onClick={() => setShowDialog(true)}>
              <Github size={16} /> Connect GitHub
            </button>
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
    </div>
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

  return (
    <article className="integration-card">
      <div className="integration-card-header">
        <span className="integration-icon"><Github size={21} /></span>
        <div>
          <strong>{connection.name}</strong>
          <small>
            {connection.provider} · {String(connection.config.slug ?? "GitHub App")}
          </small>
        </div>
        <span className={`connection-status ${connection.status}`}>
          {connection.status.replaceAll("_", " ")}
        </span>
      </div>
      {connection.status === "active" ? (
        <>
          <div className="integration-actions">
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
          </div>
          {showRepos ? (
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
          {link.isSuccess ? <p className="profile-test ok">Repository linked.</p> : null}
          {link.error ? <p className="error-text">{link.error.message}</p> : null}
        </>
      ) : (
        <p className="integration-pending">
          Finish installing the GitHub App to activate this connection.
        </p>
      )}
    </article>
  );
}
