"use client";

import { use, useState, useEffect } from "react";
import { useRouter, usePathname } from "next/navigation";
import Sidebar from "@/components/layout/Sidebar";
import DashboardView from "@/components/layout/DashboardView";
import ChatInterface from "@/components/chat/ChatInterface";
import AuthGuard from "@/components/shared/AuthGuard";
import { useApp } from "@/context/AppContext";
import { useAuth } from "@/context/AuthContext";
import { useChatHistory } from "@/context/ChatHistoryContext";
import { useChatSession } from "@/context/ChatSessionContext";
import { Download, Minimize2 } from "lucide-react";
import { Badge } from "@/components/ui";
import { NotificationBell } from "@/components/notifications/NotificationBell";
import { Suspense } from "react";
import { PageSpinner } from "@/components/ui";
import { DatabasesPageContent } from "@/app/databases/page";
import { SchemaPageContent }    from "@/app/schema/page";
import { SettingsPageContent }  from "@/app/settings/page";

const AUX_FEATURES = new Set(["databases", "schema", "settings"]);

// ─── helpers ──────────────────────────────────────────────────────────────────

const injectChartAnimation = (html: string) => {
  const animationCss = `
    <style>
      @keyframes graphEntry {
        from { transform: scale(0.85); opacity: 0; }
        to   { transform: scale(1);    opacity: 1; }
      }
      html, body {
        margin: 0; padding: 0; overflow: hidden; width: 100%; height: 100%;
        background: transparent !important;
        animation: graphEntry 1.5s cubic-bezier(0.16, 1, 0.3, 1) forwards;
        transform-origin: center center;
      }
      .plotly-graph-div { margin: 0 auto; width: 100% !important; height: 100vh !important; }
    </style>
  `;
  if (html.includes("</head>")) return html.replace("</head>", `${animationCss}</head>`);
  return animationCss + html;
};

// ─── URL helpers ──────────────────────────────────────────────────────────────

/**
 * Build a scoped base path for the current user.
 * All app URLs follow the pattern: /[orgId]/[userId]/[feature][/...]
 */
export function scopedPath(orgId: string, userId: string, feature: string, extra = "") {
  return `/${orgId}/${userId}/${feature}${extra ? `/${extra}` : ""}`;
}

// ─── slug resolution ──────────────────────────────────────────────────────────

type AppView = "dashboard" | "chat";

interface SlugResolution {
  orgId: string | null;
  userId: string | null;
  feature: string;           // "dashboard" | "chat" | "databases" | "schema" | "settings" | ""
  conversationId: string | null;
  dbId?: string | null;
  schemaName?: string | null;
  isRoot: boolean;
}

/**
 * Parse the catch-all slug array.
 *
 * Expected patterns:
 *   []                                → root  (redirect to scoped dashboard)
 *   [orgId, userId, "dashboard"]      → dashboard
 *   [orgId, userId, "chat"]           → new chat
 *   [orgId, userId, "chat","c",convId]→ specific conversation
 *   [orgId, userId, "databases"]      → databases
 *   [orgId, userId, "databases",dbId,schemaName] → specific database schema viewer
 *   [orgId, userId, "schema"]         → schema
 *   [orgId, userId, "settings"]       → settings
 */
function resolveSlug(slug: string[] | undefined): SlugResolution {
  if (!slug || slug.length === 0) {
    return { orgId: null, userId: null, feature: "", conversationId: null, isRoot: true };
  }

  // If only one or two segments, treat as root (missing scope)
  if (slug.length < 3) {
    return { orgId: null, userId: null, feature: "", conversationId: null, isRoot: true };
  }

  const [orgId, userId, feature, ...rest] = slug;

  if (feature === "chat") {
    // /org/user/chat/c/[conversationId]
    if (rest.length === 2 && rest[0] === "c" && rest[1]) {
      return { orgId, userId, feature: "chat", conversationId: rest[1], isRoot: false };
    }
    return { orgId, userId, feature: "chat", conversationId: null, isRoot: false };
  }

  if (feature === "databases") {
    const dbId = rest[0] ?? null;
    const schemaName = rest[1] ?? null;
    return { orgId, userId, feature: "databases", conversationId: null, dbId, schemaName, isRoot: false };
  }

  return { orgId, userId, feature: feature ?? "dashboard", conversationId: null, isRoot: false };
}

// ─── ChatHeader ───────────────────────────────────────────────────────────────

function ChatHeader({ orgId, userId }: { orgId: string; userId: string }) {
  const { activeDb } = useApp();
  const isConnected = activeDb?.sync_status === "synced" || activeDb?.sync_status === "completed";
  return (
    <div className="page-header">
      <div>
        <h2 style={{ fontSize: "0.9rem", fontWeight: 700, color: "var(--foreground)" }}>AI Data Assistant</h2>
        <p style={{ fontSize: "0.72rem", color: "var(--muted)" }}>
          {activeDb ? `${activeDb.display_name} · ${activeDb.db_type} · ${activeDb.schema_name}` : " "}
        </p>
      </div>
      <div style={{ display: "flex", alignItems: "center", gap: 8 }}>
        <Badge variant={isConnected ? "green" : "grey"} dot>
          {isConnected ? "Connected" : "No Database"}
        </Badge>
        <NotificationBell orgId={orgId} userId={userId} />
      </div>
    </div>
  );
}

