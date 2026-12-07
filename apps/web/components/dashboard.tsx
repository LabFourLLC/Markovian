"use client";

import { useQuery } from "@tanstack/react-query";
import {
  ArrowRight,
  Bot,
  CheckCircle2,
  CircleAlert,
  FolderKanban,
  Inbox,
  ListVideo,
  Plus,
  ShieldCheck,
  Zap,
} from "lucide-react";
import Link from "next/link";
import { useState } from "react";
import { getAgentRuns, getInbox, getProjects } from "@/lib/api";
import { NewProjectDialog } from "./new-project-dialog";
import { Sidebar } from "./sidebar";

function statusLabel(status: string) {
  return status.replaceAll("_", " ");
}

export function Dashboard() {
  const [showNewProject, setShowNewProject] = useState(false);
  const projects = useQuery({ queryKey: ["projects"], queryFn: getProjects });
  const runs = useQuery({ queryKey: ["agent-runs"], queryFn: () => getAgentRuns() });
  const inbox = useQuery({ queryKey: ["inbox"], queryFn: getInbox });

  const activeProjects = projects.data?.filter((project) => project.status === "active") ?? [];
  const runningRuns = runs.data?.filter((run) =>
    ["queued", "preparing", "running", "awaiting_approval"].includes(run.status),
  ) ?? [];
  const completedRuns = runs.data?.filter((run) => run.status === "succeeded").length ?? 0;
  const attention = inbox.data?.filter((item) => item.severity !== "success") ?? [];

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
          <section className="hero hero-compact">
            <div>
              <p className="eyebrow">Project control center</p>
              <h1>Move work forward,<br />not tickets around.</h1>
              <p className="hero-copy">
                Plan with agents, approve consequential actions, and keep every result
                tied to the work that produced it.
              </p>
              <div className="hero-actions">
                <Link className="button primary" href="/projects">
                  Open projects <ArrowRight size={15} />
                </Link>
                <Link className="button secondary" href="/inbox">
                  <Inbox size={15} /> Review inbox
                  {attention.length ? <span className="button-count">{attention.length}</span> : null}
                </Link>
              </div>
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
              <div><strong>{activeProjects.length}</strong><span>Active projects</span></div>
            </article>
            <article className="stat-card">
              <span className="stat-icon amber"><Zap size={19} /></span>
              <div><strong>{runningRuns.length}</strong><span>Runs in progress</span></div>
            </article>
            <article className="stat-card">
              <span className="stat-icon violet"><ShieldCheck size={19} /></span>
              <div><strong>{attention.length}</strong><span>Need attention</span></div>
            </article>
            <article className="stat-card">
              <span className="stat-icon green"><CheckCircle2 size={19} /></span>
              <div><strong>{completedRuns}</strong><span>Completed runs</span></div>
            </article>
          </section>

          <div className="content-grid">
            <section>
              <div className="section-heading">
                <div>
                  <p className="eyebrow">Workspace</p>
                  <h2>Active projects</h2>
                </div>
                <Link className="text-button" href="/projects">
                  View all <ArrowRight size={14} />
                </Link>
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
                {activeProjects.slice(0, 6).map((project) => (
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
              {activeProjects.length > 6 ? (
                <Link className="text-button section-more" href="/projects">
                  View all {activeProjects.length} active projects <ArrowRight size={14} />
                </Link>
              ) : null}
            </section>

            <aside className="overview-rail">
              <section className="activity-panel">
                <div className="section-heading">
                  <div>
                    <p className="eyebrow">Supervision</p>
                    <h2>Needs attention</h2>
                  </div>
                  <Link className="text-button" href="/inbox">Inbox</Link>
                </div>
                {attention.length === 0 ? (
                  <div className="activity-empty">
                    <CheckCircle2 size={24} />
                    <p>You’re all caught up. Approvals and failures will appear here.</p>
                  </div>
                ) : null}
                <div className="attention-list">
                  {attention.slice(0, 5).map((item) => (
                    <Link className={`attention-item ${item.severity}`} href={item.action_url} key={item.id}>
                      <span className="attention-icon">
                        {item.severity === "error" ? <CircleAlert size={15} /> : <ShieldCheck size={15} />}
                      </span>
                      <span>
                        <strong>{item.title}</strong>
                        <small>{item.description}</small>
                      </span>
                    </Link>
                  ))}
                </div>
              </section>

              <section className="activity-panel">
                <div className="section-heading">
                  <div>
                    <p className="eyebrow">Live</p>
                    <h2>Agent activity</h2>
                  </div>
                  <Link className="text-button" href="/runs"><ListVideo size={13} /> Runs</Link>
                </div>
                {runs.data?.length === 0 ? (
                  <div className="activity-empty">
                    <Bot size={24} />
                    <p>No agent runs yet. Open a project and choose “Plan with agent”.</p>
                  </div>
                ) : null}
                <div className="run-list">
                  {runs.data?.slice(0, 6).map((run) => (
                    <Link className="run-item" href={`/runs/${run.id}`} key={run.id}>
                      <span className={`run-status-dot ${run.status}`} />
                      <div>
                        <strong>{run.prompt}</strong>
                        <small>{statusLabel(run.status)} · {run.mode}</small>
                      </div>
                    </Link>
                  ))}
                </div>
              </section>
            </aside>
          </div>
        </div>
      </main>
      {showNewProject ? <NewProjectDialog onClose={() => setShowNewProject(false)} /> : null}
    </div>
  );
}