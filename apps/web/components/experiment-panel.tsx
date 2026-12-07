"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  CheckCircle2,
  ExternalLink,
  FlaskConical,
  Loader2,
  Play,
  RefreshCw,
  Sparkles,
  XCircle,
} from "lucide-react";
import { useEffect, useMemo, useState } from "react";
import {
  cancelExternalJob,
  createAgentRun,
  createExperimentSpec,
  decideArtifact,
  getAgentRun,
  getExternalJobs,
  getIntegrations,
  getIssueArtifacts,
  getProjectResources,
  retryExternalJob,
  submitExternalJob,
  syncExternalJob,
  updateArtifact,
  type Artifact,
  type ExperimentSpec,
  type ExternalJob,
} from "@/lib/api";
import {
  ExperimentSpecForm,
  normalizeExperimentSpec,
} from "./experiment-spec-form";
import { Modal } from "./modal";
import { ExperimentSuitePanel } from "./experiment-suites";

const terminal = new Set(["COMPLETED", "ERROR", "CANCELED", "DELETED"]);

function defaultSpec(name: string, repositoryId?: string): ExperimentSpec {
  return {
    name,
    description: "",
    source: {
      type: "github",
      repository_id: repositoryId ?? null,
      ref: "main",
      script_path: "train.py",
      working_directory: "",
      command: ["python", "train.py"],
      script: null,
      commit: true,
      branch: null,
      base_branch: "main",
      open_pull_request: true,
    },
    runtime: {
      image: "python:3.12",
      flavor: "cpu-basic",
      timeout_seconds: 3600,
      env: {},
      needs_hf_token: false,
    },
    volumes: [],
    tracking: {
      enabled: true,
      entity: "",
      project: "experiments",
      run_name: "",
      group: "",
      tags: [],
    },
    budget: { max_cost_usd: 0 },
  };
}

