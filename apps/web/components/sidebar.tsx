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
  SquareCheckBig,
} from "lucide-react";
import Link from "next/link";
import { usePathname } from "next/navigation";
import { useAuth } from "./auth-provider";

const nav = [
  { href: "/", label: "Overview", icon: CircleGauge },
  { href: "/projects", label: "Projects", icon: FolderKanban },
  { href: "/#work", label: "My work", icon: SquareCheckBig },
  { href: "/runs", label: "Run Center", icon: ListVideo },
  { href: "/inbox", label: "Inbox", icon: Inbox },
  { href: "/settings/integrations", label: "Integrations", icon: PlugZap },
  { href: "/settings/models", label: "Models", icon: Cpu },
  { href: "/settings/users", label: "Team", icon: Settings },
];

export function Sidebar() {
  const pathname = usePathname();
  const { user, logout } = useAuth();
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

      <nav className="nav">
        {nav.map((item) => {
          const Icon = item.icon;
          const active =
            item.href === "/"
              ? pathname === "/"
              : pathname === item.href || pathname.startsWith(`${item.href}/`);
          return (
            <Link className={`nav-item ${active ? "active" : ""}`} href={item.href} key={item.label}>
              <Icon size={17} />
              {item.label}
            </Link>
          );
        })}
      </nav>

      <div className="sidebar-section">
        <p className="eyebrow">Agent roles</p>
        <div className="agent-mini">
          <span className="status-dot online" />
          Project Planner
        </div>        <div className="agent-mini muted">
          <span className="status-dot" />
          Software Engineer
        </div>
        <div className="agent-mini muted">
          <span className="status-dot" />
          Experimenter
        </div>
      </div>

      <div className="sidebar-footer">
        <Link className="nav-item" href="/#settings">
          <Settings size={17} /> Settings
        </Link>
        <div className="user-chip">
          <span className="avatar">{initials || "U"}</span>
          <span className="user-details">
            <strong>{user?.display_name}</strong>
            <small>{user?.role} · {user?.email}</small>
          </span>
          <button className="logout-button" onClick={() => logout()} aria-label="Sign out">
            <LogOut size={15} />
          </button>
        </div>
      </div>
    </aside>
  );
}
