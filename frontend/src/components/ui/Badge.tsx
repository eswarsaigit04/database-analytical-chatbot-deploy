"use client";
import React from "react";

type BadgeVariant = "teal" | "green" | "orange" | "red" | "grey" | "purple" | "blue";

interface BadgeProps {
  variant?: BadgeVariant;
  children: React.ReactNode;
  dot?: boolean;
}

const variantClass: Record<BadgeVariant, string> = {
  teal:   "badge badge-teal",
  green:  "badge badge-green",
  orange: "badge badge-orange",
  red:    "badge badge-red",
  grey:   "badge badge-grey",
  purple: "badge",
  blue:   "badge badge-blue",
};

export function Badge({ variant = "grey", dot = false, children }: BadgeProps) {
  return (
    <span className={variantClass[variant]}>
      {dot && (
        <span style={{
          width: 6, height: 6, borderRadius: "50%", display: "inline-block",
          background: "currentColor", flexShrink: 0,
        }} />
      )}
      {children}
    </span>
  );
}

/** Convenience: maps a sync_status string → badge variant */
export function SyncBadge({ status }: { status?: string }) {
  const map: Record<string, BadgeVariant> = {
    completed: "green",
    synced:    "green",
    syncing:   "orange",
    failed:    "red",
    error:     "red",
    uploading: "blue",
  };
  let label = status === "completed" ? "synced" : status ?? "pending";
  if (status === "error") label = "failed";
  return <Badge variant={map[status ?? ""] ?? "grey"} dot>{label}</Badge>;
}
