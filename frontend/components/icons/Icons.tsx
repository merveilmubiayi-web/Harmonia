"use client";

/** Icônes outline minimalistes, sans dépendance externe — traits fins, cohérents avec le concept. */
type P = { size?: number; style?: React.CSSProperties };
const base = (size: number) => ({ width: size, height: size, viewBox: "0 0 24 24", fill: "none", stroke: "currentColor", strokeWidth: 1.6, strokeLinecap: "round" as const, strokeLinejoin: "round" as const });

export const MenuIcon = ({ size = 20, style }: P) => (
  <svg {...base(size)} style={style}><path d="M3 6h18M3 12h18M3 18h18" /></svg>
);
export const BackIcon = ({ size = 20, style }: P) => (
  <svg {...base(size)} style={style}><path d="M15 18l-6-6 6-6" /></svg>
);
export const ChatIcon = ({ size = 18, style }: P) => (
  <svg {...base(size)} style={style}><path d="M21 15a2 2 0 0 1-2 2H7l-4 4V5a2 2 0 0 1 2-2h14a2 2 0 0 1 2 2z" /></svg>
);
export const CheckCircleIcon = ({ size = 18, style }: P) => (
  <svg {...base(size)} style={style}><circle cx="12" cy="12" r="9" /><path d="M8 12.5l2.5 2.5L16 9.5" /></svg>
);
export const UsersIcon = ({ size = 18, style }: P) => (
  <svg {...base(size)} style={style}><circle cx="9" cy="8" r="3" /><path d="M2.5 20a6.5 6.5 0 0 1 13 0" /><path d="M16 4.2a3 3 0 0 1 0 5.8" /><path d="M17.5 20a6 6 0 0 0-3-5.2" /></svg>
);
export const TargetIcon = ({ size = 18, style }: P) => (
  <svg {...base(size)} style={style}><circle cx="12" cy="12" r="8.5" /><circle cx="12" cy="12" r="4.5" /><circle cx="12" cy="12" r="0.8" fill="currentColor" /></svg>
);
export const SettingsIcon = ({ size = 18, style }: P) => (
  <svg {...base(size)} style={style}><circle cx="12" cy="12" r="3" /><path d="M19.4 13a7.9 7.9 0 0 0 0-2l2-1.5-2-3.4-2.3.9a8 8 0 0 0-1.7-1L15 3h-6l-.4 2.3a8 8 0 0 0-1.7 1l-2.3-.9-2 3.4L4.6 11a7.9 7.9 0 0 0 0 2l-2 1.5 2 3.4 2.3-.9a8 8 0 0 0 1.7 1L9 21h6l.4-2.3a8 8 0 0 0 1.7-1l2.3.9 2-3.4z" /></svg>
);
export const PlusIcon = ({ size = 18, style }: P) => (
  <svg {...base(size)} style={style}><path d="M12 5v14M5 12h14" /></svg>
);
export const PaperclipIcon = ({ size = 18, style }: P) => (
  <svg {...base(size)} style={style}><path d="M21 11.5l-8.5 8.5a5 5 0 0 1-7-7l9-9a3.5 3.5 0 0 1 5 5l-9 9a2 2 0 0 1-3-3l8-8" /></svg>
);
export const CameraIcon = ({ size = 18, style }: P) => (
  <svg {...base(size)} style={style}><path d="M4 8h3l1.5-2h7L17 8h3a1 1 0 0 1 1 1v10a1 1 0 0 1-1 1H4a1 1 0 0 1-1-1V9a1 1 0 0 1 1-1z" /><circle cx="12" cy="14" r="3.3" /></svg>
);
export const MicIcon = ({ size = 20, style }: P) => (
  <svg {...base(size)} style={style}><rect x="9" y="3" width="6" height="11" rx="3" /><path d="M5 11a7 7 0 0 0 14 0" /><path d="M12 18v3" /></svg>
);
export const SpeakerIcon = ({ size = 18, style }: P) => (
  <svg {...base(size)} style={style}><path d="M4 9v6h4l5 4V5L8 9z" /><path d="M17 9a4.5 4.5 0 0 1 0 6" /></svg>
);
export const DotsIcon = ({ size = 18, style }: P) => (
  <svg {...base(size)} style={style}><circle cx="12" cy="5" r="1.1" fill="currentColor" stroke="none" /><circle cx="12" cy="12" r="1.1" fill="currentColor" stroke="none" /><circle cx="12" cy="19" r="1.1" fill="currentColor" stroke="none" /></svg>
);
export const CodeIcon = ({ size = 18, style }: P) => (
  <svg {...base(size)} style={style}><path d="M8 8l-4 4 4 4M16 8l4 4-4 4M14 5l-4 14" /></svg>
);
export const DocumentIcon = ({ size = 18, style }: P) => (
  <svg {...base(size)} style={style}><path d="M7 3h7l4 4v14H7z" /><path d="M14 3v4h4" /></svg>
);
export const SendIcon = ({ size = 18, style }: P) => (
  <svg {...base(size)} style={style}><path d="M4 12l16-8-6 16-3-7-7-1z" /></svg>
);
export const ReportIcon = ({ size = 18, style }: P) => (
  <svg {...base(size)} style={style}><path d="M4 20V10M10 20V4M16 20v-7M20 20H4" /></svg>
);

export const BriefcaseIcon = ({ size = 18, style }: P) => (
  <svg {...base(size)} style={style}><rect x="3" y="7" width="18" height="14" rx="2" /><path d="M8 7V5a2 2 0 0 1 2-2h4a2 2 0 0 1 2 2v2M3 12h18M10 12v2h4v-2" /></svg>
);