// ─── Main page content ────────────────────────────────────────────────────────

interface SlugPageContentProps {
  slug: string[] | undefined;
}

function SlugPageContent({ slug }: SlugPageContentProps) {
  const router = useRouter();
  const pathname = usePathname();
  const { user, loading } = useAuth();
  const { convs } = useChatHistory();
  const { conversationId, setConversationId, hadActiveConvRef } = useChatSession();

  const resolved = resolveSlug(slug);
  const [view, setView] = useState<AppView>(
    resolved.feature === "chat" ? "chat" : "dashboard"
  );
  const [historyRefreshKey, setHistoryRefreshKey] = useState(0);
  const [sidebarCollapsed, setSidebarCollapsed] = useState(false);
  const [expandedChart, setExpandedChart] = useState<{ html: string; title: string } | null>(null);

  // Lazy-mount aux pages (databases / schema / settings) on first visit.
  // Once mounted they stay alive and are shown/hidden with CSS only.
  const [visitedFeatures, setVisitedFeatures] = useState<Set<string>>(
    () => new Set([resolved.feature || "dashboard"])
  );
  useEffect(() => {
    const f = resolved.feature || "dashboard";
    setVisitedFeatures(prev => prev.has(f) ? prev : new Set([...prev, f]));
  }, [resolved.feature]);

  const activeFeature   = resolved.feature || "dashboard";
  const isAuxFeature    = AUX_FEATURES.has(activeFeature);
  const isDashboardVisible = !isAuxFeature && view === "dashboard";

  // ── Redirect root / un-scoped paths once user is loaded ─────────────────────
  useEffect(() => {
    if (loading) return; // wait for auth to resolve
    if (!user) {
      router.replace("/login");
      return;
    }
    if (resolved.isRoot) {
      router.replace(scopedPath(user.org_id, user.user_id, "dashboard"));
    }
  }, [user, loading, resolved.isRoot, router]);

  // ── Sync view when pathname changes (browser back/fwd) ───────────────────────
  useEffect(() => {
    const r = resolveSlug(slug);
    setView(r.feature === "chat" ? "chat" : "dashboard");
    if (r.conversationId && r.conversationId !== conversationId) {
      setConversationId(r.conversationId);
    }
  }, [pathname]); // eslint-disable-line

  // ── Set conversationId on first render if slug carries one ───────────────────
  useEffect(() => {
    if (resolved.conversationId && resolved.conversationId !== conversationId) {
      setConversationId(resolved.conversationId);
    }
  }, []); // eslint-disable-line

  // ── Helpers to build typed scoped URLs ───────────────────────────────────────

  const orgId  = resolved.orgId  ?? user?.org_id  ?? "";
  const userId = resolved.userId ?? user?.user_id ?? "";

  const navigateToDashboard = () => {
    setView("dashboard");
    router.push(scopedPath(orgId, userId, "dashboard"));
  };

  const navigateToNewChat = () => {
    setConversationId(null);
    setView("chat");
    router.push(scopedPath(orgId, userId, "chat"));
  };

  const navigateToChat = (id: string) => {
    setConversationId(id);
    setView("chat");
    router.push(scopedPath(orgId, userId, "chat", `c/${id}`));
  };

  // ── Event handlers ───────────────────────────────────────────────────────────

  const handleConversationCreated = (id: string) => {
    setConversationId(id);
    setHistoryRefreshKey(k => k + 1);
    // Silently update the URL without triggering Next.js navigation.
    // router.replace() re-evaluates use(params) which suspends and shows
    // the page-level spinner, interrupting the in-flight stream.
    window.history.replaceState(null, "", scopedPath(orgId, userId, "chat", `c/${id}`));
  };

  const handleHistoryRefresh = () => setHistoryRefreshKey(k => k + 1);

  const handleSelect = (id: string | null) => {
    if (!id) navigateToNewChat();
    else navigateToChat(id);
  };

  const handleNewChat    = () => navigateToNewChat();
  const handleAskAI      = () => navigateToNewChat();

  const handleViewChange = (v: AppView) => {
    if (v === "dashboard") {
      navigateToDashboard();
    } else {
      if (conversationId) {
        navigateToChat(conversationId);
      } else if (hadActiveConvRef.current && convs.length > 0) {
        const latest = convs[0];
        setConversationId(latest.conversation_id);
        navigateToChat(latest.conversation_id);
      } else {
        navigateToNewChat();
      }
    }
  };

  // ── Chart expand ─────────────────────────────────────────────────────────────

  const toggleExpand = (html: string, title: string) => {
    setExpandedChart({ html, title });
    setSidebarCollapsed(true);
  };

  const downloadChart = () => {
    if (!expandedChart) return;
    const blob = new Blob([expandedChart.html], { type: "text/html" });
    const url  = URL.createObjectURL(blob);
    const a    = document.createElement("a");
    a.href = url;
    a.download = `${expandedChart.title.replace(/\s+/g, "_") || "chart"}.html`;
    document.body.appendChild(a); a.click();
    document.body.removeChild(a); URL.revokeObjectURL(url);
  };

  // ── Render ───────────────────────────────────────────────────────────────────

  // While auth is loading or we are about to redirect from root, show spinner
  if (resolved.isRoot) return <PageSpinner />;

  return (
    <AuthGuard>
      <Sidebar
        collapsed={sidebarCollapsed}
        onToggle={() => setSidebarCollapsed(v => !v)}
        activeId={view === "chat" ? conversationId : null}
        onSelect={handleSelect}
        onNewChat={handleNewChat}
        refreshKey={historyRefreshKey}
        view={view}
        onViewChange={handleViewChange}
        scopeOrgId={orgId}
        scopeUserId={userId}
      />

      <main style={{ flex: 1, display: "flex", flexDirection: "column", overflow: "hidden", position: "relative" }}>

        {/* Expanded Chart View */}
        {expandedChart ? (
          <div style={{ display: "flex", flex: 1, flexDirection: "column", width: "100%", height: "100%", overflow: "hidden", background: "#fff" }}>
            <div style={{ padding: "16px 24px", borderBottom: "1px solid var(--card-border)", display: "flex", alignItems: "center", justifyContent: "space-between" }}>
              <h2 style={{ fontSize: "1.02rem", fontWeight: 700, color: "var(--foreground)" }}>{expandedChart.title}</h2>
              <div style={{ display: "flex", alignItems: "center", gap: 14 }}>
                <button className="msg-action-btn" onClick={downloadChart}>
                  <Download size={16} />
                  <span style={{ marginLeft: 6, fontSize: "0.75rem", fontWeight: 600 }}>Download</span>
                </button>
                <button
                  className="msg-action-btn"
                  onClick={() => setExpandedChart(null)}
                  style={{ color: "var(--primary)", background: "var(--primary-bg)", padding: "6px 12px", borderRadius: 8 }}
                >
                  <Minimize2 size={16} />
                  <span style={{ marginLeft: 6, fontSize: "0.75rem", fontWeight: 600 }}>Close</span>
                </button>
              </div>
            </div>
            <div style={{ flex: 1, padding: 40, display: "flex", alignItems: "center", justifyContent: "center", background: "var(--bg)" }}>
              <div className="card" style={{ width: "100%", height: "100%", overflow: "hidden", display: "flex" }}>
                <iframe srcDoc={injectChartAnimation(expandedChart.html)} style={{ width: "100%", height: "100%", border: "none" }} title={expandedChart.title} sandbox="allow-scripts" />
              </div>
            </div>
          </div>
        ) : (
          <>
            {/* Dashboard — always mounted, hidden when aux page or chat is active */}
            <div style={{ display: isDashboardVisible ? "flex" : "none", flex: 1, flexDirection: "column", height: "100%", overflow: "hidden" }}>
              <DashboardView isVisible={isDashboardVisible} onAskAI={handleAskAI} onGetStarted={handleAskAI} />
            </div>

            {/* Chat — always mounted, hidden when aux page or dashboard is active */}
            <div style={{ display: (!isAuxFeature && view === "chat") ? "flex" : "none", flex: 1, flexDirection: "column", height: "100%" }}>
              <ChatHeader orgId={orgId} userId={userId} />
              <ChatInterface
                conversationId={conversationId}
                onConversationCreated={handleConversationCreated}
                onHistoryRefresh={handleHistoryRefresh}
                onExpandChart={toggleExpand}
              />
            </div>

            {/* Databases — lazy mounted on first visit, CSS-toggled thereafter */}
            {visitedFeatures.has("databases") && (
              <div style={{ display: activeFeature === "databases" ? "flex" : "none", flex: 1, flexDirection: "column", height: "100%", overflow: "hidden" }}>
                <DatabasesPageContent embedded dbId={resolved.dbId} schemaName={resolved.schemaName} />
              </div>
            )}

            {/* Schema — lazy mounted on first visit */}
            {visitedFeatures.has("schema") && (
              <div style={{ display: activeFeature === "schema" ? "flex" : "none", flex: 1, flexDirection: "column", height: "100%", overflow: "hidden" }}>
                <SchemaPageContent embedded />
              </div>
            )}

            {/* Settings — lazy mounted on first visit */}
            {visitedFeatures.has("settings") && (
              <div style={{ display: activeFeature === "settings" ? "flex" : "none", flex: 1, flexDirection: "column", height: "100%", overflow: "hidden" }}>
                <SettingsPageContent embedded />
              </div>
            )}
          </>
        )}
      </main>
    </AuthGuard>
  );
}

// ─── Page export ──────────────────────────────────────────────────────────────

interface PageProps {
  params: Promise<{ slug?: string[] }>;
}

export default function SlugPage({ params }: PageProps) {
  const { slug } = use(params);

  return (
    <Suspense fallback={<PageSpinner />}>
      <SlugPageContent slug={slug} />
    </Suspense>
  );
}
