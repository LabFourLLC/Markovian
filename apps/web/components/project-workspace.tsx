"use client";

import {
  DndContext,
  PointerSensor,
  useDraggable,
  useDroppable,
  useSensor,
  useSensors,
  type DragEndEvent,
} from "@dnd-kit/core";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  ArrowLeft,
  ArrowUpRight,
  Bot,
  CheckCircle2,
  Circle,
  GitPullRequest,
  Plus,
  Target,
  Trash2,
} from "lucide-react";
import Link from "next/link";
import { useState } from "react";
import {
  deleteIssue,
  getBoard,
  getDeliverables,
  getMilestones,
  getProposals,
  updateIssue,
  type Board,
  type Issue,
  type IssuePullRequestSummary,
  type WorkflowState,
} from "@/lib/api";
import { Modal } from "./modal";
import { AgentDock } from "./agent-dock";
import { IssueDialog } from "./issue-dialog";
import { Sidebar } from "./sidebar";

function IssueCard({
  issue,
  projectKey,
  pullRequest,
  onDelete,
}: {
  issue: Issue;
  projectKey: string;
  pullRequest?: IssuePullRequestSummary;
  onDelete: (issue: Issue) => void;
}) {
  const { attributes, listeners, setNodeRef, transform, isDragging } = useDraggable({
    id: issue.id,
  });
  return (
    <article
      className={`issue-card ${isDragging ? "dragging" : ""}`}
      ref={setNodeRef}
      style={{
        transform: transform
          ? `translate3d(${transform.x}px, ${transform.y}px, 0)`
          : undefined,
      }}
      {...listeners}
      {...attributes}
    >
      <div className="issue-card-meta">
        <span>{projectKey}-{issue.number}</span>
        {issue.priority !== "none" ? (
          <span className={`priority ${issue.priority}`}>{issue.priority}</span>
        ) : null}
      </div>
      <strong>{issue.title}</strong>
      {issue.description ? <p>{issue.description}</p> : null}
      <footer>
        <span className={`priority-dot ${issue.priority}`} />
        {pullRequest ? (
          <span
            className={`board-pr ${pullRequest.checks_status}`}
            title={`PR #${pullRequest.number}: ${pullRequest.checks_status}, ${pullRequest.review_status}`}
          >
            <GitPullRequest size={11} /> #{pullRequest.number}
          </span>
        ) : null}
        {issue.estimate !== null ? <small>{issue.estimate} pt</small> : <small>No estimate</small>}
        <Link
          className="issue-open"
          href={`/projects/${issue.project_id}/issues/${issue.id}`}
          aria-label={`Open ${projectKey}-${issue.number}`}
          onPointerDown={(event) => event.stopPropagation()}
        >
          <ArrowUpRight size={12} />
        </Link>
        <button
          type="button"
          className="issue-delete"
          aria-label={`Delete ${projectKey}-${issue.number}`}
          onPointerDown={(event) => event.stopPropagation()}
          onClick={(event) => {
            event.stopPropagation();
            onDelete(issue);
          }}
        >
          <Trash2 size={12} />
        </button>
      </footer>
    </article>
  );
}

function BoardColumn({
  state,
  issues,
  projectKey,
  pullRequests,
  onAdd,
  onDeleteIssue,
}: {
  state: WorkflowState;
  issues: Issue[];
  projectKey: string;
  pullRequests: IssuePullRequestSummary[];
  onAdd: () => void;
  onDeleteIssue: (issue: Issue) => void;
}) {
  const { setNodeRef, isOver } = useDroppable({ id: state.id });
  return (
    <section className={`board-column ${isOver ? "over" : ""}`} ref={setNodeRef}>
      <header>
        <div>
          <span className="state-dot" style={{ background: state.color }} />
          <strong>{state.name}</strong>
          <span className="count">{issues.length}</span>
        </div>
        <button className="icon-button small" onClick={onAdd} aria-label={`Add issue to ${state.name}`}>
          <Plus size={15} />
        </button>
      </header>
      <div className="issue-list">
        {issues.map((issue) => (
          <IssueCard
            issue={issue}
            projectKey={projectKey}
            pullRequest={pullRequests.find((pullRequest) => pullRequest.issue_id === issue.id)}
            onDelete={onDeleteIssue}
            key={issue.id}
          />
        ))}
        {issues.length === 0 ? <div className="column-empty">Drop issues here</div> : null}
      </div>
    </section>
  );
}

