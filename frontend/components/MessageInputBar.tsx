"use client";

import { DragEvent, FormEvent, KeyboardEvent, useRef, useState } from "react";
import { CameraIcon, MicIcon, PaperclipIcon, PlusIcon, SendIcon } from "./icons/Icons";

interface MessageInputBarProps {
  value: string;
  onChange: (value: string) => void;
  onSubmit: (files: File[]) => Promise<void>;
  placeholder?: string;
  disabled?: boolean;
}

const ACCEPTED_FILES = ".pdf,.docx,.xlsx,.pptx,.csv,.txt,.md,.json,.jpg,.jpeg,.png,.webp";
const ALLOWED_EXTENSIONS = new Set([
  "pdf", "docx", "xlsx", "pptx", "csv", "txt", "md", "json", "jpg", "jpeg", "png", "webp",
]);
const MAX_FILES = 5;
const MAX_FILE_BYTES = 20 * 1024 * 1024;

export function MessageInputBar({ value, onChange, onSubmit, placeholder, disabled }: MessageInputBarProps) {
  const [files, setFiles] = useState<File[]>([]);
  const [fileError, setFileError] = useState<string | null>(null);
  const [submitting, setSubmitting] = useState(false);
  const [dragging, setDragging] = useState(false);
  const fileInput = useRef<HTMLInputElement>(null);
  const cameraInput = useRef<HTMLInputElement>(null);

  function addFiles(list: FileList | File[] | null) {
    if (!list) return;
    const incoming = Array.from(list);
    const accepted: File[] = [];
    let error: string | null = null;

    for (const file of incoming) {
      const extension = file.name.split(".").pop()?.toLowerCase() || "";
      if (!ALLOWED_EXTENSIONS.has(extension)) {
        error = "Format non pris en charge : " + file.name;
        continue;
      }
      if (file.size <= 0 || file.size > MAX_FILE_BYTES) {
        error = file.name + " doit peser entre 1 octet et 20 Mo.";
        continue;
      }
      accepted.push(file);
    }

    setFiles((current) => {
      const remaining = Math.max(0, MAX_FILES - current.length);
      if (accepted.length > remaining) {
        error = "Vous pouvez joindre au maximum 5 fichiers par message.";
      }
      return [...current, ...accepted.slice(0, remaining)];
    });
    setFileError(error);
  }

  async function submit(event?: FormEvent) {
    event?.preventDefault();
    if ((!value.trim() && files.length === 0) || disabled || submitting) return;

    setSubmitting(true);
    setFileError(null);
    try {
      await onSubmit(files);
      setFiles([]);
    } catch {
      // Le parent affiche l'erreur. Les fichiers restent sélectionnés pour permettre une nouvelle tentative.
    } finally {
      setSubmitting(false);
    }
  }

  function handleKeyDown(event: KeyboardEvent<HTMLTextAreaElement>) {
    if (event.key === "Enter" && !event.shiftKey) {
      event.preventDefault();
      void submit();
    }
  }

  function handleDrop(event: DragEvent<HTMLDivElement>) {
    event.preventDefault();
    setDragging(false);
    if (!disabled && !submitting) addFiles(event.dataTransfer.files);
  }

  return (
    <div
      onDragOver={(event) => { event.preventDefault(); if (!disabled) setDragging(true); }}
      onDragLeave={(event) => {
        if (!event.currentTarget.contains(event.relatedTarget as Node | null)) setDragging(false);
      }}
      onDrop={handleDrop}
      style={{
        borderRadius: 16,
        outline: dragging ? "2px dashed var(--accent-strong)" : "2px solid transparent",
        outlineOffset: 4,
      }}
    >
      {files.length > 0 && (
        <div style={{ display: "flex", flexWrap: "wrap", gap: 7, padding: "0 4px 10px" }}>
          {files.map((file, index) => (
            <div key={file.name + "-" + file.lastModified + "-" + index} style={{
              display: "flex", alignItems: "center", gap: 7, maxWidth: "100%",
              border: "1px solid var(--border)", background: "var(--bg-raised)",
              borderRadius: 10, padding: "6px 9px", fontSize: 11.5, color: "var(--text-muted)"
            }}>
              <PaperclipIcon size={13} />
              <span style={{ maxWidth: 170, overflow: "hidden", textOverflow: "ellipsis", whiteSpace: "nowrap" }}>{file.name}</span>
              <span style={{ color: "var(--text-faint)" }}>{(file.size / 1024 / 1024).toFixed(1)} Mo</span>
              <button type="button" className="btn-ghost" onClick={() => setFiles((current) => current.filter((_, i) => i !== index))} aria-label={"Retirer " + file.name} style={{ padding: 0, lineHeight: 1 }}>×</button>
            </div>
          ))}
        </div>
      )}
      {fileError && <p role="alert" style={{ margin: "0 8px 8px", color: "var(--danger)", fontSize: 12 }}>{fileError}</p>}
      {dragging && <p style={{ margin: "0 8px 8px", color: "var(--accent-strong)", fontSize: 12 }}>Déposez vos fichiers pour les joindre à ATLAS</p>}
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
        <button type="button" className="btn-ghost" title="Ajouter des documents ou images" aria-label="Ajouter des documents ou images" disabled={disabled || submitting || files.length >= MAX_FILES} onClick={() => fileInput.current?.click()} style={{ padding: 8, borderRadius: "50%", color: "var(--text-faint)" }}>
          <PlusIcon size={18} />
        </button>
        <textarea
          value={value}
          onChange={(e) => onChange(e.target.value)}
          onKeyDown={handleKeyDown}
          placeholder={placeholder || "Décrivez une mission ou posez une question…"}
          rows={1}
          aria-label="Message à ATLAS"
          disabled={disabled || submitting}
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
        <button type="button" className="btn-ghost" title="Prendre une photo" aria-label="Prendre une photo" disabled={disabled || submitting || files.length >= MAX_FILES} onClick={() => cameraInput.current?.click()} style={{ padding: 8, borderRadius: "50%", color: "var(--text-faint)" }}>
          <CameraIcon size={17} />
        </button>
        <button type="button" className="btn-ghost" title="Joindre un document ou une image" aria-label="Joindre un document ou une image" disabled={disabled || submitting || files.length >= MAX_FILES} onClick={() => fileInput.current?.click()} style={{ padding: 8, borderRadius: "50%", color: "var(--text-faint)" }}>
          <PaperclipIcon size={17} />
        </button>
        {value.trim() || files.length > 0 ? (
          <button type="submit" className="btn-orb" disabled={disabled || submitting} title="Envoyer">
            <SendIcon size={17} style={{ color: "#fff" }} />
          </button>
        ) : (
          <button type="button" className="btn-orb" disabled title="Saisie vocale — bientôt disponible" style={{ background: "var(--bg-sunken)", border: "1px solid var(--border)", boxShadow: "none" }}>
            <MicIcon size={18} style={{ color: "var(--text-faint)" }} />
          </button>
        )}
      </form>
      <p style={{ margin: "7px 8px 0", fontSize: 10.5, color: "var(--text-faint)" }}>Jusqu’à 5 fichiers · 20 Mo par fichier · PDF, Word, Excel, PowerPoint, CSV, texte et images. Glissez-déposez vos fichiers ici.</p>
    </div>
  );
}
