"use client";

import React, { useEffect, useRef, useState } from "react";
import { Plus, Trash2, Pencil, Loader2, Check, X, MoreHorizontal } from "lucide-react";
import { deleteChat, renameChat } from "@/lib/api";
import { useChatHistory } from "@/context/ChatHistoryContext";
import { ConfirmDialog, CONFIRM_CLOSED, type ConfirmDialogState } from "@/components/ui/ConfirmDialog";
import { Toast, useToast } from "@/components/ui/Toast";

interface Props {
  activeId:   string | null;
  onSelect:   (id: string | null) => void;
  onNewChat:  () => void;
  /** Bumped by parent to force a re-fetch after a new message creates a convo. */
  refreshKey?: number;
  collapsed?: boolean;
}

export default function ChatHistory({ activeId, onSelect, onNewChat, refreshKey, collapsed }: Props) {
  const { convs, loading, refresh, updateConv, removeConv } = useChatHistory();
  const [editingId, setEditingId] = useState<string | null>(null);
  const [editingTitle, setEditingTitle] = useState("");
  const [hoveredId, setHoveredId] = useState<string | null>(null);
  const [confirmState, setConfirmState] = useState<ConfirmDialogState>(CONFIRM_CLOSED);
  const { toast, showToast, clearToast } = useToast();

  const listRef = useRef<HTMLDivElement>(null);

  const handleScroll = (e: React.UIEvent<HTMLDivElement>) => {
    sessionStorage.setItem("sidebar_scroll", String(e.currentTarget.scrollTop));
  };

  // Restore scroll position when list loads
  useEffect(() => {
    if (!loading && convs.length > 0) {
      const saved = sessionStorage.getItem("sidebar_scroll");
      if (saved && listRef.current) {
        listRef.current.scrollTop = parseInt(saved, 10);
      }
    }
  }, [loading, convs]);

  // Only re-fetch when refreshKey actually increments (new chat created)
  // Initialize to current value so mounting never triggers a reload
  const prevRefreshKey = useRef<number | undefined>(refreshKey);
  useEffect(() => {
    if (refreshKey === undefined) return;
    if (prevRefreshKey.current === refreshKey) return;
    prevRefreshKey.current = refreshKey;
    refresh();
  }, [refreshKey, refresh]);

  const handleDelete = (id: string, e: React.MouseEvent) => {
    e.stopPropagation();
    setConfirmState({
      open: true,
      title: "Delete chat?",
      message: "This conversation will be permanently deleted and cannot be recovered.",
      variant: "danger",
      confirmLabel: "Delete",
      onConfirm: async () => {
        setConfirmState(CONFIRM_CLOSED);
        try {
          await deleteChat(id);
          removeConv(id);
          if (activeId === id) onSelect(null);
        } catch {
          showToast("error", "Failed to delete chat.");
        }
      },
    });
  };

  const startRename = (c: { conversation_id: string; title: string }, e: React.MouseEvent) => {
    e.stopPropagation();
    setEditingId(c.conversation_id);
    setEditingTitle(c.title);
  };

  const saveRename = async (id: string) => {
    const title = editingTitle.trim();
    if (!title) { setEditingId(null); return; }
    try {
      await renameChat(id, title);
      updateConv(id, title);
    } catch { /* ignore */ }
    setEditingId(null);
  };

  // When collapsed, show only a "new chat" icon
  if (collapsed) {
    return (
      <>
        <div style={{
          display: "flex", flexDirection: "column", alignItems: "center",
          paddingTop: 8,
        }}>
          <button
            onClick={onNewChat}
            title="New chat"
            style={{
              background: "none", border: "none", cursor: "pointer",
              color: "var(--muted)", padding: "10px",
              borderRadius: 9, display: "flex",
              transition: "background 0.15s, color 0.15s",
            }}
            onMouseEnter={e => { e.currentTarget.style.background = "var(--sidebar-hover)"; e.currentTarget.style.color = "var(--foreground)"; }}
            onMouseLeave={e => { e.currentTarget.style.background = "none"; e.currentTarget.style.color = "var(--muted)"; }}
          >
            <Plus size={18} />
          </button>
        </div>
        <ConfirmDialog {...confirmState} onCancel={() => setConfirmState(CONFIRM_CLOSED)} />
        <Toast toast={toast} onClose={clearToast} />
      </>
    );
  }

  return (
    <>
    <ConfirmDialog {...confirmState} onCancel={() => setConfirmState(CONFIRM_CLOSED)} />
    <Toast toast={toast} onClose={clearToast} />
    <div style={{
      display: "flex", flexDirection: "column",
      height: "100%",
      overflow: "hidden",
    }}>
      {/* New chat button */}
      <div style={{ padding: "10px 12px 8px" }}>
        <button
          onClick={onNewChat}
          style={{
            width: "100%", padding: "9px 12px", borderRadius: 9,
            display: "flex", alignItems: "center", justifyContent: "center",
            gap: 7, fontSize: "0.84rem", fontWeight: 600,
            background: "var(--primary)", color: "#fff",
            border: "none", cursor: "pointer",
            boxShadow: "0 2px 8px var(--primary-glow)",
            transition: "background 0.15s, transform 0.15s",
          }}
          onMouseEnter={e => { e.currentTarget.style.background = "var(--primary-h)"; e.currentTarget.style.transform = "translateY(-1px)"; }}
          onMouseLeave={e => { e.currentTarget.style.background = "var(--primary)"; e.currentTarget.style.transform = "none"; }}
        >
          <Plus size={14} /> New chat
        </button>
      </div>

      {/* Label */}
      <div style={{
        padding: "10px 14px 5px", fontSize: "0.67rem", color: "var(--muted)",
        textTransform: "uppercase", letterSpacing: "0.06em", fontWeight: 600,
      }}>
        Chat History
      </div>

      {/* List */}
      <div
        ref={listRef}
        onScroll={handleScroll}
        style={{ flex: 1, overflowY: "auto", padding: "3px 8px 12px" }}
      >
        {loading ? (
          <div style={{ display: "flex", justifyContent: "center", padding: 20 }}>
            <Loader2 size={15} className="spin" style={{ color: "var(--primary)" }} />
          </div>
        ) : convs.length === 0 ? (
          <div style={{
            padding: "14px 12px", fontSize: "0.78rem",
            color: "var(--muted)", textAlign: "center", lineHeight: 1.5,
          }}>
            No chats yet. Ask a question to start one.
          </div>
        ) : convs.map(c => {
          const isActive  = c.conversation_id === activeId;
          const isEditing = c.conversation_id === editingId;
          return (
            <div
              key={c.conversation_id}
              onClick={(e) => {
                if (!isEditing) {
                  onSelect(c.conversation_id);
                  const container = listRef.current;
                  if (container) {
                    const rect = e.currentTarget.getBoundingClientRect();
                    const containerRect = container.getBoundingClientRect();
                    const targetScroll = container.scrollTop + (rect.top - containerRect.top);
                    sessionStorage.setItem("sidebar_scroll", String(targetScroll));
                    container.scrollTop = targetScroll;
                  }
                }
              }}
              style={{
                display: "flex", alignItems: "center", gap: 7,
                padding: "8px 10px", borderRadius: 8, cursor: isEditing ? "default" : "pointer",
                background: isActive ? "var(--sidebar-active)" : "transparent",
                border: isActive ? "1px solid rgba(22,151,160,0.15)" : "1px solid transparent",
                transition: "all 0.13s ease", marginBottom: 2,
              }}
              onMouseEnter={e => {
                setHoveredId(c.conversation_id);
                if (!isActive) {
                  e.currentTarget.style.background = "var(--sidebar-hover)";
                  const span = e.currentTarget.querySelector(".chat-title-span") as HTMLElement;
                  if (span) span.style.color = "var(--accent)";
                }
              }}
              onMouseLeave={e => {
                setHoveredId(null);
                if (!isActive) {
                  e.currentTarget.style.background = "transparent";
                  const span = e.currentTarget.querySelector(".chat-title-span") as HTMLElement;
                  if (span) span.style.color = "var(--muted)";
                }
              }}
            >

              {isEditing ? (
                <>
                  <input
                    autoFocus
                    value={editingTitle}
                    onChange={e => setEditingTitle(e.target.value)}
                    onKeyDown={e => {
                      if (e.key === "Enter") saveRename(c.conversation_id);
                      if (e.key === "Escape") setEditingId(null);
                    }}
                    onClick={e => e.stopPropagation()}
                    style={{
                      flex: 1, minWidth: 0, padding: "3px 6px",
                      border: "1px solid var(--input-border)", borderRadius: 6,
                      fontSize: "0.81rem", background: "var(--input-bg)",
                      color: "var(--foreground)", outline: "none",
                    }}
                  />
                  <button onClick={(e) => { e.stopPropagation(); saveRename(c.conversation_id); }}
                    style={iconBtn}><Check size={12} /></button>
                  <button onClick={(e) => { e.stopPropagation(); setEditingId(null); }}
                    style={iconBtn}><X size={12} /></button>
                </>
              ) : (
                <>
                  <span
                    className="chat-title-span"
                    style={{
                      flex: 1, fontSize: "0.83rem", fontWeight: isActive ? 600 : 400,
                      color: isActive ? "var(--accent)" : "var(--muted)",
                      overflow: "hidden", textOverflow: "ellipsis", whiteSpace: "nowrap",
                    }}
                  >
                    {c.title}
                  </span>
                  <div className="chat-actions-menu" style={{ position: "relative" }}>
                    <button
                      onClick={(e) => {
                        e.stopPropagation();
                        const el = e.currentTarget.nextElementSibling as HTMLElement;
                        if (el) el.style.display = el.style.display === "none" ? "block" : "none";
                      }}
                      style={{
                        ...iconBtn,
                        opacity: hoveredId === c.conversation_id || editingId === c.conversation_id ? 1 : 0,
                        transition: "opacity 0.2s"
                      }}
                      title="Actions"
                    >
                      <MoreHorizontal size={14} />
                    </button>
                    <div style={{
                      display: "none", position: "absolute", top: "calc(100% + 5px)", right: 0,
                      background: "white", border: "1px solid rgba(0,0,0,0.1)",
                      borderRadius: 12, boxShadow: "0 4px 15px rgba(0,0,0,0.1)", zIndex: 100,
                      minWidth: 120, padding: "6px",
                    }}
                      onMouseLeave={e => e.currentTarget.style.display = "none"}
                    >
                      <button
                        onClick={(e) => { e.stopPropagation(); (e.currentTarget.parentElement as HTMLElement).style.display = "none"; startRename(c, e); }}
                        style={{ ...menuItemStyle, color: "var(--foreground)" }}
                        onMouseEnter={e => e.currentTarget.style.background = "rgba(0,0,0,0.04)"}
                        onMouseLeave={e => e.currentTarget.style.background = "none"}
                      >
                        <Pencil size={13} style={{ opacity: 0.7 }} /> Rename
                      </button>
                      <button
                        onClick={(e) => { e.stopPropagation(); (e.currentTarget.parentElement as HTMLElement).style.display = "none"; handleDelete(c.conversation_id, e); }}
                        style={{ ...menuItemStyle, color: "#d93025" }}
                        onMouseEnter={e => e.currentTarget.style.background = "rgba(217,48,37,0.04)"}
                        onMouseLeave={e => e.currentTarget.style.background = "none"}
                      >
                        <Trash2 size={13} style={{ opacity: 0.7 }} /> Delete
                      </button>
                    </div>
                  </div>
                </>
              )}
            </div>
          );
        })}
      </div>
    </div>
    </>
  );
}

const iconBtn: React.CSSProperties = {
  background: "none", border: "none", cursor: "pointer",
  color: "var(--muted)", padding: 3, borderRadius: 5,
  display: "flex", alignItems: "center", justifyContent: "center",
  flexShrink: 0, opacity: 0.7,
};

const menuItemStyle: React.CSSProperties = {
  display: "flex", alignItems: "center", gap: 8,
  width: "100%", padding: "6px 10px", borderRadius: 6,
  background: "none", border: "none", cursor: "pointer",
  fontSize: "0.78rem", textAlign: "left",
  transition: "background 0.15s",
};
