"use client";

import { useQuery } from "@tanstack/react-query";
import {
  AlertTriangle,
  CheckCircle2,
  CircleAlert,
  GitPullRequest,
  Inbox as InboxIcon,
  MessageSquare,
  ShieldCheck,
} from "lucide-react";
import Link from "next/link";
import { useMemo, useState } from "react";
import { getInbox, type InboxItem } from "@/lib/api";
import { Sidebar } from "./sidebar";

function ItemIcon({ item }: { item: InboxItem }) {
  if (item.kind === "pull_request_feedback") return <MessageSquare size={17} />;
  if (item.kind === "execution_completed") return <GitPullRequest size={17} />;
  if (item.severity === "error") return <CircleAlert size={17} />;
  if (item.severity === "warning") return <ShieldCheck size={17} />;
  return <CheckCircle2 size={17} />;
}

export function Inbox() {
  const [filter, setFilter] = useState("actionable");
  const inbox = useQuery({
    queryKey: ["inbox"],
    queryFn: getInbox,
    refetchInterval: 15000,
  });
  const items = useMemo(() => {
    const all = inbox.data ?? [];
    if (filter === "all") return all;
    if (filter === "failures") return all.filter((item) => item.severity === "error");
    if (filter === "feedback") return all.filter((item) => item.kind === "pull_request_feedback");
    return all.filter((item) => item.severity !== "success");
  }, [filter, inbox.data]);

  return (
    <div className="app-shell">
      <Sidebar />
      <main className="main-content">
        <header className="topbar">
          <div>
            <div className="breadcrumbs">Operations / Inbox</div>
            <h1>Needs your attention</h1>
          </div>
          <span className="status-pill">{items.length} items</span>
        </header>
        <div className="page-container narrow operations-page">
          <section className="filter-bar">
            {[
              ["actionable", "Actionable"],
              ["feedback", "PR feedback"],
              ["failures", "Failures"],
              ["all", "All activity"],
            ].map(([value, label]) => (
              <button
                key={value}
                className={filter === value ? "button primary" : "button secondary"}
                onClick={() => setFilter(value)}
              >
                {label}
              </button>
            ))}
          </section>
          <section className="inbox-list">
            {inbox.isLoading ? <div className="empty-card">Loading inbox…</div> : null}
            {inbox.error ? <div className="empty-card error-text">{inbox.error.message}</div> : null}
            {!inbox.isLoading && items.length === 0 ? (
              <div className="empty-card">
                <InboxIcon size={28} />
                <h3>You’re all caught up</h3>
                <p>Approvals, failures, and pull-request feedback will appear here.</p>
              </div>
            ) : null}
            {items.map((item) => (
              <Link className={`inbox-item ${item.severity}`} href={item.action_url} key={item.id}>
                <span className="inbox-item-icon"><ItemIcon item={item} /></span>
                <span className="inbox-item-content">
                  <strong>{item.title}</strong>
                  <p>{item.description}</p>
                  <small>
                    {item.kind.replaceAll("_", " ")} · {new Date(item.created_at).toLocaleString()}
                  </small>
                </span>
                {item.severity === "error" ? <AlertTriangle size={15} /> : null}
              </Link>
            ))}
          </section>
        </div>
      </main>
    </div>
  );
}
