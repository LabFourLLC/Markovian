"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { ExternalLink, Github, Link2, Search, Unlink } from "lucide-react";
import Link from "next/link";
import { useMemo, useState } from "react";
import {
  getIntegrations,
  getProjectResources,
  getRepositories,
  linkProjectResource,
  unlinkProjectResource,
  type IntegrationConnection,
} from "@/lib/api";

function ConnectionRepositories({
  connection,
  projectId,
  linkedResourceIds,
  search,
}: {
  connection: IntegrationConnection;
  projectId: string;
  linkedResourceIds: Set<string>;
  search: string;
}) {
  const queryClient = useQueryClient();
  const repositories = useQuery({
    queryKey: ["repositories", connection.id],
    queryFn: () => getRepositories(connection.id),
  });
  const link = useMutation({
    mutationFn: (resourceId: string) => linkProjectResource(projectId, resourceId),
    onSuccess: () =>
      queryClient.invalidateQueries({ queryKey: ["project-resources", projectId] }),
  });
  const filtered = useMemo(() => {
    const needle = search.trim().toLowerCase();
    return (repositories.data ?? []).filter(
      (repository) =>
        !linkedResourceIds.has(repository.id) &&
        (!needle || repository.name.toLowerCase().includes(needle)),
    );
  }, [linkedResourceIds, repositories.data, search]);

  return (
    <section className="repository-group">
      <header>
        <span className="integration-icon"><Github size={17} /></span>
        <div>
          <strong>{connection.name}</strong>
          <small>{String(connection.config.slug ?? "GitHub App")}</small>
        </div>
      </header>
      {repositories.isLoading ? <p className="muted-copy">Loading repositories…</p> : null}
      {repositories.error ? (
        <p className="error-text">{repositories.error.message}</p>
      ) : null}
      {!repositories.isLoading && filtered.length === 0 ? (
        <p className="muted-copy">
          {search ? "No repositories match your search." : "All available repositories are linked."}
        </p>
      ) : null}
      <div className="repository-list">
        {filtered.map((repository) => (
          <div className="repository-row" key={repository.id}>
            <div>
              <strong>{repository.name}</strong>
              <small>
                {repository.resource_metadata.private ? "Private" : "Public"} ·{" "}
                {String(repository.resource_metadata.default_branch ?? "main")}
              </small>
            </div>
            <button
              className="button secondary"
              onClick={() => link.mutate(repository.id)}
              disabled={link.isPending}
            >
              <Link2 size={13} /> Link
            </button>
          </div>
        ))}
      </div>
      {link.error ? <p className="error-text">{link.error.message}</p> : null}
    </section>
  );
}

export function ProjectRepositories({ projectId }: { projectId: string }) {
  const queryClient = useQueryClient();
  const [search, setSearch] = useState("");
  const resources = useQuery({
    queryKey: ["project-resources", projectId],
    queryFn: () => getProjectResources(projectId),
  });
  const integrations = useQuery({ queryKey: ["integrations"], queryFn: getIntegrations });
  const githubConnections = (integrations.data ?? []).filter(
    (connection) => connection.provider === "github" && connection.status === "active",
  );
  const unlink = useMutation({
    mutationFn: (linkId: string) => unlinkProjectResource(projectId, linkId),
    onSuccess: () =>
      queryClient.invalidateQueries({ queryKey: ["project-resources", projectId] }),
  });
  const linkedResourceIds = new Set(
    (resources.data ?? []).map((link) => link.resource.id),
  );

  return (
    <section className="project-collection">
      <div className="section-heading">
        <div>
          <p className="eyebrow">Source control</p>
          <h2>Repositories</h2>
          <p className="section-copy">
            Link the repositories agents may inspect and use for implementation plans,
            execution branches, and pull requests.
          </p>
        </div>
      </div>

      <div className="repository-layout">
        <section className="repository-panel">
          <h3>Linked to this project</h3>
          {resources.isLoading ? <p className="muted-copy">Loading links…</p> : null}
          {resources.data?.length === 0 ? (
            <div className="empty-card compact">
              <Link2 size={22} />
              <h3>No repositories linked</h3>
              <p>Choose a repository from the available GitHub connections.</p>
            </div>
          ) : null}
          <div className="repository-list">
            {resources.data?.map((link) => (
              <div className="repository-row" key={link.id}>
                <div>
                  <strong>{link.resource.name}</strong>
                  <small>
                    {link.resource.provider} · {link.role} ·{" "}
                    {String(link.resource.resource_metadata.default_branch ?? "main")}
                  </small>
                </div>
                <div className="repository-row-actions">
                  {link.resource.url ? (
                    <a
                      className="icon-button"
                      href={link.resource.url}
                      target="_blank"
                      rel="noreferrer"
                      aria-label={`Open ${link.resource.name}`}
                    >
                      <ExternalLink size={14} />
                    </a>
                  ) : null}
                  <button
                    className="text-button danger"
                    onClick={() => unlink.mutate(link.id)}
                    disabled={unlink.isPending}
                  >
                    <Unlink size={13} /> Unlink
                  </button>
                </div>
              </div>
            ))}
          </div>
          {unlink.error ? <p className="error-text">{unlink.error.message}</p> : null}
        </section>

        <section className="repository-panel">
          <div className="repository-panel-heading">
            <h3>Available repositories</h3>
            {githubConnections.length ? (
              <label className="search-field compact-search">
                <Search size={14} />
                <input
                  value={search}
                  onChange={(event) => setSearch(event.target.value)}
                  placeholder="Filter repositories…"
                  aria-label="Filter repositories"
                />
              </label>
            ) : null}
          </div>
          {!integrations.isLoading && githubConnections.length === 0 ? (
            <div className="empty-card compact">
              <Github size={22} />
              <h3>No GitHub connection</h3>
              <p>Install the GitHub App first, then return here to link a repository.</p>
              <Link className="button primary" href="/settings/integrations">
                Open integrations
              </Link>
            </div>
          ) : null}
          {githubConnections.map((connection) => (
            <ConnectionRepositories
              key={connection.id}
              connection={connection}
              projectId={projectId}
              linkedResourceIds={linkedResourceIds}
              search={search}
            />
          ))}
        </section>
      </div>
    </section>
  );
}