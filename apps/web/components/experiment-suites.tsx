"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  BarChart3,
  CheckCircle2,
  ExternalLink,
  FlaskConical,
  Loader2,
  Play,
  RefreshCw,
  Trophy,
  XCircle,
} from "lucide-react";
import { useEffect, useState } from "react";
import {
  createExperimentSuite,
  decideArtifact,
  getDeliverables,
  getExperimentSuiteComparison,
  getExperimentSuites,
  getIntegrations,
  promoteExperimentResult,
  submitExperimentSuite,
  updateArtifact,
  type Artifact,
  type ExperimentSuiteComparison,
  type ExperimentSuiteSpec,
} from "@/lib/api";
import { Modal } from "./modal";

function defaultSuite(name: string): ExperimentSuiteSpec {
  return {
    name,
    description: "Compare parameter variants with a shared reproducible script.",
    experiment: {
      name: "Base experiment",
      description: "",
      source: {
        type: "inline",
        repository_id: null,
        ref: "main",
        script_path: "train.py",
        working_directory: "",
        command: ["python", "train.py"],
        script: "print('train')\n",
        commit: false,
        branch: null,
        base_branch: "main",
        open_pull_request: false,
        resolved_commit_sha: null,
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
    },
    cases: [
      {
        key: "baseline",
        name: "Baseline",
        parameters: {},
        env: {},
      },
    ],
    comparison: { metric_key: "", direction: "maximize" },
    budget: { max_total_cost_usd: 0, max_jobs: 10 },
  };
}

function formatCost(value: number | null | undefined): string {
  return value === null || value === undefined ? "pending" : `$${value.toFixed(4)}`;
}

function formatDuration(value: number | null): string {
  if (value === null) return "—";
  if (value < 60) return `${value.toFixed(0)}s`;
  return `${(value / 60).toFixed(1)}m`;
}

function formatMetric(value: number | null): string {
  if (value === null) return "—";
  return Math.abs(value) >= 100 ? value.toFixed(2) : value.toFixed(4);
}

export function ExperimentSuitePanel({
  projectId,
  issueId,
}: {
  projectId: string;
  issueId: string;
}) {
  const queryClient = useQueryClient();
  const [showCreate, setShowCreate] = useState(false);
  const [editingSuite, setEditingSuite] = useState<Artifact | null>(null);
  const [selectedSuiteId, setSelectedSuiteId] = useState<string | null>(null);
  const [metricInput, setMetricInput] = useState("");
  const [metricKey, setMetricKey] = useState("");
  const [deliverableId, setDeliverableId] = useState("");
  const [selectedHf, setSelectedHf] = useState("");
  const [selectedWandb, setSelectedWandb] = useState("");

  const suites = useQuery({
    queryKey: ["experiment-suites", issueId],
    queryFn: () => getExperimentSuites(issueId),
    refetchInterval: 10000,
  });
  const integrations = useQuery({ queryKey: ["integrations"], queryFn: getIntegrations });
  const deliverables = useQuery({
    queryKey: ["deliverables", projectId],
    queryFn: () => getDeliverables(projectId),
  });
  const hfConnections = integrations.data?.filter((item) => item.provider === "huggingface") ?? [];
  const wandbConnections = integrations.data?.filter((item) => item.provider === "wandb") ?? [];

  useEffect(() => {
    if (!selectedSuiteId && suites.data?.[0]) setSelectedSuiteId(suites.data[0].id);
  }, [selectedSuiteId, suites.data]);
  useEffect(() => {
    if (!selectedHf && hfConnections[0]) setSelectedHf(hfConnections[0].id);
  }, [hfConnections, selectedHf]);
  useEffect(() => {
    if (!selectedWandb && wandbConnections[0]) setSelectedWandb(wandbConnections[0].id);
  }, [selectedWandb, wandbConnections]);
  useEffect(() => {
    if (!deliverableId && deliverables.data?.[0]) setDeliverableId(deliverables.data[0].id);
  }, [deliverableId, deliverables.data]);

  const comparison = useQuery({
    queryKey: ["experiment-suite-comparison", selectedSuiteId, metricKey],
    queryFn: () => getExperimentSuiteComparison(selectedSuiteId!, metricKey || undefined),
    enabled: Boolean(selectedSuiteId),
    refetchInterval: 10000,
  });

  const invalidateSuite = async (suiteId: string | null) => {
    await queryClient.invalidateQueries({ queryKey: ["experiment-suites", issueId] });
    await queryClient.invalidateQueries({
      queryKey: ["experiment-suite-comparison", suiteId],
    });
    await queryClient.invalidateQueries({ queryKey: ["external-jobs", issueId] });
    await queryClient.invalidateQueries({ queryKey: ["artifacts", issueId] });
  };

  const decide = useMutation({
    mutationFn: ({ artifactId, decision }: { artifactId: string; decision: "approve" | "reject" }) =>
      decideArtifact(artifactId, decision, "", selectedHf || undefined),
    onSuccess: (_artifact, variables) => invalidateSuite(variables.artifactId),
  });
  const submit = useMutation({
    mutationFn: (suiteId: string) =>
      submitExperimentSuite(suiteId, selectedHf || undefined, selectedWandb || undefined),
    onSuccess: (_jobs, suiteId) => invalidateSuite(suiteId),
  });
  const retryFailed = useMutation({
    mutationFn: (suiteId: string) =>
      submitExperimentSuite(
        suiteId,
        selectedHf || undefined,
        selectedWandb || undefined,
        true,
      ),
    onSuccess: (_jobs, suiteId) => invalidateSuite(suiteId),
  });
  const promote = useMutation({
    mutationFn: ({
      suiteId,
      jobId,
    }: {
      suiteId: string;
      jobId: string;
    }) =>
      promoteExperimentResult(suiteId, {
        job_id: jobId,
        deliverable_id: deliverableId,
        note: "Promoted from the experiment-suite comparison.",
      }),
    onSuccess: (_artifact, variables) => {
      invalidateSuite(variables.suiteId);
      if (deliverableId) {
        queryClient.invalidateQueries({
          queryKey: ["deliverable-artifacts", deliverableId],
        });
      }
    },
  });

  return (
    <section className="experiment-suite-section">
      <div className="section-heading">
        <div>
          <p className="eyebrow">Repeatable experiments</p>
          <h2>Experiment suites</h2>
        </div>
        <button className="button secondary" onClick={() => setShowCreate(true)}>
          <FlaskConical size={14} /> New suite
        </button>
      </div>
      <p className="muted-copy">
        Approve one parameter sweep, run every case with the same script and input revisions,
        then compare metrics and promote the best result.
      </p>

      {suites.data?.length ? (
        <div className="experiment-list">
          {suites.data.map((suite) => (
            <article
              className={`experiment-card ${selectedSuiteId === suite.id ? "selected" : ""}`}
              key={suite.id}
            >
              <div>
                <strong>{suite.name}</strong>
                <small>
                  {String(suite.artifact_metadata.case_count ?? "?")} cases · {suite.approval_status}
                  {suite.artifact_metadata.comparison_metric
                    ? ` · ${String(suite.artifact_metadata.comparison_metric)}`
                    : ""}
                </small>
              </div>
              <div className="experiment-actions">
                <button className="text-button" onClick={() => setSelectedSuiteId(suite.id)}>
                  <BarChart3 size={13} /> Compare
                </button>
                <button className="text-button" onClick={() => setEditingSuite(suite)}>
                  Edit JSON
                </button>
                {suite.approval_status === "draft" ? (
                  <>
                    <button
                      className="button secondary"
                      onClick={() => decide.mutate({ artifactId: suite.id, decision: "reject" })}
                      disabled={decide.isPending}
                    >
                      <XCircle size={13} /> Reject
                    </button>
                    <button
                      className="button primary"
                      onClick={() => decide.mutate({ artifactId: suite.id, decision: "approve" })}
                      disabled={decide.isPending}
                    >
                      <CheckCircle2 size={13} /> Approve
                    </button>
                  </>
                ) : null}
                {suite.approval_status === "approved" ? (
                  <button
                    className="button primary"
                    onClick={() => submit.mutate(suite.id)}
                    disabled={submit.isPending || !hfConnections.length}
                  >
                    {submit.isPending ? (
                      <Loader2 className="spin" size={13} />
                    ) : (
                      <Play size={13} />
                    )}
                    Submit suite
                  </button>
                ) : null}
              </div>
            </article>
          ))}
        </div>
      ) : (
        <div className="empty-card compact">
          <FlaskConical size={22} />
          <h3>No experiment suites yet</h3>
          <p>Create a suite to compare repeatable cases and promote the strongest result.</p>
        </div>
      )}
      {decide.error ? <p className="error-text">{decide.error.message}</p> : null}
      {submit.error ? <p className="error-text">{submit.error.message}</p> : null}
      {retryFailed.error ? <p className="error-text">{retryFailed.error.message}</p> : null}
      {promote.error ? <p className="error-text">{promote.error.message}</p> : null}

      {selectedSuiteId && comparison.data ? (
        <SuiteComparison
          comparison={comparison.data}
          metricInput={metricInput}
          onMetricInput={setMetricInput}
          onApplyMetric={() => setMetricKey(metricInput)}
          deliverableId={deliverableId}
          onDeliverableChange={setDeliverableId}
          deliverables={deliverables.data ?? []}
          onRefresh={() => comparison.refetch()}
          refreshing={comparison.isFetching}
          onPromote={(jobId) => promote.mutate({ suiteId: selectedSuiteId, jobId })}
          promoting={promote.isPending}
          onRetryFailed={() => retryFailed.mutate(selectedSuiteId)}
          retryingFailed={retryFailed.isPending}
        />
      ) : null}

      {showCreate ? (
        <SuiteEditorDialog
          issueId={issueId}
          onClose={() => setShowCreate(false)}
          onSaved={(artifactId) => {
            setShowCreate(false);
            setSelectedSuiteId(artifactId);
            invalidateSuite(artifactId);
          }}
        />
      ) : null}
      {editingSuite ? (
        <SuiteEditorDialog
          issueId={issueId}
          artifact={editingSuite}
          onClose={() => setEditingSuite(null)}
          onSaved={(artifactId) => {
            setEditingSuite(null);
            invalidateSuite(artifactId);
          }}
        />
      ) : null}
    </section>
  );
}

function SuiteComparison({
  comparison,
  metricInput,
  onMetricInput,
  onApplyMetric,
  deliverableId,
  onDeliverableChange,
  deliverables,
  onRefresh,
  refreshing,
  onPromote,
  promoting,
  onRetryFailed,
  retryingFailed,
}: {
  comparison: ExperimentSuiteComparison;
  metricInput: string;
  onMetricInput: (value: string) => void;
  onApplyMetric: () => void;
  deliverableId: string;
  onDeliverableChange: (value: string) => void;
  deliverables: Array<{ id: string; title: string }>;
  onRefresh: () => void;
  refreshing: boolean;
  onPromote: (jobId: string) => void;
  promoting: boolean;
  onRetryFailed: () => void;
  retryingFailed: boolean;
}) {
  const maxValue = Math.max(
    ...comparison.jobs.map((job) => Math.abs(job.metric_value ?? 0)),
    1,
  );
  return (
    <div className="suite-comparison">
      <div className="suite-comparison-header">
        <div>
          <p className="eyebrow">Comparison</p>
          <h3>{comparison.suite.name}</h3>
          <small>
            {comparison.totals.completed}/{comparison.totals.jobs} complete ·{""}
            {formatCost(comparison.totals.estimated_cost_usd)} estimated · actual{""}
            {formatCost(comparison.totals.actual_cost_usd)}
          </small>
        </div>
        <div className="suite-comparison-controls">
          <label>
            Metric
            <input
              value={metricInput}
              placeholder={comparison.metric_key || "e.g. accuracy"}
              onChange={(event) => onMetricInput(event.target.value)}
            />
          </label>
          <button className="button secondary" onClick={onApplyMetric}>
            Apply
          </button>
          <button className="icon-button" onClick={onRefresh} aria-label="Refresh comparison">
            <RefreshCw className={refreshing ? "spin" : ""} size={14} />
          </button>
          {comparison.totals.failed > 0 ? (
            <button
              className="button secondary"
              onClick={onRetryFailed}
              disabled={retryingFailed}
            >
              {retryingFailed ? <Loader2 className="spin" size={13} /> : <RefreshCw size={13} />}
              Retry failed
            </button>
          ) : null}
        </div>
      </div>
      <div className="suite-comparison-controls promotion-controls">
        <label>
          Promotion target
          <select
            value={deliverableId}
            onChange={(event) => onDeliverableChange(event.target.value)}
          >
            <option value="">Select deliverable…</option>
            {deliverables.map((deliverable) => (
              <option value={deliverable.id} key={deliverable.id}>
                {deliverable.title}
              </option>
            ))}
          </select>
        </label>
        <small>
          {comparison.direction === "maximize" ? "Higher" : "Lower"} is better. W&B metric values
          are read from each run summary.
        </small>
      </div>
      <div className="suite-table-wrap">
        <table className="suite-table">
          <thead>
            <tr>
              <th>Case</th>
              <th>Status</th>
              <th>{comparison.metric_key || "Metric"}</th>
              <th>Duration</th>
              <th>Cost</th>
              <th>Evidence</th>
              <th>Action</th>
            </tr>
          </thead>
          <tbody>
            {comparison.jobs.map((job) => {
              const isBest = comparison.best_job_id === job.job_id;
              const width = Math.max(2, (Math.abs(job.metric_value ?? 0) / maxValue) * 100);
              return (
                <tr className={isBest ? "best-result" : ""} key={job.job_id}>
                  <td>
                    <strong>{job.case_key}</strong>
                    <small>{job.name}</small>
                    {Object.keys(job.parameters).length ? (
                      <code>{JSON.stringify(job.parameters)}</code>
                    ) : null}
                  </td>
                  <td>
                    <span className={`job-state ${job.status.toLowerCase()}`}>{job.status}</span>
                    {job.error ? <small className="error-text">{job.error}</small> : null}
                  </td>
                  <td>
                    <strong>{formatMetric(job.metric_value)}</strong>
                    {job.metric_value !== null ? (
                      <span className="metric-bar" aria-hidden="true">
                        <span style={{ width: `${width}%` }} />
                      </span>
                    ) : null}
                  </td>
                  <td>{formatDuration(job.duration_seconds)}</td>
                  <td>
                    {formatCost(job.estimated_cost_usd)}
                    <small>
                      {job.actual_cost_usd === null
                        ? "actual pending"
                        : `${formatCost(job.actual_cost_usd)} actual`}
                    </small>
                  </td>
                  <td>
                    <div className="evidence-links">
                      {job.wandb_run_url ? (
                        <a href={job.wandb_run_url} target="_blank" rel="noreferrer">
                          W&B <ExternalLink size={11} />
                        </a>
                      ) : null}
                      {job.provider_url ? (
                        <a href={job.provider_url} target="_blank" rel="noreferrer">
                          HF Job <ExternalLink size={11} />
                        </a>
                      ) : null}
                      {job.script_commit_sha ? (
                        <small>
                          {job.script_repository}@{job.script_commit_sha.slice(0, 8)}
                        </small>
                      ) : null}
                    </div>
                  </td>
                  <td>
                    {job.promotions.length ? (
                      <span className="promoted-label">
                        <Trophy size={12} /> Promoted
                      </span>
                    ) : (
                      <button
                        className="button secondary"
                        disabled={
                          job.status !== "COMPLETED" || !deliverableId || promoting
                        }
                        onClick={() => onPromote(job.job_id)}
                      >
                        Promote
                      </button>
                    )}
                    {isBest ? (
                      <small className="best-label">
                        <Trophy size={11} /> Best {comparison.metric_key || "result"}
                      </small>
                    ) : null}
                  </td>
                </tr>
              );
            })}
          </tbody>
        </table>
      </div>
      {!comparison.jobs.length ? (
        <div className="empty-card compact">
          <p>No jobs submitted for this suite yet.</p>
        </div>
      ) : null}
    </div>
  );
}

function SuiteEditorDialog({
  issueId,
  artifact,
  onClose,
  onSaved,
}: {
  issueId: string;
  artifact?: Artifact;
  onClose: () => void;
  onSaved: (artifactId: string) => void;
}) {
  const [name, setName] = useState(
    artifact?.name ?? "Experiment suite: Parameter sweep",
  );
  const [content, setContent] = useState(() => {
    if (artifact) {
      try {
        return JSON.stringify(JSON.parse(artifact.content), null, 2);
      } catch {
        return artifact.content;
      }
    }
    return JSON.stringify(defaultSuite("Parameter sweep"), null, 2);
  });
  const [parseError, setParseError] = useState("");

  const save = useMutation({
    mutationFn: async () => {
      let spec: ExperimentSuiteSpec;
      try {
        spec = JSON.parse(content) as ExperimentSuiteSpec;
      } catch (error) {
        setParseError(error instanceof Error ? error.message : "Invalid JSON");
        throw error;
      }
      setParseError("");
      if (artifact) {
        return updateArtifact(artifact.id, { name, content });
      }
      return createExperimentSuite(issueId, name, spec);
    },
    onSuccess: (saved) => onSaved(saved.id),
  });

  return (
    <Modal title={artifact ? `Edit ${artifact.name}` : "New experiment suite"} onClose={onClose}>
      <div className="form">
        <p className="auth-subtitle">
          Approved suites pin the shared script, dataset/model revisions, case parameters, and
          aggregate budget. Saving an approved suite resets it to draft.
        </p>
        <label>
          Name
          <input value={name} onChange={(event) => setName(event.target.value)} />
        </label>
        <label>
          Suite JSON
          <textarea
            className="json-editor suite-json-editor"
            rows={26}
            value={content}
            onChange={(event) => setContent(event.target.value)}
            spellCheck={false}
          />
        </label>
        {parseError ? <p className="error-text">{parseError}</p> : null}
        {save.error ? <p className="error-text">{save.error.message}</p> : null}
        <footer className="form-actions">
          <button className="button secondary" onClick={onClose}>
            Cancel
          </button>
          <button
            className="button primary"
            onClick={() => save.mutate()}
            disabled={save.isPending || !name.trim()}
          >
            {save.isPending ? "Saving…" : artifact ? "Save draft" : "Create suite"}
          </button>
        </footer>
      </div>
    </Modal>
  );
}