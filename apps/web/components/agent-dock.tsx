"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  Bot,
  CalendarDays,
  Check,
  ChevronDown,
  Flag,
  Link2,
  Loader2,
  PackageCheck,
  ShieldCheck,
  Sparkles,
  SquareCheckBig,
  X,
} from "lucide-react";
import { useEffect, useMemo, useState } from "react";
import {
  cancelAgentRun,
  createAgentRun,
  decideProposal,
  getAgentRun,
  getAgents,
  getProposal,
  getRunEvents,
} from "@/lib/api";

const terminal = new Set(["succeeded", "failed", "cancelled", "timed_out"]);

type PlanOperation = Record<string, unknown>;

function text(value: unknown): string {
  return typeof value === "string" ? value : "";
}

function operationIcon(type: string) {
  if (type === "create_milestone") return <Flag size={14} />;
  if (type === "create_deliverable") return <PackageCheck size={14} />;
  return <SquareCheckBig size={14} />;
}

function operationLabel(type: string) {
  if (type === "create_milestone") return "Milestone";
  if (type === "create_deliverable") return "Deliverable";
  if (type === "create_issue") return "Issue";
  return type.replaceAll("_", " ");
}

function PlanOperationDetails({
  operation,
  referenceTitles,
  defaultOpen,
}: {
  operation: PlanOperation;
  referenceTitles: Map<string, string>;
  defaultOpen: boolean;
}) {
  const type = text(operation.type);
  const title = text(operation.title) || "Untitled";
  const description = text(operation.description);
  const ref = text(operation.ref);
  const milestoneRef = text(operation.milestone_ref);
  const deliverableRef = text(operation.deliverable_ref);
  const acceptanceCriteria = text(operation.acceptance_criteria);
  const dueDate = text(operation.due_date);
  const priority = text(operation.priority);
  const estimate =
    typeof operation.estimate === "number" ? operation.estimate : null;
  const linkedMilestone = milestoneRef
    ? referenceTitles.get(milestoneRef) ?? milestoneRef
    : "";
  const linkedDeliverable = deliverableRef
    ? referenceTitles.get(deliverableRef) ?? deliverableRef
    : "";

  return (
    <details className="operation-detail" open={defaultOpen}>
      <summary>
        <span className={`operation-kind ${type}`}>{operationIcon(type)}</span>
        <span className="operation-summary-text">
          <strong>{title}</strong>
          <small>{operationLabel(type)}</small>
        </span>
        {priority && priority !== "none" ? (
          <span className={`priority ${priority}`}>{priority}</span>
        ) : null}
        {estimate !== null ? <span className="operation-estimate">{estimate} pt</span> : null}
        <ChevronDown className="operation-chevron" size={14} />
      </summary>
      <div className="operation-body">
        {description ? <p>{description}</p> : <p className="muted-copy">No description provided.</p>}
        {acceptanceCriteria ? (
          <div className="operation-acceptance">
            <strong>Acceptance criteria</strong>
            <p>{acceptanceCriteria}</p>
          </div>
        ) : null}
        <dl className="operation-meta">
          {linkedMilestone ? (
            <div>
              <dt><Link2 size={12} /> Milestone</dt>
              <dd>{linkedMilestone}</dd>
            </div>
          ) : null}
          {linkedDeliverable ? (
            <div>
              <dt><Link2 size={12} /> Deliverable</dt>
              <dd>{linkedDeliverable}</dd>
            </div>
          ) : null}
          {dueDate ? (
            <div>
              <dt><CalendarDays size={12} /> Target date</dt>
              <dd>{dueDate}</dd>
            </div>
          ) : null}
          {ref ? (
            <div>
              <dt>Reference</dt>
              <dd><code>{ref}</code></dd>
            </div>
          ) : null}
        </dl>
      </div>
    </details>
  );
}