export function ExperimentPanel({
  projectId,
  issueId,
}: {
  projectId: string;
  issueId: string;
}) {
  const queryClient = useQueryClient();
  const [showCreate, setShowCreate] = useState(false);
  const [editingSpec, setEditingSpec] = useState<Artifact | null>(null);
  const [draftRunId, setDraftRunId] = useState<string | null>(null);
  const [selectedHf, setSelectedHf] = useState("");
  const [selectedWandb, setSelectedWandb] = useState("");
  const integrations = useQuery({ queryKey: ["integrations"], queryFn: getIntegrations });
  const resources = useQuery({
    queryKey: ["project-resources", projectId],
    queryFn: () => getProjectResources(projectId),
  });
  const artifacts = useQuery({
    queryKey: ["artifacts", issueId],
    queryFn: () => getIssueArtifacts(issueId),
    refetchInterval: 8000,
  });
  const jobs = useQuery({
    queryKey: ["external-jobs", issueId],
    queryFn: () => getExternalJobs(issueId),
    refetchInterval: 10000,
  });
  const specs = useMemo(
    () => artifacts.data?.filter((artifact) => artifact.kind === "experiment_spec") ?? [],
    [artifacts.data],
  );
  const hfConnections = integrations.data?.filter((item) => item.provider === "huggingface") ?? [];
  const wandbConnections = integrations.data?.filter((item) => item.provider === "wandb") ?? [];

  useEffect(() => {
    if (!selectedHf && hfConnections[0]) setSelectedHf(hfConnections[0].id);
  }, [hfConnections, selectedHf]);
  useEffect(() => {
    if (!selectedWandb && wandbConnections[0]) setSelectedWandb(wandbConnections[0].id);
  }, [wandbConnections, selectedWandb]);

  const draftRun = useQuery({
    queryKey: ["agent-run", draftRunId],
    queryFn: () => getAgentRun(draftRunId!),
    enabled: Boolean(draftRunId),
    refetchInterval: (query) =>
      query.state.data && ["succeeded", "failed", "cancelled", "timed_out"].includes(query.state.data.status)
        ? false
        : 1500,
  });
  useEffect(() => {
    if (draftRun.data?.status === "succeeded") {
      queryClient.invalidateQueries({ queryKey: ["artifacts", issueId] });
      setDraftRunId(null);
    }
  }, [draftRun.data?.status, issueId, queryClient]);

  const draft = useMutation({
    mutationFn: () =>
      createAgentRun({
        agent_slug: "experimenter",
        project_id: projectId,
        issue_id: issueId,
        mode: "plan",
        prompt:
          "Inspect the linked repository and design a reproducible experiment for this issue. " +
          "If a new script is needed, include complete runnable code in an inline experiment spec.",
      }),
    onSuccess: (run) => setDraftRunId(run.id),
  });

  const decide = useMutation({
    mutationFn: ({ artifactId, decision }: { artifactId: string; decision: "approve" | "reject" }) =>
      decideArtifact(artifactId, decision, "", selectedHf || undefined),
    onSuccess: () => queryClient.invalidateQueries({ queryKey: ["artifacts", issueId] }),
  });
  const submit = useMutation({
    mutationFn: (artifactId: string) =>
      submitExternalJob(artifactId, selectedHf || undefined, selectedWandb || undefined),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ["external-jobs", issueId] });
      queryClient.invalidateQueries({ queryKey: ["artifacts", issueId] });
    },
  });
  const sync = useMutation({
    mutationFn: (jobId: string) => syncExternalJob(jobId),
    onSuccess: () => queryClient.invalidateQueries({ queryKey: ["external-jobs", issueId] }),
  });
  const cancel = useMutation({
    mutationFn: (jobId: string) => cancelExternalJob(jobId),
    onSuccess: () => queryClient.invalidateQueries({ queryKey: ["external-jobs", issueId] }),
  });
  const retry = useMutation({
    mutationFn: (jobId: string) => retryExternalJob(jobId),
    onSuccess: () => queryClient.invalidateQueries({ queryKey: ["external-jobs", issueId] }),
  });

  return (
    <>
      <section className="experiment-section">
      <div className="section-heading">
        <div>
          <p className="eyebrow">Data science</p>
          <h2>Experiments</h2>
        </div>
        <div className="topbar-actions">
          <button
            className="button secondary"
            onClick={() => draft.mutate()}
            disabled={draft.isPending || Boolean(draftRunId)}
          >
            {draft.isPending || draftRunId ? <Loader2 className="spin" size={14} /> : <Sparkles size={14} />}
            Draft with agent
          </button>
          <button className="button primary" onClick={() => setShowCreate(true)}>
            <FlaskConical size={14} /> New experiment
          </button>
        </div>
      </div>
      {hfConnections.length || wandbConnections.length ? (
        <div className="connection-bar">
          <label>
            Hugging Face connection
            <select value={selectedHf} onChange={(event) => setSelectedHf(event.target.value)}>
              {hfConnections.map((connection) => (
                <option value={connection.id} key={connection.id}>{connection.name}</option>
              ))}
            </select>
          </label>
          <label>
            W&amp;B connection
            <select
              value={selectedWandb}
              onChange={(event) => setSelectedWandb(event.target.value)}
            >
              <option value="">Use job default</option>
              {wandbConnections.map((connection) => (
                <option value={connection.id} key={connection.id}>{connection.name}</option>
              ))}
            </select>
          </label>
        </div>
      ) : null}
      {draft.error ? <p className="error-text">{draft.error.message}</p> : null}
      {draftRunId ? <p className="muted-copy">Experimenter is drafting a specification…</p> : null}
      {!hfConnections.length ? (
        <p className="muted-copy">
          Add a Hugging Face Jobs connection in Settings → Integrations before submitting.
        </p>
      ) : null}

      {specs.length === 0 ? (
        <div className="empty-card">
          <FlaskConical size={24} />
          <h3>No experiment specification yet</h3>
          <p>Create one manually or ask the Experimenter to draft a reproducible job.</p>
        </div>
      ) : null}
      <div className="experiment-list">
        {specs.map((spec) => {
          const parsed = parseSpec(spec.content);
          const history = Array.isArray(spec.artifact_metadata.approval_history)
            ? (spec.artifact_metadata.approval_history as Array<Record<string, unknown>>)
            : [];
          return (
            <article className="experiment-card" key={spec.id}>
              <div className="experiment-card-row">
                <div>
                  <strong>{spec.name}</strong>
                  <small>
                    {String(spec.artifact_metadata.source_type ?? "experiment")} · {spec.approval_status}
                  </small>
                </div>
                <div className="experiment-actions">
                  <button className="text-button" onClick={() => setEditingSpec(spec)}>
                    Edit
                  </button>
                  {spec.approval_status === "draft" ? (
                    <>
                      <button
                        className="button secondary"
                        onClick={() => decide.mutate({ artifactId: spec.id, decision: "reject" })}
                        disabled={decide.isPending}
                      >
                        <XCircle size={13} /> Reject
                      </button>
                      <button
                        className="button primary"
                        onClick={() => decide.mutate({ artifactId: spec.id, decision: "approve" })}
                        disabled={decide.isPending}
                      >
                        <CheckCircle2 size={13} /> Approve
                      </button>
                    </>
                  ) : null}
                  {spec.approval_status === "approved" ? (
                    <button
                      className="button primary"
                      onClick={() => submit.mutate(spec.id)}
                      disabled={submit.isPending || !hfConnections.length}
                    >
                      <Play size={13} /> Submit job
                    </button>
                  ) : null}
                </div>
              </div>
              {parsed ? (
                <details className="spec-details">
                  <summary>Review specification</summary>
                  <SpecSummary spec={parsed} repositories={resources.data ?? []} />
                  {history.length ? (
                    <div className="approval-history">
                      <strong>Decision history</strong>
                      {history.map((entry, index) => (
                        <div key={index}>
                          <span>{String(entry.decision ?? "decision")}</span>
                          <small>
                            {entry.created_at
                              ? new Date(String(entry.created_at)).toLocaleString()
                              : ""}
                            {entry.note ? ` · ${String(entry.note)}` : ""}
                          </small>
                        </div>
                      ))}
                    </div>
                  ) : null}
                </details>
              ) : null}
            </article>
          );
        })}
      </div>
      {submit.error ? <p className="error-text">{submit.error.message}</p> : null}

      {jobs.data?.length ? (
        <div className="job-list">
          {jobs.data.map((job) => (
            <JobCard
              key={job.id}
              job={job}
              onSync={() => sync.mutate(job.id)}
              onCancel={() => cancel.mutate(job.id)}
              onRetry={() => retry.mutate(job.id)}
              syncing={sync.isPending}
            />
          ))}
        </div>
      ) : null}

      {showCreate ? (
        <ExperimentDialog
          issueId={issueId}
          repositories={resources.data ?? []}
          hfConnectionId={selectedHf || undefined}
          onClose={() => setShowCreate(false)}
          onCreated={() => {
            queryClient.invalidateQueries({ queryKey: ["artifacts", issueId] });
            setShowCreate(false);
          }}
        />
      ) : null}
      {editingSpec ? (
        <EditSpecDialog
          artifact={editingSpec}
          repositories={resources.data ?? []}
          hfConnectionId={selectedHf || undefined}
          onClose={() => setEditingSpec(null)}
          onSaved={() => {
            queryClient.invalidateQueries({ queryKey: ["artifacts", issueId] });
            setEditingSpec(null);
          }}
        />
      ) : null}
      </section>
      <ExperimentSuitePanel projectId={projectId} issueId={issueId} />
    </>
  );
}

