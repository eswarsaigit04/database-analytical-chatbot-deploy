"use client";

import React from "react";
import { MessageSquare, RefreshCw, AlertCircle } from "lucide-react";
import type { Notification } from "@/lib/api/notifications";

interface NotificationItemProps {
  notification: Notification;
  onClick: (n: Notification) => void;
}

function timeAgo(iso: string | null): string {
  if (!iso) return "";
  const diff = Math.floor((Date.now() - new Date(iso).getTime()) / 1000);
  if (diff < 60)   return "just now";
  if (diff < 3600) return `${Math.floor(diff / 60)}m ago`;
  if (diff < 86400) return `${Math.floor(diff / 3600)}h ago`;
  return `${Math.floor(diff / 86400)}d ago`;
}

function NotifIcon({ type, status }: { type: string; status?: string }) {
  const isFailed = status === "failed";
  if (type === "sync_completed") {
    return isFailed
      ? <AlertCircle size={15} color="#ef4444" />
      : <RefreshCw size={15} color="var(--primary)" />;
  }
  return <MessageSquare size={15} color="var(--primary)" />;
}

export function NotificationItem({ notification: n, onClick }: NotificationItemProps) {
  const isUnread = !n.is_read;
  const status   = n.metadata?.status;

  return (
    <button
      onClick={() => onClick(n)}
      style={{
        display:       "flex",
        alignItems:    "flex-start",
        gap:           10,
        width:         "100%",
        padding:       "10px 14px",
        background:    isUnread ? "rgba(22,151,160,0.05)" : "transparent",
        border:        "none",
        borderBottom:  "1px solid var(--card-border)",
        cursor:        "pointer",
        textAlign:     "left",
        transition:    "background 0.12s",
      }}
      onMouseEnter={e => (e.currentTarget.style.background = "rgba(22,151,160,0.09)")}
      onMouseLeave={e => (e.currentTarget.style.background = isUnread ? "rgba(22,151,160,0.05)" : "transparent")}
    >
      {/* Icon */}
      <div style={{
        marginTop:    2,
        flexShrink:   0,
        width:        28,
        height:       28,
        borderRadius: 8,
        background:   status === "failed" ? "rgba(239,68,68,0.08)" : "var(--primary-bg)",
        display:      "flex",
        alignItems:   "center",
        justifyContent: "center",
      }}>
        <NotifIcon type={n.type} status={status} />
      </div>

      {/* Text */}
      <div style={{ flex: 1, minWidth: 0 }}>
        <p style={{
          margin:       0,
          fontSize:     "0.78rem",
          fontWeight:   isUnread ? 600 : 400,
          color:        "var(--foreground)",
          lineHeight:   1.4,
          whiteSpace:   "normal",
          wordBreak:    "break-word",
        }}>
          {n.message}
        </p>
        <p style={{
          margin:   "2px 0 0",
          fontSize: "0.68rem",
          color:    "var(--muted-light)",
        }}>
          {timeAgo(n.created_at)}
        </p>
      </div>

      {/* Unread dot */}
      {isUnread && (
        <div style={{
          marginTop:    6,
          flexShrink:   0,
          width:        7,
          height:       7,
          borderRadius: "50%",
          background:   "var(--primary)",
        }} />
      )}
    </button>
  );
}
