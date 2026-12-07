"use client";

import { useMutation, useQueryClient } from "@tanstack/react-query";
import { useState, type FormEvent } from "react";
import {
  createIssue,
  updateIssue,
  type Deliverable,
  type Issue,
  type Milestone,
  type WorkflowState,
} from "@/lib/api";
import { Modal } from "./modal";

export function IssueDialog({
  projectId,
  states,
  defaultStateId,
  issue = null,
  milestones = [],
  deliverables = [],
  onClose,
}: {
  projectId: string;
  states: WorkflowState[];
  defaultStateId?: string;
  issue?: Issue | null;
  milestones?: Milestone[];
  deliverables?: Deliverable[];
  onClose: () => void;
}) {
  const queryClient = useQueryClient();
  const editing = Boolean(issue);
  const [title, setTitle] = useState(issue?.title ?? "");
  const [description, setDescription] = useState(issue?.description ?? "");
  const [stateId, setStateId] = useState(issue?.state_id ?? defaultStateId ?? states[0]?.id ?? "");
  const [priority, setPriority] = useState<string>(issue?.priority ?? "none");
  const [estimate, setEstimate] = useState(
    issue?.estimate === null || issue?.estimate === undefined ? "" : String(issue.estimate),
  );
  const [milestoneId, setMilestoneId] = useState(issue?.milestone_id ?? "");
  const [deliverableId, setDeliverableId] = useState(issue?.deliverable_id ?? "");
  const mutation = useMutation({
    mutationFn: () => {
      const payload = {
        title,
        description,
        state_id: stateId || undefined,
        milestone_id: milestoneId || null,
        deliverable_id: deliverableId || null,
        priority,
        estimate: estimate ? Number(estimate) : null,
      };
      return issue
        ? updateIssue(issue.id, payload)
        : createIssue(projectId, payload);
    },
    onSuccess: async () => {
      await Promise.all([
        queryClient.invalidateQueries({ queryKey: ["board", projectId] }),
        issue
          ? queryClient.invalidateQueries({ queryKey: ["issue", issue.id] })
          : Promise.resolve(),
      ]);
      onClose();
    },
  });

  function submit(event: FormEvent) {
    event.preventDefault();
    mutation.mutate();
  }

  return (
    <Modal title={editing ? "Edit issue" : "Create issue"} onClose={onClose}>
      <form className="form" onSubmit={submit}>
        <label>
          Title
          <input
            autoFocus
            value={title}
            onChange={(event) => setTitle(event.target.value)}
            placeholder="A small, verifiable outcome"
            required
          />
        </label>
        <label>
          Description
          <textarea
            value={description}
            onChange={(event) => setDescription(event.target.value)}
            placeholder="Context, acceptance criteria, and expected evidence"
            rows={5}
          />
        </label>
        <div className="form-row">
          <label>
            State
            <select value={stateId} onChange={(event) => setStateId(event.target.value)}>
              {states.map((state) => (
                <option value={state.id} key={state.id}>{state.name}</option>
              ))}
            </select>
          </label>
          <label>
            Priority
            <select value={priority} onChange={(event) => setPriority(event.target.value)}>
              <option value="none">No priority</option>
              <option value="urgent">Urgent</option>
              <option value="high">High</option>
              <option value="medium">Medium</option>
              <option value="low">Low</option>
            </select>
          </label>
          <label>
            Estimate
            <input
              type="number"
              min="0"
              value={estimate}
              onChange={(event) => setEstimate(event.target.value)}
              placeholder="Points"
            />
          </label>
        </div>
        <div className="form-row two">
          <label>
            Milestone
            <select value={milestoneId} onChange={(event) => setMilestoneId(event.target.value)}>
              <option value="">No milestone</option>
              {milestones.map((milestone) => (
                <option value={milestone.id} key={milestone.id}>{milestone.title}</option>
              ))}
            </select>
          </label>
          <label>
            Deliverable
            <select
              value={deliverableId}
              onChange={(event) => setDeliverableId(event.target.value)}
            >
              <option value="">No deliverable</option>
              {deliverables.map((deliverable) => (
                <option value={deliverable.id} key={deliverable.id}>
                  {deliverable.title}
                </option>
              ))}
            </select>
          </label>
        </div>
        {mutation.error ? <p className="error-text">{mutation.error.message}</p> : null}
        <footer className="form-actions">
          <button type="button" className="button secondary" onClick={onClose}>Cancel</button>
          <button className="button primary" disabled={mutation.isPending || !title.trim()}>
            {mutation.isPending
              ? editing ? "Saving…" : "Creating…"
              : editing ? "Save issue" : "Create issue"}
          </button>
        </footer>
      </form>
    </Modal>
  );
}