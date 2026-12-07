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

const storageKey = "control-center-inbox-read";

function loadReadIds(): Set<string> {
  if (typeof window === "undefined") return new Set();
  try {
    return new Set(JSON.parse(window.localStorage.getItem(storageKey) ?? "[]") as string[]);
  } catch {
    return new Set();
  }
}

function ItemIcon({ item }: { item: InboxItem }) {
  if (item.kind === "pull_request_feedback") return <MessageSquare size={17} />;
  if (item.kind === "execution_completed") return <GitPullRequest size={17} />;
  if (item.severity === "error") return <CircleAlert size={17} />;
  if (item.severity === "warning") return <ShieldCheck size={17} />;
  return <CheckCircle2 size={17} />;
}

export function Inbox() {
  const [filter, setFilter] = useState("actionable");
  const [readIds, setReadIds] = useState<Set<string>>(loadReadIds);
  const inbox = useQuery({
    queryKey: ["inbox"],
    queryFn: getInbox,
    refetchInterval: 15000,
  });

  function persist(next: Set<string>) {
    setReadIds(next);
    window.localStorage.setItem(storageKey, JSON.stringify([...next]));
    window.dispatchEvent(new Event("inbox-read-changed"));
  }

  function markRead(id: string) {
    if (readIds.has(id)) return;
    const next = new Set(readIds);
    next.add(id);
    persist(next);
  }

  function markAllRead() {
    persist(new Set((inbox.data ?? []).map((item) => item.id)));
  }

  const items = useMemo(() => {
    const all = inbox.data ?? [];
    if (filter === "all") return all;
    if (filter === "failures") {
      return all.filter((item) => item.severity === "error" && !readIds.has(item.id));
    }
    if (filter === "feedback") {
      return all.filter(
        (item) => item.kind === "pull_request_feedback" && !readIds.has(item.id),
      );
    }
    return all.filter(
      (item) => item.severity !== "success" && !readIds.has(item.id),
    );
  }, [filter, inbox.data, readIds]);

  return (
    <div className="app-shell">
      <Sidebar />
      <main className="main-content">
        <header className="topbar">
          <div>
            <div className="breadcrumbs">Operations / Inbox</div>
            <h1>Needs your attention</h1>
          </div>
          <div className="topbar-actions">
            <span className="status-pill">{items.length} items</span>
            <button className="button secondary" onClick={markAllRead}>
              Mark all read
            </button>
          </div>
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
              <Link
                className={`inbox-item ${item.severity} ${readIds.has(item.id) ? "read" : ""}`}
                href={
                  item.proposal_id
                    ? `${item.action_url}?proposal=${item.proposal_id}`
                    : item.action_url
                }
                key={item.id}
                onClick={() => markRead(item.id)}
              >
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
