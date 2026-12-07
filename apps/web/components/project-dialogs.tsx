"use client";

import { useMutation, useQueryClient } from "@tanstack/react-query";
import { useState, type FormEvent } from "react";
import {
  createDeliverable,
  createMilestone,
  updateProject,
  type Milestone,
  type Project,
} from "@/lib/api";
import { Modal } from "./modal";

export function ProjectEditDialog({
  project,
  onClose,
}: {
  project: Project;
  onClose: () => void;
}) {
  const queryClient = useQueryClient();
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
        <footer className="form-actions">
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
  onClose,
}: {
  projectId: string;
  position: number;
  onClose: () => void;
}) {
  const queryClient = useQueryClient();
  const [title, setTitle] = useState("");
  const [description, setDescription] = useState("");
  const [dueDate, setDueDate] = useState("");
  const mutation = useMutation({
    mutationFn: () =>
      createMilestone(projectId, {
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
    <Modal title="Add milestone" onClose={onClose}>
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
        <label>
          Target date
          <input
            type="date"
            value={dueDate}
            onChange={(event) => setDueDate(event.target.value)}
          />
        </label>
        {mutation.error ? <p className="error-text">{mutation.error.message}</p> : null}
        <footer className="form-actions">
          <button type="button" className="button secondary" onClick={onClose}>
            Cancel
          </button>
          <button className="button primary" disabled={mutation.isPending || !title.trim()}>
            {mutation.isPending ? "Adding…" : "Add milestone"}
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
  onClose,
}: {
  projectId: string;
  milestones: Milestone[];
  position: number;
  onClose: () => void;
}) {
  const queryClient = useQueryClient();
  const [title, setTitle] = useState("");
  const [description, setDescription] = useState("");
  const [acceptanceCriteria, setAcceptanceCriteria] = useState("");
  const [milestoneId, setMilestoneId] = useState("");
  const mutation = useMutation({
    mutationFn: () =>
      createDeliverable(projectId, {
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
    <Modal title="Add deliverable" onClose={onClose}>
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
            {mutation.isPending ? "Adding…" : "Add deliverable"}
          </button>
        </footer>
      </form>
    </Modal>
  );
}