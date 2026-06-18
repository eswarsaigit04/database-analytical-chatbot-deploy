"use client";

import React, { useState, useCallback } from "react";
import { Bell } from "lucide-react";
import { useRouter } from "next/navigation";
import { useNotifications } from "@/context/NotificationContext";
import { NotificationDropdown } from "./NotificationDropdown";
import type { Notification } from "@/lib/api/notifications";

interface NotificationBellProps {
  orgId:  string;
  userId: string;
}

function resolveRoute(n: Notification, orgId: string, userId: string): string | null {
  switch (n.type) {
    case "chat_completed": {
      const convId = n.metadata?.conversation_id;
      if (convId) return `/${orgId}/${userId}/chat/c/${convId}`;
      return `/${orgId}/${userId}/chat`;
    }
    case "sync_completed":
      return `/${orgId}/${userId}/databases`;
    default:
      return null;
  }
}

export function NotificationBell({ orgId, userId }: NotificationBellProps) {
  const router = useRouter();
  const { notifications, unreadCount, markRead, clearAll } = useNotifications();
  const [open, setOpen] = useState(false);

  const handleToggle = () => setOpen(v => !v);
  const handleClose  = useCallback(() => setOpen(false), []);

  const handleClickItem = useCallback(async (n: Notification) => {
    if (!n.is_read) await markRead(n.id);
    setOpen(false);
    const route = resolveRoute(n, orgId, userId);
    if (route) router.push(route);
  }, [markRead, orgId, userId, router]);

  const handleClearAll = useCallback(async () => {
    await clearAll();
    setOpen(false);
  }, [clearAll]);

  return (
    <div style={{ position: "relative" }}>
      <button
        onClick={handleToggle}
        title="Notifications"
        style={{
          position:       "relative",
          display:        "flex",
          alignItems:     "center",
          justifyContent: "center",
          width:          34,
          height:         34,
          borderRadius:   9,
          background:     open ? "var(--primary-bg)" : "none",
          border:         "none",
          cursor:         "pointer",
          color:          open ? "var(--primary)" : "var(--muted)",
          transition:     "all 0.15s",
        }}
        onMouseEnter={e => {
          if (!open) {
            (e.currentTarget as HTMLButtonElement).style.background = "var(--primary-bg)";
            (e.currentTarget as HTMLButtonElement).style.color = "var(--primary)";
          }
        }}
        onMouseLeave={e => {
          if (!open) {
            (e.currentTarget as HTMLButtonElement).style.background = "none";
            (e.currentTarget as HTMLButtonElement).style.color = "var(--muted)";
          }
        }}
      >
        <Bell size={18} />
        {unreadCount > 0 && (
          <span style={{
            position:     "absolute",
            top:          4,
            right:        4,
            width:        8,
            height:       8,
            borderRadius: "50%",
            background:   "#ef4444",
            border:       "1.5px solid var(--sidebar-bg)",
          }} />
        )}
      </button>

      {open && (
        <NotificationDropdown
          notifications={notifications}
          onClickItem={handleClickItem}
          onClearAll={handleClearAll}
          onClose={handleClose}
        />
      )}
    </div>
  );
}
