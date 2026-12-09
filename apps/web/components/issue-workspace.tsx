"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  ArrowLeft,
  Bot,
  CheckCircle2,
  FileText,
  FlaskConical,
  GitPullRequest,
  Loader2,
  MessageSquare,
  Pencil,
  Play,
  Save,
  ShieldCheck,
  Sparkles,
  X,
  XCircle,
} from "lucide-react";
import Link from "next/link";
import { useEffect, useMemo, useState } from "react";
import {
  createAgentRun,
  decideArtifact,
  getAgentRun,
  getBoard,
  getDeliverables,
  getIssue,
  getIssueArtifacts,
  getMilestones,
  getRunEvents,
  revisePlan,
  updateArtifact,
} from "@/lib/api";
import { ExperimentPanel } from "./experiment-panel";
import { IssueDialog } from "./issue-dialog";
import { Markdown } from "./markdown";
import { PullRequestPanel } from "./pull-request-panel";
import { Sidebar } from "./sidebar";

const terminal = new Set(["succeeded", "failed", "cancelled", "timed_out"]);

export function IssueWorkspace({
  projectId,
  issueId,
}: {
  projectId: string;
  issueId: string;
}) {
  const queryClient = useQueryClient();
  const [runId, setRunId] = useState<string | null>(null);
  const [selectedPlanId, setSelectedPlanId] = useState<string | null>(null);
  const [editing, setEditing] = useState(false);
  const [feedbackOpen, setFeedbackOpen] = useState(false);
  const [feedback, setFeedback] = useState("");
  const [editingIssue, setEditingIssue] = useState(false);
  const [tab, setTab] = useState<"delivery" | "experiments">("delivery");
  const [draftName, setDraftName] = useState("");
  const [draftContent, setDraftContent] = useState("");
  const [prompt, setPrompt] = useState(
    "Inspect the linked repository and produce a read-only implementation plan for this issue.",
  );
  const issue = useQuery({ queryKey: ["issue", issueId], queryFn: () => getIssue(issueId) });
  const board = useQuery({ queryKey: ["board", projectId], queryFn: () => getBoard(projectId) });
  const milestones = useQuery({
    queryKey: ["milestones", projectId],
    queryFn: () => getMilestones(projectId),
  });
  const deliverables = useQuery({
    queryKey: ["deliverables", projectId],
    queryFn: () => getDeliverables(projectId),
  });
  const artifacts = useQuery({
    queryKey: ["artifacts", issueId],
    queryFn: () => getIssueArtifacts(issueId),
    refetchInterval: (query) =>
      runId && !query.state.data?.some((artifact) => artifact.run_id === runId)
        ? 2000
        : false,
  });
  const run = useQuery({
    queryKey: ["agent-run", runId],
    queryFn: () => getAgentRun(runId!),
    enabled: Boolean(runId),
    refetchInterval: (query) =>
      query.state.data && terminal.has(query.state.data.status) ? false : 1000,
  });
  const events = useQuery({
    queryKey: ["run-events", runId],
    queryFn: () => getRunEvents(runId!),
    enabled: Boolean(runId),
    refetchInterval: (query) => {
      const current = query.state.data;
      if (current?.some((event) => event.type === "run.completed" || event.type === "run.failed")) {
        return false;
      }
      return 1000;
    },
  });

  const startPlan = useMutation({
    mutationFn: () =>
      createAgentRun({
        agent_slug: "software-engineer",
        prompt,
        project_id: projectId,
        issue_id: issueId,
        mode: "plan",
      }),
    onSuccess: (created) => {
      setRunId(created.id);
      queryClient.invalidateQueries({ queryKey: ["agent-runs"] });
    },
  });

  const savePlan = useMutation({
    mutationFn: () =>
      updateArtifact(selectedPlanId!, {
        name: draftName,
        content: draftContent,
      }),
    onSuccess: async (updated) => {
      await queryClient.invalidateQueries({ queryKey: ["artifacts", issueId] });
      setSelectedPlanId(updated.id);
      setEditing(false);
    },
  });

  const decidePlan = useMutation({
    mutationFn: (decision: "approve" | "reject") =>
      decideArtifact(selectedPlanId!, decision),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ["artifacts", issueId] });
    },
  });

  const requestRevision = useMutation({
    mutationFn: () => revisePlan(selectedPlanId!, feedback),
    onSuccess: (created) => {
      setRunId(created.id);
      setFeedbackOpen(false);
      setFeedback("");
      queryClient.invalidateQueries({ queryKey: ["agent-runs"] });
    },
  });

  const executePlan = useMutation({
    mutationFn: () =>
      createAgentRun({
        agent_slug: "software-engineer",
        prompt:
          "Execute the approved implementation plan. Make the code changes and run " +
          "the relevant tests. Do not run git commit, git push, or open a pull " +
          "request; the control center handles those steps after your run.",
        project_id: projectId,
        issue_id: issueId,
        plan_artifact_id: selectedPlanId!,
        mode: "execute",
      }),
    onSuccess: (created) => {
      setRunId(created.id);
      queryClient.invalidateQueries({ queryKey: ["agent-runs"] });
    },
  });

  useEffect(() => {
    if (run.data?.status === "succeeded") {
      queryClient.invalidateQueries({ queryKey: ["artifacts", issueId] });
    }
  }, [run.data?.status, issueId, queryClient]);

  useEffect(() => {
    if (!runId || !artifacts.data) return;
    const produced = artifacts.data.find(
      (artifact) =>
        artifact.run_id === runId && artifact.kind === "implementation_plan",
    );
    if (produced) setSelectedPlanId(produced.id);
  }, [artifacts.data, runId]);

  const assistantText = useMemo(
    () =>
      events.data
        ?.filter((event) => event.type === "assistant.delta")
        .map((event) => String(event.payload.delta ?? ""))
        .join("") ?? "",
    [events.data],
  );
  const plans = artifacts.data?.filter(
    (artifact) => artifact.kind === "implementation_plan",
  ) ?? [];
  const selectedPlan =
    plans.find((artifact) => artifact.id === selectedPlanId) ?? plans[0] ?? null;
  const legacyPullRequest = artifacts.data?.find(
    (artifact) => artifact.kind === "pull_request",
  );
  const patch = artifacts.data?.find((artifact) => artifact.kind === "patch");
  const running = run.data ? !terminal.has(run.data.status) : false;

  useEffect(() => {
    if (plans.length > 0 && !plans.some((plan) => plan.id === selectedPlanId)) {
      setSelectedPlanId(plans[0].id);
    }
  }, [artifacts.data, selectedPlanId]);

  useEffect(() => {
    setEditing(false);
    setFeedbackOpen(false);
    setFeedback("");
  }, [selectedPlanId]);

  if (issue.isLoading || board.isLoading) {
    return <div className="full-page-loading">Loading issue…</div>;
  }
  if (issue.error || !issue.data || !board.data) {
    return <div className="full-page-loading error-text">{issue.error?.message ?? "Issue not found"}</div>;
  }

  const state = board.data.states.find((item) => item.id === issue.data.state_id);

  return (
    <div className="app-shell">
      <Sidebar />
      <main className="main-content">
        <header className="topbar project-topbar">
          <div className="project-heading">
            <Link className="back-link" href={`/projects/${projectId}`}>
              <ArrowLeft size={16} />
            </Link>
            <div>
              <div className="breadcrumbs">
                {board.data.project.key}-{issue.data.number} / {tab === "delivery" ? "Delivery" : "Experiments"}
              </div>
              <h1>{issue.data.title}</h1>
            </div>
          </div>
          <div className="topbar-actions">
            <span className="status-pill">{state?.name ?? "Issue"}</span>
            <button className="button secondary" onClick={() => setEditingIssue(true)}>
              <Pencil size={14} /> Edit issue
            </button>
          </div>
        </header>

        <div className={`issue-layout ${tab === "experiments" ? "single-column" : ""}`}>
          <section className="issue-main-panel">
            <div className="issue-description-card">
              <div className="issue-description-heading">
                <div>
                  <p className="eyebrow">Issue</p>
                  <h2>{issue.data.title}</h2>
                </div>
                <span className="issue-number">
                  {board.data.project.key}-{issue.data.number}
                </span>
              </div>
              <p>{issue.data.description || "No description provided."}</p>
              <div className="issue-properties">
                <span>Priority: <strong>{issue.data.priority}</strong></span>
                <span>Estimate: <strong>{issue.data.estimate ?? "—"}</strong></span>
                <span>State: <strong>{state?.name ?? "—"}</strong></span>
                <span>
                  Milestone:{" "}
                  <strong>
                    {milestones.data?.find((item) => item.id === issue.data.milestone_id)?.title ?? "—"}
                  </strong>
                </span>
                <span>
                  Deliverable:{" "}
                  <strong>
                    {deliverables.data?.find((item) => item.id === issue.data.deliverable_id)?.title ?? "—"}
                  </strong>
                </span>
              </div>
            </div>

            <div className="issue-tabs" role="tablist" aria-label="Issue views">
              <button
                role="tab"
                aria-selected={tab === "delivery"}
                className={tab === "delivery" ? "active" : ""}
                onClick={() => setTab("delivery")}
              >
                <GitPullRequest size={14} /> Delivery
              </button>
              <button
                role="tab"
                aria-selected={tab === "experiments"}
                className={tab === "experiments" ? "active" : ""}
                onClick={() => setTab("experiments")}
              >
                <FlaskConical size={14} /> Experiments
              </button>
            </div>

            {tab === "delivery" ? (
              <>
                <div className="plan-section">
                  <div className="section-heading">
                    <div>
                      <p className="eyebrow">Agent output</p>
                      <h2>Implementation plan</h2>
                    </div>
                    {selectedPlan ? <span className="status-pill">Saved artifact</span> : null}
                  </div>
              {plans.length > 1 ? (
                <div className="plan-history">
                  {plans.map((plan) => (
                    <button
                      key={plan.id}
                      className={plan.id === selectedPlan?.id ? "active" : ""}
                      onClick={() => setSelectedPlanId(plan.id)}
                    >
                      {plan.artifact_metadata?.revision_of ? "Revision · " : ""}
                      {new Date(plan.created_at).toLocaleDateString()}
                    </button>
                  ))}
                </div>
              ) : null}
              {selectedPlan ? (
                <article className="plan-document">
                  <div className="plan-document-meta">
                    <FileText size={15} />
                    {editing ? (
                      <input
                        className="plan-name-input"
                        value={draftName}
                        onChange={(event) => setDraftName(event.target.value)}
                      />
                    ) : (
                      <span>{selectedPlan.name}</span>
                    )}
                    <small>{new Date(selectedPlan.created_at).toLocaleString()}</small>
                    <span className={`approval-badge ${selectedPlan.approval_status}`}>
                      {selectedPlan.approval_status}
                    </span>
                    {!editing ? (
                      <button
                        className="text-button"
                        onClick={() => {
                          setDraftName(selectedPlan.name);
                          setDraftContent(selectedPlan.content);
                          setEditing(true);
                        }}
                      >
                        <Pencil size={13} /> Edit
                      </button>
                    ) : null}
                  </div>
                  {selectedPlan.artifact_metadata?.revision_of ? (
                    <div className="plan-revision-note">
                      <strong>Revision of an earlier plan</strong>
                      {typeof selectedPlan.artifact_metadata.feedback === "string" ? (
                        <p>{selectedPlan.artifact_metadata.feedback}</p>
                      ) : null}
                    </div>
                  ) : null}
                  {!editing && selectedPlan.approval_status === "draft" ? (
                    <div className="plan-approval-bar">
                      <div>
                        <strong>Review required</strong>
                        <span>Approve this plan before execution.</span>
                      </div>
                      <div className="approval-actions">
                        <button
                          className="button secondary"
                          onClick={() => setFeedbackOpen((open) => !open)}
                          disabled={running || requestRevision.isPending}
                        >
                          <MessageSquare size={14} /> Request changes
                        </button>
                        <button
                          className="button secondary"
                          onClick={() => decidePlan.mutate("reject")}
                          disabled={decidePlan.isPending}
                        >
                          <XCircle size={14} /> Reject
                        </button>
                        <button
                          className="button primary"
                          onClick={() => decidePlan.mutate("approve")}
                          disabled={decidePlan.isPending}
                        >
                          <CheckCircle2 size={14} /> Approve plan
                        </button>
                      </div>
                    </div>
                  ) : null}
                  {!editing && selectedPlan.approval_status === "rejected" ? (
                    <div className="plan-approval-bar rejected">
                      <div>
                        <strong>Plan rejected</strong>
                        <span>Revise the plan or approve it to continue.</span>
                      </div>
                      <div className="approval-actions">
                        <button
                          className="button secondary"
                          onClick={() => setFeedbackOpen((open) => !open)}
                          disabled={running || requestRevision.isPending}
                        >
                          <MessageSquare size={14} /> Request changes
                        </button>
                        <button
                          className="button secondary"
                          onClick={() => decidePlan.mutate("approve")}
                          disabled={decidePlan.isPending}
                        >
                          Approve instead
                        </button>
                      </div>
                    </div>
                  ) : null}
                  {feedbackOpen && !editing && selectedPlan.approval_status !== "approved" ? (
                    <div className="plan-feedback-box">
                      <label>
                        Feedback / additional context
                        <textarea
                          value={feedback}
                          onChange={(event) => setFeedback(event.target.value)}
                          rows={5}
                          placeholder="Answer the agent's questions, clarify constraints, or describe what should change."
                          disabled={requestRevision.isPending || running}
                        />
                      </label>
                      {requestRevision.error ? (
                        <p className="error-text">{requestRevision.error.message}</p>
                      ) : null}
                      <footer className="form-actions">
                        <button
                          className="button secondary"
                          onClick={() => {
                            setFeedbackOpen(false);
                            setFeedback("");
                          }}
                          disabled={requestRevision.isPending}
                        >
                          <X size={14} /> Cancel
                        </button>
                        <button
                          className="button primary"
                          onClick={() => requestRevision.mutate()}
                          disabled={
                            requestRevision.isPending || running || !feedback.trim()
                          }
                        >
                          {requestRevision.isPending ? (
                            <Loader2 className="spin" size={14} />
                          ) : (
                            <MessageSquare size={14} />
                          )}
                          {requestRevision.isPending ? "Requesting…" : "Rework plan"}
                        </button>
                      </footer>
                    </div>
                  ) : null}
                  {!editing && selectedPlan.approval_status === "approved" ? (
                    <div className="plan-approval-bar approved">
                      <div>
                        <strong>Plan approved</strong>
                        <span>Execution will create a branch, commit changes, and open a draft PR.</span>
                      </div>
                      <button
                        className="button primary"
                        onClick={() => executePlan.mutate()}
                        disabled={executePlan.isPending || running}
                      >
                        <Play size={14} />
                        {executePlan.isPending ? "Starting…" : "Execute plan"}
                      </button>
                    </div>
                  ) : null}
                  {editing ? (
                    <div className="plan-editor">
                      <textarea
                        value={draftContent}
                        onChange={(event) => setDraftContent(event.target.value)}
                        rows={22}
                      />
                      {savePlan.error ? (
                        <p className="error-text">{savePlan.error.message}</p>
                      ) : null}
                      <footer className="form-actions">
                        <button
                          className="button secondary"
                          onClick={() => setEditing(false)}
                          disabled={savePlan.isPending}
                        >
                          <X size={14} /> Cancel
                        </button>
                        <button
                          className="button primary"
                          onClick={() => savePlan.mutate()}
                          disabled={savePlan.isPending || !draftName.trim()}
                        >
                          <Save size={14} />
                          {savePlan.isPending ? "Saving…" : "Save plan"}
                        </button>
                      </footer>
                    </div>
                  ) : (
                    <Markdown content={selectedPlan.content} />
                  )}
                </article>
              ) : (
                <div className="empty-card">
                  <Bot size={26} />
                  <h3>No implementation plan yet</h3>
                  <p>
                    Ask the Software Engineer to inspect the linked repository and produce a
                    read-only plan. No branches or pull requests will be created.
                  </p>
                </div>
              )}
              {!selectedPlan && assistantText ? (
                <details className="agent-output" open>
                  <summary>Live planner output</summary>
                  <pre>{assistantText}</pre>
                </details>
              ) : null}
                  <PullRequestPanel
                    issueId={issueId}
                    legacyPullRequest={legacyPullRequest ?? null}
                    onRunSelected={setRunId}
                  />
                  {patch ? (
                    <details className="agent-output">
                      <summary>Execution diff</summary>
                      <pre>{patch.content}</pre>
                    </details>
                  ) : null}
                </div>
              </>
            ) : null}

            {tab === "experiments" ? (
              <section className="issue-experiments-panel">
                <ExperimentPanel projectId={projectId} issueId={issueId} />
              </section>
            ) : null}
          </section>

          {tab === "delivery" ? (
          <aside className="issue-agent-panel">
            <div className="agent-title">
              <span className="agent-avatar"><Sparkles size={18} /></span>
              <div>
                <strong>Software Engineer</strong>
                <small>
                  {run.data?.mode === "execute" ? "Approved execution mode" : "Read-only planning mode"}
                </small>
              </div>
            </div>
            <div className="permission-note">
              <ShieldCheck size={16} />
              <span>
                {run.data?.mode === "execute"
                  ? "Can edit files and run tests in the isolated workspace. The control center handles commit, push, and draft PR creation after approval."
                  : "Can inspect the linked repository and project context. Cannot create branches, edit files, or open pull requests."}
              </span>
            </div>
            <label className="agent-prompt-label">
              Planning objective
              <textarea
                value={prompt}
                onChange={(event) => setPrompt(event.target.value)}
                rows={5}
                disabled={running}
              />
            </label>
            <button
              className="button primary full-width"
              onClick={() => startPlan.mutate()}
              disabled={startPlan.isPending || running || !prompt.trim()}
            >
              {startPlan.isPending || running ? (
                <Loader2 className="spin" size={16} />
              ) : (
                <Sparkles size={16} />
              )}
              {running
                ? run.data?.mode === "execute"
                  ? "Executing…"
                  : "Planning…"
                : "Plan implementation"}
            </button>
            {startPlan.error ? <p className="error-text">{startPlan.error.message}</p> : null}
            {executePlan.error ? <p className="error-text">{executePlan.error.message}</p> : null}

            {run.data ? (
              <section className="run-progress">
                <div className="run-progress-heading">
                  <span className={`run-status-dot ${run.data.status}`} />
                  <strong>{run.data.status.replaceAll("_", " ")}</strong>
                  <small>{run.data.mode} run</small>
                </div>
                {run.data.error ? <p className="error-text">{run.data.error}</p> : null}
                <Link className="text-button" href={`/runs/${run.data.id}`}>
                  Open in Run Center
                </Link>
              </section>
            ) : null}

            {events.data?.length ? (
              <div className="run-event-list">
                {events.data
                  .filter((event) => !event.type.includes("thinking"))
                  .slice(-12)
                  .map((event) => (
                    <div className="run-event" key={event.id}>
                      <span>{event.type.replaceAll("_", " ")}</span>
                      <small>
                        {event.type === "runtime.tool_call"
                          ? String(event.payload.name ?? "tool")
                          : event.type === "artifact.created"
                            ? "Plan saved"
                            : ""}
                      </small>
                    </div>
                  ))}
              </div>
            ) : null}
          </aside>
          ) : null}
        </div>
      </main>
      {editingIssue ? (
        <IssueDialog
          projectId={projectId}
          states={board.data.states}
          issue={issue.data}
          milestones={milestones.data ?? []}
          deliverables={deliverables.data ?? []}
          onClose={() => setEditingIssue(false)}
        />
      ) : null}
    </div>
  );
}
