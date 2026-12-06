"use client";

import { FormEvent, KeyboardEvent, useRef, useState } from "react";
import { CameraIcon, MicIcon, PaperclipIcon, PlusIcon, SendIcon } from "./icons/Icons";

interface MessageInputBarProps {
  value: string;
  onChange: (value: string) => void;
  onSubmit: (files: File[]) => void;
  placeholder?: string;
  disabled?: boolean;
  sending?: boolean;
  onStop?: () => void;
  stopDisabled?: boolean;
}

const ACCEPTED_FILES = ".pdf,.docx,.xlsx,.pptx,.csv,.txt,.md,.json";

export function MessageInputBar({ value, onChange, onSubmit, placeholder, disabled, sending = false, onStop, stopDisabled = false }: MessageInputBarProps) {
  const [files, setFiles] = useState<File[]>([]);
  const fileInput = useRef<HTMLInputElement>(null);
  const cameraInput = useRef<HTMLInputElement>(null);

  function addFiles(list: FileList | null) {
    if (!list) return;
    setFiles((current) => [...current, ...Array.from(list)].slice(0, 5));
  }

  function submit(event?: FormEvent) {
    event?.preventDefault();
    if ((!value.trim() && files.length === 0) || disabled) return;
    const pending = files;
    setFiles([]);
    onSubmit(pending);
  }

  function handleKeyDown(event: KeyboardEvent<HTMLTextAreaElement>) {
    if (event.key === "Enter" && !event.shiftKey) {
      event.preventDefault();
      submit();
    }
  }

  return (
    <div>
      {files.length > 0 && (
        <div style={{ display: "flex", flexWrap: "wrap", gap: 7, padding: "0 4px 10px" }}>
          {files.map((file, index) => (
            <div key={`${file.name}-${file.lastModified}-${index}`} style={{
              display: "flex", alignItems: "center", gap: 7, maxWidth: "100%",
              border: "1px solid var(--border)", background: "var(--bg-raised)",
              borderRadius: 10, padding: "6px 9px", fontSize: 11.5, color: "var(--text-muted)"
            }}>
              <PaperclipIcon size={13} />
              <span style={{ maxWidth: 170, overflow: "hidden", textOverflow: "ellipsis", whiteSpace: "nowrap" }}>{file.name}</span>
              <span style={{ color: "var(--text-faint)" }}>{(file.size / 1024 / 1024).toFixed(1)} Mo</span>
              <button type="button" className="btn-ghost" onClick={() => setFiles((current) => current.filter((_, i) => i !== index))} aria-label={`Retirer ${file.name}`} style={{ padding: 0, lineHeight: 1 }}>×</button>
            </div>
          ))}
        </div>
      )}
      <form
        onSubmit={submit}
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
        <input ref={fileInput} type="file" accept={ACCEPTED_FILES} multiple hidden onChange={(e) => { addFiles(e.currentTarget.files); e.currentTarget.value = ""; }} />
        <input ref={cameraInput} type="file" accept="image/*" capture="environment" hidden onChange={(e) => { addFiles(e.currentTarget.files); e.currentTarget.value = ""; }} />
        <button type="button" className="btn-ghost" title="Ajouter des documents" aria-label="Ajouter des documents" disabled={disabled || files.length >= 5} onClick={() => fileInput.current?.click()} style={{ padding: 8, borderRadius: "50%", color: "var(--text-faint)" }}>
          <PlusIcon size={18} />
        </button>
        <textarea
          value={value}
          onChange={(e) => onChange(e.target.value)}
          onKeyDown={handleKeyDown}
          placeholder={placeholder || "Décrivez une mission ou posez une question…"}
          rows={1}
          aria-label="Message à ATLAS"
          style={{
            flex: 1,
            minWidth: 0,
            resize: "none",
            background: "transparent",
            border: 0,
            outline: 0,
            padding: "8px 0",
            maxHeight: 120,
            fontSize: 14.5,
          }}
        />
        <button type="button" className="btn-ghost" title="Prendre une photo" aria-label="Prendre une photo" disabled={disabled || files.length >= 5} onClick={() => cameraInput.current?.click()} style={{ padding: 8, borderRadius: "50%", color: "var(--text-faint)" }}>
          <CameraIcon size={17} />
        </button>
        <button type="button" className="btn-ghost" title="Joindre un document" aria-label="Joindre un document" disabled={disabled || files.length >= 5} onClick={() => fileInput.current?.click()} style={{ padding: 8, borderRadius: "50%", color: "var(--text-faint)" }}>
          <PaperclipIcon size={17} />
        </button>
        {sending ? (
          <button
            type="button"
            className="btn-orb"
            onClick={onStop}
            disabled={stopDisabled}
            title="Interrompre la mission"
            aria-label="Interrompre la mission"
            style={{ background: "var(--danger, #dc5555)", boxShadow: "none", width: 38, height: 38, minWidth: 38, display: "grid", placeItems: "center" }}
          >
            <span style={{ width: 11, height: 11, borderRadius: 2, background: "#fff", display: "block" }} />
          </button>
        ) : value.trim() || files.length > 0 ? (
          <button type="submit" className="btn-orb" disabled={disabled} title="Envoyer">
            <SendIcon size={17} style={{ color: "#fff" }} />
          </button>
        ) : (
          <button type="button" className="btn-orb" disabled title="Saisie vocale — bientôt disponible" style={{ background: "var(--bg-sunken)", border: "1px solid var(--border)", boxShadow: "none" }}>
            <MicIcon size={18} style={{ color: "var(--text-faint)" }} />
          </button>
        )}
      </form>
      <p style={{ margin: "7px 8px 0", fontSize: 10.5, color: "var(--text-faint)" }}>Jusqu’à 5 fichiers · 20 Mo par fichier · PDF, Word, Excel, PowerPoint, CSV et texte</p>
    </div>
  );
}
