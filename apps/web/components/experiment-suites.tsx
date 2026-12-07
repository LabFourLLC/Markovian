"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  BarChart3,
  CheckCircle2,
  ExternalLink,
  FlaskConical,
  Loader2,
  Play,
  Plus,
  RefreshCw,
  Trash2,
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
  getProjectResources,
  promoteExperimentResult,
  submitExperimentSuite,
  updateArtifact,
  type Artifact,
  type ExperimentSpec,
  type ExperimentSuiteCase,
  type ExperimentSuiteComparison,
  type ExperimentSuiteSpec,
} from "@/lib/api";
import {
  ExperimentSpecForm,
  normalizeExperimentSpec,
} from "./experiment-spec-form";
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
  const resources = useQuery({
    queryKey: ["project-resources", projectId],
    queryFn: () => getProjectResources(projectId),
  });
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
                  Edit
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
          repositories={resources.data ?? []}
          hfConnectionId={selectedHf || undefined}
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
          repositories={resources.data ?? []}
          hfConnectionId={selectedHf || undefined}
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

function parseParameter(value: string): string | number | boolean {
  if (value === "true") return true;
  if (value === "false") return false;
  if (value.trim() !== "" && !Number.isNaN(Number(value))) return Number(value);
  return value;
}

function RecordRows({
  value,
  onChange,
  keyPlaceholder,
  valuePlaceholder,
  transform,
}: {
  value: Record<string, string | number | boolean>;
  onChange: (value: Record<string, string | number | boolean>) => void;
  keyPlaceholder: string;
  valuePlaceholder: string;
  transform?: (value: string) => string | number | boolean;
}) {
  const [rows, setRows] = useState<Array<[string, string]>>(() =>
    Object.entries(value).map(([key, entryValue]) => [key, String(entryValue)]),
  );
  function commit(next: Array<[string, string]>) {
    setRows(next);
    onChange(
      Object.fromEntries(
        next.map(([key, entryValue]) => [
          key,
          transform ? transform(entryValue) : entryValue,
        ]),
      ),
    );
  }
  function update(index: number, key: string, entryValue: string) {
    const next = [...rows];
    next[index] = [key, entryValue];
    commit(next);
  }
  return (
    <div className="env-editor">
      {rows.map(([key, entryValue], index) => (
        <div className="env-row" key={index}>
          <input
            value={key}
            onChange={(event) => update(index, event.target.value, entryValue)}
            placeholder={keyPlaceholder}
            aria-label={`${keyPlaceholder} name`}
          />
          <input
            value={entryValue}
            onChange={(event) => update(index, key, event.target.value)}
            placeholder={valuePlaceholder}
            aria-label={`${keyPlaceholder} value`}
          />
          <button
            type="button"
            className="icon-button"
            onClick={() => commit(rows.filter((_, i) => i !== index))}
            aria-label={`Remove ${key || "row"}`}
          >
            <Trash2 size={14} />
          </button>
        </div>
      ))}
      <button
        type="button"
        className="button secondary"
        onClick={() => commit([...rows, ["", ""]])}
      >
        <Plus size={14} /> Add row
      </button>
    </div>
  );
}

