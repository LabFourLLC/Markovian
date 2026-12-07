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
        {specs.map((spec) => (
          <article className="experiment-card" key={spec.id}>
            <div>
              <strong>{spec.name}</strong>
              <small>
                {String(spec.artifact_metadata.source_type ?? "experiment")} · {spec.approval_status}
              </small>
            </div>
            <div className="experiment-actions">
              <button className="text-button" onClick={() => setEditingSpec(spec)}>
                Edit JSON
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
          </article>
        ))}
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
          projectId={projectId}
          issueId={issueId}
          repositories={resources.data ?? []}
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

function EditSpecDialog({
  artifact,
  onClose,
  onSaved,
}: {
  artifact: Artifact;
  onClose: () => void;
  onSaved: () => void;
}) {
  const [content, setContent] = useState(() => {
    try {
      return JSON.stringify(JSON.parse(artifact.content), null, 2);
    } catch {
      return artifact.content;
    }
  });
  const save = useMutation({
    mutationFn: () => updateArtifact(artifact.id, { content }),
    onSuccess: onSaved,
  });
  return (
    <Modal title={`Edit ${artifact.name}`} onClose={onClose}>
      <div className="form">
        <p className="auth-subtitle">
          Saving resets the specification to draft and requires re-approval.
        </p>
        <textarea
          className="json-editor"
          rows={22}
          value={content}
          onChange={(event) => setContent(event.target.value)}
        />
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
      {job.wandb_run_url ? (
        <a className="run-pr-link" href={job.wandb_run_url} target="_blank" rel="noreferrer">
          <ExternalLink size={13} /> W&B run
        </a>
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
  projectId,
  issueId,
  repositories,
  onClose,
  onCreated,
}: {
  projectId: string;
  issueId: string;
  repositories: Array<{ resource: { id: string; name: string } }>;
  onClose: () => void;
  onCreated: () => void;
}) {
  const [name, setName] = useState("New experiment");
  const [sourceType, setSourceType] = useState<"github" | "inline">("github");
  const [repositoryId, setRepositoryId] = useState(repositories[0]?.resource.id ?? "");
  const [ref, setRef] = useState("main");
  const [scriptPath, setScriptPath] = useState("train.py");
  const [workingDirectory, setWorkingDirectory] = useState("");
  const [command, setCommand] = useState("python train.py");
  const [script, setScript] = useState("# Write a reproducible experiment script\n");
  const [image, setImage] = useState("python:3.12");
  const [flavor, setFlavor] = useState("cpu-basic");
  const [timeoutSeconds, setTimeoutSeconds] = useState(3600);
  const [budget, setBudget] = useState(0);
  const [wandbProject, setWandbProject] = useState("experiments");
  const [wandbEntity, setWandbEntity] = useState("");
  const [branch, setBranch] = useState("");
  const [commitScript, setCommitScript] = useState(true);
  const create = useMutation({
    mutationFn: () => {
      const spec = defaultSpec(name, repositoryId || undefined);
      spec.source = {
        ...spec.source,
        type: sourceType,
        repository_id: repositoryId || null,
        ref,
        script_path: scriptPath,
        working_directory: workingDirectory,
        command: command.trim() ? command.trim().split(/\s+/) : null,
        script: sourceType === "inline" ? script : null,
        commit: sourceType === "inline" ? commitScript : false,
        branch: branch || null,
      };
      spec.runtime = { ...spec.runtime, image, flavor, timeout_seconds: timeoutSeconds };
      spec.tracking = {
        ...spec.tracking,
        entity: wandbEntity,
        project: wandbProject,
        run_name: name,
      };
      spec.budget = { max_cost_usd: budget };
      return createExperimentSpec(issueId, `Experiment: ${name}`, spec);
    },
    onSuccess: onCreated,
  });

  return (
    <Modal title="New experiment" onClose={onClose}>
      <div className="form experiment-form">
        <label>Name<input value={name} onChange={(event) => setName(event.target.value)} /></label>
        <label>
          Script source
          <select value={sourceType} onChange={(event) => setSourceType(event.target.value as "github" | "inline")}>
            <option value="github">Existing GitHub script</option>
            <option value="inline">Agent/user-authored script committed to GitHub</option>
          </select>
        </label>
        <label>
          Repository
          <select value={repositoryId} onChange={(event) => setRepositoryId(event.target.value)}>
            <option value="">Select linked repository…</option>
            {repositories.map((link) => (
              <option value={link.resource.id} key={link.resource.id}>{link.resource.name}</option>
            ))}
          </select>
        </label>
        {sourceType === "github" ? (
          <label>Git ref<input value={ref} onChange={(event) => setRef(event.target.value)} /></label>
        ) : (
          <>
            <label className="checkbox-label">
              <input type="checkbox" checked={commitScript} onChange={(event) => setCommitScript(event.target.checked)} />
              Commit script to an agent branch before submission
            </label>
            {commitScript ? (
              <label>Branch (optional)<input value={branch} onChange={(event) => setBranch(event.target.value)} placeholder="agent/experiments/my-job" /></label>
            ) : null}
            <label>Script<textarea rows={10} value={script} onChange={(event) => setScript(event.target.value)} /></label>
          </>
        )}
        <div className="form-row">
          <label>Script path<input value={scriptPath} onChange={(event) => setScriptPath(event.target.value)} /></label>
          <label>Working directory<input value={workingDirectory} onChange={(event) => setWorkingDirectory(event.target.value)} /></label>
        </div>
        <label>Command<input value={command} onChange={(event) => setCommand(event.target.value)} /></label>
        <div className="form-row">
          <label>Image<input value={image} onChange={(event) => setImage(event.target.value)} /></label>
          <label>Hardware<input value={flavor} onChange={(event) => setFlavor(event.target.value)} /></label>
        </div>
        <div className="form-row">
          <label>Timeout seconds<input type="number" value={timeoutSeconds} onChange={(event) => setTimeoutSeconds(Number(event.target.value))} /></label>
          <label>Budget USD (0 = unlimited)<input type="number" value={budget} onChange={(event) => setBudget(Number(event.target.value))} /></label>
        </div>
        <div className="form-row">
          <label>W&B entity<input value={wandbEntity} onChange={(event) => setWandbEntity(event.target.value)} /></label>
          <label>W&B project<input value={wandbProject} onChange={(event) => setWandbProject(event.target.value)} /></label>
        </div>
        {create.error ? <p className="error-text">{create.error.message}</p> : null}
        <footer className="form-actions">
          <button className="button secondary" onClick={onClose}>Cancel</button>
          <button className="button primary" onClick={() => create.mutate()} disabled={create.isPending || !name.trim()}>
            {create.isPending ? "Creating…" : "Create specification"}
          </button>
        </footer>
      </div>
    </Modal>
  );
}
