"use client";

import { FormEvent, KeyboardEvent, useRef, useState } from "react";
import { CameraIcon, MicIcon, PaperclipIcon, PlusIcon, SendIcon } from "./icons/Icons";
import { api, ApiError } from "@/lib/api";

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
  const [recording, setRecording] = useState(false);
  const [transcribing, setTranscribing] = useState(false);
  const [voiceError, setVoiceError] = useState("");
  const fileInput = useRef<HTMLInputElement>(null);
  const cameraInput = useRef<HTMLInputElement>(null);
  const recorder = useRef<MediaRecorder | null>(null);
  const stream = useRef<MediaStream | null>(null);
  const chunks = useRef<Blob[]>([]);

  function addFiles(list: FileList | null) {
    if (!list) return;
    setFiles((current) => [...current, ...Array.from(list)].slice(0, 5));
  }

  function submit(event?: FormEvent) {
    event?.preventDefault();
    if ((!value.trim() && files.length === 0) || disabled || recording || transcribing) return;
    const pending = files;
    setFiles([]);
    onSubmit(pending);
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
    <div>
      {files.length > 0 && <div style={{ display: "flex", flexWrap: "wrap", gap: 7, padding: "0 4px 10px" }}>
        {files.map((file, index) => <div key={`${file.name}-${file.lastModified}-${index}`} style={{ display: "flex", alignItems: "center", gap: 7, maxWidth: "100%", border: "1px solid var(--border)", background: "var(--bg-raised)", borderRadius: 10, padding: "6px 9px", fontSize: 11.5, color: "var(--text-muted)" }}>
          <PaperclipIcon size={13} /><span style={{ maxWidth: 170, overflow: "hidden", textOverflow: "ellipsis", whiteSpace: "nowrap" }}>{file.name}</span>
          <span style={{ color: "var(--text-faint)" }}>{(file.size / 1024 / 1024).toFixed(1)} Mo</span>
          <button type="button" className="btn-ghost" onClick={() => setFiles((current) => current.filter((_, i) => i !== index))} aria-label={`Retirer ${file.name}`} style={{ padding: 0, lineHeight: 1 }}>×</button>
        </div>)}
      </div>}
      <form onSubmit={submit} style={{ display: "flex", alignItems: "flex-end", gap: 8, background: "var(--bg-raised)", border: "1px solid var(--border)", borderRadius: 26, padding: "8px 8px 8px 14px" }}>
        <input ref={fileInput} type="file" accept={ACCEPTED_FILES} multiple hidden onChange={(e) => { addFiles(e.currentTarget.files); e.currentTarget.value = ""; }} />
        <input ref={cameraInput} type="file" accept="image/*" capture="environment" hidden onChange={(e) => { addFiles(e.currentTarget.files); e.currentTarget.value = ""; }} />
        <button type="button" className="btn-ghost" title="Ajouter des documents" aria-label="Ajouter des documents" disabled={disabled || files.length >= 5} onClick={() => fileInput.current?.click()} style={{ padding: 8, borderRadius: "50%", color: "var(--text-faint)" }}><PlusIcon size={18} /></button>
        <textarea value={value} onChange={(e) => onChange(e.target.value)} onKeyDown={(event: KeyboardEvent<HTMLTextAreaElement>) => { if (event.key === "Enter" && !event.shiftKey) { event.preventDefault(); submit(); } }} placeholder={placeholder || "Décrivez une mission ou posez une question…"} rows={1} aria-label="Message à ATLAS" style={{ flex: 1, minWidth: 0, resize: "none", background: "transparent", border: 0, outline: 0, padding: "8px 0", maxHeight: 120, fontSize: 14.5 }} />
        <button type="button" className="btn-ghost" title="Prendre une photo" aria-label="Prendre une photo" disabled={disabled || files.length >= 5} onClick={() => cameraInput.current?.click()} style={{ padding: 8, borderRadius: "50%", color: "var(--text-faint)" }}><CameraIcon size={17} /></button>
        <button type="button" className="btn-ghost" title="Joindre un document" aria-label="Joindre un document" disabled={disabled || files.length >= 5} onClick={() => fileInput.current?.click()} style={{ padding: 8, borderRadius: "50%", color: "var(--text-faint)" }}><PaperclipIcon size={17} /></button>
        <button type="button" className="btn-ghost" title={recording ? "Arrêter l'enregistrement" : "Dicter un message"} aria-label={recording ? "Arrêter l'enregistrement" : "Dicter un message"} disabled={disabled || sending || transcribing} onClick={recording ? stopRecording : () => void startRecording()} style={{ padding: 8, borderRadius: "50%", color: recording ? "var(--danger, #dc5555)" : "var(--accent-strong)", background: recording ? "rgba(220,85,85,.12)" : "transparent" }}>
          {recording ? <span style={{ display: "block", width: 13, height: 13, borderRadius: 3, background: "currentColor" }} /> : <MicIcon size={18} />}
        </button>
        {sending ? <button type="button" className="btn-orb" onClick={onStop} disabled={stopDisabled} title="Interrompre la mission" aria-label="Interrompre la mission" style={{ background: "var(--danger, #dc5555)", boxShadow: "none", width: 38, height: 38, minWidth: 38, display: "grid", placeItems: "center" }}><span style={{ width: 11, height: 11, borderRadius: 2, background: "#fff", display: "block" }} /></button>
        : value.trim() || files.length > 0 ? <button type="submit" className="btn-orb" disabled={disabled || transcribing || recording} title="Envoyer"><SendIcon size={17} style={{ color: "#fff" }} /></button>
        : <button type="button" className="btn-orb" disabled title={transcribing ? "Transcription en cours" : "Saisir un message vocal"} style={{ background: "var(--bg-sunken)", border: "1px solid var(--border)", boxShadow: "none" }}>{transcribing ? <span style={{ fontSize: 10 }}>…</span> : <MicIcon size={18} style={{ color: "var(--text-faint)" }} />}</button>}
      </form>
      {(voiceError || recording || transcribing) && <p role="status" style={{ margin: "7px 8px 0", fontSize: 11, color: voiceError ? "var(--danger, #dc5555)" : "var(--accent-strong)" }}>{voiceError || (recording ? "Enregistrement en cours… Appuie de nouveau sur le micro pour terminer." : "Transcription de ta voix…")}</p>}
      {!voiceError && !recording && !transcribing && <p style={{ margin: "7px 8px 0", fontSize: 10.5, color: "var(--text-faint)" }}>Jusqu’à 5 fichiers · 20 Mo par fichier · PDF, Word, Excel, PowerPoint, CSV et texte</p>}
    </div>
  );
}