function PlanOperations({ operations }: { operations: PlanOperation[] }) {
  const referenceTitles = new Map<string, string>();
  for (const operation of operations) {
    const ref = text(operation.ref);
    const title = text(operation.title);
    if (ref && title) referenceTitles.set(ref, title);
  }
  const groups = [
    { type: "create_milestone", label: "Milestones" },
    { type: "create_deliverable", label: "Deliverables" },
    { type: "create_issue", label: "Issues" },
  ];
  return (
    <div className="operation-groups">
      {groups.map((group) => {
        const items = operations
          .map((operation, index) => ({ operation, index }))
          .filter(({ operation }) => operation.type === group.type);
        if (!items.length) return null;
        return (
          <section className="operation-group" key={group.type}>
            <header>
              <span>{operationIcon(group.type)} {group.label}</span>
              <span className="tab-count">{items.length}</span>
            </header>
            <div className="operation-list">
              {items.map(({ operation, index }) => (
                <PlanOperationDetails
                  key={`${group.type}-${index}`}
                  operation={operation}
                  referenceTitles={referenceTitles}
                  defaultOpen={operations.length <= 6}
                />
              ))}
            </div>
          </section>
        );
      })}
    </div>
  );
}

export function AgentDock({
  projectId,
  initialProposalId = null,
  onClose,
  onApplied,
}: {
  projectId: string;
  initialProposalId?: string | null;
  onClose: () => void;
  onApplied: () => void;
}) {
  const queryClient = useQueryClient();
  const [prompt, setPrompt] = useState(
    "Create a thin, end-to-end delivery plan with milestones, deliverables, and small verifiable issues.",
  );
  const [runId, setRunId] = useState<string | null>(null);
  const [proposalId, setProposalId] = useState<string | null>(initialProposalId);
  const agents = useQuery({ queryKey: ["agents"], queryFn: getAgents });
  const planner = agents.data?.find((agent) => agent.slug === "project-planner");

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
      if (run.data?.status === "cancelled") return false;
      return 1000;
    },
  });

  useEffect(() => {
    if (initialProposalId) setProposalId(initialProposalId);
  }, [initialProposalId]);

  useEffect(() => {
    const proposalEvent = events.data?.find((event) => event.type === "proposal.created");
    const id = proposalEvent?.payload.proposal_id;
    if (typeof id === "string" && id !== proposalId) setProposalId(id);
  }, [events.data, proposalId]);

  const proposal = useQuery({
    queryKey: ["proposal", proposalId],
    queryFn: () => getProposal(proposalId!),
    enabled: Boolean(proposalId),
  });

  useEffect(() => {
    if (proposal.data && !runId) setRunId(proposal.data.run_id);
  }, [proposal.data, runId]);

  const startRun = useMutation({
    mutationFn: () =>
      createAgentRun({
        agent_slug: "project-planner",
        prompt,
        project_id: projectId,
        mode: "plan",
      }),
    onSuccess: (created) => {
      setProposalId(null);
      setRunId(created.id);
      queryClient.invalidateQueries({ queryKey: ["agent-runs"] });
    },
  });

  const cancelRun = useMutation({
    mutationFn: () => cancelAgentRun(runId!),
    onSuccess: () => queryClient.invalidateQueries({ queryKey: ["agent-run", runId] }),
  });

  const decide = useMutation({
    mutationFn: (decision: "approve" | "reject") =>
      decideProposal(proposalId!, decision),
    onSuccess: async (result) => {
      await queryClient.invalidateQueries({ queryKey: ["proposal", proposalId] });
      await queryClient.invalidateQueries({ queryKey: ["proposals", projectId] });
      if (result.status === "applied") {
        await queryClient.invalidateQueries({ queryKey: ["board", projectId] });
        await queryClient.invalidateQueries({ queryKey: ["milestones", projectId] });
        await queryClient.invalidateQueries({ queryKey: ["deliverables", projectId] });
        onApplied();
      }
    },
  });

  const assistantText = useMemo(
    () =>
      events.data
        ?.filter((event) => event.type === "assistant.delta")
        .map((event) => String(event.payload.delta ?? ""))
        .join("") ?? "",
    [events.data],
  );

  const running = run.data ? !terminal.has(run.data.status) : false;

  return (
    <aside className="agent-dock">
      <header className="agent-dock-header">
        <div className="agent-title">
          <span className="agent-avatar"><Sparkles size={18} /></span>
          <div>
            <strong>Plan with agent</strong>
            <small>Project Planner · supervised</small>
          </div>
        </div>
        <button className="icon-button" onClick={onClose} aria-label="Close agent panel">
          <X size={18} />
        </button>
      </header>

      <div className="agent-dock-body">
        <div className="permission-note">
          <ShieldCheck size={16} />
          <span>Can read project context and propose changes. Cannot apply them.</span>
        </div>

        {planner ? (
          <div className="tool-list">
            {planner.allowed_tools.map((tool) => <code key={tool}>{tool}</code>)}
          </div>
        ) : null}

        <label className="agent-prompt-label">
          Objective
          <textarea
            value={prompt}
            onChange={(event) => setPrompt(event.target.value)}
            rows={5}
            disabled={running}
          />
        </label>
        {!runId || terminal.has(run.data?.status ?? "") ? (
          <button
            className="button primary full-width"
            onClick={() => startRun.mutate()}
            disabled={startRun.isPending || !prompt.trim() || running}
          >
            {startRun.isPending ? <Loader2 className="spin" size={16} /> : <Sparkles size={16} />}
            {runId ? "Run planner again" : "Generate plan"}
          </button>
        ) : (
          <button
            className="button secondary full-width"
            onClick={() => cancelRun.mutate()}
            disabled={cancelRun.isPending}
          >
            Cancel run
          </button>
        )}
        {startRun.error ? <p className="error-text">{startRun.error.message}</p> : null}

        {run.data ? (
          <section className="run-progress">
            <div className="run-progress-heading">
              <span className={`run-status-dot ${run.data.status}`} />
              <strong>{run.data.status.replaceAll("_", " ")}</strong>
              <small>{run.data.mode} run</small>
            </div>
            {run.data.error ? <p className="error-text">{run.data.error}</p> : null}
          </section>
        ) : null}

        {proposal.data ? (
          <section className="proposal-card">
            <div className="proposal-heading">
              <span><Check size={15} /></span>
              <div>
                <small>Proposal ready</small>
                <strong>Review project changes</strong>
              </div>
            </div>
            <p>{proposal.data.summary}</p>
            <div className="proposal-stats">
              <span>
                {proposal.data.operations.filter((operation) => operation.type === "create_milestone").length} milestones
              </span>
              <span>
                {proposal.data.operations.filter((operation) => operation.type === "create_deliverable").length} deliverables
              </span>
              <span>
                {proposal.data.operations.filter((operation) => operation.type === "create_issue").length} issues
              </span>
            </div>
            <p className="proposal-hint">
              Select a component to review its description, relationships, and acceptance criteria.
              Nothing is created until you approve.
            </p>
            <PlanOperations operations={proposal.data.operations} />
            {proposal.data.status === "pending" ? (
              <div className="proposal-actions">
                <button
                  className="button secondary"
                  onClick={() => decide.mutate("reject")}
                  disabled={decide.isPending}
                >
                  Reject
                </button>
                <button
                  className="button primary"
                  onClick={() => decide.mutate("approve")}
                  disabled={decide.isPending}
                >
                  {decide.isPending ? "Applying…" : "Approve & apply"}
                </button>
              </div>
            ) : (
              <div className={`proposal-result ${proposal.data.status}`}>
                {proposal.data.status === "applied"
                  ? "Changes applied to the project."
                  : `Proposal ${proposal.data.status}.`}
              </div>
            )}
            {decide.error ? <p className="error-text">{decide.error.message}</p> : null}
          </section>
        ) : null}

        {assistantText ? (
          <details className="agent-output raw-planner-output">
            <summary>Raw planner output (JSON)</summary>
            <pre>{assistantText}</pre>
          </details>
        ) : null}

        {events.data?.some((event) => event.type === "run.failed") ? (
          <p className="error-text">The run failed. Inspect the error above and try again.</p>
        ) : null}
      </div>
    </aside>
  );
}
