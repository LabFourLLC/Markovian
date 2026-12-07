"use client";

import { useMutation, useQueryClient } from "@tanstack/react-query";
import { useRouter } from "next/navigation";
import { useState, type FormEvent } from "react";
import {
  createDeliverable,
  createMilestone,
  deleteProject,
  updateDeliverable,
  updateMilestone,
  updateProject,
  type Deliverable,
  type Milestone,
  type Project,
} from "@/lib/api";
import { Modal } from "./modal";

export function DeleteProjectDialog({
  project,
  onClose,
  onDeleted,
}: {
  project: Project;
  onClose: () => void;
  onDeleted?: () => void;
}) {
  const queryClient = useQueryClient();
  const mutation = useMutation({
    mutationFn: () => deleteProject(project.id),
    onSuccess: async () => {
      await queryClient.invalidateQueries({ queryKey: ["projects"] });
      onDeleted?.();
      onClose();
    },
  });
  return (
    <Modal title="Delete project" onClose={onClose}>
      <div className="form">
        <p className="auth-subtitle">
          Delete <strong>{project.key} · {project.name}</strong>? This permanently
          removes its milestones, deliverables, issues, agent runs, proposals, and
          linked repository associations. This cannot be undone.
        </p>
        {mutation.error ? <p className="error-text">{mutation.error.message}</p> : null}
        <footer className="form-actions">
          <button type="button" className="button secondary" onClick={onClose}>
            Cancel
          </button>
          <button
            type="button"
            className="button danger-button"
            onClick={() => mutation.mutate()}
            disabled={mutation.isPending}
          >
            {mutation.isPending ? "Deleting…" : "Delete project"}
          </button>
        </footer>
      </div>
    </Modal>
  );
}

export function ProjectEditDialog({
  project,
  onClose,
}: {
  project: Project;
  onClose: () => void;
}) {
  const queryClient = useQueryClient();
  const router = useRouter();
  const [confirmingDelete, setConfirmingDelete] = useState(false);
  const [name, setName] = useState(project.name);
  const [description, setDescription] = useState(project.description);
  const [status, setStatus] = useState(project.status);
  const mutation = useMutation({
    mutationFn: () => updateProject(project.id, { name, description, status }),
    onSuccess: async () => {
      await Promise.all([
        queryClient.invalidateQueries({ queryKey: ["projects"] }),
        queryClient.invalidateQueries({ queryKey: ["board", project.id] }),
      ]);
      onClose();
    },
  });

  function submit(event: FormEvent) {
    event.preventDefault();
    mutation.mutate();
  }

  if (confirmingDelete) {
    return (
      <DeleteProjectDialog
        project={project}
        onClose={() => setConfirmingDelete(false)}
        onDeleted={() => {
          onClose();
          router.push("/projects");
        }}
      />
    );
  }

  return (
    <Modal title="Edit project" onClose={onClose}>
      <form className="form" onSubmit={submit}>
        <label>
          Project name
          <input value={name} onChange={(event) => setName(event.target.value)} required />
        </label>
        <label>
          Description
          <textarea
            value={description}
            onChange={(event) => setDescription(event.target.value)}
            rows={4}
          />
        </label>
        <label>
          Status
          <select value={status} onChange={(event) => setStatus(event.target.value)}>
            <option value="active">Active</option>
            <option value="paused">Paused</option>
            <option value="completed">Completed</option>
            <option value="archived">Archived</option>
          </select>
        </label>
        {mutation.error ? <p className="error-text">{mutation.error.message}</p> : null}
        <footer className="form-actions spread">
          <button
            type="button"
            className="button danger-button"
            onClick={() => setConfirmingDelete(true)}
          >
            Delete project
          </button>
          <button type="button" className="button secondary" onClick={onClose}>
            Cancel
          </button>
          <button className="button primary" disabled={mutation.isPending || !name.trim()}>
            {mutation.isPending ? "Saving…" : "Save project"}
          </button>
        </footer>
      </form>
    </Modal>
  );
}

