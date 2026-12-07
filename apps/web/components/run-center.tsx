"use client";

import { useInfiniteQuery, useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Bot, ChevronLeft, Loader2, RotateCcw, Square } from "lucide-react";
import Link from "next/link";
import { useState } from "react";
import {
  cancelAgentRun,
  getAgentRunPage,
  getAgents,
  getProjects,
  retryAgentRun,
  type AgentRun,
} from "@/lib/api";
import { Sidebar } from "./sidebar";

const terminal = new Set(["succeeded", "failed", "cancelled", "timed_out"]);

function RunRow({
  run,
  projectLabel,
  agentName,
  onChanged,
}: {
  run: AgentRun;
  projectLabel: string;
  agentName: string;
  onChanged: () => void;
}) {
  const cancel = useMutation({
    mutationFn: () => cancelAgentRun(run.id),
    onSuccess: onChanged,
  });
  const retry = useMutation({
    mutationFn: () => retryAgentRun(run.id),
    onSuccess: (created) => {
      onChanged();
      window.location.href = `/runs/${created.id}`;
    },
  });
  return (
    <article className="run-row">
      <span className={`run-status-dot ${run.status}`} />
      <div className="run-row-main">
        <Link href={`/runs/${run.id}`} title={run.prompt}>
          <strong>{run.prompt}</strong>
          <small>
            {agentName} · {run.mode} · {run.status.replaceAll("_", " ")} · {projectLabel} · {new Date(run.created_at).toLocaleString()}
          </small>
        </Link>
        {run.error ? <p className="error-text">{run.error}</p> : null}
      </div>
      <div className="run-row-actions">
        {!terminal.has(run.status) ? (
          <button
            className="text-button danger"
            onClick={() => cancel.mutate()}
            disabled={cancel.isPending}
          >
            <Square size={12} /> Cancel
          </button>
        ) : (
          <button
            className="text-button"
            onClick={() => retry.mutate()}
            disabled={retry.isPending}
          >
            <RotateCcw size={12} /> Retry
          </button>
        )}
        <Link className="text-button" href={`/runs/${run.id}`}>Inspect</Link>
      </div>
    </article>
  );
}

export function RunCenter() {
  const queryClient = useQueryClient();
  const [status, setStatus] = useState("");
  const [mode, setMode] = useState("");
  const [projectId, setProjectId] = useState("");
  const [agentSlug, setAgentSlug] = useState("");
  const projects = useQuery({ queryKey: ["projects"], queryFn: getProjects });
  const agents = useQuery({ queryKey: ["agents"], queryFn: getAgents });
  const runs = useInfiniteQuery({
    queryKey: ["agent-runs", "page", status, mode, projectId, agentSlug],
    queryFn: ({ pageParam }) =>
      getAgentRunPage({
        status: status || undefined,
        mode: mode || undefined,
        projectId: projectId || undefined,
        agentSlug: agentSlug || undefined,
        cursor: pageParam,
        limit: 30,
      }),
    initialPageParam: undefined as string | undefined,
    getNextPageParam: (lastPage) => lastPage.next_cursor ?? undefined,
    refetchInterval: 5000,
  });
  const refresh = () => queryClient.invalidateQueries({ queryKey: ["agent-runs"] });
  const items = runs.data?.pages.flatMap((page) => page.items) ?? [];
  const projectNames = new Map(
    (projects.data ?? []).map((project) => [project.id, `${project.key} · ${project.name}`]),
  );
  const agentNames = new Map(
    (agents.data ?? []).map((agent) => [agent.slug, agent.name]),
  );

  return (
    <div className="app-shell">
      <Sidebar />
      <main className="main-content">
        <header className="topbar">
          <div>
            <div className="breadcrumbs">Operations / Run Center</div>
            <h1>Agent runs</h1>
          </div>
          <Link className="button secondary" href="/"><ChevronLeft size={14} /> Overview</Link>
        </header>
        <div className="page-container narrow operations-page">
          <section className="filter-bar">
            <select value={status} onChange={(event) => setStatus(event.target.value)}>
              <option value="">All statuses</option>
              {["queued", "awaiting_approval", "preparing", "running", "succeeded", "failed", "timed_out", "cancelled"].map((value) => (
                <option value={value} key={value}>{value.replaceAll("_", " ")}</option>
              ))}
            </select>
            <select value={mode} onChange={(event) => setMode(event.target.value)}>
              <option value="">All modes</option>
              {["plan", "execute", "revise", "ask", "review"].map((value) => (
                <option value={value} key={value}>{value}</option>
              ))}
            </select>
            <select value={projectId} onChange={(event) => setProjectId(event.target.value)}>
              <option value="">All projects</option>
              {projects.data?.map((project) => (
                <option value={project.id} key={project.id}>{project.key} · {project.name}</option>
              ))}
            </select>
            <select value={agentSlug} onChange={(event) => setAgentSlug(event.target.value)}>
              <option value="">All agents</option>
              {agents.data?.map((agent) => (
                <option value={agent.slug} key={agent.id}>{agent.name}</option>
              ))}
            </select>
            <button className="button secondary" onClick={refresh}>Refresh</button>
          </section>

          <section className="run-table">
            {runs.isLoading ? <div className="empty-card">Loading runs…</div> : null}
            {runs.error ? <div className="empty-card error-text">{runs.error.message}</div> : null}
            {!runs.isLoading && items.length === 0 ? (
              <div className="empty-card">
                <Bot size={26} />
                <h3>No runs found</h3>
                <p>Start a planning or execution run to see it here.</p>
              </div>
            ) : null}
            {items.map((run) => (
              <RunRow
                run={run}
                projectLabel={run.project_id ? projectNames.get(run.project_id) ?? "Project" : "Workspace"}
                agentName={agentNames.get(run.agent_slug) ?? run.agent_slug ?? "Agent"}
                onChanged={refresh}
                key={run.id}
              />
            ))}
          </section>
          {runs.hasNextPage ? (
            <button
              className="button secondary load-more"
              onClick={() => runs.fetchNextPage()}
              disabled={runs.isFetchingNextPage}
            >
              {runs.isFetchingNextPage ? <Loader2 className="spin" size={14} /> : null}
              Load more
            </button>
          ) : null}
        </div>
      </main>
    </div>
  );
}