function CaseEditor({
  value,
  index,
  onChange,
  onRemove,
}: {
  value: ExperimentSuiteCase;
  index: number;
  onChange: (value: ExperimentSuiteCase) => void;
  onRemove: () => void;
}) {
  return (
    <article className="case-card">
      <div className="volume-card-header">
        <strong>Case {index + 1}</strong>
        <button
          type="button"
          className="icon-button"
          onClick={onRemove}
          aria-label={`Remove case ${index + 1}`}
        >
          <Trash2 size={14} />
        </button>
      </div>
      <div className="form-row two">
        <label>
          Key
          <input
            value={value.key}
            onChange={(event) => onChange({ ...value, key: event.target.value })}
            placeholder="baseline"
          />
        </label>
        <label>
          Display name
          <input
            value={value.name}
            onChange={(event) => onChange({ ...value, name: event.target.value })}
            placeholder="Baseline"
          />
        </label>
      </div>
      <div className="form-row two">
        <label>
          Hardware override
          <input
            value={value.flavor ?? ""}
            onChange={(event) =>
              onChange({ ...value, flavor: event.target.value || null })
            }
            placeholder="Use suite default"
          />
        </label>
        <label>
          Timeout override (seconds)
          <input
            type="number"
            min="60"
            value={value.timeout_seconds ?? ""}
            onChange={(event) =>
              onChange({
                ...value,
                timeout_seconds: event.target.value ? Number(event.target.value) : null,
              })
            }
            placeholder="Use suite default"
          />
        </label>
      </div>
      <label>
        Command override
        <input
          value={value.command?.join(" ") ?? ""}
          onChange={(event) =>
            onChange({
              ...value,
              command: event.target.value.trim()
                ? event.target.value.trim().split(/\s+/)
                : null,
            })
          }
          placeholder="Use suite command"
        />
      </label>
      <div className="field-block">
        <span className="field-label">Parameters</span>
        <RecordRows
          value={value.parameters}
          onChange={(parameters) => onChange({ ...value, parameters })}
          keyPlaceholder="parameter"
          valuePlaceholder="value"
          transform={parseParameter}
        />
        <small>Values true/false become booleans; numeric values become numbers.</small>
      </div>
      <div className="field-block">
        <span className="field-label">Environment overrides</span>
        <RecordRows
          value={value.env}
          onChange={(env) => onChange({ ...value, env: env as Record<string, string> })}
          keyPlaceholder="NAME"
          valuePlaceholder="value"
        />
      </div>
    </article>
  );
}

