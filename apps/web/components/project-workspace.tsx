"use client";

import {
  DndContext,
  DragOverlay,
  PointerSensor,
  pointerWithin,
  useDraggable,
  useDroppable,
  useSensor,
  useSensors,
  type DragCancelEvent,
  type DragEndEvent,
  type DragStartEvent,
} from "@dnd-kit/core";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  ArrowLeft,
  ArrowUpRight,
  Bot,
  CheckCircle2,
  Circle,
  Flag,
  GitPullRequest,
  PackageCheck,
  Pencil,
  Plus,
  Target,
  Trash2,
} from "lucide-react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useEffect, useRef, useState } from "react";
import {
  deleteIssue,
  getBoard,
  getDeliverableArtifacts,
  getDeliverables,
  getMilestones,
  getProposals,
  updateIssue,
  type Board,
  type Deliverable,
  type Issue,
  type IssuePullRequestSummary,
  type Milestone,
  type WorkflowState,
} from "@/lib/api";
import { Modal } from "./modal";
import { AgentDock } from "./agent-dock";
import { IssueDialog } from "./issue-dialog";
import {
  DeliverableDialog,
  MilestoneDialog,
  ProjectEditDialog,
} from "./project-dialogs";
import { ProjectRepositories } from "./project-repositories";
import { Sidebar } from "./sidebar";

function DeliverableEvidence({ deliverableId }: { deliverableId: string }) {
  const artifacts = useQuery({
    queryKey: ["deliverable-artifacts", deliverableId],
    queryFn: () => getDeliverableArtifacts(deliverableId),
  });
  if (!artifacts.data?.length) return null;
  return (
    <div className="deliverable-evidence">
      <strong>Promoted evidence</strong>
      {artifacts.data.map((artifact) => (
        <a
          key={artifact.id}
          href={artifact.uri || undefined}
          target={artifact.uri ? "_blank" : undefined}
          rel="noreferrer"
          title={artifact.content || artifact.name}
        >
          <PackageCheck size={12} />
          <span>{artifact.name}</span>
        </a>
      ))}
    </div>
  );
}

