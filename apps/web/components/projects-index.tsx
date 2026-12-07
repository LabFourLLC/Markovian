"use client";

import { useQuery } from "@tanstack/react-query";
import { ArrowRight, FolderKanban, Plus, Search } from "lucide-react";
import Link from "next/link";
import { useMemo, useState } from "react";
import { getProjects } from "@/lib/api";
import { NewProjectDialog } from "./new-project-dialog";
import { Sidebar } from "./sidebar";

const statusFilters = ["all", "active", "paused", "completed", "archived"];

export function ProjectsIndex() {
  const [showNewProject, setShowNewProject] = useState(false);
  const [query, setQuery] = useState("");
  const [status, setStatus] = useState("all");
  const projects = useQuery({ queryKey: ["projects"], queryFn: getProjects });

  const filtered = useMemo(() => {
    const needle = query.trim().toLowerCase();
    return (projects.data ?? []).filter((project) => {
      if (status !== "all" && project.status !== status) return false;
      if (!needle) return true;
      return `${project.key} ${project.name} ${project.description}`
        .toLowerCase()
        .includes(needle);
    });
  }, [projects.data, query, status]);

  return (
    <div className="app-shell">
      <Sidebar />
      <main className="main-content">
        <header className="topbar">
          <div className="breadcrumbs">Workspace / Projects</div>
          <button className="button primary" onClick={() => setShowNewProject(true)}>
            <Plus size={16} /> New project
          </button>
        </header>
        <div className="page-container">
          <div className="section-heading page-heading">
            <div>
              <p className="eyebrow">Workspace</p>
              <h1>All projects</h1>
              <p className="section-copy">
                Open a project to manage its board, milestones, deliverables, and agent runs.
              </p>
            </div>
            <span className="result-count">
              {filtered.length} of {projects.data?.length ?? 0}
            </span>
          </div>

          <section className="toolbar-card">
            <label className="search-field">
              <Search size={15} />
              <input
                value={query}
                onChange={(event) => setQuery(event.target.value)}
                placeholder="Search projects by name, key, or description…"
                aria-label="Search projects"
              />
            </label>
            <div className="filter-pills" role="group" aria-label="Filter by status">
              {statusFilters.map((value) => (
                <button
                  key={value}
                  className={status === value ? "filter-pill active" : "filter-pill"}
                  onClick={() => setStatus(value)}
                >
                  {value}
                </button>
              ))}
            </div>
          </section>

          {projects.isLoading ? <div className="empty-card">Loading projects…</div> : null}
          {projects.error ? (
            <div className="empty-card error-text">{projects.error.message}</div>
          ) : null}
          {projects.data?.length === 0 ? (
            <div className="empty-card">
              <FolderKanban size={28} />
              <h3>No projects yet</h3>
              <p>Create a project, then ask the Project Planner to build out the plan.</p>
              <button className="button primary" onClick={() => setShowNewProject(true)}>
                Create your first project
              </button>
            </div>
          ) : null}
          {projects.data?.length && filtered.length === 0 ? (
            <div className="empty-card">
              <Search size={26} />
              <h3>No matching projects</h3>
              <p>Try a different search or status filter.</p>
            </div>
          ) : null}

          <div className="project-grid projects-page-grid">
            {filtered.map((project) => (
              <Link className="project-card" href={`/projects/${project.id}`} key={project.id}>
                <div className="project-card-top">
                  <span className="project-key">{project.key}</span>
                  <span className={`status-pill ${project.status}`}>{project.status}</span>
                </div>
                <h3>{project.name}</h3>
                <p>{project.description || "No description yet."}</p>
                <footer>
                  <span>Open control center</span>
                  <ArrowRight size={16} />
                </footer>
              </Link>
            ))}
          </div>
        </div>
      </main>
      {showNewProject ? <NewProjectDialog onClose={() => setShowNewProject(false)} /> : null}
    </div>
  );
}