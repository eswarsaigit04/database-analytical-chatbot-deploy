"use client";

import React, { useEffect, useRef } from "react";
import { Trash2 } from "lucide-react";
import type { Notification } from "@/lib/api/notifications";
import { NotificationItem } from "./NotificationItem";

interface NotificationDropdownProps {
  notifications: Notification[];
  onClickItem:   (n: Notification) => void;
  onClearAll:    () => void;
  onClose:       () => void;
}

export function NotificationDropdown({
  notifications,
  onClickItem,
  onClearAll,
  onClose,
}: NotificationDropdownProps) {
  const ref = useRef<HTMLDivElement>(null);

  // Close on outside click
  useEffect(() => {
    const handler = (e: MouseEvent) => {
      if (ref.current && !ref.current.contains(e.target as Node)) onClose();
    };
    document.addEventListener("mousedown", handler);
    return () => document.removeEventListener("mousedown", handler);
  }, [onClose]);

  return (
    <div
      ref={ref}
      style={{
        position:     "absolute",
        top:          "calc(100% + 8px)",
        right:        0,
        zIndex:       1000,
        width:        320,
        background:   "var(--sidebar-bg)",
        border:       "1px solid var(--card-border)",
        borderRadius: 12,
        boxShadow:    "0 8px 32px rgba(0,0,0,0.12)",
        display:      "flex",
        flexDirection:"column",
        overflow:     "hidden",
      }}
    >
      {/* Header */}
      <div style={{
        display:        "flex",
        alignItems:     "center",
        justifyContent: "space-between",
        padding:        "12px 14px 10px",
        borderBottom:   "1px solid var(--card-border)",
        flexShrink:     0,
      }}>
        <span style={{ fontSize: "0.82rem", fontWeight: 700, color: "var(--foreground)" }}>
          Notifications
        </span>
        {notifications.length > 0 && (
          <span style={{ fontSize: "0.68rem", color: "var(--muted-light)" }}>
            {notifications.filter(n => !n.is_read).length} unread
          </span>
        )}
      </div>

      {/* List */}
      <div style={{ overflowY: "auto", maxHeight: 360, flexShrink: 0 }}>
        {notifications.length === 0 ? (
          <p style={{
            margin:    0,
            padding:   "28px 16px",
            textAlign: "center",
            fontSize:  "0.78rem",
            color:     "var(--muted-light)",
          }}>
            No notifications yet
          </p>
        ) : (
          notifications.map(n => (
            <NotificationItem key={n.id} notification={n} onClick={onClickItem} />
          ))
        )}
      </div>

      {/* Footer — Clear all */}
      {notifications.length > 0 && (
        <div style={{
          flexShrink:  0,
          borderTop:   "1px solid var(--card-border)",
          padding:     "8px 14px",
        }}>
          <button
            onClick={onClearAll}
            style={{
              display:        "flex",
              alignItems:     "center",
              gap:            6,
              width:          "100%",
              background:     "none",
              border:         "none",
              cursor:         "pointer",
              color:          "#ef4444",
              fontSize:       "0.75rem",
              fontWeight:     600,
              padding:        "4px 0",
              justifyContent: "center",
              borderRadius:   6,
              transition:     "opacity 0.15s",
            }}
            onMouseEnter={e => (e.currentTarget.style.opacity = "0.7")}
            onMouseLeave={e => (e.currentTarget.style.opacity = "1")}
          >
            <Trash2 size={13} />
            Clear all notifications
          </button>
        </div>
      )}
    </div>
  );
}