export function MilestoneDialog({
  projectId,
  position,
  milestone = null,
  onClose,
}: {
  projectId: string;
  position: number;
  milestone?: Milestone | null;
  onClose: () => void;
}) {
  const queryClient = useQueryClient();
  const editing = Boolean(milestone);
  const [title, setTitle] = useState(milestone?.title ?? "");
  const [description, setDescription] = useState(milestone?.description ?? "");
  const [status, setStatus] = useState(milestone?.status ?? "planned");
  const [dueDate, setDueDate] = useState(milestone?.due_date ?? "");
  const mutation = useMutation({
    mutationFn: () =>
      milestone
        ? updateMilestone(projectId, milestone.id, {
            title,
            description,
            status,
            due_date: dueDate || null,
          })
        : createMilestone(projectId, {
            title,
            description,
            due_date: dueDate || null,
            position,
          }),
    onSuccess: async () => {
      await queryClient.invalidateQueries({ queryKey: ["milestones", projectId] });
      onClose();
    },
  });

  function submit(event: FormEvent) {
    event.preventDefault();
    mutation.mutate();
  }

  return (
    <Modal title={editing ? "Edit milestone" : "Add milestone"} onClose={onClose}>
      <form className="form" onSubmit={submit}>
        <label>
          Title
          <input
            autoFocus
            value={title}
            onChange={(event) => setTitle(event.target.value)}
            placeholder="e.g. End-to-end baseline slice"
            required
          />
        </label>
        <label>
          Description
          <textarea
            value={description}
            onChange={(event) => setDescription(event.target.value)}
            rows={4}
          />
        </label>
        <div className="form-row two">
          <label>
            Status
            <select value={status} onChange={(event) => setStatus(event.target.value)}>
              <option value="planned">Planned</option>
              <option value="in_progress">In progress</option>
              <option value="completed">Completed</option>
              <option value="cancelled">Cancelled</option>
            </select>
          </label>
          <label>
            Target date
            <input
              type="date"
              value={dueDate}
              onChange={(event) => setDueDate(event.target.value)}
            />
          </label>
        </div>
        {mutation.error ? <p className="error-text">{mutation.error.message}</p> : null}
        <footer className="form-actions">
          <button type="button" className="button secondary" onClick={onClose}>
            Cancel
          </button>
          <button className="button primary" disabled={mutation.isPending || !title.trim()}>
            {mutation.isPending
              ? editing ? "Saving…" : "Adding…"
              : editing ? "Save milestone" : "Add milestone"}
          </button>
        </footer>
      </form>
    </Modal>
  );
}

export function DeliverableDialog({
  projectId,
  milestones,
  position,
  deliverable = null,
  onClose,
}: {
  projectId: string;
  milestones: Milestone[];
  position: number;
  deliverable?: Deliverable | null;
  onClose: () => void;
}) {
  const queryClient = useQueryClient();
  const editing = Boolean(deliverable);
  const [title, setTitle] = useState(deliverable?.title ?? "");
  const [description, setDescription] = useState(deliverable?.description ?? "");
  const [acceptanceCriteria, setAcceptanceCriteria] = useState(
    deliverable?.acceptance_criteria ?? "",
  );
  const [status, setStatus] = useState(deliverable?.status ?? "planned");
  const [milestoneId, setMilestoneId] = useState(deliverable?.milestone_id ?? "");
  const mutation = useMutation({
    mutationFn: () =>
      deliverable
        ? updateDeliverable(projectId, deliverable.id, {
            title,
            description,
            acceptance_criteria: acceptanceCriteria,
            status,
            milestone_id: milestoneId || null,
          })
        : createDeliverable(projectId, {
            title,
            description,
            acceptance_criteria: acceptanceCriteria,
            milestone_id: milestoneId || null,
            position,
          }),
    onSuccess: async () => {
      await queryClient.invalidateQueries({ queryKey: ["deliverables", projectId] });
      onClose();
    },
  });

  function submit(event: FormEvent) {
    event.preventDefault();
    mutation.mutate();
  }

  return (
    <Modal title={editing ? "Edit deliverable" : "Add deliverable"} onClose={onClose}>
      <form className="form" onSubmit={submit}>
        <label>
          Title
          <input
            autoFocus
            value={title}
            onChange={(event) => setTitle(event.target.value)}
            placeholder="A verifiable outcome"
            required
          />
        </label>
        <div className="form-row two">
          <label>
            Milestone
            <select value={milestoneId} onChange={(event) => setMilestoneId(event.target.value)}>
              <option value="">No milestone</option>
              {milestones.map((milestone) => (
                <option value={milestone.id} key={milestone.id}>
                  {milestone.title}
                </option>
              ))}
            </select>
          </label>
          <label>
            Status
            <select value={status} onChange={(event) => setStatus(event.target.value)}>
              <option value="planned">Planned</option>
              <option value="in_progress">In progress</option>
              <option value="completed">Completed</option>
              <option value="cancelled">Cancelled</option>
            </select>
          </label>
        </div>
        <label>
          Description
          <textarea
            value={description}
            onChange={(event) => setDescription(event.target.value)}
            rows={3}
          />
        </label>
        <label>
          Acceptance criteria
          <textarea
            value={acceptanceCriteria}
            onChange={(event) => setAcceptanceCriteria(event.target.value)}
            placeholder="What evidence will prove this deliverable is complete?"
            rows={5}
          />
        </label>
        {mutation.error ? <p className="error-text">{mutation.error.message}</p> : null}
        <footer className="form-actions">
          <button type="button" className="button secondary" onClick={onClose}>
            Cancel
          </button>
          <button className="button primary" disabled={mutation.isPending || !title.trim()}>
            {mutation.isPending
              ? editing ? "Saving…" : "Adding…"
              : editing ? "Save deliverable" : "Add deliverable"}
          </button>
        </footer>
      </form>
    </Modal>
  );
}