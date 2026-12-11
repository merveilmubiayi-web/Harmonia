"use client";

import { DragEvent, FormEvent, KeyboardEvent, useRef, useState } from "react";
import { CameraIcon, MicIcon, PaperclipIcon, PlusIcon, SendIcon } from "./icons/Icons";
import { api, ApiError } from "@/lib/api";

interface MessageInputBarProps {
  value: string;
  onChange: (value: string) => void;
  onSubmit: (files: File[]) => Promise<void>;
  placeholder?: string;
  disabled?: boolean;
  sending?: boolean;
  onStop?: () => void;
  stopDisabled?: boolean;
  modelLabel?: string;
  onOpenModels?: () => void;
}

const ACCEPTED_FILES = ".pdf,.docx,.xlsx,.pptx,.csv,.txt,.md,.json,.jpg,.jpeg,.png,.webp";
const ALLOWED_EXTENSIONS = new Set(["pdf", "docx", "xlsx", "pptx", "csv", "txt", "md", "json", "jpg", "jpeg", "png", "webp"]);
const MAX_FILES = 5;
const MAX_FILE_BYTES = 20 * 1024 * 1024;

export function MessageInputBar({ value, onChange, onSubmit, placeholder, disabled, sending = false, onStop, stopDisabled = false, modelLabel = "Automatique", onOpenModels }: MessageInputBarProps) {
  const [files, setFiles] = useState<File[]>([]);
  const [fileError, setFileError] = useState<string | null>(null);
  const [submitting, setSubmitting] = useState(false);
  const [dragging, setDragging] = useState(false);
  const [recording, setRecording] = useState(false);
  const [transcribing, setTranscribing] = useState(false);
  const [voiceError, setVoiceError] = useState("");
  const fileInput = useRef<HTMLInputElement>(null);
  const cameraInput = useRef<HTMLInputElement>(null);
  const recorder = useRef<MediaRecorder | null>(null);
  const stream = useRef<MediaStream | null>(null);
  const chunks = useRef<Blob[]>([]);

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
      if (accepted.length > remaining) error = "Vous pouvez joindre au maximum 5 fichiers par message.";
      return [...current, ...accepted.slice(0, remaining)];
    });
    setFileError(error);
  }

  async function submit(event?: FormEvent): Promise<void> {
    event?.preventDefault();
    if ((!value.trim() && files.length === 0) || disabled || sending || recording || transcribing || submitting) return;
    setSubmitting(true);
    setFileError(null);
    try {
      await onSubmit(files);
      setFiles([]);
    } catch {
      // Le parent affiche l'erreur ; texte et fichiers restent disponibles pour réessayer.
    } finally {
      setSubmitting(false);
    }
  }

  function handleDrop(event: DragEvent<HTMLDivElement>) {
    event.preventDefault();
    setDragging(false);
    if (!disabled && !sending && !submitting) addFiles(event.dataTransfer.files);
  }

  async function startRecording() {
    setVoiceError("");
    if (!navigator.mediaDevices?.getUserMedia || typeof MediaRecorder === "undefined") {
      setVoiceError("L'enregistrement audio n'est pas pris en charge par ce navigateur. Mets Safari ou Chrome à jour.");
      return;
    }
    try {
      const audioStream = await navigator.mediaDevices.getUserMedia({ audio: { echoCancellation: true, noiseSuppression: true, autoGainControl: true } });
      stream.current = audioStream;
      const preferred = ["audio/webm;codecs=opus", "audio/mp4", "audio/webm", "audio/ogg;codecs=opus"];
      const mimeType = preferred.find((type) => MediaRecorder.isTypeSupported(type));
      const mediaRecorder = mimeType ? new MediaRecorder(audioStream, { mimeType }) : new MediaRecorder(audioStream);
      chunks.current = [];
      mediaRecorder.ondataavailable = (event) => { if (event.data.size) chunks.current.push(event.data); };
      mediaRecorder.onerror = () => {
        setVoiceError("Une erreur est survenue pendant l'enregistrement.");
        audioStream.getTracks().forEach((track) => track.stop());
        setRecording(false);
      };
      mediaRecorder.onstop = async () => {
        audioStream.getTracks().forEach((track) => track.stop());
        stream.current = null;
        const blob = new Blob(chunks.current, { type: mediaRecorder.mimeType || "audio/webm" });
        if (!blob.size) { setVoiceError("Aucune voix n'a été enregistrée."); setRecording(false); return; }
        setRecording(false);
        setTranscribing(true);
        try {
          const result = await api.transcribeAudio(blob);
          onChange(value.trim() ? value.trim() + " " + result.text : result.text);
        } catch (error) {
          setVoiceError(error instanceof ApiError ? error.message : "Transcription impossible. Réessaie.");
        } finally {
          setTranscribing(false);
        }
      };
      recorder.current = mediaRecorder;
      mediaRecorder.start(250);
      setRecording(true);
    } catch (error) {
      const name = error instanceof DOMException ? error.name : "";
      setVoiceError(name === "NotAllowedError" ? "Autorise l'accès au microphone dans les réglages du navigateur." : "Impossible d'accéder au microphone. Vérifie qu'il est connecté et autorisé.");
    }
  }

  function stopRecording() {
    if (recorder.current?.state === "recording") recorder.current.stop();
  }

  return (
    <div
      onDragOver={(event) => { event.preventDefault(); if (!disabled && !sending) setDragging(true); }}
      onDragLeave={(event) => {
        if (!event.currentTarget.contains(event.relatedTarget as Node | null)) setDragging(false);
      }}
      onDrop={handleDrop}
      style={{ borderRadius: 16, outline: dragging ? "2px dashed var(--accent-strong)" : "2px solid transparent", outlineOffset: 4 }}
    >
      {files.length > 0 && <div style={{ display: "flex", flexWrap: "wrap", gap: 7, padding: "0 4px 10px" }}>
        {files.map((file, index) => <div key={`${file.name}-${file.lastModified}-${index}`} style={{ display: "flex", alignItems: "center", gap: 7, maxWidth: "100%", border: "1px solid var(--border)", background: "var(--bg-raised)", borderRadius: 10, padding: "6px 9px", fontSize: 11.5, color: "var(--text-muted)" }}>
          <PaperclipIcon size={13} /><span style={{ maxWidth: 170, overflow: "hidden", textOverflow: "ellipsis", whiteSpace: "nowrap" }}>{file.name}</span>
          <span style={{ color: "var(--text-faint)" }}>{(file.size / 1024 / 1024).toFixed(1)} Mo</span>
          <button type="button" className="btn-ghost" onClick={() => setFiles((current) => current.filter((_, i) => i !== index))} aria-label={`Retirer ${file.name}`} style={{ padding: 0, lineHeight: 1 }}>×</button>
        </div>)}
      </div>}
      {fileError && <p role="alert" style={{ margin: "0 8px 8px", color: "var(--danger)", fontSize: 12 }}>{fileError}</p>}
      {dragging && <p style={{ margin: "0 8px 8px", color: "var(--accent-strong)", fontSize: 12 }}>Déposez vos fichiers pour les joindre à ATLAS</p>}
      <form onSubmit={submit} style={{ display: "flex", flexDirection: "column", gap: 6, background: "var(--bg-raised)", border: "1px solid var(--border)", borderRadius: 26, padding: "12px 12px 9px" }}>
        <input ref={fileInput} type="file" accept={ACCEPTED_FILES + ",.jpg,.jpeg,.png,.webp"} multiple hidden onChange={(e) => { addFiles(e.currentTarget.files); e.currentTarget.value = ""; }} />
        <input ref={cameraInput} type="file" accept="image/*" capture="environment" hidden onChange={(e) => { addFiles(e.currentTarget.files); e.currentTarget.value = ""; }} />
        <textarea value={value} onChange={(e) => onChange(e.target.value)} onKeyDown={(event: KeyboardEvent<HTMLTextAreaElement>) => { if (event.key === "Enter" && !event.shiftKey) { event.preventDefault(); submit(); } }} placeholder={placeholder || "Demander à Harmonia…"} rows={1} aria-label="Message à ATLAS" style={{ width: "100%", minWidth: 0, resize: "none", background: "transparent", border: 0, outline: 0, padding: "5px 2px 12px", maxHeight: 120, fontSize: 16 }} />
        <div style={{ display: "flex", alignItems: "center", gap: 8 }}>
          <button type="button" className="btn-ghost" title="Ajouter des documents ou images" aria-label="Ajouter des documents ou images" disabled={disabled || sending || submitting || files.length >= 5} onClick={() => fileInput.current?.click()} style={{ width: 42, height: 42, padding: 8, borderRadius: "50%", color: "var(--text-faint)", background: "var(--bg-sunken)" }}><PlusIcon size={22} /></button>
          <button type="button" onClick={onOpenModels} disabled={!onOpenModels || sending} aria-label="Choisir un modèle IA" style={{ display: "flex", alignItems: "center", gap: 7, minWidth: 0, maxWidth: "58%", border: "0", borderRadius: 999, padding: "10px 14px", background: "var(--bg-sunken)", color: "var(--text)", fontSize: 13, fontWeight: 600 }}>
            <span style={{ overflow: "hidden", textOverflow: "ellipsis", whiteSpace: "nowrap" }}>{modelLabel}</span><span aria-hidden="true" style={{ color: "var(--text-faint)" }}>⌄</span>
          </button>
          <span style={{ flex: 1 }} />
          <button type="button" className="btn-ghost" title={recording ? "Arrêter l'enregistrement" : "Dicter un message"} aria-label={recording ? "Arrêter l'enregistrement" : "Dicter un message"} disabled={disabled || sending || transcribing} onClick={recording ? stopRecording : () => void startRecording()} style={{ width: 42, height: 42, padding: 8, borderRadius: "50%", color: recording ? "var(--danger, #dc5555)" : "var(--text)", background: recording ? "rgba(220,85,85,.12)" : "var(--bg-sunken)" }}>
            {recording ? <span style={{ display: "block", width: 13, height: 13, borderRadius: 3, background: "currentColor" }} /> : <MicIcon size={20} />}
          </button>
          {sending ? <button type="button" className="btn-orb" onClick={onStop} disabled={stopDisabled} title="Interrompre la mission" aria-label="Interrompre la mission" style={{ background: "var(--danger, #dc5555)", boxShadow: "none", width: 42, height: 42, minWidth: 42, display: "grid", placeItems: "center" }}><span style={{ width: 11, height: 11, borderRadius: 2, background: "#fff", display: "block" }} /></button>
          : value.trim() || files.length > 0 ? <button type="submit" className="btn-orb" disabled={disabled || transcribing || recording} title="Envoyer"><SendIcon size={18} style={{ color: "#fff" }} /></button>
          : <button type="button" className="btn-orb" disabled title={transcribing ? "Transcription en cours" : "Saisir un message vocal"} style={{ background: "var(--bg-sunken)", border: "1px solid var(--border)", boxShadow: "none", width: 42, height: 42, minWidth: 42 }}>{transcribing ? <span style={{ fontSize: 10 }}>…</span> : <MicIcon size={19} style={{ color: "var(--text-faint)" }} />}</button>}
        </div>
      </form>
      {(voiceError || recording || transcribing) && <p role="status" style={{ margin: "7px 8px 0", fontSize: 11, color: voiceError ? "var(--danger, #dc5555)" : "var(--accent-strong)" }}>{voiceError || (recording ? "Enregistrement en cours… Appuie de nouveau sur le micro pour terminer." : "Transcription de ta voix…")}</p>}
      {!voiceError && !recording && !transcribing && <p style={{ margin: "7px 8px 0", fontSize: 10.5, color: "var(--text-faint)" }}>Jusqu’à 5 fichiers · 20 Mo par fichier · PDF, Word, Excel, PowerPoint, CSV, texte et images</p>}
    </div>
  );
}
