"use client";
import React, { useCallback, useState } from "react";
import { CheckCircle2, AlertCircle, AlertTriangle, Info, X } from "lucide-react";

// ─── Types ────────────────────────────────────────────────────────────────────

export type ToastType = "success" | "error" | "warning" | "info";

export interface ToastData {
  id:       string;
  type:     ToastType;
  msg:      string;
  duration: number;
}

// ─── Styles per type ──────────────────────────────────────────────────────────

const STYLES: Record<ToastType, { bg: string; border: string; color: string; progress: string }> = {
  success: {
    bg:       "var(--card-bg, #fff)",
    border:   "rgba(34,197,94,0.35)",
    color:    "#16a34a",
    progress: "#22c55e",
  },
  error: {
    bg:       "var(--card-bg, #fff)",
    border:   "rgba(239,68,68,0.35)",
    color:    "#dc2626",
    progress: "#ef4444",
  },
  warning: {
    bg:       "var(--card-bg, #fff)",
    border:   "rgba(245,158,11,0.35)",
    color:    "#d97706",
    progress: "#f59e0b",
  },
  info: {
    bg:       "var(--card-bg, #fff)",
    border:   "rgba(99,102,241,0.3)",
    color:    "var(--primary, #6366f1)",
    progress: "var(--primary, #6366f1)",
  },
};

const ICONS: Record<ToastType, React.ReactNode> = {
  success: <CheckCircle2  size={16} />,
  error:   <AlertCircle   size={16} />,
  warning: <AlertTriangle size={16} />,
  info:    <Info          size={16} />,
};

// ─── Single toast item ────────────────────────────────────────────────────────

function ToastItem({ toast, onClose }: { toast: ToastData; onClose: (id: string) => void }) {
  const s = STYLES[toast.type];

  return (
    <div
      style={{
        position:     "relative",
        display:      "flex",
        alignItems:   "flex-start",
        gap:          10,
        padding:      "13px 14px",
        borderRadius: 12,
        background:   s.bg,
        border:       `1px solid ${s.border}`,
        color:        s.color,
        fontSize:     "0.85rem",
        fontWeight:   600,
        boxShadow:    "0 8px 32px rgba(0,0,0,0.12), 0 2px 8px rgba(0,0,0,0.06)",
        minWidth:     280,
        maxWidth:     420,
        overflow:     "hidden",
        animation:    "toastSlideIn 0.28s cubic-bezier(0.16,1,0.3,1)",
      }}
    >
      {/* Icon */}
      <span style={{ flexShrink: 0, marginTop: 1 }}>{ICONS[toast.type]}</span>

      {/* Message */}
      <span style={{ flex: 1, lineHeight: 1.45, wordBreak: "break-word", color: "var(--foreground, #111)" }}>
        {toast.msg}
      </span>

      {/* Close */}
      <button
        onClick={() => onClose(toast.id)}
        style={{
          flexShrink:  0,
          background:  "none",
          border:      "none",
          cursor:      "pointer",
          color:       "var(--muted, #888)",
          display:     "flex",
          padding:     2,
          marginTop:   1,
          borderRadius: 4,
          transition:  "opacity 0.15s",
        }}
        onMouseEnter={e => (e.currentTarget.style.opacity = "1")}
        onMouseLeave={e => (e.currentTarget.style.opacity = "0.6")}
      >
        <X size={13} />
      </button>

    </div>
  );
}

// ─── Container ────────────────────────────────────────────────────────────────

export function ToastContainer({ toasts, onClose }: { toasts: ToastData[]; onClose: (id: string) => void }) {
  if (toasts.length === 0) return null;
  return (
    <>
      <div
        style={{
          position:      "fixed",
          top:           24,
          right:         24,
          zIndex:        9999,
          display:       "flex",
          flexDirection: "column",
          gap:           10,
          pointerEvents: "auto",
        }}
      >
        {toasts.map(t => (
          <ToastItem key={t.id} toast={t} onClose={onClose} />
        ))}
      </div>
      <style>{`
        @keyframes toastSlideIn {
          from { opacity: 0; transform: translateX(24px) scale(0.96); }
          to   { opacity: 1; transform: translateX(0)    scale(1);    }
        }
      `}</style>
    </>
  );
}

// ─── Legacy single-toast component (kept for backward compatibility) ──────────

export interface ToastDataLegacy {
  type: ToastType;
  msg:  string;
}

interface ToastProps {
  toast:    ToastDataLegacy | null;
  onClose?: () => void;
}

export function Toast({ toast, onClose }: ToastProps) {
  if (!toast) return null;
  const s = STYLES[toast.type];
  return (
    <>
      <div style={{
        position:  "fixed",
        top:       24,
        right:     24,
        zIndex:    9999,
        animation: "toastSlideIn 0.28s cubic-bezier(0.16,1,0.3,1)",
      }}>
        <div style={{
          display:      "flex",
          alignItems:   "center",
          gap:          10,
          padding:      "13px 16px",
          borderRadius: 12,
          background:   s.bg,
          border:       `1px solid ${s.border}`,
          color:        s.color,
          fontSize:     "0.85rem",
          fontWeight:   600,
          boxShadow:    "0 8px 32px rgba(0,0,0,0.12)",
          minWidth:     280,
          maxWidth:     420,
        }}>
          {ICONS[toast.type]}
          <span style={{ flex: 1, color: "var(--foreground, #111)" }}>{toast.msg}</span>
          {onClose && (
            <button onClick={onClose} style={{ background: "none", border: "none", cursor: "pointer", color: "var(--muted)", display: "flex" }}>
              <X size={13} />
            </button>
          )}
        </div>
      </div>
      <style>{`
        @keyframes toastSlideIn {
          from { opacity: 0; transform: translateX(24px) scale(0.96); }
          to   { opacity: 1; transform: translateX(0)    scale(1);    }
        }
      `}</style>
    </>
  );
}

// ─── Hook ─────────────────────────────────────────────────────────────────────

let _idCounter = 0;

export function useToast(defaultDurationMs = 4500) {
  const [toasts, setToasts] = useState<ToastData[]>([]);

  const dismiss = useCallback((id: string) => {
    setToasts(prev => prev.filter(t => t.id !== id));
  }, []);

  const showToast = useCallback((type: ToastType, msg: string, durationMs?: number) => {
    const id = String(++_idCounter);
    const duration = (type === "error" || type === "warning")
      ? (durationMs ?? 30000)
      : (durationMs ?? defaultDurationMs);
    // Replace any existing toasts — only one visible at a time
    setToasts([{ id, type, msg, duration }]);
    setTimeout(() => dismiss(id), duration);
  }, [defaultDurationMs, dismiss]);

  // Legacy single-toast API — returns the most recent toast for pages still using <Toast toast={toast} />
  const toast: ToastDataLegacy | null = toasts.length > 0
    ? { type: toasts[toasts.length - 1].type, msg: toasts[toasts.length - 1].msg }
    : null;

  const clearToast = useCallback(() => setToasts([]), []);

  return { toasts, toast, showToast, dismiss, clearToast };
}