function SuiteEditorDialog({
  issueId,
  artifact,
  repositories,
  hfConnectionId,
  onClose,
  onSaved,
}: {
  issueId: string;
  artifact?: Artifact;
  repositories: Array<{ resource: { id: string; name: string } }>;
  hfConnectionId?: string;
  onClose: () => void;
  onSaved: (artifactId: string) => void;
}) {
  const initial = (() => {
    if (!artifact) return null;
    try {
      const parsed = JSON.parse(artifact.content) as ExperimentSuiteSpec;
      return {
        ...parsed,
        experiment: normalizeExperimentSpec(parsed.experiment),
      };
    } catch {
      return null;
    }
  })();
  const [name, setName] = useState(
    artifact?.name ?? "Experiment suite: Parameter sweep",
  );
  const [suite, setSuite] = useState<ExperimentSuiteSpec>(
    initial ?? defaultSuite("Parameter sweep"),
  );
  const [mode, setMode] = useState<"guided" | "json">(
    artifact && !initial ? "json" : "guided",
  );
  const [caseIds, setCaseIds] = useState<string[]>(() =>
    (initial?.cases ?? defaultSuite("Parameter sweep").cases).map(
      (_, index) => `case-${Date.now()}-${index}`,
    ),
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
      let payload: ExperimentSuiteSpec;
      if (mode === "json") {
        try {
          payload = JSON.parse(content) as ExperimentSuiteSpec;
        } catch (error) {
          setParseError(error instanceof Error ? error.message : "Invalid JSON");
          throw error;
        }
      } else {
        payload = { ...suite, name };
      }
      setParseError("");
      if (artifact) {
        return updateArtifact(artifact.id, {
          name,
          content: JSON.stringify(payload),
        });
      }
      return createExperimentSuite(issueId, name, payload);
    },
    onSuccess: (saved) => onSaved(saved.id),
  });

  function switchMode(next: "guided" | "json") {
    if (next === mode) return;
    if (next === "json") {
      setContent(JSON.stringify({ ...suite, name }, null, 2));
      setParseError("");
    } else {
      try {
        const parsed = JSON.parse(content) as ExperimentSuiteSpec;
        setSuite({
          ...parsed,
          experiment: normalizeExperimentSpec(parsed.experiment),
        });
        setCaseIds(
          parsed.cases.map((_, index) => `json-${Date.now()}-${index}`),
        );
        setParseError("");
      } catch (error) {
        setParseError(error instanceof Error ? error.message : "Invalid JSON");
        return;
      }
    }
    setMode(next);
  }

  function updateCase(index: number, next: ExperimentSuiteCase) {
    setSuite({
      ...suite,
      cases: suite.cases.map((item, i) => (i === index ? next : item)),
    });
  }

  return (
    <Modal title={artifact ? `Edit ${artifact.name}` : "New experiment suite"} onClose={onClose} wide>
      <div className="form suite-editor">
        <div className="editor-mode-bar">
          <p className="auth-subtitle">
            Approval pins the script, volumes, cases, and aggregate budget. Saving an
            approved suite resets it to draft.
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
        {mode === "json" ? (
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
        ) : (
          <>
            <section className="form-section">
              <h3>Suite</h3>
              <div className="form-row two">
                <label>
                  Name
                  <input value={name} onChange={(event) => setName(event.target.value)} />
                </label>
                <label>
                  Comparison metric
                  <input
                    value={suite.comparison.metric_key}
                    onChange={(event) =>
                      setSuite({
                        ...suite,
                        comparison: { ...suite.comparison, metric_key: event.target.value },
                      })
                    }
                    placeholder="accuracy"
                  />
                </label>
              </div>
              <label>
                Description
                <textarea
                  rows={2}
                  value={suite.description}
                  onChange={(event) => setSuite({ ...suite, description: event.target.value })}
                />
              </label>
              <div className="form-row two">
                <label>
                  Direction
                  <select
                    value={suite.comparison.direction}
                    onChange={(event) =>
                      setSuite({
                        ...suite,
                        comparison: {
                          ...suite.comparison,
                          direction: event.target.value as "maximize" | "minimize",
                        },
                      })
                    }
                  >
                    <option value="maximize">Maximize</option>
                    <option value="minimize">Minimize</option>
                  </select>
                </label>
                <label>
                  Max jobs
                  <input
                    type="number"
                    min="1"
                    max="50"
                    value={suite.budget.max_jobs}
                    onChange={(event) =>
                      setSuite({
                        ...suite,
                        budget: { ...suite.budget, max_jobs: Number(event.target.value) },
                      })
                    }
                  />
                </label>
              </div>
              <label>
                Aggregate budget USD (0 = unlimited)
                <input
                  type="number"
                  min="0"
                  step="0.01"
                  value={suite.budget.max_total_cost_usd}
                  onChange={(event) =>
                    setSuite({
                      ...suite,
                      budget: {
                        ...suite.budget,
                        max_total_cost_usd: Number(event.target.value),
                      },
                    })
                  }
                />
              </label>
            </section>

            <section className="form-section">
              <h3>Shared experiment</h3>
              <ExperimentSpecForm
                value={suite.experiment}
                onChange={(experiment: ExperimentSpec) => setSuite({ ...suite, experiment })}
                repositories={repositories}
                hfConnectionId={hfConnectionId}
              />
            </section>

            <section className="form-section">
              <div className="form-section-heading">
                <div>
                  <h3>Cases</h3>
                  <p>Each case runs as a separately auditable job.</p>
                </div>
                <button
                  type="button"
                  className="button secondary"
                  onClick={() => {
                    setSuite({
                      ...suite,
                      cases: [
                        ...suite.cases,
                        {
                          key: `case_${suite.cases.length + 1}`,
                          name: "",
                          parameters: {},
                          env: {},
                          command: null,
                          flavor: null,
                          timeout_seconds: null,
                        },
                      ],
                    });
                    setCaseIds([...caseIds, `case-${Date.now()}`]);
                  }}
                >
                  <Plus size={14} /> Add case
                </button>
              </div>
              <div className="case-list">
                {suite.cases.map((item, index) => (
                  <CaseEditor
                    key={caseIds[index] ?? index}
                    value={item}
                    index={index}
                    onChange={(next) => updateCase(index, next)}
                    onRemove={() => {
                      setSuite({
                        ...suite,
                        cases: suite.cases.filter((_, i) => i !== index),
                      });
                      setCaseIds(caseIds.filter((_, i) => i !== index));
                    }}
                  />
                ))}
              </div>
            </section>
          </>
        )}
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
