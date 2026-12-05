"use client";

import { useQuery } from "@tanstack/react-query";
import { ArrowRight, FolderKanban, Plus } from "lucide-react";
import Link from "next/link";
import { useState } from "react";
import { getProjects } from "@/lib/api";
import { NewProjectDialog } from "./new-project-dialog";
import { Sidebar } from "./sidebar";

export function ProjectsIndex() {
  const [showNewProject, setShowNewProject] = useState(false);
  const projects = useQuery({ queryKey: ["projects"], queryFn: getProjects });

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
          <div className="section-heading">
            <div>
              <p className="eyebrow">Workspace</p>
              <h2>All projects</h2>
              <p className="section-copy">
                Open a project to manage its board, milestones, deliverables, and agent runs.
              </p>
            </div>
          </div>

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

          <div className="project-grid projects-page-grid">
            {projects.data?.map((project) => (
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
