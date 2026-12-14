"use client";

import type { ReactNode, TouchEventHandler } from "react";

export type AppFrameNavItem = { id: string; label: string };

export function AppFrame({
  userLabel,
  userSubLabel,
  activeNav,
  navItems,
  onNavigate,
  onNewAction,
  newActionLabel,
  header,
  children,
  preview,
  overlay,
  onTouchStart,
  onTouchEnd,
}: {
  userLabel: string;
  userSubLabel: string;
  activeNav: string;
  navItems: AppFrameNavItem[];
  onNavigate: (id: string) => void;
  onNewAction: () => void;
  newActionLabel: string;
  header: ReactNode;
  children: ReactNode;
  preview: ReactNode;
  overlay?: ReactNode;
  onTouchStart?: TouchEventHandler<HTMLDivElement>;
  onTouchEnd?: TouchEventHandler<HTMLDivElement>;
}) {
  return (
    <div onTouchStart={onTouchStart} onTouchEnd={onTouchEnd} className="harmonia-app-layout" style={{ position: "fixed", inset: 0, width: "100%", height: "100dvh", display: "flex", flexDirection: "row", minHeight: 0, overflow: "hidden", overscrollBehavior: "none", touchAction: "pan-y" }}>
      <aside className="desktop-nav" aria-label="Navigation principale">
        <div className="desktop-nav-brand"><img src="/brand/harmonia-mark.webp" alt="" /><span>HARMONIA<small>ATLAS • Intelligence in Harmony</small></span></div>
        <div className="desktop-nav-user">{userLabel}<small>{userSubLabel}</small></div>
        {navItems.map((item) => <button key={item.id} type="button" className={activeNav === item.id ? "active" : ""} onClick={() => onNavigate(item.id)}>{item.label}</button>)}
        <button type="button" className="desktop-nav-new" onClick={onNewAction}>＋ {newActionLabel}</button>
      </aside>
      <div className="workspace-center">
        {header}
        <main style={{ flex: 1, minHeight: 0, overflow: "hidden", position: "relative" }}>{children}</main>
      </div>
      <aside className="desktop-work-preview" aria-label="Aperçu du travail">{preview}</aside>
      {overlay}
    </div>
  );
}
