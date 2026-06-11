"use client";

import { useState, useEffect } from "react";
import { useRouter, useSearchParams } from "next/navigation";
import Sidebar from "@/components/layout/Sidebar";
import DashboardView from "@/components/layout/DashboardView";
import ChatInterface from "@/components/chat/ChatInterface";
import AuthGuard from "@/components/shared/AuthGuard";
import { useApp } from "@/context/AppContext";
import { Download, Minimize2 } from "lucide-react";
import { Badge, Button } from "@/components/ui";

const injectChartAnimation = (html: string) => {
  const animationCss = `
    <style>
      @keyframes graphEntry {
        from { transform: scale(0.85); opacity: 0; }
        to { transform: scale(1); opacity: 1; }
      }
      html, body {
        margin: 0; padding: 0; overflow: hidden; width: 100%; height: 100%; background: transparent !important;
        animation: graphEntry 1.5s cubic-bezier(0.16, 1, 0.3, 1) forwards;
        transform-origin: center center;
      }
      .plotly-graph-div { margin: 0 auto; width: 100% !important; height: 100vh !important; }
    </style>
  `;
  if (html.includes("</head>")) return html.replace("</head>", `${animationCss}</head>`);
  return animationCss + html;
};

function ChatHeader() {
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
      <Badge variant={isConnected ? "green" : "grey"} dot>
        {isConnected ? "Connected" : "No Database"}
      </Badge>
    </div>
  );
}

import { Suspense } from "react";
import { PageSpinner } from "@/components/ui";

function HomeContent() {
  const router = useRouter();
  const searchParams = useSearchParams();
  const urlId = searchParams.get("id");
  const chatParam = searchParams.get("chat");

  const [view, setView] = useState<"dashboard" | "chat">(
    chatParam === "1" ? "chat" : "dashboard"
  );
  const [conversationId, setConversationId] = useState<string | null>(null);
  const [historyRefreshKey, setHistoryRefreshKey] = useState(0);
  const [sidebarCollapsed, setSidebarCollapsed] = useState(false);
  const [expandedChart, setExpandedChart] = useState<{ html: string; title: string } | null>(null);

  useEffect(() => {
    if (urlId && urlId !== conversationId) {
      setConversationId(urlId);
      setView("chat");
    }
  }, [urlId]); // eslint-disable-line

  useEffect(() => {
    if (chatParam === "1") setView("chat");
  }, [chatParam]);

  const toggleExpand = (html: string, title: string) => {
    setExpandedChart({ html, title });
    setSidebarCollapsed(true);
  };

  const downloadChart = () => {
    if (!expandedChart) return;
    const blob = new Blob([expandedChart.html], { type: "text/html" });
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = `${expandedChart.title.replace(/\s+/g, "_") || "chart"}.html`;
    document.body.appendChild(a); a.click();
    document.body.removeChild(a); URL.revokeObjectURL(url);
  };

  const handleConversationCreated = (id: string) => {
    setConversationId(id);
    setHistoryRefreshKey(k => k + 1);
  };

  const handleSelect = (id: string | null) => {
    setConversationId(id);
    setView("chat");
    if (!id) router.push("/");
    else router.push(`/?id=${id}`);
  };

  const handleNewChat = () => {
    setConversationId(null);
    setView("chat");
    router.push("/");
  };

  const handleAskAI = () => {
    setView("chat");
    router.push("/");
  };

  const handleViewChange = (v: "dashboard" | "chat") => {
    setView(v);
    if (v === "dashboard") router.push("/");
  };

  return (
    <AuthGuard>
      <Sidebar
        collapsed={sidebarCollapsed}
        onToggle={() => setSidebarCollapsed(v => !v)}
        activeId={conversationId}
        onSelect={handleSelect}
        onNewChat={handleNewChat}
        refreshKey={historyRefreshKey}
        view={view}
        onViewChange={handleViewChange}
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
            {/* Dashboard — always mounted, hidden when in chat */}
            <div style={{ display: view === "dashboard" ? "flex" : "none", flex: 1, flexDirection: "column", height: "100%", overflow: "hidden" }}>
              <DashboardView onAskAI={handleAskAI} />
            </div>

            {/* Chat — always mounted, hidden when on dashboard */}
            <div style={{ display: view === "chat" ? "flex" : "none", flex: 1, flexDirection: "column", height: "100%" }}>
              <ChatHeader />
              <ChatInterface
                conversationId={conversationId}
                onConversationCreated={handleConversationCreated}
                onExpandChart={toggleExpand}
              />
            </div>
          </>
        )}
      </main>
    </AuthGuard>
  );
}

export default function Home() {
  return (
    <Suspense fallback={<PageSpinner />}>
      <HomeContent />
    </Suspense>
  );
}
