"use client";

import {
  Bot,
  CircleGauge,
  Cpu,
  FolderKanban,
  Inbox,
  ListVideo,
  LogOut,
  PlugZap,
  Settings,
} from "lucide-react";
import Link from "next/link";
import { usePathname } from "next/navigation";
import { useEffect, useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { getAgents, getInbox } from "@/lib/api";
import { useAuth } from "./auth-provider";

type NavItem = {
  href: string;
  label: string;
  icon: typeof CircleGauge;
  badge?: number;
};

const sections: Array<{ label: string; items: NavItem[] }> = [
  {
    label: "Work",
    items: [
      { href: "/", label: "Overview", icon: CircleGauge },
      { href: "/projects", label: "Projects", icon: FolderKanban },
    ],
  },
  {
    label: "Operations",
    items: [
      { href: "/runs", label: "Run Center", icon: ListVideo },
      { href: "/inbox", label: "Inbox", icon: Inbox },
    ],
  },
  {
    label: "Configure",
    items: [
      { href: "/settings/integrations", label: "Integrations", icon: PlugZap },
      { href: "/settings/models", label: "Models", icon: Cpu },
      { href: "/settings/users", label: "Team", icon: Settings },
    ],
  },
];

export function Sidebar() {
  const pathname = usePathname();
  const { user, logout } = useAuth();
  const agents = useQuery({ queryKey: ["agents"], queryFn: getAgents });
  const inbox = useQuery({
    queryKey: ["inbox"],
    queryFn: getInbox,
    refetchInterval: 30000,
  });
  const [readIds, setReadIds] = useState<Set<string>>(new Set());
  useEffect(() => {
    function syncReadState() {
      try {
        setReadIds(
          new Set(
            JSON.parse(
              window.localStorage.getItem("control-center-inbox-read") ?? "[]",
            ) as string[],
          ),
        );
      } catch {
        setReadIds(new Set());
      }
    }
    syncReadState();
    window.addEventListener("inbox-read-changed", syncReadState);
    window.addEventListener("storage", syncReadState);
    return () => {
      window.removeEventListener("inbox-read-changed", syncReadState);
      window.removeEventListener("storage", syncReadState);
    };
  }, []);
  const attentionCount =
    inbox.data?.filter(
      (item) => item.severity !== "success" && !readIds.has(item.id),
    ).length ?? 0;
  const initials = user?.display_name
    .split(/\s+/)
    .map((part) => part[0])
    .join("")
    .slice(0, 2)
    .toUpperCase();

  return (
    <aside className="sidebar">
      <Link className="brand" href="/">
        <span className="brand-mark">
          <Bot size={20} />
        </span>
        <span>
          <strong>Control Center</strong>
          <small>Private workspace</small>
        </span>
      </Link>

      <nav className="nav" aria-label="Primary navigation">
        {sections.map((section) => (
          <div className="nav-group" key={section.label}>
            <p className="nav-section-label">{section.label}</p>
            {section.items.map((item) => {
              const Icon = item.icon;
              const active =
                item.href === "/"
                  ? pathname === "/"
                  : pathname === item.href || pathname.startsWith(`${item.href}/`);
              const badge = item.href === "/inbox" ? attentionCount : item.badge;
              return (
                <Link
                  className={`nav-item ${active ? "active" : ""}`}
                  href={item.href}
                  key={item.label}
                  aria-current={active ? "page" : undefined}
                >
                  <Icon size={17} />
                  <span>{item.label}</span>
                  {badge ? <span className="nav-badge">{badge}</span> : null}
                </Link>
              );
            })}
          </div>
        ))}
      </nav>

      <div className="sidebar-section">
        <p className="eyebrow">Agent roles</p>
        {agents.data?.slice(0, 4).map((agent) => (
          <div
            className={`agent-mini ${agent.is_active ? "" : "muted"}`}
            key={agent.id}
            title={agent.description}
          >
            <span className={`status-dot ${agent.is_active ? "online" : ""}`}
            />
            {agent.name}
          </div>
        )) ?? <div className="agent-mini muted">Loading agents…</div>}
      </div>

      <div className="sidebar-footer">
        <div className="user-chip">
          <span className="avatar">{initials || "U"}</span>
          <span className="user-details">
            <strong>{user?.display_name}</strong>
            <small>{user?.role} · {user?.email}</small>
          </span>
          <button
            className="logout-button"
            onClick={() => void logout()}
            aria-label="Sign out"
            title="Sign out"
          >
            <LogOut size={15} />
          </button>
        </div>
      </div>
    </aside>
  );
}