function parseSpec(content: string): ExperimentSpec | null {
  try {
    return JSON.parse(content) as ExperimentSpec;
  } catch {
    return null;
  }
}

function SpecSummary({
  spec: rawSpec,
  repositories,
}: {
  spec: ExperimentSpec;
  repositories: Array<{ resource: { id: string; name: string } }>;
}) {
  const spec = normalizeExperimentSpec(rawSpec);
  const repository = repositories.find(
    (link) => link.resource.id === spec.source.repository_id,
  );
  return (
    <div className="spec-summary">
      <div>
        <span>Source</span>
        <strong>
          {spec.source.type === "github" ? "GitHub script" : "Inline script"}
          {repository ? ` · ${repository.resource.name}` : ""}
        </strong>
        <small>
          {spec.source.script_path} · {spec.source.ref}
          {spec.source.resolved_commit_sha
            ? ` · ${spec.source.resolved_commit_sha.slice(0, 10)}`
            : ""}
        </small>
      </div>
      <div>
        <span>Runtime</span>
        <strong>{spec.runtime.flavor}</strong>
        <small>
          {spec.runtime.image} · {spec.runtime.timeout_seconds}s timeout
        </small>
      </div>
      <div>
        <span>Volumes</span>
        <strong>{spec.volumes.length}</strong>
        <small>
          {spec.volumes.length
            ? spec.volumes.map((volume) => `${volume.type}:${volume.mount_path}`).join(", ")
            : "No external inputs or outputs"}
        </small>
      </div>
      <div>
        <span>Tracking</span>
        <strong>
          {spec.tracking.enabled
            ? `${spec.tracking.entity || "default"}/${spec.tracking.project || "default"}`
            : "Disabled"}
        </strong>
        <small>{spec.tracking.run_name || "Provider-generated run name"}</small>
      </div>
      <div>
        <span>Budget</span>
        <strong>
          {spec.budget.max_cost_usd > 0
            ? `$${spec.budget.max_cost_usd.toFixed(2)}`
            : "Unlimited"}
        </strong>
        <small>Estimated hardware cost is checked before submission.</small>
      </div>
    </div>
  );
}

