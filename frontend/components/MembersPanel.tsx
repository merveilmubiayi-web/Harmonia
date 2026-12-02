"use client";

import { FormEvent, useEffect, useState } from "react";
import { api, ApiError } from "@/lib/api";
import type { Member, MemberStatus, Role } from "@/lib/types";

const ROLE_OPTIONS: { value: Role; label: string }[] = [
  { value: "member", label: "Membre" },
  { value: "approver", label: "Approbateur" },
  { value: "admin", label: "Administrateur" },
  { value: "owner", label: "Propriétaire" },
];

const STATUS_LABELS: Record<MemberStatus, string> = {
  active: "Actif",
  invited: "Invité(e)",
  suspended: "Suspendu",
};

const STATUS_COLORS: Record<MemberStatus, string> = {
  active: "var(--text-muted)",
  invited: "var(--accent-strong)",
  suspended: "var(--danger)",
};

export function MembersPanel({ orgId }: { orgId: string }) {
  const [members, setMembers] = useState<Member[] | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [email, setEmail] = useState("");
  const [role, setRole] = useState<Role>("member");
  const [inviting, setInviting] = useState(false);

  async function refresh() {
    try {
      setMembers(await api.listMembers(orgId));
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Chargement impossible.");
    }
  }

  useEffect(() => {
    refresh();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [orgId]);

  async function handleInvite(event: FormEvent) {
    event.preventDefault();
    if (!email.trim() || inviting) return;
    setInviting(true);
    setError(null);
    try {
      await api.addMember(orgId, email.trim(), role);
      setEmail("");
      await refresh();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Ajout impossible.");
    } finally {
      setInviting(false);
    }
  }

  async function changeRole(userId: string, newRole: Role) {
    setError(null);
    try {
      await api.updateMember(orgId, userId, { role: newRole });
      await refresh();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Modification impossible.");
    }
  }

  async function toggleSuspend(member: Member) {
    setError(null);
    try {
      await api.updateMember(orgId, member.user_id, {
        status: member.status === "suspended" ? "active" : "suspended",
      });
      await refresh();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Modification impossible.");
    }
  }

  return (
    <div style={{ padding: 24, maxWidth: 760, display: "flex", flexDirection: "column", gap: 16 }}>
      <h2 style={{ fontSize: 20 }}>Membres de l&rsquo;organisation</h2>
      {error && <div className="error-banner">{error}</div>}

      <form onSubmit={handleInvite} className="card" style={{ display: "flex", gap: 10, flexWrap: "wrap" }}>
        <input
          type="email"
          placeholder="E-mail à inviter"
          value={email}
          onChange={(e) => setEmail(e.target.value)}
          style={{
            flex: "1 1 220px",
            background: "var(--bg-sunken)",
            border: "1px solid var(--border)",
            borderRadius: 6,
            padding: "10px 12px",
          }}
        />
        <select
          value={role}
          onChange={(e) => setRole(e.target.value as Role)}
          style={{ background: "var(--bg-sunken)", border: "1px solid var(--border)", borderRadius: 6, padding: "10px 12px" }}
        >
          {ROLE_OPTIONS.map((opt) => (
            <option key={opt.value} value={opt.value}>
              {opt.label}
            </option>
          ))}
        </select>
        <button type="submit" className="btn btn-primary" disabled={inviting || !email.trim()}>
          Inviter
        </button>
      </form>
      <p style={{ color: "var(--text-faint)", fontSize: 12.5, marginTop: -8 }}>
        Si l&rsquo;adresse n&rsquo;a pas encore de compte, une invitation par e-mail lui est envoyée ; elle
        apparaîtra ici comme « Invité(e) » jusqu&rsquo;à sa première connexion.
      </p>

      {members === null ? (
        <p style={{ color: "var(--text-muted)" }}>Chargement…</p>
      ) : (
        <div style={{ display: "flex", flexDirection: "column", gap: 10 }}>
          {members.map((m) => (
            <div
              key={m.user_id}
              className="card"
              style={{ display: "flex", alignItems: "center", justifyContent: "space-between", gap: 10, flexWrap: "wrap" }}
            >
              <div>
                <div style={{ fontWeight: 500 }}>{m.email}</div>
                <div style={{ fontSize: 12.5, color: STATUS_COLORS[m.status] }}>{STATUS_LABELS[m.status]}</div>
              </div>
              <div style={{ display: "flex", gap: 8, alignItems: "center" }}>
                <select
                  value={m.role}
                  onChange={(e) => changeRole(m.user_id, e.target.value as Role)}
                  style={{ background: "var(--bg-sunken)", border: "1px solid var(--border)", borderRadius: 6, padding: "6px 10px" }}
                >
                  {ROLE_OPTIONS.map((opt) => (
                    <option key={opt.value} value={opt.value}>
                      {opt.label}
                    </option>
                  ))}
                </select>
                <button className="btn btn-ghost" onClick={() => toggleSuspend(m)} style={{ fontSize: 13 }}>
                  {m.status === "suspended" ? "Réactiver" : "Suspendre"}
                </button>
              </div>
            </div>
          ))}
        </div>
      )}
    </div>
  );
}
