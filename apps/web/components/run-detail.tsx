"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  ArrowLeft,
  CheckCircle2,
  ExternalLink,
  FileText,
  GitPullRequest,
  RotateCcw,
  Square,
  XCircle,
} from "lucide-react";
import Link from "next/link";
import { useEffect, useMemo, useState } from "react";
import {
  cancelAgentRun,
  decideArtifact,
  getAgentRun,
  getAgents,
  getIssue,
  getProjects,
  getPullRequest,
  getRunArtifacts,
  getRunEvents,
  getRunToolInvocations,
  getRunUsage,
  retryAgentRun,
  type RunEvent,
} from "@/lib/api";
import { Markdown } from "./markdown";
import { RunTrace } from "./run-trace";
import { Sidebar } from "./sidebar";

const terminal = new Set(["succeeded", "failed", "cancelled", "timed_out"]);

export function RunDetail({ runId }: { runId: string }) {
  const queryClient = useQueryClient();
  const [liveEvents, setLiveEvents] = useState<RunEvent[]>([]);
  const run = useQuery({
    queryKey: ["agent-run", runId],
    queryFn: () => getAgentRun(runId),
    refetchInterval: (query) =>
      query.state.data && terminal.has(query.state.data.status) ? false : 2000,
  });
  const initialEvents = useQuery({
    queryKey: ["run-events", runId],
    queryFn: () => getRunEvents(runId),
  });
  const tools = useQuery({
    queryKey: ["run-tools", runId],
    queryFn: () => getRunToolInvocations(runId),
    refetchInterval: 4000,
  });
  const usage = useQuery({
    queryKey: ["run-usage", runId],
    queryFn: () => getRunUsage(runId),
    refetchInterval: 4000,
  });
  const artifacts = useQuery({
    queryKey: ["run-artifacts", runId],
    queryFn: () => getRunArtifacts(runId),
    refetchInterval: 4000,
  });
  const pullRequest = useQuery({
    queryKey: ["pull-request", run.data?.pull_request_id],
    queryFn: () => getPullRequest(run.data!.pull_request_id!),
    enabled: Boolean(run.data?.pull_request_id),
  });
  const projects = useQuery({ queryKey: ["projects"], queryFn: getProjects });
  const agents = useQuery({ queryKey: ["agents"], queryFn: getAgents });
  const issue = useQuery({
    queryKey: ["issue", run.data?.issue_id],
    queryFn: () => getIssue(run.data!.issue_id!),
    enabled: Boolean(run.data?.issue_id),
  });

  useEffect(() => {
    setLiveEvents([]);
    const source = new EventSource(`/api/v1/agent-runs/${runId}/events/stream`);
    source.onmessage = (message) => {
      try {
        const event = JSON.parse(message.data) as RunEvent;
        setLiveEvents((current) =>
          current.some((item) => item.id === event.id) ? current : [...current, event],
        );
      } catch {
        // Ignore malformed transport messages; persisted events remain available.
      }
    };
    source.addEventListener("end", () => {
      source.close();
      queryClient.invalidateQueries({ queryKey: ["agent-run", runId] });
      queryClient.invalidateQueries({ queryKey: ["run-artifacts", runId] });
      queryClient.invalidateQueries({ queryKey: ["run-tools", runId] });
      queryClient.invalidateQueries({ queryKey: ["run-trace", runId] });
    });
    return () => source.close();
  }, [runId, queryClient]);

  const events = useMemo(() => {
    const byId = new Map<string, RunEvent>();
    for (const event of [...(initialEvents.data ?? []), ...liveEvents]) byId.set(event.id, event);
    return [...byId.values()].sort((a, b) => a.sequence - b.sequence);
  }, [initialEvents.data, liveEvents]);

  const cancel = useMutation({
    mutationFn: () => cancelAgentRun(runId),
    onSuccess: () => queryClient.invalidateQueries({ queryKey: ["agent-run", runId] }),
  });
  const retry = useMutation({
    mutationFn: () => retryAgentRun(runId),
    onSuccess: (created) => {
      window.location.href = `/runs/${created.id}`;
    },
  });
  const decide = useMutation({
    mutationFn: ({ artifactId, decision }: { artifactId: string; decision: "approve" | "reject" }) =>
      decideArtifact(artifactId, decision),
    onSuccess: async () => {
      await Promise.all([
        queryClient.invalidateQueries({ queryKey: ["agent-run", runId] }),
        queryClient.invalidateQueries({ queryKey: ["run-artifacts", runId] }),
        queryClient.invalidateQueries({ queryKey: ["inbox"] }),
      ]);
    },
  });

  if (run.isLoading) return <div className="full-page-loading">Loading run…</div>;
  if (run.error || !run.data) {
    return <div className="full-page-loading error-text">{run.error?.message ?? "Run not found"}</div>;
  }
  const current = run.data;
  const project = projects.data?.find((item) => item.id === current.project_id);
  const agent = agents.data?.find((item) => item.slug === current.agent_slug);
  const pendingApproval = artifacts.data?.find(
    (artifact) =>
      artifact.kind === "continuation_plan" && artifact.approval_status === "draft",
  );

  return (
    <div className="app-shell">
      <Sidebar />
      <main className="main-content">
        <header className="topbar project-topbar">
          <div className="project-heading">
            <Link className="back-link" href="/runs"><ArrowLeft size={16} /></Link>
            <div>
              <div className="breadcrumbs">
                Run Center / {agent?.name ?? current.agent_slug}
              </div>
              <h1>{current.mode} run</h1>
            </div>
          </div>
          <div className="topbar-actions">
            {!terminal.has(current.status) ? (
              <button className="button secondary" onClick={() => cancel.mutate()}>
                <Square size={13} /> Cancel
              </button>
            ) : (
              <button className="button secondary" onClick={() => retry.mutate()}>
                <RotateCcw size={13} /> Retry
              </button>
            )}
          </div>
        </header>

        <div className="run-detail-grid">
          <section className="run-detail-main">
            <div className="run-summary-card">
              <div className="run-summary-status">
                <span className={`run-status-dot ${current.status}`} />
                <strong>{current.status.replaceAll("_", " ")}</strong>
                <span>{current.mode}</span>
                <small>{new Date(current.created_at).toLocaleString()}</small>
              </div>
              <p>{current.prompt}</p>
              {project || issue.data ? (
                <div className="run-context-links">
                  {project ? (
                    <Link href={`/projects/${project.id}`}>
                      {project.key} · {project.name}
                    </Link>
                  ) : null}
                  {issue.data ? (
                    <Link href={`/projects/${issue.data.project_id}/issues/${issue.data.id}`}>
                      {project?.key ?? "Issue"}-{issue.data.number} · {issue.data.title}
                    </Link>
                  ) : null}
                </div>
              ) : null}
              {current.error ? <div className="auth-error">{current.error}</div> : null}
              {pullRequest.data ? (
                <a
                  className="run-pr-link"
                  href={pullRequest.data.url}
                  target="_blank"
                  rel="noreferrer"
                >
                  <GitPullRequest size={15} />
                  PR #{pullRequest.data.number} · {pullRequest.data.checks_status} · {pullRequest.data.review_status}
                  <ExternalLink size={12} />
                </a>
              ) : null}
              <div className="run-timestamps">
                <span>Started: {current.started_at ? new Date(current.started_at).toLocaleString() : "—"}</span>
                <span>Completed: {current.completed_at ? new Date(current.completed_at).toLocaleString() : "—"}</span>
                {current.retry_of_run_id ? (
                  <Link href={`/runs/${current.retry_of_run_id}`}>
                    Retry of {current.retry_of_run_id.slice(0, 8)}
                  </Link>
                ) : null}
                {current.parent_run_id ? (
                  <Link href={`/runs/${current.parent_run_id}`}>
                    Parent run {current.parent_run_id.slice(0, 8)}
                  </Link>
                ) : null}
              </div>
              <div className="usage-summary" data-testid="usage-summary">
                <span>
                  Tokens: <strong>{Number(current.usage.total_tokens ?? 0).toLocaleString()}</strong>
                  {current.budget.max_total_tokens
                    ? ` / ${Number(current.budget.max_total_tokens).toLocaleString()}`
                    : ""}
                </span>
                <span>
                  LLM calls: <strong>{Number(current.usage.llm_calls ?? usage.data?.length ?? 0)}</strong>
                </span>
                <span>
                  Estimated cost: <strong>${Number(current.usage.estimated_cost_usd ?? 0).toFixed(6)}</strong>
                  {current.budget.max_cost_usd
                    ? ` / $${Number(current.budget.max_cost_usd).toFixed(2)}`
                    : ""}
                </span>
              </div>
            </div>

            {pendingApproval ? (
              <section className="continuation-approval">
                <p className="eyebrow">Approval required</p>
                <h2>{pendingApproval.name}</h2>
                <Markdown content={pendingApproval.content} />
                <div className="approval-actions">
                  <button
                    className="button secondary"
                    onClick={() => decide.mutate({ artifactId: pendingApproval.id, decision: "reject" })}
                    disabled={decide.isPending}
                  >
                    <XCircle size={14} /> Reject
                  </button>
                  <button
                    className="button primary"
                    onClick={() => decide.mutate({ artifactId: pendingApproval.id, decision: "approve" })}
                    disabled={decide.isPending}
                  >
                    <CheckCircle2 size={14} /> Approve & start
                  </button>
                </div>
                {decide.error ? <p className="error-text">{decide.error.message}</p> : null}
              </section>
            ) : null}

            {current.response ? (
              <section className="run-output-card">
                <p className="eyebrow">Final response</p>
                <Markdown content={current.response} />
              </section>
            ) : null}

            <RunTrace
              run={current}
              events={events}
              tools={tools.data ?? []}
              isTerminal={terminal.has(current.status)}
            />

            <section className="run-output-card">
              <div className="section-heading">
                <div><p className="eyebrow">Evidence</p><h2>Artifacts</h2></div>
              </div>
              {!artifacts.data?.length ? <p className="muted-copy">No artifacts saved for this run.</p> : null}
              <div className="artifact-list">
                {artifacts.data?.map((artifact) => (
                  <details key={artifact.id}>
                    <summary>
                      <FileText size={14} />
                      <span>{artifact.name}</span>
                      <small>{artifact.kind} · {artifact.approval_status}</small>
                    </summary>
                    {artifact.content ? (
                      artifact.kind === "patch"
                        ? <pre className="patch-content">{artifact.content}</pre>
                        : <Markdown content={artifact.content} />
                    ) : artifact.uri ? (
                      <a href={artifact.uri} target="_blank" rel="noreferrer">{artifact.uri}</a>
                    ) : null}
                  </details>
                ))}
              </div>
            </section>
          </section>

          <aside className="run-detail-side">
            <section>
              <h2>Tool audit</h2>
              {tools.error ? (
                <p className="error-text">Unable to load tool audit: {tools.error.message}</p>
              ) : !tools.data?.length ? (
                <p className="muted-copy">No tool calls recorded.</p>
              ) : null}
              <div className="tool-audit-list">
                {tools.data?.map((tool) => (
                  <details key={tool.id}>
                    <summary>
                      <span className={`run-status-dot ${tool.status === "succeeded" ? "succeeded" : tool.status === "running" ? "running" : "failed"}`} />
                      <strong>{tool.tool_name}</strong>
                      <small>{tool.status}</small>
                    </summary>
                    <pre>{JSON.stringify({ arguments: tool.arguments, result: tool.result, error: tool.error }, null, 2)}</pre>
                  </details>
                ))}
              </div>
            </section>
            <section>
              <h2>Live events</h2>
              <div className="run-event-timeline">
                {events.map((event) => (
                  <div key={event.id}>
                    <span>{event.sequence}</span>
                    <strong>{event.type}</strong>
                    <small>{new Date(event.created_at).toLocaleTimeString()}</small>
                  </div>
                ))}
              </div>
            </section>
          </aside>
        </div>
      </main>
    </div>
  );
}
