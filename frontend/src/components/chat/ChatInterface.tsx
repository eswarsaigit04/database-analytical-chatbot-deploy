"use client";

import React, { useState, useRef, useEffect, useCallback } from "react";
import { motion, AnimatePresence } from "framer-motion";
import {
  Send, Bot, User, Loader2, Database, Table,
  BarChart2, AlertCircle, ChevronRight, ChevronDown, Check, Sparkles,
  ThumbsUp, ThumbsDown, Copy, RotateCcw, MoreHorizontal, Maximize2, Code,
  Plus, X,
} from "lucide-react";
import {
  chatQueryStream, listDatabases, getChat,
  type DatabaseRecord, type StreamEvent,
} from "@/lib/api";
import { useApp } from "@/context/AppContext";
import { useAuth } from "@/context/AuthContext";
import ReactMarkdown from "react-markdown";
import remarkGfm from "remark-gfm";

interface Message {
  id: string;
  role: "user" | "assistant";
  content: string;
  sql?: string;
  data?: Record<string, unknown>[];
  understanding?: string | Record<string, any>;
  query_type?: string;
  charts?: string[];
  streaming?: boolean;
  isError?: boolean;
}

/* ── DB selector ── */
function DBSelector({ orgId, activeDb, setActiveDb }: {
  orgId: string;
  activeDb: DatabaseRecord | null;
  setActiveDb: (db: DatabaseRecord) => void;
}) {
  const [dbs, setDbs] = useState<DatabaseRecord[]>([]);
  const [loading, setLoading] = useState(false);

  const load = useCallback(async () => {
    setLoading(true);
    try {
      const r = await listDatabases(orgId);
      if (r.success) setDbs(r.databases);
    } catch { }
    setLoading(false);
  }, [orgId]);

  useEffect(() => {
    load();
  }, [load]);

  return (
    <div>
      <div style={{ maxHeight: 260, overflowY: "auto" }}>
        {loading ? (
          <div style={{ display: "flex", justifyContent: "center", padding: 20 }}>
            <Loader2 size={18} className="spin" style={{ color: "var(--primary)" }} />
          </div>
        ) : dbs.length === 0 ? (
          <div style={{ padding: "16px 14px", fontSize: "0.82rem", color: "var(--muted)", textAlign: "center" }}>
            No databases. <a href="/databases" style={{ color: "var(--primary)", fontWeight: 600 }}>Add one →</a>
          </div>
        ) : dbs.map(db => {
          const isSel = activeDb?.db_id === db.db_id;
          return (
            <button
              key={db.db_id}
              onClick={() => { setActiveDb(db); }}
              style={{
                display: "flex", alignItems: "center", gap: 10, width: "100%",
                padding: "10px 14px", border: "none", cursor: "pointer", textAlign: "left",
                background: isSel ? "var(--sidebar-active)" : "transparent",
                transition: "background 0.15s",
              }}
              onMouseEnter={e => { if (!isSel) e.currentTarget.style.background = "var(--sidebar-hover)"; }}
              onMouseLeave={e => { if (!isSel) e.currentTarget.style.background = "transparent"; }}
            >
              <Database size={14} color={isSel ? "var(--primary)" : "var(--muted)"} />
              <div style={{ flex: 1, minWidth: 0 }}>
                <p style={{ fontWeight: 600, fontSize: "0.84rem", overflow: "hidden", textOverflow: "ellipsis", whiteSpace: "nowrap", margin: 0, color: isSel ? "var(--accent)" : "var(--foreground)" }}>
                  {db.display_name}
                </p>
                <p style={{ fontSize: "0.71rem", color: "var(--muted)", margin: "2px 0 0" }}>
                  {db.db_type} · {db.schema_name}
                </p>
              </div>
              {isSel && <Check size={13} color="var(--primary)" />}
            </button>
          );
        })}
      </div>
      <div style={{ padding: "8px 14px", borderTop: "1px solid var(--card-border)", background: "var(--sidebar-hover)" }}>
        <a href="/databases" style={{ fontSize: "0.76rem", color: "var(--primary)", fontWeight: 600, textDecoration: "none", display: "inline-block" }}>
          + Register new database
        </a>
      </div>
    </div>
  );
}