function EditSpecDialog({
  artifact,
  repositories,
  hfConnectionId,
  onClose,
  onSaved,
}: {
  artifact: Artifact;
  repositories: Array<{ resource: { id: string; name: string } }>;
  hfConnectionId?: string;
  onClose: () => void;
  onSaved: () => void;
}) {
  const parsed = parseSpec(artifact.content);
  const initial = parsed ? normalizeExperimentSpec(parsed) : null;
  const [mode, setMode] = useState<"guided" | "json">(initial ? "guided" : "json");
  const [spec, setSpec] = useState<ExperimentSpec>(
    initial ?? defaultSpec(artifact.name),
  );
  const [content, setContent] = useState(() => {
    try {
      return JSON.stringify(JSON.parse(artifact.content), null, 2);
    } catch {
      return artifact.content;
    }
  });
  const [parseError, setParseError] = useState("");
  const save = useMutation({
    mutationFn: () =>
      updateArtifact(artifact.id, {
        content: mode === "guided" ? JSON.stringify(spec) : content,
      }),
    onSuccess: onSaved,
  });

  function switchMode(next: "guided" | "json") {
    if (next === mode) return;
    if (next === "json") {
      setContent(JSON.stringify(spec, null, 2));
      setParseError("");
    } else {
      try {
        setSpec(normalizeExperimentSpec(JSON.parse(content) as ExperimentSpec));
        setParseError("");
      } catch (error) {
        setParseError(error instanceof Error ? error.message : "Invalid JSON");
        return;
      }
    }
    setMode(next);
  }

  return (
    <Modal title={`Edit ${artifact.name}`} onClose={onClose} wide>
      <div className="form">
        <div className="editor-mode-bar">
          <p className="auth-subtitle">
            Saving resets the specification to draft and requires re-approval.
          </p>
          <div className="segmented-control" aria-label="Editor mode">
            <button
              type="button"
              className={mode === "guided" ? "active" : ""}
              onClick={() => switchMode("guided")}
            >
              Guided
            </button>
            <button
              type="button"
              className={mode === "json" ? "active" : ""}
              onClick={() => switchMode("json")}
            >
              Advanced JSON
            </button>
          </div>
        </div>
        {mode === "guided" ? (
          <ExperimentSpecForm
            value={spec}
            onChange={setSpec}
            repositories={repositories}
            hfConnectionId={hfConnectionId}
          />
        ) : (
          <textarea
            className="json-editor"
            rows={22}
            value={content}
            onChange={(event) => setContent(event.target.value)}
            spellCheck={false}
          />
        )}
        {parseError ? <p className="error-text">{parseError}</p> : null}
        {save.error ? <p className="error-text">{save.error.message}</p> : null}
        <footer className="form-actions">
          <button className="button secondary" onClick={onClose}>Cancel</button>
          <button className="button primary" onClick={() => save.mutate()} disabled={save.isPending}>
            {save.isPending ? "Saving…" : "Save draft"}
          </button>
        </footer>
      </div>
    </Modal>
  );
}

