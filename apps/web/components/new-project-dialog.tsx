"use client";

import { useMutation, useQueryClient } from "@tanstack/react-query";
import { useRouter } from "next/navigation";
import { useState, type FormEvent } from "react";
import { createProject } from "@/lib/api";
import { Modal } from "./modal";

function suggestedKey(name: string) {
  return name
    .toUpperCase()
    .replace(/[^A-Z0-9 ]/g, "")
    .split(/\s+/)
    .filter(Boolean)
    .map((word) => word[0])
    .join("")
    .slice(0, 6) || "PROJ";
}

export function NewProjectDialog({ onClose }: { onClose: () => void }) {
  const router = useRouter();
  const queryClient = useQueryClient();
  const [name, setName] = useState("");
  const [key, setKey] = useState("");
  const [description, setDescription] = useState("");
  const mutation = useMutation({
    mutationFn: createProject,
    onSuccess: async (project) => {
      await queryClient.invalidateQueries({ queryKey: ["projects"] });
      onClose();
      router.push(`/projects/${project.id}`);
    },
  });

  function submit(event: FormEvent) {
    event.preventDefault();
    mutation.mutate({
      name,
      key: (key || suggestedKey(name)).toUpperCase(),
      description,
    });
  }

  return (
    <Modal title="Create a project" onClose={onClose}>
      <form className="form" onSubmit={submit}>
        <label>
          Project name
          <input
            autoFocus
            value={name}
            onChange={(event) => setName(event.target.value)}
            placeholder="e.g. Recommendation platform"
            required
          />
        </label>
        <label>
          Project key
          <input
            value={key} onChange={(event) => setKey(event.target.value.toUpperCase())}
            placeholder={suggestedKey(name)}
            pattern="[A-Z][A-Z0-9]+"
            maxLength={12}
          />
          <small>Used for issue identifiers such as {key || suggestedKey(name)}-1.</small>
        </label>
        <label>
          Description
          <textarea
            value={description}
            onChange={(event) => setDescription(event.target.value)}
            placeholder="What outcome should this project deliver?"
            rows={4}
          />
        </label>
        {mutation.error ? <p className="error-text">{mutation.error.message}</p> : null}
        <footer className="form-actions">
          <button type="button" className="button secondary" onClick={onClose}>
            Cancel
          </button>
          <button className="button primary" disabled={mutation.isPending || !name.trim()}>
            {mutation.isPending ? "Creating…" : "Create project"}
          </button>
        </footer>
      </form>
    </Modal>
  );
}
