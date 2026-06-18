"use client";

import { useRouter, usePathname } from "next/navigation";
import { useAuth } from "@/context/AuthContext";
import { useChatSession } from "@/context/ChatSessionContext";
import { SidebarLogo } from "./SidebarLogo";
import { SidebarNav, DEFAULT_NAV } from "./SidebarNav";
import { SidebarUserProfile } from "./SidebarUserProfile";
import ChatHistory from "./ChatHistory";

interface SidebarProps {
  collapsed: boolean;
  onToggle: () => void;
  activeId?: string | null;
  onSelect?: (id: string | null) => void;
  onNewChat?: () => void;
  refreshKey?: number;
  view?: "dashboard" | "chat";
  onViewChange?: (v: "dashboard" | "chat") => void;
  /** Scope identifiers — provided by [[...slug]] page; used to build scoped URLs. */
  scopeOrgId?: string;
  scopeUserId?: string;
}

export default function Sidebar({
  collapsed, onToggle,
  activeId, onSelect, onNewChat, refreshKey,
  view, onViewChange,
  scopeOrgId, scopeUserId,
}: SidebarProps) {
  const pathname = usePathname();
  const router   = useRouter();
  const { user, logout } = useAuth();
  const { conversationId: activeConvId } = useChatSession();

  // Resolve scope: prefer explicit props, fall back to auth user
  const orgId  = scopeOrgId  ?? user?.org_id  ?? "";
  const userId = scopeUserId ?? user?.user_id ?? "";

  /** Build a full scoped path for a feature. */
  const sp = (feature: string, extra = "") =>
    `/${orgId}/${userId}/${feature}${extra ? `/${extra}` : ""}`;

  const handleLogout = () => { logout(); router.replace("/login"); };

  const isActive = (href: string) => {
    // href is a feature key like "/dashboard", "/chat", "/databases"
    // We match against the feature segment of the current scoped path
    const feature = href.replace(/^\//, ""); // strip leading slash
    // pathname is like /orgId/userId/dashboard or /orgId/userId/chat/c/id
    const parts = pathname.split("/").filter(Boolean); // ["orgId","userId","feature",...]
    const currentFeature = parts[2] ?? "";

    if (feature === "dashboard") {
      return currentFeature === "dashboard" || (parts.length <= 2 && view !== "chat");
    }
    if (feature === "chat") {
      return currentFeature === "chat" || (parts.length <= 2 && view === "chat");
    }
    return currentFeature === feature;
  };

  const handleNav = (href: string) => {
    const feature = href.replace(/^\//, "");

    if (feature === "chat") {
      if (onViewChange) {
        onViewChange("chat");
      } else {
        const storedId =
          typeof window !== "undefined"
            ? sessionStorage.getItem("_activeConvId")
            : null;
        const targetId = activeConvId || storedId;
        if (targetId) router.push(sp("chat", `c/${targetId}`));
        else router.push(sp("chat"));
      }
    } else if (feature === "dashboard") {
      if (onViewChange) onViewChange("dashboard");
      else router.push(sp("dashboard"));
    } else {
      // e.g. /databases, /schema, /settings
      router.push(sp(feature));
    }
  };

  return (
    <aside
      style={{
        width: collapsed ? 72 : 260,
        display: "flex", flexDirection: "column", flexShrink: 0,
        backgroundColor: "var(--sidebar-bg)",
        borderRight: "1px solid var(--card-border)",
        height: "100vh",
        transition: "width 0.25s cubic-bezier(0.4,0,0.2,1)",
        overflow: "hidden",
        cursor: collapsed ? "pointer" : "default",
      }}
      onClick={collapsed ? onToggle : undefined}
    >
      <SidebarLogo
        collapsed={collapsed}
        onCollapse={e => { e.stopPropagation(); onToggle(); }}
      />

      <SidebarNav
        items={DEFAULT_NAV}
        isActive={isActive}
        onNavigate={handleNav}
        collapsed={collapsed}
      />

      <div style={{ flex: 1, overflow: "hidden", display: "flex", flexDirection: "column", borderTop: "1px solid var(--card-border)" }}>
        <ChatHistory
          activeId={activeId ?? null}
          onSelect={onSelect ?? ((id) => {
            if (id) router.push(sp("chat", `c/${id}`));
            else router.push(sp("chat"));
          })}
          onNewChat={onNewChat ?? (() => router.push(sp("chat")))}
          refreshKey={refreshKey}
          collapsed={collapsed}
        />
      </div>

      {user && (
        <SidebarUserProfile
          user={user}
          collapsed={collapsed}
          onLogout={handleLogout}
        />
      )}
    </aside>
  );
}
