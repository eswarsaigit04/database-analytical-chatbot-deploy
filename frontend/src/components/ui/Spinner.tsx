"use client";
import React from "react";
import { Loader2 } from "lucide-react";

interface SpinnerProps {
  size?: number;
  color?: string;
  label?: string;
}

export function Spinner({ size = 18, color = "var(--primary)", label }: SpinnerProps) {
  return (
    <div style={{ display: "flex", alignItems: "center", gap: 8 }}>
      <Loader2 size={size} className="spin" style={{ color }} />
      {label && <span style={{ fontSize: "0.82rem", color: "var(--muted)" }}>{label}</span>}
    </div>
  );
}

export function PageSpinner({ label = "Loading…" }: { label?: string }) {
  return (
    <div style={{ flex: 1, display: "flex", alignItems: "center", justifyContent: "center", flexDirection: "column", gap: 12, color: "var(--muted)" }}>
      <Loader2 size={28} className="spin" style={{ color: "var(--primary)", opacity: 0.6 }} />
      <p style={{ fontSize: "0.85rem", fontWeight: 500 }}>{label}</p>
    </div>
  );
}
