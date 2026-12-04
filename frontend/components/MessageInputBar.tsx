"use client";

import { FormEvent, KeyboardEvent } from "react";
import { CameraIcon, MicIcon, PaperclipIcon, PlusIcon, SendIcon } from "./icons/Icons";

interface MessageInputBarProps {
  value: string;
  onChange: (value: string) => void;
  onSubmit: () => void;
  placeholder?: string;
  disabled?: boolean;
}

export function MessageInputBar({ value, onChange, onSubmit, placeholder, disabled }: MessageInputBarProps) {
  function handleSubmit(event: FormEvent) {
    event.preventDefault();
    if (!value.trim() || disabled) return;
    onSubmit();
  }

  function handleKeyDown(event: KeyboardEvent<HTMLTextAreaElement>) {
    if (event.key === "Enter" && !event.shiftKey) {
      event.preventDefault();
      if (value.trim() && !disabled) onSubmit();
    }
  }

  return (
    <form
      onSubmit={handleSubmit}
      style={{
        display: "flex",
        alignItems: "flex-end",
        gap: 8,
        background: "var(--bg-raised)",
        border: "1px solid var(--border)",
        borderRadius: 26,
        padding: "8px 8px 8px 14px",
      }}
    >
      <button type="button" className="btn-ghost" title="Joindre" style={{ padding: 8, borderRadius: "50%", color: "var(--text-faint)" }}>
        <PlusIcon size={18} />
      </button>
      <textarea
        value={value}
        onChange={(e) => onChange(e.target.value)}
        onKeyDown={handleKeyDown}
        placeholder={placeholder || "Décrivez une mission ou posez une question…"}
        rows={1}
        style={{
          flex: 1,
          resize: "none",
          background: "transparent",
          border: 0,
          outline: 0,
          padding: "8px 0",
          maxHeight: 120,
          fontSize: 14.5,
        }}
      />
      <button type="button" className="btn-ghost" title="Appareil photo" style={{ padding: 8, borderRadius: "50%", color: "var(--text-faint)" }}>
        <CameraIcon size={17} />
      </button>
      <button type="button" className="btn-ghost" title="Joindre un fichier" style={{ padding: 8, borderRadius: "50%", color: "var(--text-faint)" }}>
        <PaperclipIcon size={17} />
      </button>
      {value.trim() ? (
        <button type="submit" className="btn-orb" disabled={disabled} title="Envoyer">
          <SendIcon size={17} style={{ color: "#fff" }} />
        </button>
      ) : (
        <button
          type="button"
          className="btn-orb"
          disabled
          title="Saisie vocale — bientôt disponible"
          style={{ background: "var(--bg-sunken)", border: "1px solid var(--border)", boxShadow: "none" }}
        >
          <MicIcon size={18} style={{ color: "var(--text-faint)" }} />
        </button>
      )}
    </form>
  );
}