export function ProjectWorkspace({ projectId }: { projectId: string }) {
  const queryClient = useQueryClient();
  const [showAgent, setShowAgent] = useState(false);
  const [reviewProposalId, setReviewProposalId] = useState<string | null>(null);
  const [issueState, setIssueState] = useState<string | null>(null);
  const [deletingIssue, setDeletingIssue] = useState<Issue | null>(null);
  const [notice, setNotice] = useState("");
  const board = useQuery({ queryKey: ["board", projectId], queryFn: () => getBoard(projectId) });
  const milestones = useQuery({
    queryKey: ["milestones", projectId],
    queryFn: () => getMilestones(projectId),
  });
  const deliverables = useQuery({
    queryKey: ["deliverables", projectId],
    queryFn: () => getDeliverables(projectId),
  });
  const pendingProposals = useQuery({
    queryKey: ["proposals", projectId, "pending"],
    queryFn: () => getProposals(projectId, "pending"),
    refetchInterval: 5000,
  });
  const sensors = useSensors(
    useSensor(PointerSensor, { activationConstraint: { distance: 5 } }),
  );

  const removeIssue = useMutation({
    mutationFn: (issueId: string) => deleteIssue(issueId),
    onSuccess: async () => {
      await queryClient.invalidateQueries({ queryKey: ["board", projectId] });
      setNotice("Issue deleted.");
      setDeletingIssue(null);
    },
  });

  const moveIssue = useMutation({
    mutationFn: ({ issueId, stateId }: { issueId: string; stateId: string }) =>
      updateIssue(issueId, { state_id: stateId }),
    onMutate: async ({ issueId, stateId }) => {
      await queryClient.cancelQueries({ queryKey: ["board", projectId] });
      const previous = queryClient.getQueryData<Board>(["board", projectId]);
      queryClient.setQueryData<Board>(["board", projectId], (current) =>
        current
          ? {
              ...current,
              issues: current.issues.map((issue) =>
                issue.id === issueId ? { ...issue, state_id: stateId } : issue,
              ),
            }
          : current,
      );
      return { previous };
    },
    onError: (_error, _variables, context) => {
      if (context?.previous) {
        queryClient.setQueryData(["board", projectId], context.previous);
      }
    },
    onSettled: () => queryClient.invalidateQueries({ queryKey: ["board", projectId] }),
  });

  function dragEnd(event: DragEndEvent) {
    const issueId = String(event.active.id);
    const stateId = event.over ? String(event.over.id) : null;
    const issue = board.data?.issues.find((candidate) => candidate.id === issueId);
    if (!stateId || !issue || issue.state_id === stateId) return;
    moveIssue.mutate({ issueId, stateId });
  }

  if (board.isLoading) {
    return <div className="full-page-loading">Loading project…</div>;
  }
  if (board.error || !board.data) {
    return <div className="full-page-loading error-text">{board.error?.message ?? "Project not found"}</div>;
  }

  const { project, states, issues } = board.data;
  const completed = issues.filter((issue) =>
    states.find((state) => state.id === issue.state_id)?.category === "completed",
  ).length;

  return (
    <div className="app-shell">
      <Sidebar />
      <main className="main-content project-main">
        <header className="topbar project-topbar">
          <div className="project-heading">
            <Link className="back-link" href="/"><ArrowLeft size={16} /></Link>
            <div>
              <div className="breadcrumbs">{project.key} / Board</div>
              <h1>{project.name}</h1>
            </div>
          </div>
          <div className="topbar-actions">
            <button
              className="button secondary"
              onClick={() => {
                setReviewProposalId(null);
                setShowAgent(true);
              }}
            >
              <Bot size={16} /> Plan with agent
            </button>
            <button className="button primary" onClick={() => setIssueState(states[0]?.id ?? "")}>
              <Plus size={16} /> New issue
            </button>
          </div>
        </header>

        <div className="project-summary">
          <p>{project.description || "No project description yet."}</p>
          <div className="summary-stats">
            <span><Circle size={14} /> {issues.length} issues</span>
            <span><CheckCircle2 size={14} /> {completed} completed</span>
            <span><Target size={14} /> {milestones.data?.length ?? 0} milestones</span>
<span><CheckCircle2 size={14} /> {deliverables.data?.length ?? 0} deliverables</span>
          </div>
        </div>

        {notice ? <div className="notice">{notice}<button onClick={() => setNotice("")}>Dismiss</button></div> : null}

        {pendingProposals.data?.length ? (
          <div className="proposal-banner">
            <div>
              <strong>Agent plan ready for review</strong>
              <span>
                {pendingProposals.data.length} pending proposal
                {pendingProposals.data.length === 1 ? "" : "s"}. Nothing is created until you approve.
              </span>
            </div>
            <button
              className="button primary"
              onClick={() => {
                setReviewProposalId(pendingProposals.data[0].id);
                setShowAgent(true);
              }}
            >
              Review plan
            </button>
          </div>
        ) : null}

        <DndContext sensors={sensors} onDragEnd={dragEnd}>
          <div className="board">
            {states.map((state) => (
              <BoardColumn
                key={state.id}
                state={state}
                projectKey={project.key}
                issues={issues.filter((issue) => issue.state_id === state.id)}
                pullRequests={board.data.pull_requests ?? []}
                onAdd={() => setIssueState(state.id)}
                onDeleteIssue={setDeletingIssue}
              />
            ))}
          </div>
        </DndContext>
      </main>

      {showAgent ? (
        <AgentDock
          projectId={projectId}
          initialProposalId={reviewProposalId}
          onClose={() => {
            setShowAgent(false);
            setReviewProposalId(null);
          }}
          onApplied={() => {
            setNotice(
              "Agent proposal applied. Milestones, deliverables, and issues are now on the board.",
            );
            queryClient.invalidateQueries({ queryKey: ["proposals", projectId] });
            setShowAgent(false);
            setReviewProposalId(null);
          }}
        />
      ) : null}
      {issueState !== null ? (
        <IssueDialog
          projectId={projectId}
          states={states}
          defaultStateId={issueState}
          onClose={() => setIssueState(null)}
        />
      ) : null}
      {deletingIssue ? (
        <Modal title="Delete issue" onClose={() => setDeletingIssue(null)}>
          <div className="form">
            <p className="auth-subtitle">
              Delete <strong>{project.key}-{deletingIssue.number}</strong>: {deletingIssue.title}?
              This cannot be undone.
            </p>
            {removeIssue.error ? (
              <p className="error-text">{removeIssue.error.message}</p>
            ) : null}
            <footer className="form-actions">
              <button
                type="button"
                className="button secondary"
                onClick={() => setDeletingIssue(null)}
              >
                Cancel
              </button>
              <button
                type="button"
                className="button danger-button"
                onClick={() => removeIssue.mutate(deletingIssue.id)}
                disabled={removeIssue.isPending}
              >
                <Trash2 size={15} />
                {removeIssue.isPending ? "Deleting…" : "Delete issue"}
              </button>
            </footer>
          </div>
        </Modal>
      ) : null}
    </div>
  );
}
