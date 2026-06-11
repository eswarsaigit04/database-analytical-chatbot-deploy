"use client";
import React from "react";
import { AnimatePresence, motion } from "framer-motion";
import { AlertTriangle, Trash2, RotateCcw, ShieldCheck } from "lucide-react";

export interface ConfirmDialogState {
  open: boolean;
  title: string;
  message: string;
  detail?: string;
  variant?: "danger" | "reset" | "default";
  confirmLabel?: string;
  cancelLabel?: string;
  onConfirm: () => void;
}

export const CONFIRM_CLOSED: ConfirmDialogState = {
  open: false, title: "", message: "", onConfirm: () => {},
};

interface ConfirmDialogProps {
  open: boolean;
  title: string;
  message: string;
  detail?: string;
  variant?: "danger" | "reset" | "default";
  confirmLabel?: string;
  cancelLabel?: string;
  onConfirm: () => void;
  onCancel: () => void;
}

const VARIANT_STYLES = {
  danger: {
    iconBg: "rgba(229,57,53,0.09)",
    iconColor: "var(--danger)",
    icon: <Trash2 size={20} color="var(--danger)" />,
    btnBg: "var(--danger)",
    btnShadow: "0 4px 14px rgba(229,57,53,0.3)",
  },
  reset: {
    iconBg: "rgba(234,88,12,0.09)",
    iconColor: "#EA580C",
    icon: <RotateCcw size={20} color="#EA580C" />,
    btnBg: "#EA580C",
    btnShadow: "0 4px 14px rgba(234,88,12,0.28)",
  },
  default: {
    iconBg: "rgba(46,125,50,0.09)",
    iconColor: "var(--primary)",
    icon: <AlertTriangle size={20} color="var(--primary)" />,
    btnBg: "var(--primary)",
    btnShadow: "0 4px 14px var(--primary-glow)",
  },
};

export function ConfirmDialog({
  open, title, message, detail, variant = "default",
  confirmLabel = "Confirm", cancelLabel = "Cancel",
  onConfirm, onCancel,
}: ConfirmDialogProps) {
  const styles = VARIANT_STYLES[variant];

  return (
    <AnimatePresence>
      {open && (
        <>
          <motion.div
            key="cd-backdrop"
            initial={{ opacity: 0 }}
            animate={{ opacity: 1 }}
            exit={{ opacity: 0 }}
            transition={{ duration: 0.15 }}
            onClick={onCancel}
            style={{
              position: "fixed", inset: 0, zIndex: 10000,
              background: "rgba(0,0,0,0.35)",
              backdropFilter: "blur(4px)",
            }}
          />

          <motion.div
            key="cd-panel"
            initial={{ opacity: 0, scale: 0.93, y: 16 }}
            animate={{ opacity: 1, scale: 1, y: 0 }}
            exit={{ opacity: 0, scale: 0.93, y: 16 }}
            transition={{ duration: 0.18, ease: [0.4, 0, 0.2, 1] }}
            style={{
              position: "fixed", inset: 0, zIndex: 10001,
              display: "flex", alignItems: "center", justifyContent: "center",
              pointerEvents: "none",
            }}
          >
            <div style={{
              width: "100%", maxWidth: 440, margin: "0 16px",
              background: "#fff",
              border: "1px solid var(--card-border)",
              borderRadius: 16,
              padding: "28px 28px 24px",
              boxShadow: "0 20px 60px rgba(0,0,0,0.18), 0 0 0 1px rgba(0,0,0,0.04)",
              pointerEvents: "auto",
            }}>
              {/* Icon */}
              <div style={{
                width: 44, height: 44, borderRadius: "50%",
                background: styles.iconBg,
                display: "flex", alignItems: "center", justifyContent: "center",
                marginBottom: 16,
              }}>
                {styles.icon}
              </div>

              {/* Title */}
              <h3 style={{
                fontSize: "1rem", fontWeight: 700,
                color: "var(--foreground)", margin: "0 0 8px",
              }}>
                {title}
              </h3>

              {/* Message */}
              <p style={{
                fontSize: "0.87rem", color: "var(--muted)",
                margin: detail ? "0 0 12px" : "0 0 24px",
                lineHeight: 1.6,
              }}>
                {message}
              </p>

              {/* Safety note */}
              {detail && (
                <div style={{
                  display: "flex", alignItems: "flex-start", gap: 8,
                  background: "rgba(22,163,74,0.06)",
                  border: "1px solid rgba(22,163,74,0.18)",
                  borderRadius: 8,
                  padding: "10px 12px",
                  marginBottom: 24,
                }}>
                  <ShieldCheck size={15} color="#16A34A" style={{ flexShrink: 0, marginTop: 1 }} />
                  <span style={{ fontSize: "0.82rem", color: "#15803D", lineHeight: 1.5 }}>
                    {detail}
                  </span>
                </div>
              )}

              {/* Actions */}
              <div style={{ display: "flex", gap: 10, justifyContent: "flex-end" }}>
                <button onClick={onCancel} className="btn btn-outline" style={{ padding: "9px 20px" }}>
                  {cancelLabel}
                </button>
                <button
                  onClick={onConfirm}
                  className="btn"
                  style={{
                    padding: "9px 20px",
                    background: styles.btnBg,
                    color: "#fff", border: "none",
                    boxShadow: styles.btnShadow,
                  }}
                >
                  {confirmLabel}
                </button>
              </div>
            </div>
          </motion.div>
        </>
      )}
    </AnimatePresence>
  );
}