function JobCard({
  job,
  onSync,
  onCancel,
  onRetry,
  syncing,
}: {
  job: ExternalJob;
  onSync: () => void;
  onCancel: () => void;
  onRetry: () => void;
  syncing: boolean;
}) {
  const metrics = job.metrics ?? {};
  const outputArtifacts = job.output_artifacts ?? [];
  return (
    <article className="job-card">
      <div className="job-card-header">
        <span className={`run-status-dot ${job.status === "COMPLETED" ? "succeeded" : terminal.has(job.status) ? "failed" : "running"}`} />
        <div>
          <strong>{job.name}</strong>
          <small>
            {job.status} · {job.hardware_flavor} · ${job.estimated_cost_usd.toFixed(4)} estimated
          </small>
        </div>
        <div className="topbar-actions">
          <button className="icon-button" onClick={onSync} disabled={syncing} aria-label="Sync job">
            <RefreshCw className={syncing ? "spin" : ""} size={14} />
          </button>
          {!terminal.has(job.status) ? (
            <button className="text-button danger" onClick={onCancel}>Cancel</button>
          ) : (
            <button className="text-button" onClick={onRetry}>Retry</button>
          )}
        </div>
      </div>
      {job.script_repository ? (
        <small className="job-meta">
          {job.script_repository} · {job.script_branch} · {job.script_commit_sha.slice(0, 10)}
        </small>
      ) : null}
      {job.error ? <p className="error-text">{job.error}</p> : null}
      <div className="job-links">
        {job.wandb_run_url ? (
          <a className="run-pr-link" href={job.wandb_run_url} target="_blank" rel="noreferrer">
            <ExternalLink size={13} /> W&B run
          </a>
        ) : null}
        {job.provider_url ? (
          <a className="run-pr-link" href={job.provider_url} target="_blank" rel="noreferrer">
            <ExternalLink size={13} /> HF Job
          </a>
        ) : null}
        {job.script_pr_url ? (
          <a className="run-pr-link" href={job.script_pr_url} target="_blank" rel="noreferrer">
            <ExternalLink size={13} /> Script PR
          </a>
        ) : null}
      </div>
      {Object.keys(metrics).length ? (
        <details className="agent-output">
          <summary>Observed metrics</summary>
          <pre>{JSON.stringify(metrics, null, 2)}</pre>
        </details>
      ) : null}
      {outputArtifacts.length ? (
        <details className="agent-output">
          <summary>Output files ({outputArtifacts.length})</summary>
          <pre>
            {outputArtifacts
              .map((artifact) => JSON.stringify(artifact))
              .join("\n")}
          </pre>
        </details>
      ) : null}
      {job.result_summary ? (
        <details className="agent-output">
          <summary>Result summary</summary>
          <pre>{job.result_summary}</pre>
        </details>
      ) : null}
      {job.logs_tail ? (
        <details className="agent-output">
          <summary>Job logs</summary>
          <pre>{job.logs_tail}</pre>
        </details>
      ) : null}
    </article>
  );
}

function ExperimentDialog({
  issueId,
  repositories,
  hfConnectionId,
  onClose,
  onCreated,
}: {
  issueId: string;
  repositories: Array<{ resource: { id: string; name: string } }>;
  hfConnectionId?: string;
  onClose: () => void;
  onCreated: () => void;
}) {
  const [spec, setSpec] = useState<ExperimentSpec>(() =>
    defaultSpec("New experiment", repositories[0]?.resource.id),
  );
  const create = useMutation({
    mutationFn: () => createExperimentSpec(issueId, `Experiment: ${spec.name}`, spec),
    onSuccess: onCreated,
  });

  return (
    <Modal title="New experiment" onClose={onClose} wide>
      <div className="form experiment-form">
        <p className="auth-subtitle">
          Define a reproducible job. Approval resolves the script and volume revisions
          before any provider job can be submitted.
        </p>
        <ExperimentSpecForm
          value={spec}
          onChange={setSpec}
          repositories={repositories}
          hfConnectionId={hfConnectionId}
        />
        {create.error ? <p className="error-text">{create.error.message}</p> : null}
        <footer className="form-actions">
          <button className="button secondary" onClick={onClose}>Cancel</button>
          <button
            className="button primary"
            onClick={() => create.mutate()}
            disabled={create.isPending || !spec.name.trim()}
          >
            {create.isPending ? "Creating…" : "Create specification"}
          </button>
        </footer>
      </div>
    </Modal>
  );
}
