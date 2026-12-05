"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Bot, Check, ChevronRight, Loader2, ShieldCheck, Sparkles, X } from "lucide-react";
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

        {assistantText ? (
          <details className="agent-output">
            <summary>Planner output</summary>
            <pre>{assistantText}</pre>
          </details>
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
            <div className="operation-list">
              {proposal.data.operations.map((operation, index) => (
                <div className="operation" key={`${operation.type}-${index}`}>
                  <ChevronRight size={14} />
                  <div>
                    <small>{String(operation.type).replaceAll("_", " ")}</small>
                    <strong>{String(operation.title ?? "Untitled")}</strong>
                  </div>
                </div>
              ))}
            </div>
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

        {events.data?.some((event) => event.type === "run.failed") ? (
          <p className="error-text">The run failed. Inspect the error above and try again.</p>
        ) : null}
      </div>
    </aside>
  );
}