/* ── Action buttons below AI messages ── */
function MessageActions({
  content,
  onRegenerate,
  onExpand,
  hasCharts
}: {
  content: string;
  onRegenerate?: () => void;
  onExpand?: () => void;
  hasCharts?: boolean;
}) {
  const [copied, setCopied] = useState(false);
  const [liked, setLiked] = useState<"up" | "down" | null>(null);

  const handleCopy = async () => {
    await navigator.clipboard.writeText(content);
    setCopied(true);
    setTimeout(() => setCopied(false), 2000);
  };

  return (
    <div className="msg-actions">
      <button className={`msg-action-btn${liked === "up" ? " active" : ""}`} onClick={() => setLiked(v => v === "up" ? null : "up")} title="Good response">
        <ThumbsUp size={14} />
      </button>
      <button className={`msg-action-btn${liked === "down" ? " active" : ""}`} onClick={() => setLiked(v => v === "down" ? null : "down")} title="Bad response">
        <ThumbsDown size={14} />
      </button>
      <button className="msg-action-btn" onClick={handleCopy} title={copied ? "Copied!" : "Copy"}>
        {copied ? <Check size={14} /> : <Copy size={14} />}
      </button>
      {onRegenerate && (
        <button className="msg-action-btn" onClick={onRegenerate} title="Regenerate">
          <RotateCcw size={14} />
        </button>
      )}
      {hasCharts && onExpand && (
        <button className="msg-action-btn" onClick={onExpand} title="Expand Chart View" style={{ color: "var(--primary)" }}>
          <Maximize2 size={14} />
          <span style={{ marginLeft: 4, fontSize: "0.7rem", fontWeight: 600 }}>Expand</span>
        </button>
      )}
    </div>
  );
}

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
  if (html.includes("</head>")) {
    return html.replace("</head>", `${animationCss}</head>`);
  }
  return animationCss + html;
};