function IssueCardDetails({
  issue,
  projectKey,
  pullRequest,
  onDelete,
  interactive,
}: {
  issue: Issue;
  projectKey: string;
  pullRequest?: IssuePullRequestSummary;
  onDelete?: (issue: Issue) => void;
  interactive: boolean;
}) {
  return (
    <>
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
        {interactive ? (
          <>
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
                onDelete?.(issue);
              }}
            >
              <Trash2 size={12} />
            </button>
          </>
        ) : null}
      </footer>
    </>
  );
}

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
  const router = useRouter();
  const pointerStart = useRef<{ x: number; y: number } | null>(null);
  const { attributes, listeners, setNodeRef, isDragging } = useDraggable({
    id: issue.id,
  });
  return (
    <article
      className={`issue-card ${isDragging ? "dragging" : ""}`}
      ref={setNodeRef}
      style={{ opacity: isDragging ? 0.35 : 1 }}
      {...listeners}
      {...attributes}
      onPointerDownCapture={(event) => {
        pointerStart.current = { x: event.clientX, y: event.clientY };
      }}
      onClick={(event) => {
        if (event.defaultPrevented) return;
        const target = event.target as HTMLElement;
        if (target.closest("a, button")) return;
        const start = pointerStart.current;
        if (
          start &&
          Math.hypot(event.clientX - start.x, event.clientY - start.y) > 6
        ) {
          return;
        }
        router.push(`/projects/${issue.project_id}/issues/${issue.id}`);
      }}
    >
      <IssueCardDetails
        issue={issue}
        projectKey={projectKey}
        pullRequest={pullRequest}
        onDelete={onDelete}
        interactive
      />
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
  const [view, setView] = useState<
    "board" | "milestones" | "deliverables" | "repositories"
  >("board");
  const [activeIssueId, setActiveIssueId] = useState<string | null>(null);
  const [showAgent, setShowAgent] = useState(false);

  useEffect(() => {
    const proposalId = new URLSearchParams(window.location.search).get("proposal");
    if (proposalId) {
      setReviewProposalId(proposalId);
      setShowAgent(true);
    }
  }, []);
  const [reviewProposalId, setReviewProposalId] = useState<string | null>(null);
  const [issueState, setIssueState] = useState<string | null>(null);
  const [deletingIssue, setDeletingIssue] = useState<Issue | null>(null);
  const [editingProject, setEditingProject] = useState(false);
  const [showMilestone, setShowMilestone] = useState(false);
  const [editingMilestone, setEditingMilestone] = useState<Milestone | null>(null);
  const [showDeliverable, setShowDeliverable] = useState(false);
  const [editingDeliverable, setEditingDeliverable] = useState<Deliverable | null>(null);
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

  function dragStart(event: DragStartEvent) {
    setActiveIssueId(String(event.active.id));
  }

  function dragEnd(event: DragEndEvent) {
    setActiveIssueId(null);
    const issueId = String(event.active.id);
    const stateId = event.over ? String(event.over.id) : null;
    const issue = board.data?.issues.find((candidate) => candidate.id === issueId);
    if (!stateId || !issue || issue.state_id === stateId) return;
    moveIssue.mutate({ issueId, stateId });
  }

  function dragCancel(_event: DragCancelEvent) {
    setActiveIssueId(null);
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
  const activeIssue = activeIssueId
    ? issues.find((issue) => issue.id === activeIssueId) ?? null
    : null;

  return (
    <div className="app-shell">
      <Sidebar />
      <main className="main-content project-main">
        <header className="topbar project-topbar">
          <div className="project-heading">
            <Link className="back-link" href="/"><ArrowLeft size={16} /></Link>
            <div>
              <div className="breadcrumbs">
                {project.key} / {view === "board"
                  ? "Board"
                  : view === "milestones"
                    ? "Milestones"
                    : view === "deliverables"
                      ? "Deliverables"
                      : "Repositories"}
              </div>
              <h1>{project.name}</h1>
            </div>
          </div>
          <div className="topbar-actions">
            <button className="button secondary" onClick={() => setEditingProject(true)}>
              <Pencil size={15} /> Edit
            </button>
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
            <span><PackageCheck size={14} /> {deliverables.data?.length ?? 0} deliverables</span>
          </div>
        </div>

        <div className="project-tabs" role="tablist" aria-label="Project views">
          <button
            role="tab"
            aria-selected={view === "board"}
            className={view === "board" ? "active" : ""}
            onClick={() => setView("board")}
          >
            <Circle size={14} /> Board
          </button>
          <button
            role="tab"
            aria-selected={view === "milestones"}
            className={view === "milestones" ? "active" : ""}
            onClick={() => setView("milestones")}
          >
            <Target size={14} /> Milestones
            <span className="tab-count">{milestones.data?.length ?? 0}</span>
          </button>
          <button
            role="tab"
            aria-selected={view === "deliverables"}
            className={view === "deliverables" ? "active" : ""}
            onClick={() => setView("deliverables")}
          >
            <PackageCheck size={14} /> Deliverables
            <span className="tab-count">{deliverables.data?.length ?? 0}</span>
          </button>
          <button
            role="tab"
            aria-selected={view === "repositories"}
            className={view === "repositories" ? "active" : ""}
            onClick={() => setView("repositories")}
          >
            <GitPullRequest size={14} /> Repositories
          </button>
        </div>

        {notice ? <div className="notice">{notice}<button onClick={() => setNotice("")}>Dismiss</button></div> : null}

        {view === "board" ? (
          <>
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

            <DndContext
              sensors={sensors}
              collisionDetection={pointerWithin}
              onDragStart={dragStart}
              onDragEnd={dragEnd}
              onDragCancel={dragCancel}
            >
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
              <DragOverlay dropAnimation={null}>
                {activeIssue ? (
                  <article className="issue-card drag-overlay-card">
                    <IssueCardDetails
                      issue={activeIssue}
                      projectKey={project.key}
                      pullRequest={board.data.pull_requests?.find(
                        (pullRequest) => pullRequest.issue_id === activeIssue.id,
                      )}
                      interactive={false}
                    />
                  </article>
                ) : null}
              </DragOverlay>
            </DndContext>
          </>
        ) : null}

        {view === "milestones" ? (
          <section className="project-collection">
            <div className="section-heading">
              <div>
                <p className="eyebrow">Plan</p>
                <h2>Milestones</h2>
                <p className="section-copy">
                  Group deliverables and issues into meaningful delivery checkpoints.
                </p>
              </div>
              <button className="button primary" onClick={() => setShowMilestone(true)}>
                <Plus size={15} /> Add milestone
              </button>
            </div>
            {milestones.data?.length ? (
              <div className="collection-grid">
                {milestones.data.map((milestone) => (
                  <article className="collection-card" key={milestone.id}>
                    <div className="collection-card-top">
                      <span className="collection-icon"><Flag size={16} /></span>
                      <span className={`status-pill ${milestone.status}`}>{milestone.status}</span>
                    </div>
                    <h3>{milestone.title}</h3>
                    <p>{milestone.description || "No description yet."}</p>
                    <footer>
                      <span>{milestone.due_date ? `Due ${milestone.due_date}` : "No target date"}</span>
                      <span>
                        {deliverables.data?.filter((item) => item.milestone_id === milestone.id).length ?? 0} deliverables
                      </span>
                      <button
                        className="text-button"
                        onClick={() => setEditingMilestone(milestone)}
                      >
                        <Pencil size={12} /> Edit
                      </button>
                    </footer>
                  </article>
                ))}
              </div>
            ) : (
              <div className="empty-card">
                <Target size={26} />
                <h3>No milestones yet</h3>
                <p>Create a milestone or ask the Project Planner to propose a delivery plan.</p>
                <button className="button primary" onClick={() => setShowMilestone(true)}>
                  Add milestone
                </button>
              </div>
            )}
          </section>
        ) : null}

        {view === "repositories" ? (
          <ProjectRepositories projectId={projectId} />
        ) : null}

        {view === "deliverables" ? (
          <section className="project-collection">
            <div className="section-heading">
              <div>
                <p className="eyebrow">Outcomes</p>
                <h2>Deliverables</h2>
                <p className="section-copy">
                  Track acceptance criteria and the evidence attached to each outcome.
                </p>
              </div>
              <button className="button primary" onClick={() => setShowDeliverable(true)}>
                <Plus size={15} /> Add deliverable
              </button>
            </div>
            {deliverables.data?.length ? (
              <div className="collection-grid">
                {deliverables.data.map((deliverable) => (
                  <article className="collection-card" key={deliverable.id}>
                    <div className="collection-card-top">
                      <span className="collection-icon"><PackageCheck size={16} /></span>
                      <span className={`status-pill ${deliverable.status}`}>{deliverable.status}</span>
                    </div>
                    <h3>{deliverable.title}</h3>
                    <p>{deliverable.description || "No description yet."}</p>
                    {deliverable.acceptance_criteria ? (
                      <div className="acceptance-criteria">
                        <strong>Acceptance criteria</strong>
                        <p>{deliverable.acceptance_criteria}</p>
                      </div>
                    ) : null}
                    <DeliverableEvidence deliverableId={deliverable.id} />
                    <footer>
                      <span>
                        {milestones.data?.find((item) => item.id === deliverable.milestone_id)?.title ?? "No milestone"}
                      </span>
                      <button
                        className="text-button"
                        onClick={() => setEditingDeliverable(deliverable)}
                      >
                        <Pencil size={12} /> Edit
                      </button>
                    </footer>
                  </article>
                ))}
              </div>
            ) : (
              <div className="empty-card">
                <PackageCheck size={26} />
                <h3>No deliverables yet</h3>
                <p>Create a deliverable to define what “done” means for this project.</p>
                <button className="button primary" onClick={() => setShowDeliverable(true)}>
                  Add deliverable
                </button>
              </div>
            )}
          </section>
        ) : null}
      </main>

      {editingProject ? (
        <ProjectEditDialog project={project} onClose={() => setEditingProject(false)} />
      ) : null}
      {showMilestone ? (
        <MilestoneDialog
          projectId={projectId}
          position={milestones.data?.length ?? 0}
          onClose={() => setShowMilestone(false)}
        />
      ) : null}
      {showDeliverable ? (
        <DeliverableDialog
          projectId={projectId}
          milestones={milestones.data ?? []}
          position={deliverables.data?.length ?? 0}
          onClose={() => setShowDeliverable(false)}
        />
      ) : null}
      {editingMilestone ? (
        <MilestoneDialog
          projectId={projectId}
          position={milestones.data?.length ?? 0}
          milestone={editingMilestone}
          onClose={() => setEditingMilestone(null)}
        />
      ) : null}
      {editingDeliverable ? (
        <DeliverableDialog
          projectId={projectId}
          milestones={milestones.data ?? []}
          position={deliverables.data?.length ?? 0}
          deliverable={editingDeliverable}
          onClose={() => setEditingDeliverable(null)}
        />
      ) : null}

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
          milestones={milestones.data ?? []}
          deliverables={deliverables.data ?? []}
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
