"use client";

import { useQuery } from "@tanstack/react-query";
import { ArrowRight, Bot, CheckCircle2, FolderKanban, Plus, Zap } from "lucide-react";
import Link from "next/link";
import { useState } from "react";
import { getAgentRuns, getAgents, getProjects } from "@/lib/api";
import { NewProjectDialog } from "./new-project-dialog";
import { Sidebar } from "./sidebar";

function statusLabel(status: string) {
  return status.replaceAll("_", " ");
}

export function Dashboard() {
  const [showNewProject, setShowNewProject] = useState(false);
  const projects = useQuery({ queryKey: ["projects"], queryFn: getProjects });
  const runs = useQuery({ queryKey: ["agent-runs"], queryFn: () => getAgentRuns() });
  const agents = useQuery({ queryKey: ["agents"], queryFn: getAgents });

  const activeProjects = projects.data?.filter((project) => project.status === "active").length ?? 0;
  const completedRuns = runs.data?.filter((run) => run.status === "succeeded").length ?? 0;
  const activeAgents = agents.data?.filter((agent) => agent.is_active).length ?? 0;

  return (
    <div className="app-shell">
      <Sidebar />
      <main className="main-content">
        <header className="topbar">
          <div className="breadcrumbs">Workspace / Overview</div>
          <button className="button primary" onClick={() => setShowNewProject(true)}>
            <Plus size={16} /> New project
          </button>
        </header>

        <div className="page-container">
          <section className="hero">
            <div>
              <p className="eyebrow">Project control center</p>
              <h1>Move work forward,<br />not tickets around.</h1>
              <p className="hero-copy">
                Plan with agents, connect execution environments, and keep every result tied
                to the work that produced it.
              </p>
            </div>
            <div className="hero-orbit" aria-hidden="true">
              <div className="orbit-center"><Bot size={28} /></div>
              <span className="orbit-item one">Plan</span>
              <span className="orbit-item two">Build</span>
              <span className="orbit-item three">Verify</span>
            </div>
          </section>

          <section className="stats-grid">
            <article className="stat-card">
              <span className="stat-icon blue"><FolderKanban size={19} /></span>
              <div><strong>{activeProjects}</strong><span>Active projects</span></div>
            </article>
            <article className="stat-card">
<span className="stat-icon violet"><Bot size={19} /></span>
              <div><strong>{activeAgents}</strong><span>Enabled agents</span></div>
            </article>
            <article className="stat-card">
              <span className="stat-icon amber"><Zap size={19} /></span>
              <div><strong>{runs.data?.length ?? 0}</strong><span>Total agent runs</span></div>
            </article>
            <article className="stat-card">
              <span className="stat-icon green"><CheckCircle2 size={19} /></span>
              <div><strong>{completedRuns}</strong><span>Completed runs</span></div>
            </article>
          </section>

          <div className="content-grid">
            <section id="projects">
              <div className="section-heading">
                <div>
                  <p className="eyebrow">Workspace</p>
                  <h2>Projects</h2>
                </div>
                <button className="text-button" onClick={() => setShowNewProject(true)}>
                  <Plus size={15} /> Add project
                </button>
              </div>

              {projects.isLoading ? <div className="empty-card">Loading projects…</div> : null}
              {projects.error ? <div className="empty-card error-text">{projects.error.message}</div> : null}
              {projects.data?.length === 0 ? (
                <div className="empty-card">
                  <FolderKanban size={28} />
                  <h3>Start with an outcome</h3>
                  <p>Create a project, then ask the Project Planner to build out the plan.</p>
                  <button className="button primary" onClick={() => setShowNewProject(true)}>
                    Create your first project
                  </button>
                </div>
              ) : null}

              <div className="project-grid">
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
            </section>

            <aside className="activity-panel">
              <div className="section-heading">
                <div>
                  <p className="eyebrow">Live</p>
                  <h2>Agent activity</h2>
                </div>
              </div>
              {runs.data?.length === 0 ? (
                <div className="activity-empty">
                  <Bot size={24} />
                  <p>No agent runs yet. Open a project and choose “Plan with agent”.</p>
                </div>
              ) : null}
              <div className="run-list">
                {runs.data?.slice(0, 7).map((run) => (
                  <Link
                    className="run-item"
                    href={run.project_id ? `/projects/${run.project_id}` : "/"}
                    key={run.id}
                  >
                    <span className={`run-status-dot ${run.status}`} />
                    <div>
                      <strong>{run.prompt}</strong>
                      <small>{statusLabel(run.status)} · {run.mode}</small>
                    </div>
                  </Link>
                ))}
              </div>
            </aside>
          </div>
        </div>
      </main>
      {showNewProject ? <NewProjectDialog onClose={() => setShowNewProject(false)} /> : null}
    </div>
  );
}
