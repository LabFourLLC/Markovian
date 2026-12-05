"use client";

import { useMutation, useQueryClient } from "@tanstack/react-query";
import { useState, type FormEvent } from "react";
import { createIssue, type WorkflowState } from "@/lib/api";
import { Modal } from "./modal";

export function IssueDialog({
  projectId,
  states,
  defaultStateId,
  onClose,
}: {
  projectId: string;
  states: WorkflowState[];
  defaultStateId?: string;
  onClose: () => void;
}) {
  const queryClient = useQueryClient();
  const [title, setTitle] = useState("");
  const [description, setDescription] = useState("");
  const [stateId, setStateId] = useState(defaultStateId ?? states[0]?.id ?? "");
  const [priority, setPriority] = useState("none");
  const [estimate, setEstimate] = useState("");
  const mutation = useMutation({
    mutationFn: () =>
      createIssue(projectId, {
        title,
        description,
        state_id: stateId || undefined,
        priority,
        estimate: estimate ? Number(estimate) : null,
      }),
    onSuccess: async () => {
      await queryClient.invalidateQueries({ queryKey: ["board", projectId] });
      onClose();
    },
  });

  function submit(event: FormEvent) {
    event.preventDefault();
    mutation.mutate();
  }

  return (
    <Modal title="Create issue" onClose={onClose}>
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
        {mutation.error ? <p className="error-text">{mutation.error.message}</p> : null}
        <footer className="form-actions">
          <button type="button" className="button secondary" onClick={onClose}>Cancel</button>
          <button className="button primary" disabled={mutation.isPending || !title.trim()}>
            {mutation.isPending ? "Creating…" : "Create issue"}
          </button>
        </footer>
      </form>
    </Modal>
  );
}
