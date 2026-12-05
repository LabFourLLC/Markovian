"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { KeyRound, Plus, Shield, UserPlus } from "lucide-react";
import { useState, type FormEvent } from "react";
import {
  createUser,
  getUsers,
  resetUserPassword,
  updateUser,
  type TeamMember,
} from "@/lib/api";
import { useAuth } from "./auth-provider";
import { Modal } from "./modal";
import { Sidebar } from "./sidebar";

export function TeamSettings() {
  const { user } = useAuth();
  const queryClient = useQueryClient();
  const [showCreate, setShowCreate] = useState(false);
  const [resetTarget, setResetTarget] = useState<TeamMember | null>(null);
  const canManage = user?.role === "owner" || user?.role === "admin";
  const members = useQuery({
    queryKey: ["team-members"],
    queryFn: getUsers,
    enabled: canManage,
  });

  const toggleActive = useMutation({
    mutationFn: (member: TeamMember) =>
      updateUser(member.id, { is_active: !member.is_active }),
    onSuccess: () => queryClient.invalidateQueries({ queryKey: ["team-members"] }),
  });

  return (
    <div className="app-shell">
      <Sidebar />
      <main className="main-content">
        <header className="topbar">
          <div className="breadcrumbs">Settings / Team</div>
          {canManage ? (
            <button className="button primary" onClick={() => setShowCreate(true)}>
              <UserPlus size={16} /> Add team member
            </button>
          ) : null}
        </header>
        <div className="page-container narrow">
          <div className="section-heading">
            <div>
              <p className="eyebrow">Workspace access</p>
              <h2>Team members</h2>
            </div>
          </div>
          {!canManage ? (
            <div className="empty-card">Only workspace owners and admins can manage the team.</div>
          ) : null}
          {members.isLoading ? <div className="empty-card">Loading team…</div> : null}
          {members.data ? (
            <div className="team-table">
              <div className="team-row team-header">
                <span>Member</span><span>Role</span><span>Status</span><span>Actions</span>
              </div>
              {members.data.map((member) => (
                <div className="team-row" key={member.id}>
                  <div className="member-identity">
                    <span className="avatar">{member.display_name.slice(0, 2).toUpperCase()}</span>
                    <div>
                      <strong>{member.display_name}</strong>
                      <small>{member.email}</small>
                    </div>
                  </div>
                  <span className="role-badge"><Shield size={12} /> {member.role}</span>
                  <span className={`member-status ${member.is_active ? "active" : "disabled"}`}>
                    {member.is_active ? "Active" : "Disabled"}
                  </span>
                  <div className="team-actions">
                    <button className="text-button" onClick={() => setResetTarget(member)}>
                      <KeyRound size={13} /> Reset password
                    </button>
                    {member.id !== user?.id ? (
                      <button
                        className="text-button"
                        onClick={() => toggleActive.mutate(member)}
                        disabled={toggleActive.isPending}
                      >
                        {member.is_active ? "Disable" : "Enable"}
                      </button>
                    ) : null}
                  </div>
                </div>
              ))}
            </div>
          ) : null}
        </div>
      </main>
      {showCreate ? (
        <CreateUserDialog
          canCreateAdmin={user?.role === "owner"}
          onClose={() => setShowCreate(false)}
          onCreated={() => {
            setShowCreate(false);
            queryClient.invalidateQueries({ queryKey: ["team-members"] });
          }}
        />
      ) : null}
      {resetTarget ? (
        <ResetPasswordDialog member={resetTarget} onClose={() => setResetTarget(null)} />
      ) : null}
    </div>
  );
}

function CreateUserDialog({
  canCreateAdmin,
  onClose,
  onCreated,
}: {
  canCreateAdmin: boolean;
  onClose: () => void;
  onCreated: () => void;
}) {
  const [email, setEmail] = useState("");
  const [displayName, setDisplayName] = useState("");
  const [password, setPassword] = useState("");
  const [role, setRole] = useState("member");
  const mutation = useMutation({
    mutationFn: () => createUser({ email, password, display_name: displayName, role }),
    onSuccess: onCreated,
  });

  function submit(event: FormEvent) {
    event.preventDefault();
    mutation.mutate();
  }

  return (
    <Modal title="Add team member" onClose={onClose}>
      <form className="form" onSubmit={submit}>
        <label>
          Display name
          <input value={displayName} onChange={(event) => setDisplayName(event.target.value)} required />
        </label>
        <label>
          Email
          <input type="email" value={email} onChange={(event) => setEmail(event.target.value)} required />
        </label>
        <label>
          Temporary password
          <input
            type="password"
            minLength={12}
            value={password}
            onChange={(event) => setPassword(event.target.value)}
            placeholder="At least 12 characters"
            required
          />
        </label>
        <label>
          Role
          <select value={role} onChange={(event) => setRole(event.target.value)}>
            <option value="member">Member</option>
            {canCreateAdmin ? <option value="admin">Admin</option> : null}
          </select>
        </label>
        {mutation.error ? <p className="error-text">{mutation.error.message}</p> : null}
        <footer className="form-actions">
          <button type="button" className="button secondary" onClick={onClose}>Cancel</button>
          <button className="button primary" disabled={mutation.isPending}>
            <Plus size={15} /> {mutation.isPending ? "Creating…" : "Create account"}
          </button>
        </footer>
      </form>
    </Modal>
  );
}

function ResetPasswordDialog({
  member,
  onClose,
}: {
  member: TeamMember;
  onClose: () => void;
}) {
  const [password, setPassword] = useState("");
  const mutation = useMutation({
    mutationFn: () => resetUserPassword(member.id, password),
    onSuccess: onClose,
  });
  return (
    <Modal title={`Reset password for ${member.display_name}`} onClose={onClose}>
      <form
        className="form"
        onSubmit={(event) => {
          event.preventDefault();
          mutation.mutate();
        }}
      >
        <p className="auth-subtitle">
          This signs the user out of existing sessions. Share the temporary password securely.
        </p>
        <label>
          New temporary password
          <input
            type="password"
            minLength={12}
            value={password}
            onChange={(event) => setPassword(event.target.value)}
            required
          />
        </label>
        {mutation.error ? <p className="error-text">{mutation.error.message}</p> : null}
        <footer className="form-actions">
          <button type="button" className="button secondary" onClick={onClose}>Cancel</button>
          <button className="button primary" disabled={mutation.isPending}>
            {mutation.isPending ? "Resetting…" : "Reset password"}
          </button>
        </footer>
      </form>
    </Modal>
  );
}
