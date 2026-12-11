"use client";

import { BackIcon, MenuIcon } from "./icons/Icons";

interface TopBarProps {
  mode: "menu" | "back";
  onAction: () => void;
  title: string;
  subtitle?: string;
  statusLabel?: string;
  rightSlot?: React.ReactNode;
}

export function TopBar({ mode, onAction, title, subtitle, statusLabel, rightSlot }: TopBarProps) {
  return (
    <header
      style={{
        display: "flex",
        alignItems: "center",
        gap: 12,
        padding: "max(16px, env(safe-area-inset-top)) 16px 16px",
        borderBottom: "1px solid var(--border-soft)",
        flex: "0 0 auto",
        position: "relative",
        zIndex: 20,
        background: "var(--bg)",
      }}
    >
      <button onClick={onAction} className="btn-ghost" style={{ padding: 8, borderRadius: "50%" }}>
        {mode === "menu" ? <MenuIcon size={20} /> : <BackIcon size={20} />}
      </button>
<img src="/brand/harmonia-mark.webp" alt="" aria-hidden="true" className="harmonia-header-mark" />
      <div style={{ flex: 1, minWidth: 0, textAlign: "left" }}>
        <div style={{ fontSize: 14.5, fontWeight: 600, whiteSpace: "nowrap", overflow: "hidden", textOverflow: "ellipsis" }}>
          {title}
        </div>
        {subtitle && <div style={{ fontSize: 11.5, color: "var(--text-faint)" }}>{subtitle}</div>}
      </div>
      {statusLabel && <span className="pill pill-accent">{statusLabel}</span>}
      {rightSlot}
      {mode === "menu" && !statusLabel && !rightSlot && <div style={{ width: 36 }} />}
    </header>
  );
}