/* ── Data Table component (CSV view) ── */
function DataTable({ data, title = "Query Results" }: {
  data: Record<string, unknown>[],
  title?: string
}) {
  if (!data || data.length === 0) return null;

  const headers = Object.keys(data[0]);
  const displayData = data.slice(0, 5);

  const openFullView = () => {
    const csvData = [
      headers.join(","),
      ...data.map(row => headers.map(h => {
        const val = row[h] ?? "";
        const strVal = typeof val === "object" ? JSON.stringify(val) : String(val);
        return `"${strVal.replace(/"/g, '""')}"`;
      }).join(","))
    ].join("\\n");

    const tableHtml = `
      <!DOCTYPE html>
      <html>
      <head>
        <title>${title}</title>
        <style>
          body { font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif; padding: 40px; color: #333; background: #fcfcfc; }
          .header { display: flex; justify-content: space-between; align-items: center; margin-bottom: 24px; }
          h2 { margin: 0; color: #111; font-size: 1.5rem; }
          .btn {
            background: #2e7d32; color: white; border: none; padding: 10px 20px;
            border-radius: 8px; cursor: pointer; font-weight: 600; font-size: 0.9rem;
            box-shadow: 0 2px 4px rgba(0,0,0,0.1); transition: background 0.2s;
          }
          .btn:hover { background: #1b5e20; }
          table { width: 100%; border-collapse: collapse; box-shadow: 0 1px 3px rgba(0,0,0,0.1); border-radius: 12px; overflow: hidden; background: white; }
          th { background: #f8f9fa; padding: 14px 18px; text-align: left; border-bottom: 2px solid #dee2e6; color: #495057; font-weight: 700; font-size: 0.9rem; }
          td { padding: 12px 18px; border-bottom: 1px solid #eee; white-space: nowrap; font-size: 0.85rem; }
          tr:hover { background: #f9f9f9; }
        </style>
      </head>
      <body>
        <div class="header">
          <h2>${title} <span style="color: #888; font-weight: 400; font-size: 1rem;">(${data.length} records)</span></h2>
          <button class="btn" onclick="downloadCsv()">Download CSV</button>
        </div>
        <div style="overflow-x: auto; border-radius: 12px; border: 1px solid #eee;">
          <table>
            <thead>
              <tr>${headers.map(h => `<th>${h}</th>`).join("")}</tr>
            </thead>
            <tbody>
              ${data.map(row => `
                <tr>
                  ${headers.map(h => {
                    const val = row[h];
                    const displayVal = typeof val === "object" ? JSON.stringify(val) : String(val ?? "");
                    return `<td>${displayVal.replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;")}</td>`;
                  }).join("")}
                </tr>
              `).join("")}
            </tbody>
          </table>
        </div>
        <script>
          function downloadCsv() {
            const csv = \`${csvData}\`;
            const blob = new Blob([csv], { type: "text/csv;charset=utf-8;" });
            const url = URL.createObjectURL(blob);
            const link = document.createElement("a");
            link.href = url;
            link.setAttribute("download", "${title.replace(/\s+/g, "_")}.csv");
            document.body.appendChild(link);
            link.click();
            document.body.removeChild(link);
          }
        </script>
      </body>
      </html>
    `;
    const blob = new Blob([tableHtml], { type: "text/html" });
    const url = URL.createObjectURL(blob);
    window.open(url, "_blank");
  };

  const downloadCsv = () => {
    const csvContent = [
      headers.join(","),
      ...data.map(row => headers.map(h => {
        const val = row[h] ?? "";
        const strVal = typeof val === "object" ? JSON.stringify(val) : String(val);
        return `"${strVal.replace(/"/g, '""')}"`;
      }).join(","))
    ].join("\n");

    const blob = new Blob([csvContent], { type: "text/csv;charset=utf-8;" });
    const url = URL.createObjectURL(blob);
    const link = document.createElement("a");
    link.href = url;
    link.setAttribute("download", "query_results.csv");
    document.body.appendChild(link);
    link.click();
    document.body.removeChild(link);
  };

  return (
    <div className="card" style={{ marginTop: 12, overflow: "hidden", background: "#fff", display: "flex", flexDirection: "column", border: "1px solid var(--card-border)", borderRadius: 12 }}>
      <div style={{
        padding: "10px 16px", borderBottom: "1px solid var(--card-border)",
        display: "flex", alignItems: "center", justifyContent: "space-between",
        background: "rgba(0,0,0,0.02)"
      }}>
        <div style={{ display: "flex", alignItems: "center", gap: 10 }}>
          <Table size={14} color="var(--primary)" />
          <span style={{ fontSize: "0.8rem", fontWeight: 700, color: "var(--foreground)" }}>{title} ({data.length} rows)</span>
        </div>
        <div style={{ display: "flex", gap: 8 }}>
          {data.length > 5 && (
            <button
              onClick={openFullView}
              className="btn btn-outline"
              title="Open Full Results in New Tab"
              style={{ padding: "4px 10px", fontSize: "0.7rem", gap: 5, borderColor: "var(--primary)", color: "var(--primary)" }}
            >
              <Maximize2 size={12} />
              Full View
            </button>
          )}
          <button
            onClick={downloadCsv}
            className="btn btn-outline"
            title="Download CSV"
            style={{ padding: "4px 10px", fontSize: "0.7rem", gap: 5 }}
          >
            <Database size={12} />
            Download CSV
          </button>
        </div>
      </div>
      <div style={{ padding: 0, overflowX: "auto" }}>
        <table style={{ width: "100%", borderCollapse: "collapse", fontSize: "0.8rem", textAlign: "left" }}>
          <thead style={{ background: "rgba(0,0,0,0.01)", borderBottom: "1px solid var(--card-border)" }}>
            <tr>
              {headers.map((h, i) => <th key={i} style={{ padding: "10px 14px", fontWeight: 600, color: "var(--muted)", whiteSpace: "nowrap" }}>{h}</th>)}
            </tr>
          </thead>
          <tbody>
            {displayData.map((row, i) => (
              <tr key={i} style={{ borderBottom: "1px solid var(--card-border)", transition: "background 0.15s" }} onMouseEnter={e => e.currentTarget.style.background = "rgba(0,0,0,0.02)"} onMouseLeave={e => e.currentTarget.style.background = "none"}>
                {headers.map((h, j) => {
                  const val = row[h];
                  const displayVal = typeof val === "object" ? JSON.stringify(val) : String(val ?? "");
                  return <td key={j} style={{ padding: "10px 14px", whiteSpace: "nowrap" }}>{displayVal}</td>;
                })}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </div>
  );
}

/* ── Message bubble ── */
function MessageBubble({ m, isLast, onRegenerate, onExpandChart }: {
  m: Message;
  isLast?: boolean;
  onRegenerate?: () => void;
  onExpandChart?: (html: string, title: string) => void;
}) {
  const [showSql, setShowSql] = useState(false);
  const isUser = m.role === "user";
  return (
    <motion.div
      initial={{ opacity: 0, y: 8 }}
      animate={{ opacity: 1, y: 0 }}
      transition={{ duration: 0.2 }}
      className={isUser ? undefined : "msg-actions-wrap"}
      style={{
        display: "flex",
        flexDirection: "column",
        alignItems: isUser ? "flex-end" : "flex-start",
        width: "100%",
        padding: "0",
      }}
    >
      {isUser ? (
        <div style={{ display: "flex", flexDirection: "column", alignItems: "flex-end", gap: 6, maxWidth: "85%" }}>
          <div style={{
            padding: "11px 16px",
            borderRadius: 18,
            background: "#f4f4f4",
            color: "var(--foreground)",
            fontSize: "0.92rem",
            lineHeight: 1.6,
            whiteSpace: "pre-wrap",
            border: "1px solid rgba(0,0,0,0.06)",
          }}>
            {m.content}
          </div>
        </div>
      ) : (
        <div style={{ width: "100%" }}>
          <div style={{
            fontSize: "0.92rem",
            lineHeight: 1.7,
            color: m.isError ? "var(--danger)" : "var(--foreground)",
          }}>
            <ReactMarkdown
              remarkPlugins={[remarkGfm]}
              components={{
                table: ({ children }) => (
                  <div style={{ overflowX: "auto", margin: "16px 0", borderRadius: 10, border: "1px solid var(--card-border)" }}>
                    <table style={{ width: "100%", borderCollapse: "collapse", fontSize: "0.85rem" }}>{children}</table>
                  </div>
                ),
                thead: ({ children }) => <thead style={{ background: "rgba(0,0,0,0.03)", borderBottom: "2px solid var(--card-border)" }}>{children}</thead>,
                th: ({ children }) => <th style={{ padding: "10px 14px", textAlign: "left", fontWeight: 700, color: "var(--primary)" }}>{children}</th>,
                td: ({ children }) => <td style={{ padding: "10px 14px", borderBottom: "1px solid var(--card-border)" }}>{children}</td>,
                tr: ({ children }) => <tr style={{ transition: "background 0.15s" }} onMouseEnter={e => e.currentTarget.style.background = "rgba(0,0,0,0.02)"} onMouseLeave={e => e.currentTarget.style.background = "none"}>{children}</tr>,
              }}
            >
              {m.content}
            </ReactMarkdown>
          </div>

          {/* SQL View Toggle */}
          {m.sql && (
            <div style={{ marginTop: 12 }}>
              <button
                onClick={() => setShowSql(!showSql)}
                className="btn btn-outline"
                style={{ padding: "4px 10px", fontSize: "0.75rem", gap: 5, color: "var(--muted)", display: "inline-flex", alignItems: "center", border: "1px solid var(--card-border)", borderRadius: "6px", background: showSql ? "rgba(0,0,0,0.04)" : "transparent", cursor: "pointer" }}
              >
                <Code size={12} />
                {showSql ? "Hide SQL" : "View SQL"}
              </button>
              {showSql && (
                <div style={{
                  marginTop: 8,
                  padding: 12,
                  background: "rgba(0,0,0,0.03)",
                  border: "1px solid var(--card-border)",
                  color: "var(--foreground)",
                  borderRadius: 8,
                  fontSize: "0.85rem",
                  fontFamily: "monospace",
                  whiteSpace: "pre-wrap",
                  overflowX: "auto"
                }}>
                  {m.sql}
                </div>
              )}
            </div>
          )}

          {/* Data Table / CSV View */}
          {m.data && m.data.length > 0 && (
            <DataTable data={m.data} title="Data Results" />
          )}

          {/* Charts */}
          {m.charts && m.charts.length > 0 && (
            <div style={{ marginTop: 12, display: "flex", flexDirection: "column", gap: 14 }}>
              {m.charts.map((chartHTML, idx) => {
                const titleMatch = chartHTML.match(/<title>(.*?)<\/title>/i) || chartHTML.match(/text:\s*['"](.*?)['"]/i);
                const title = titleMatch ? titleMatch[1] : `Chart ${idx + 1}`;

                return (
                  <div key={idx} className="card" style={{ overflow: "hidden", background: "#fff", display: "flex", flexDirection: "column" }}>
                    <div style={{
                      padding: "10px 16px", borderBottom: "1px solid var(--card-border)",
                      display: "flex", alignItems: "center", justifyContent: "space-between",
                      background: "rgba(0,0,0,0.02)"
                    }}>
                      <div style={{ display: "flex", alignItems: "center", gap: 10 }}>
                        <BarChart2 size={14} color="var(--primary)" />
                        <span style={{ fontSize: "0.8rem", fontWeight: 700, color: "var(--foreground)" }}>{title}</span>
                      </div>
                      <button
                        onClick={() => onExpandChart?.(chartHTML, title)}
                        className="btn btn-outline"
                        title="Analyze in Full View"
                        style={{ padding: "4px 10px", fontSize: "0.7rem", gap: 5 }}
                      >
                        <Maximize2 size={12} />
                        Full View
                      </button>
                    </div>
                    <div style={{ padding: 12 }}>
                      <iframe
                        srcDoc={injectChartAnimation(chartHTML)}
                        style={{ width: "100%", height: "320px", border: "none", display: "block" }}
                        title={title}
                        sandbox="allow-scripts"
                      />
                    </div>
                  </div>
                );
              })}
            </div>
          )}

          {/* Action buttons — only shown after streaming completes */}
          {!m.streaming && (
            <MessageActions
              content={m.content}
              onRegenerate={isLast ? onRegenerate : undefined}
              hasCharts={!!m.charts?.length}
              onExpand={() => m.charts?.[0] && onExpandChart?.(m.charts[0], "Chart Analysis")}
            />
          )}
        </div>
      )}
    </motion.div>
  );
}

/* ── Thinking indicator (ChatGPT-style dots) ── */
function ThinkingIndicator({ progress }: { progress: { step: string; label: string; status: "start" | "done" | "retry" }[] }) {
  return (
    <motion.div initial={{ opacity: 0 }} animate={{ opacity: 1 }}
      style={{ display: "flex", flexDirection: "column", gap: 10, padding: "8px 0" }}>
      <div style={{ display: "flex", alignItems: "center", gap: 12 }}>
        <motion.div
          animate={{
            scale: [1, 1.4, 1],
            opacity: [0.3, 1, 0.3],
          }}
          transition={{
            duration: 1.2,
            repeat: Infinity,
            ease: "easeInOut"
          }}
          style={{
            width: 10, height: 10,
            borderRadius: "50%",
            background: "var(--primary)",
            boxShadow: "0 0 10px var(--primary-glow)"
          }}
        />
        <span style={{ fontSize: "0.85rem", color: "var(--muted)", fontWeight: 500 }}>Thinking…</span>
      </div>
    </motion.div>
  );
}

/* ── Welcome screen ── */
function WelcomeScreen({ onSelectPrompt }: { onSelectPrompt: (p: string) => void }) {
  const examples = [
    {
      title: "Analyze database trends",
      desc: "Show me a summary of records in the active database",
      prompt: "Show me a summary of records in the active database.",
      icon: <Database size={16} />
    },
    {
      title: "Visualize query results",
      desc: "Compare active vs churned users this month",
      prompt: "Show me a chart comparing active vs churned users this month.",
      icon: <BarChart2 size={16} />
    },
    {
      title: "Top performing records",
      desc: "List the top 10 records by the most common metric",
      prompt: "List the top 10 records by the most commonly tracked metric.",
      icon: <Table size={16} />
    },
    {
      title: "Data quality check",
      desc: "Find any null or missing values in the main tables",
      prompt: "Check for null or missing values in the main tables.",
      icon: <Sparkles size={16} />
    }
  ];

  return (
    <div style={{
      flex: 1, display: "flex", flexDirection: "column",
      alignItems: "center", justifyContent: "center",
      padding: "40px 20px", gap: 28,
      background: "radial-gradient(circle at center, rgba(46,125,50,0.03) 0%, transparent 70%)"
    }}>
      <div style={{ display: "flex", flexDirection: "column", alignItems: "center", gap: 10, textAlign: "center" }}>
        <div style={{
          width: 52, height: 52, borderRadius: "50%",
          background: "rgba(46,125,50,0.08)",
          color: "var(--primary)",
          display: "flex", alignItems: "center", justifyContent: "center",
          marginBottom: 12,
          boxShadow: "0 4px 20px rgba(46,125,50,0.12)"
        }}>
          <Sparkles size={26} />
        </div>
        <h2 style={{ fontSize: "2rem", fontWeight: 800, color: "var(--foreground)", letterSpacing: "-0.03em" }}>
          Ready when you are.
        </h2>
        <p style={{ fontSize: "0.92rem", color: "var(--muted)", maxWidth: 440, lineHeight: 1.5 }}>
          Use the <strong>+</strong> button to connect a database, or choose one of the examples below to start:
        </p>
      </div>

      <div style={{
        display: "grid",
        gridTemplateColumns: "repeat(auto-fit, minmax(280px, 1fr))",
        gap: 14,
        width: "100%",
        maxWidth: 680,
        marginTop: 10
      }}>
        {examples.map((ex, i) => (
          <div
            key={i}
            onClick={() => onSelectPrompt(ex.prompt)}
            style={{
              padding: "16px",
              borderRadius: "14px",
              background: "#fff",
              border: "1px solid var(--card-border)",
              boxShadow: "0 2px 8px rgba(0,0,0,0.02)",
              cursor: "pointer",
              transition: "all 0.2s cubic-bezier(0.4, 0, 0.2, 1)",
              display: "flex",
              alignItems: "flex-start",
              gap: 12,
            }}
            onMouseEnter={e => {
              e.currentTarget.style.transform = "translateY(-2px)";
              e.currentTarget.style.borderColor = "var(--primary)";
              e.currentTarget.style.boxShadow = "0 6px 20px rgba(46,125,50,0.06)";
              e.currentTarget.style.background = "rgba(46,125,50,0.01)";
            }}
            onMouseLeave={e => {
              e.currentTarget.style.transform = "none";
              e.currentTarget.style.borderColor = "var(--card-border)";
              e.currentTarget.style.boxShadow = "0 2px 8px rgba(0,0,0,0.02)";
              e.currentTarget.style.background = "#fff";
            }}
          >
            <div style={{
              width: 32, height: 32, borderRadius: "8px",
              background: "rgba(46,125,50,0.08)",
              color: "var(--primary)",
              display: "flex", alignItems: "center", justifyContent: "center",
              flexShrink: 0
            }}>
              {ex.icon}
            </div>
            <div style={{ display: "flex", flexDirection: "column", gap: 3, textAlign: "left" }}>
              <h3 style={{ fontSize: "0.86rem", fontWeight: 700, color: "var(--foreground)", margin: 0 }}>
                {ex.title}
              </h3>
              <p style={{ fontSize: "0.76rem", color: "var(--muted)", margin: 0, lineHeight: 1.4 }}>
                {ex.desc}
              </p>
            </div>
          </div>
        ))}
      </div>
    </div>
  );
}

/* ── Main ChatInterface ── */
interface ChatInterfaceProps {
  conversationId: string | null;
  onConversationCreated?: (id: string) => void;
  onExpandChart?: (html: string, title: string) => void;
  compact?: boolean;
}

const WELCOME_MESSAGE: Message = {
  id: "welcome", role: "assistant",
  content: "Hello! I'm your AI Data Assistant.\nTap the **+** button below to select a database, then ask me anything in plain English.",
};

export default function ChatInterface({
  conversationId,
  onConversationCreated,
  onExpandChart,
  compact = false
}: ChatInterfaceProps) {
  const { orgId, activeDb, setActiveDb } = useApp();
  const { user } = useAuth();
  const sessionId = useRef(`sess_${Math.random().toString(36).slice(2)}`);

  const [messages, setMessages] = useState<Message[]>([WELCOME_MESSAGE]);
  const [input, setInput] = useState("");
  const [loading, setLoading] = useState(false);
  const [historyLoading, setHistoryLoading] = useState(false);
  const [progress, setProgress] = useState<{ step: string; label: string; status: "start" | "done" | "retry" }[]>([]);
  const endRef = useRef<HTMLDivElement>(null);
  const inputRef = useRef<HTMLTextAreaElement>(null);

  const [showSourcePicker, setShowSourcePicker] = useState(false);
  const sourcePickerRef = useRef<HTMLDivElement>(null);

  const isWelcomeOnly = messages.length === 1 && messages[0].id === "welcome";

  useEffect(() => {
    let cancelled = false;
    if (!conversationId) { setMessages([WELCOME_MESSAGE]); return; }
    setHistoryLoading(true);
    getChat(conversationId).then(r => {
      if (cancelled) return;
      if (r.success && r.messages) {
        const mapped: Message[] = r.messages.map((m: any) => {
          const tabularData = Array.isArray(m.data) ? m.data : undefined;
          return {
            id: m.message_id, role: m.role === "system" ? "assistant" : m.role,
            content: m.content ?? "", sql: m.sql ?? undefined,
            data: tabularData,
            understanding: m.understanding ?? undefined,
            query_type: m.query_type ?? undefined,
            charts: (m.charts as string[] | undefined) ?? undefined,
            isError: m.is_error,
          };
        });
        setMessages(mapped.length ? mapped : [WELCOME_MESSAGE]);
        
        // Auto-resume if last message is from user (unanswered pending query)
        if (mapped.length > 0 && mapped[mapped.length - 1].role === "user") {
          const lastUserMsg = mapped[mapped.length - 1].content;
          setTimeout(() => {
            if (!cancelled) {
              send(lastUserMsg, conversationId);
            }
          }, 100);
        }
      }
    }).catch(() => { if (!cancelled) setMessages([WELCOME_MESSAGE]); })
      .finally(() => { if (!cancelled) setHistoryLoading(false); });
    return () => { cancelled = true; };
  }, [conversationId]);

  useEffect(() => { endRef.current?.scrollIntoView({ behavior: "smooth" }); }, [messages, progress]);

  useEffect(() => {
    const handler = (e: MouseEvent) => {
      if (sourcePickerRef.current && !sourcePickerRef.current.contains(e.target as Node)) {
        setShowSourcePicker(false);
      }
    };
    document.addEventListener("mousedown", handler);
    return () => document.removeEventListener("mousedown", handler);
  }, []);

  // Auto-resize textarea
  const handleInputChange = (e: React.ChangeEvent<HTMLTextAreaElement>) => {
    setInput(e.target.value);
    e.target.style.height = "auto";
    e.target.style.height = Math.min(e.target.scrollHeight, 160) + "px";
  };

  const handleKeyDown = (e: React.KeyboardEvent<HTMLTextAreaElement>) => {
    if (e.key === "Enter" && !e.shiftKey) {
      e.preventDefault();
      send();
    }
  };

  const send = async (queryToSubmit?: string, overrideConvId?: string) => {
    const q = (queryToSubmit ?? input).trim();
    if (!q || loading || (!queryToSubmit && !activeDb)) return;

    if (!queryToSubmit) {
      setMessages(prev => [...prev.filter(m => m.id !== "welcome"), { id: Date.now().toString(), role: "user", content: q }]);
      setInput("");
      if (inputRef.current) inputRef.current.style.height = "auto";
    }
    
    setLoading(true);
    setProgress([]);

    const onEvent = (evt: StreamEvent) => {
      if (evt.type !== "progress") return;
      setProgress(prev => {
        const idx = prev.findIndex(p => p.step === evt.step);
        if (idx === -1) return [...prev, { step: evt.step, label: evt.label, status: evt.status }];
        const next = prev.slice();
        next[idx] = { step: evt.step, label: evt.label, status: evt.status };
        return next;
      });
    };

    try {
      const activeId = overrideConvId ?? conversationId;
      const data = await chatQueryStream({
        query: q, user_id: user?.user_id ?? "anonymous",
        org_id: orgId, db_id: activeDb?.db_id ?? "default",
        db_type: activeDb?.db_type ?? "postgresql",
        schema_name: activeDb?.schema_name ?? "public",
        session_id: sessionId.current, conversation_id: activeId ?? undefined,
      }, onEvent);

      if (data.conversation_id && data.conversation_id !== activeId) {
        onConversationCreated?.(data.conversation_id);
      }
      if (data.success) {
        setMessages(prev => [...prev, {
          id: (Date.now() + 1).toString(), role: "assistant",
          content: data.answer ?? "Done.", sql: data.sql, data: data.data,
          understanding: data.understanding, query_type: data.query_type,
          charts: data.visualizations,
        }]);
      } else {
        throw new Error(data.message ?? "Request failed");
      }
    } catch (err: unknown) {
      setMessages(prev => [...prev, {
        id: (Date.now() + 1).toString(), role: "assistant",
        content: `⚠️ ${err instanceof Error ? err.message : "Unknown error"}`,
        isError: true,
      }]);
    }

    setLoading(false);
    setProgress([]);
  };

  const [isFocused, setIsFocused] = useState(false);

  return (
    <div style={{ display: "flex", height: "100%", width: "100%", overflow: "hidden", background: "#fff" }}>
      <div style={{
        flex: 1,
        display: "flex",
        flexDirection: "column",
        height: "100%",
        minWidth: 0,
        transition: "all 0.4s cubic-bezier(0.4, 0, 0.2, 1)"
      }}>

        {/* Messages area */}
        {isWelcomeOnly ? (
          <WelcomeScreen onSelectPrompt={(prompt) => {
            setInput(prompt);
            if (inputRef.current) {
              inputRef.current.focus();
              setTimeout(() => {
                if (inputRef.current) {
                  inputRef.current.style.height = "auto";
                  inputRef.current.style.height = Math.min(inputRef.current.scrollHeight, 160) + "px";
                }
              }, 50);
            }
          }} />
        ) : (
          <div style={{ flex: 1, overflowY: "auto", padding: compact ? "16px 0" : "28px 0", display: "flex", flexDirection: "column", gap: 20 }}>
            <div style={{
              width: "100%",
              maxWidth: compact ? "100%" : 1000,
              margin: "0 auto",
              padding: compact ? "0 14px" : "0 40px",
              display: "flex", flexDirection: "column", gap: 22
            }}>
              <AnimatePresence>
                {messages.filter(m => m.id !== "welcome").map((m, idx, arr) => (
                  <MessageBubble
                    key={m.id} m={m}
                    isLast={idx === arr.length - 1 && m.role === "assistant"}
                    onExpandChart={onExpandChart}
                  />
                ))}
              </AnimatePresence>

              {loading && (
                <div style={{ padding: "2px 0" }}>
                  <ThinkingIndicator progress={progress} />
                </div>
              )}
              <div ref={endRef} />
            </div>
          </div>
        )}

        {/* Input area — ChatGPT style */}
        <div style={{ padding: compact ? "10px 12px 14px" : "14px 40px 24px", background: "#fff", flexShrink: 0 }}>
          <div style={{ maxWidth: compact ? "100%" : 760, margin: "0 auto" }}>
            <div ref={sourcePickerRef} style={{ position: "relative" }}>

              {/* DB selector popup */}
              <AnimatePresence>
                {showSourcePicker && (
                  <motion.div
                    initial={{ opacity: 0, y: 10, scale: 0.97 }}
                    animate={{ opacity: 1, y: 0, scale: 1 }}
                    exit={{ opacity: 0, y: 10 }}
                    style={{
                      position: "absolute",
                      bottom: "calc(100% + 10px)",
                      left: 0,
                      minWidth: 290,
                      maxWidth: 360,
                      zIndex: 200,
                      boxShadow: "0 8px 32px rgba(0,0,0,0.14), 0 0 0 1px rgba(0,0,0,0.06)",
                      overflow: "hidden",
                      border: "1px solid var(--card-border)",
                      borderRadius: 14,
                      background: "#fff",
                    }}
                  >
                    <div style={{ padding: "9px 12px", borderBottom: "1px solid var(--card-border)", fontSize: "0.71rem", color: "var(--muted)", fontWeight: 600, textTransform: "uppercase", letterSpacing: "0.05em" }}>
                      Select Database
                    </div>
                    <DBSelector
                      orgId={orgId}
                      activeDb={activeDb}
                      setActiveDb={(db) => { setActiveDb(db); setShowSourcePicker(false); }}
                    />
                  </motion.div>
                )}
              </AnimatePresence>

              <div style={{
                border: isFocused ? "1px solid var(--primary)" : "1px solid rgba(0,0,0,0.15)",
                borderRadius: 16,
                background: "#fff",
                boxShadow: isFocused ? "0 4px 20px rgba(46,125,50,0.15)" : "0 2px 12px rgba(0,0,0,0.08)",
                padding: "10px 14px 10px 12px",
                transition: "all 0.2s ease-in-out",
              }}>


                {/* Input row: + button · textarea · send button */}
                <div style={{ display: "flex", alignItems: "flex-end", gap: 0 }}>
                  <button
                    onClick={() => setShowSourcePicker(v => !v)}
                    title="Select database"
                    style={{
                      width: 30, height: 30, borderRadius: 8,
                      border: `1px solid ${showSourcePicker ? "var(--primary)" : "var(--card-border)"}`,
                      background: showSourcePicker ? "rgba(46,125,50,0.1)" : "var(--input-bg)",
                      color: showSourcePicker ? "var(--primary)" : "var(--muted)",
                      cursor: "pointer", display: "flex", alignItems: "center", justifyContent: "center",
                      flexShrink: 0, transition: "all 0.2s", marginRight: 10, marginBottom: 1,
                    }}
                  >
                    <Plus size={15} />
                  </button>

                  <textarea
                    ref={inputRef}
                    id="chat-input"
                    value={input}
                    onChange={handleInputChange}
                    onKeyDown={handleKeyDown}
                    onFocus={() => setIsFocused(true)}
                    onBlur={() => setIsFocused(false)}
                    placeholder={
                      activeDb ? `Ask about ${activeDb.display_name}…` : "Select a database with + or just ask…"
                    }
                    disabled={loading}
                    rows={1}
                    style={{
                      flex: 1, border: "none", outline: "none", resize: "none",
                      background: "transparent", color: "var(--foreground)",
                      fontSize: "0.92rem", lineHeight: 1.5, fontFamily: "inherit",
                      maxHeight: 160, overflowY: "auto",
                      paddingRight: 8,
                    }}
                  />

                  <div
                    title={
                      !activeDb && input.trim()
                        ? "Please choose a pool"
                        : activeDb && !input.trim()
                        ? "Please enter"
                        : !activeDb && !input.trim()
                        ? "Please choose a pool and enter"
                        : "Send"
                    }
                    style={{ display: "inline-flex", flexShrink: 0 }}
                  >
                    <button
                      id="chat-send"
                      onClick={() => send()}
                      disabled={loading || !input.trim() || !activeDb}
                      style={{
                        width: 32, height: 32, borderRadius: 9, border: "none",
                        background: loading || !input.trim() || !activeDb ? "#e5e5e5" : "#0d0d0d",
                        color: "#fff", cursor: loading || !input.trim() || !activeDb ? "not-allowed" : "pointer",
                        display: "flex", alignItems: "center", justifyContent: "center",
                        flexShrink: 0, transition: "background 0.2s",
                        pointerEvents: loading || !input.trim() || !activeDb ? "none" : "auto",
                      }}
                    >
                      {loading ? <Loader2 size={14} className="spin" /> : <Send size={14} />}
                    </button>
                  </div>
                </div>
              </div>
            </div>
          </div>
        </div>
      </div>
    </div>
  );
}
