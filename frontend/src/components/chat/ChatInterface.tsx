"use client";

import React, { useState, useRef, useEffect, useCallback } from "react";
import { motion, AnimatePresence } from "framer-motion";
import {
  Send, Loader2, Database, Table,
  BarChart2, Check, Sparkles, Plus, Search,
} from "lucide-react";
import {
  chatQueryStream, listDatabases, getChat, createChat,
  type DatabaseRecord, type StreamEvent,
} from "@/lib/api";
import { useApp } from "@/context/AppContext";
import { useAuth } from "@/context/AuthContext";
import type { Message } from "./types";
import MessageBubble, { ReasoningDropdown } from "./MessageBubble";

// ── DB selector ───────────────────────────────────────────────────────────────

function DBSelector({
  orgId,
  activeDb,
  setActiveDb,
}: {
  orgId: string;
  activeDb: DatabaseRecord | null;
  setActiveDb: (db: DatabaseRecord) => void;
}) {
  const [dbs, setDbs] = useState<DatabaseRecord[]>([]);
  const [loading, setLoading] = useState(false);
  const [searchQuery, setSearchQuery] = useState("");

  const load = useCallback(async () => {
    setLoading(true);
    try {
      const r = await listDatabases(orgId);
      if (r.success) setDbs(r.databases);
    } catch {}
    setLoading(false);
  }, [orgId]);

  useEffect(() => { load(); }, [load]);

  const filteredDbs = dbs.filter(db =>
    db.display_name.toLowerCase().includes(searchQuery.toLowerCase()) ||
    db.db_type.toLowerCase().includes(searchQuery.toLowerCase()) ||
    db.schema_name.toLowerCase().includes(searchQuery.toLowerCase())
  );

  return (
    <div>
      {dbs.length > 0 && (
        <div style={{ padding: "8px 14px", borderBottom: "1px solid var(--card-border)", display: "flex", alignItems: "center", gap: 8, background: "var(--sidebar-hover)" }}>
          <Search size={13} style={{ color: "var(--muted)" }} />
          <input
            type="text"
            placeholder="Search databases..."
            value={searchQuery}
            onChange={e => setSearchQuery(e.target.value)}
            style={{
              flex: 1,
              background: "transparent",
              border: "none",
              outline: "none",
              fontSize: "0.78rem",
              color: "var(--foreground)",
            }}
          />
        </div>
      )}
      <div style={{ maxHeight: 172, overflowY: "auto" }}>
        {loading ? (
          <div style={{ display: "flex", justifyContent: "center", padding: 20 }}>
            <Loader2 size={18} className="spin" style={{ color: "var(--primary)" }} />
          </div>
        ) : dbs.length === 0 ? (
          <div style={{ padding: "16px 14px", fontSize: "0.82rem", color: "var(--muted)", textAlign: "center" }}>
            No databases.{" "}
            <a href="/databases" style={{ color: "var(--primary)", fontWeight: 600 }}>Add one →</a>
          </div>
        ) : filteredDbs.length === 0 ? (
          <div style={{ padding: "16px 14px", fontSize: "0.82rem", color: "var(--muted)", textAlign: "center" }}>
            No matching databases found.
          </div>
        ) : filteredDbs.map(db => {
          const isSel = activeDb?.db_id === db.db_id;
          return (
            <button
              key={db.db_id}
              onClick={() => setActiveDb(db)}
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
                  {db.db_type}
                </p>
              </div>
              {isSel && <Check size={13} color="var(--primary)" />}
            </button>
          );
        })}
      </div>
      <div style={{ padding: "8px 14px", borderTop: "1px solid var(--card-border)", background: "var(--sidebar-hover)" }}>
        <a href="/databases?wizard=1" style={{ fontSize: "0.76rem", color: "var(--primary)", fontWeight: 600, textDecoration: "none", display: "inline-block" }}>
          + Register new database
        </a>
      </div>
    </div>
  );
}

// ── Thinking indicator ────────────────────────────────────────────────────────

function ThinkingIndicator() {
  return (
    <motion.div
      initial={{ opacity: 0 }}
      animate={{ opacity: 1 }}
      style={{ display: "flex", flexDirection: "column", gap: 10, padding: "8px 0" }}
    >
      <div style={{ display: "flex", alignItems: "center", gap: 12 }}>
        <motion.div
          animate={{ scale: [1, 1.4, 1], opacity: [0.3, 1, 0.3] }}
          transition={{ duration: 1.2, repeat: Infinity, ease: "easeInOut" }}
          style={{
            width: 10, height: 10, borderRadius: "50%",
            background: "var(--primary)",
            boxShadow: "0 0 10px var(--primary-glow)",
          }}
        />
        <span style={{ fontSize: "0.85rem", color: "var(--muted)", fontWeight: 500 }}>Thinking…</span>
      </div>
    </motion.div>
  );
}

// ── Welcome screen ────────────────────────────────────────────────────────────

// ── Welcome screen ────────────────────────────────────────────────────────────

function WelcomeScreen({
  onSelectPrompt,
  inputElement,
  recommendations = [],
  loading = false,
}: {
  onSelectPrompt: (p: string) => void;
  inputElement: React.ReactNode;
  recommendations?: any[];
  loading?: boolean;
}) {
  const staticExamples = [
    { title: "Analyze database trends",    desc: "Show me a summary of records in the active database",  prompt: "Show me a summary of records in the active database.",    icon: "database" },
    { title: "Visualize query results",    desc: "Compare active vs churned users this month",           prompt: "Show me a chart comparing active vs churned users this month.", icon: "bar-chart" },
    { title: "Top performing records",     desc: "List the top 10 records by the most common metric",    prompt: "List the top 10 records by the most commonly tracked metric.", icon: "table" },
    { title: "Data quality check",         desc: "Find any null or missing values in the main tables",   prompt: "Check for null or missing values in the main tables.",     icon: "sparkles" },
  ];

  const getIcon = (name: string) => {
    switch (name) {
      case "database":
        return <Database size={16} />;
      case "bar-chart":
        return <BarChart2 size={16} />;
      case "table":
        return <Table size={16} />;
      case "sparkles":
      default:
        return <Sparkles size={16} />;
    }
  };

  const items = recommendations.length > 0 ? recommendations : staticExamples;

  return (
    <div style={{
      flex: 1, display: "flex", flexDirection: "column",
      alignItems: "center", justifyContent: "center",
      padding: "40px 20px", gap: 28,
      background: "radial-gradient(circle at center, rgba(46,125,50,0.03) 0%, transparent 70%)",
    }}>
      <div style={{ display: "flex", flexDirection: "column", alignItems: "center", gap: 10, textAlign: "center" }}>
        <div style={{
          width: 52, height: 52, borderRadius: "50%",
          background: "rgba(46,125,50,0.08)", color: "var(--primary)",
          display: "flex", alignItems: "center", justifyContent: "center",
          marginBottom: 12, boxShadow: "0 4px 20px rgba(46,125,50,0.12)",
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

      <div style={{ width: "100%", maxWidth: 760 }}>{inputElement}</div>

      {loading ? (
        <div style={{ display: "grid", gridTemplateColumns: "repeat(auto-fit, minmax(280px, 1fr))", gap: 14, width: "100%", maxWidth: 680 }}>
          {Array.from({ length: 4 }).map((_, i) => (
            <motion.div
              key={i}
              animate={{ opacity: [0.4, 0.8, 0.4] }}
              transition={{ duration: 1.5, repeat: Infinity, ease: "easeInOut" }}
              style={{
                padding: 16, borderRadius: 14, background: "#fff",
                border: "1px solid var(--card-border)", boxShadow: "0 2px 8px rgba(0,0,0,0.02)",
                display: "flex", alignItems: "flex-start", gap: 12, height: 80,
              }}
            >
              <div style={{ width: 32, height: 32, borderRadius: 8, background: "rgba(0,0,0,0.05)", flexShrink: 0 }} />
              <div style={{ display: "flex", flexDirection: "column", gap: 8, flex: 1 }}>
                <div style={{ height: 14, borderRadius: 4, background: "rgba(0,0,0,0.06)", width: "60%" }} />
                <div style={{ height: 10, borderRadius: 4, background: "rgba(0,0,0,0.04)", width: "90%" }} />
              </div>
            </motion.div>
          ))}
        </div>
      ) : (
        <div style={{ display: "grid", gridTemplateColumns: "repeat(auto-fit, minmax(280px, 1fr))", gap: 14, width: "100%", maxWidth: 680 }}>
          {items.map((ex, i) => (
            <div
              key={i}
              onClick={() => onSelectPrompt(ex.prompt)}
              style={{
                padding: 16, borderRadius: 14, background: "#fff",
                border: "1px solid var(--card-border)", boxShadow: "0 2px 8px rgba(0,0,0,0.02)",
                cursor: "pointer", transition: "all 0.2s cubic-bezier(0.4,0,0.2,1)",
                display: "flex", alignItems: "flex-start", gap: 12,
              }}
              onMouseEnter={e => { e.currentTarget.style.transform = "translateY(-2px)"; e.currentTarget.style.borderColor = "var(--primary)"; e.currentTarget.style.boxShadow = "0 6px 20px rgba(46,125,50,0.06)"; e.currentTarget.style.background = "rgba(46,125,50,0.01)"; }}
              onMouseLeave={e => { e.currentTarget.style.transform = "none"; e.currentTarget.style.borderColor = "var(--card-border)"; e.currentTarget.style.boxShadow = "0 2px 8px rgba(0,0,0,0.02)"; e.currentTarget.style.background = "#fff"; }}
            >
              <div style={{ width: 32, height: 32, borderRadius: 8, background: "rgba(46,125,50,0.08)", color: "var(--primary)", display: "flex", alignItems: "center", justifyContent: "center", flexShrink: 0 }}>
                {getIcon(ex.icon)}
              </div>
              <div style={{ display: "flex", flexDirection: "column", gap: 3, textAlign: "left" }}>
                <h3 style={{ fontSize: "0.86rem", fontWeight: 700, color: "var(--foreground)", margin: 0 }}>{ex.title}</h3>
                <p style={{ fontSize: "0.76rem", color: "var(--muted)", margin: 0, lineHeight: 1.4 }}>{ex.desc}</p>
              </div>
            </div>
          ))}
        </div>
      )}
    </div>
  );
}

// ── Module-level message cache ────────────────────────────────────────────────

const _msgCache         = new Map<string, Message[]>();
const _streamingConvIds = new Set<string>();

// ── ChatInterface ─────────────────────────────────────────────────────────────

interface ChatInterfaceProps {
  conversationId: string | null;
  onConversationCreated?: (id: string) => void;
  onHistoryRefresh?: () => void;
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
  onHistoryRefresh,
  onExpandChart,
  compact = false,
}: ChatInterfaceProps) {
  const { orgId, activeDb, setActiveDb } = useApp();
  const { user } = useAuth();
  const sessionId = useRef(`sess_${Math.random().toString(36).slice(2)}`);

  const [messages, setMessages] = useState<Message[]>([WELCOME_MESSAGE]);
  const [input, setInput] = useState("");
  const [loading, setLoading] = useState(false);
  const [historyLoading, setHistoryLoading] = useState(false);
  const [isTransitioning, setIsTransitioning] = useState(false);
  const [progress, setProgress] = useState<{ step: string; label: string; status: "start" | "done" | "retry" }[]>([]);
  const [recommendations, setRecommendations] = useState<any[]>([]);
  const [recsLoading, setRecsLoading] = useState(false);
  const endRef = useRef<HTMLDivElement>(null);
  const inputRef = useRef<HTMLTextAreaElement>(null);
  const isSwitchingRef = useRef(false);

  const [showSourcePicker, setShowSourcePicker] = useState(false);
  const sourcePickerRef = useRef<HTMLDivElement>(null);
  const [isFocused, setIsFocused] = useState(false);

  const conversationIdRef = useRef<string | null>(conversationId);
  const streamTokenRef = useRef(0);
  const skipNextLoadRef = useRef(false);

  // ── Fetch dynamic query recommendations based on selected database schema ──
  useEffect(() => {
    if (!orgId || !activeDb) {
      setRecommendations([]);
      return;
    }

    let cancelled = false;
    setRecsLoading(true);

    const API_BASE = process.env.NEXT_PUBLIC_API_URL || "http://localhost:5000";
    const url = `${API_BASE}/recommend-queries?org_id=${encodeURIComponent(orgId)}&db_id=${encodeURIComponent(activeDb.db_id)}`;

    fetch(url, { credentials: "include" })
      .then(res => {
        if (!res.ok) throw new Error("Failed to fetch");
        return res.json();
      })
      .then(data => {
        if (!cancelled && data.success && Array.isArray(data.recommendations)) {
          setRecommendations(data.recommendations);
        }
      })
      .catch(err => {
        console.error("Error fetching recommended queries:", err);
      })
      .finally(() => {
        if (!cancelled) setRecsLoading(false);
      });

    return () => {
      cancelled = true;
    };
  }, [orgId, activeDb?.db_id]);

  useEffect(() => { conversationIdRef.current = conversationId; }, [conversationId]);

  const isWelcomeOnly = messages.length === 1 && messages[0].id === "welcome";

  // ── Load / switch conversation ──────────────────────────────────────────────

  useEffect(() => {
    if (skipNextLoadRef.current) {
      skipNextLoadRef.current = false;
      return;
    }

    isSwitchingRef.current = true;
    setIsTransitioning(true);
    setMessages([]); // Clear messages immediately to show a blank chat UI
    streamTokenRef.current++;
    const tokenAtLoad = streamTokenRef.current;
    setLoading(false);
    setProgress([]);

    let cancelled = false;
    let pollIntervalId: ReturnType<typeof setInterval> | null = null;
    if (!conversationId) { setMessages([WELCOME_MESSAGE]); setIsTransitioning(false); return; }

    const cached = _msgCache.get(conversationId);
    if (cached) {
      setMessages(cached);
      setHistoryLoading(false);
      return;
    }

    const mapMessages = (raw: any[]): Message[] =>
      raw.map((m: any) => ({
        id: m.message_id,
        role: m.role === "system" ? "assistant" : m.role,
        content: m.content ?? "",
        sql: m.sql ?? undefined,
        data: Array.isArray(m.data) ? m.data : undefined,
        understanding: m.understanding ?? undefined,
        query_type: m.query_type ?? undefined,
        markdown_type: m.markdown_type ?? undefined,
        charts: (m.charts as string[] | undefined) ?? undefined,
        isError: m.is_error,
        steps: m.steps ?? undefined,
        duration: m.duration ?? undefined,
      }));

    setHistoryLoading(true);
    getChat(conversationId)
      .then(r => {
        if (cancelled) return;
        if (r.success && r.messages) {
          const mapped = mapMessages(r.messages);
          const toShow = mapped.length ? mapped : [WELCOME_MESSAGE];
          setMessages(toShow);
          if (mapped.length) _msgCache.set(conversationId, mapped);

          if (mapped.length > 0 && mapped[mapped.length - 1].role === "user") {
            const lastQ = mapped[mapped.length - 1].content;

            if (_streamingConvIds.has(conversationId)) {
              // A stream is live in the background for this conversation.
              // Poll until the assistant response is saved — no duplicate submit.
              setLoading(true);
              const pollConvId = conversationId;
              pollIntervalId = setInterval(async () => {
                if (cancelled) { clearInterval(pollIntervalId!); pollIntervalId = null; return; }
                try {
                  const pr = await getChat(pollConvId);
                  if (!pr.success || !pr.messages) return;
                  const pMapped = mapMessages(pr.messages);
                  if (pMapped.length > 0 && pMapped[pMapped.length - 1].role !== "user") {
                    clearInterval(pollIntervalId!);
                    pollIntervalId = null;
                    if (!cancelled) {
                      setMessages(pMapped);
                      _msgCache.set(pollConvId, pMapped);
                      setLoading(false);
                      setProgress([]);
                    }
                  }
                } catch {}
              }, 2500);
            } else {
              // No active stream — auto-resume only for page-refresh recovery.
              setTimeout(() => {
                if (!cancelled && streamTokenRef.current === tokenAtLoad) {
                  send(lastQ, conversationId);
                }
              }, 100);
            }
          }
        }
      })
      .catch(() => { if (!cancelled) setMessages([WELCOME_MESSAGE]); })
      .finally(() => { if (!cancelled) setHistoryLoading(false); });

    return () => {
      cancelled = true;
      if (pollIntervalId) { clearInterval(pollIntervalId); pollIntervalId = null; }
    };
  }, [conversationId]);

  useEffect(() => {
    if (messages.length === 0) return;
    if (isSwitchingRef.current) {
      endRef.current?.scrollIntoView({ behavior: "auto" });
      isSwitchingRef.current = false;
      const timer = setTimeout(() => {
        setIsTransitioning(false);
      }, 100);
      return () => clearTimeout(timer);
    } else {
      endRef.current?.scrollIntoView({ behavior: "smooth" });
    }
  }, [messages, progress]);

  useEffect(() => {
    const handler = (e: MouseEvent) => {
      if (sourcePickerRef.current && !sourcePickerRef.current.contains(e.target as Node)) {
        setShowSourcePicker(false);
      }
    };
    document.addEventListener("mousedown", handler);
    return () => document.removeEventListener("mousedown", handler);
  }, []);

  // ── Input helpers ───────────────────────────────────────────────────────────

  const handleInputChange = (e: React.ChangeEvent<HTMLTextAreaElement>) => {
    setInput(e.target.value);
    e.target.style.height = "auto";
    e.target.style.height = Math.min(e.target.scrollHeight, 160) + "px";
  };

  const handleKeyDown = (e: React.KeyboardEvent<HTMLTextAreaElement>) => {
    if (e.key === "Enter" && !e.shiftKey) { e.preventDefault(); send(); }
  };

  // ── Send ────────────────────────────────────────────────────────────────────

  const send = async (queryToSubmit?: string, overrideConvId?: string, editMessageId?: string) => {
    const q = (queryToSubmit ?? input).trim();
    if (!q || loading || (!queryToSubmit && !activeDb)) return;

    let capturedConvId = overrideConvId ?? conversationId;

    if (!queryToSubmit) {
      setMessages(prev => [...prev.filter(m => m.id !== "welcome"), { id: Date.now().toString(), role: "user", content: q }]);
      setInput("");
      if (inputRef.current) inputRef.current.style.height = "auto";
    }

    setLoading(true);
    setProgress([]);
    const myToken = ++streamTokenRef.current;

    if (capturedConvId === null) {
      try {
        const r = await createChat({ db_id: activeDb?.db_id, title: q.slice(0, 60) });
        if (r.success && r.conversation?.conversation_id) {
          if (streamTokenRef.current !== myToken) return;
          capturedConvId = r.conversation.conversation_id;
          skipNextLoadRef.current = true;
          onConversationCreated?.(capturedConvId);
        }
      } catch {}
    }

    // Register the active stream so other component instances can detect it
    // and poll instead of auto-resuming (prevents duplicate submissions).
    if (capturedConvId) _streamingConvIds.add(capturedConvId);

    const onEvent = (evt: StreamEvent) => {
      if (evt.type !== "progress") return;
      if (streamTokenRef.current !== myToken) return;
      setProgress(prev => {
        const idx = prev.findIndex(p => p.step === evt.step);
        if (idx === -1) return [...prev, { ...evt }];
        const next = prev.slice();
        next[idx] = { ...evt };
        return next;
      });
    };

    try {
      const data = await chatQueryStream({
        query: q, user_id: user?.user_id ?? "anonymous",
        org_id: orgId, db_id: activeDb?.db_id ?? "default",
        db_type: activeDb?.db_type ?? "postgresql",
        schema_name: activeDb?.schema_name ?? "public",
        session_id: sessionId.current, conversation_id: capturedConvId ?? undefined,
        message_id: editMessageId,
      }, onEvent);

      const isSameConversation =
        conversationIdRef.current === capturedConvId ||
        conversationIdRef.current === data.conversation_id;

      if (data.conversation_id && data.conversation_id !== capturedConvId) {
        if (isSameConversation) {
          onConversationCreated?.(data.conversation_id);
        } else {
          onHistoryRefresh?.();
        }
      }

      if (data.success) {
        if (isSameConversation) {
          setMessages(prev => {
            const updated = prev.map((msg, i) => {
              if (msg.role === "user" && i === prev.length - 1 && data.user_message_id) {
                return { ...msg, id: data.user_message_id };
              }
              return msg;
            });
            const newMsg: Message = {
              id: data.assistant_message_id || (Date.now() + 1).toString(),
              role: "assistant",
              content: data.answer ?? "Done.",
              sql: data.sql,
              data: data.data,
              understanding: data.understanding,
              query_type: data.query_type,
              markdown_type: data.markdown_type,
              charts: data.visualizations,
              follow_up_questions: data.follow_up_questions,
              steps: data.steps,
              duration: data.duration,
              animate: true,
            };
            const next = [...updated, newMsg];
            const convId = capturedConvId ?? conversationIdRef.current;
            if (convId) _msgCache.set(convId, next);
            return next;
          });
        } else {
          // Stream finished while the user was on a different conversation.
          // Evict the stale cache entry so the next visit fetches fresh data from the API.
          if (capturedConvId) _msgCache.delete(capturedConvId);
        }
      } else if (isSameConversation) {
        throw new Error(data.message ?? "Request failed");
      } else {
        if (capturedConvId) _msgCache.delete(capturedConvId);
      }
    } catch (err: unknown) {
      if (conversationIdRef.current === capturedConvId) {
        setMessages(prev => [...prev, {
          id: (Date.now() + 1).toString(), role: "assistant",
          content: `⚠️ ${err instanceof Error ? err.message : "Unknown error"}`,
          isError: true,
        }]);
      } else if (capturedConvId) {
        _msgCache.delete(capturedConvId);
      }
    } finally {
      if (capturedConvId) _streamingConvIds.delete(capturedConvId);
    }

    if (streamTokenRef.current === myToken) {
      setLoading(false);
      setProgress([]);
    }
  };

  // ── Input box (shared between welcome + messages view) ──────────────────────

  const inputBox = (
    <div ref={sourcePickerRef} style={{ position: "relative" }}>
      <AnimatePresence>
        {showSourcePicker && (
          <>
            <div style={{ position: "fixed", inset: 0, zIndex: 199 }} onClick={() => setShowSourcePicker(false)} />
            <motion.div
              initial={{ opacity: 0, y: 10, scale: 0.97 }}
              animate={{ opacity: 1, y: 0, scale: 1 }}
              exit={{ opacity: 0, y: 10 }}
              style={{
                position: "absolute", bottom: "calc(100% + 10px)", left: 0,
                minWidth: 290, maxWidth: 360, zIndex: 200,
                boxShadow: "0 8px 32px rgba(0,0,0,0.14), 0 0 0 1px rgba(0,0,0,0.06)",
                overflow: "hidden", border: "1px solid var(--card-border)", borderRadius: 14, background: "#fff",
              }}
            >
              <div style={{ padding: "9px 12px", borderBottom: "1px solid var(--card-border)", fontSize: "0.71rem", color: "var(--muted)", fontWeight: 600, textTransform: "uppercase", letterSpacing: "0.05em" }}>
                Select Database
              </div>
              <DBSelector orgId={orgId} activeDb={activeDb} setActiveDb={db => { setActiveDb(db); setShowSourcePicker(false); }} />
            </motion.div>
          </>
        )}
      </AnimatePresence>

      <div style={{
        border: isFocused ? "1px solid var(--primary)" : "1px solid rgba(0,0,0,0.15)",
        borderRadius: 16, background: "#fff",
        boxShadow: isFocused ? "0 4px 20px rgba(46,125,50,0.15)" : "0 2px 12px rgba(0,0,0,0.08)",
        padding: "10px 14px 10px 12px", transition: "all 0.2s ease-in-out",
      }}>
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
            placeholder={activeDb ? `Ask about ${activeDb.display_name}…` : "Select a database with + or just ask…"}
            disabled={loading}
            rows={1}
            style={{
              flex: 1, border: "none", outline: "none", resize: "none",
              background: "transparent", color: "var(--foreground)",
              fontSize: "0.92rem", lineHeight: 1.5, fontFamily: "inherit",
              maxHeight: 160, overflowY: "auto", paddingRight: 8,
            }}
          />

          <div
            title={!activeDb && input.trim() ? "Please choose a pool" : activeDb && !input.trim() ? "Please enter" : !activeDb && !input.trim() ? "Please choose a pool and enter" : "Send"}
            style={{ display: "inline-flex", flexShrink: 0 }}
          >
            <button
              id="chat-send"
              onClick={() => send()}
              disabled={loading || !input.trim() || !activeDb}
              style={{
                width: 32, height: 32, borderRadius: 9, border: "none",
                background: loading || !input.trim() || !activeDb ? "#e5e5e5" : "#0d0d0d",
                color: "#fff",
                cursor: loading || !input.trim() || !activeDb ? "not-allowed" : "pointer",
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
  );

  // ── Render ──────────────────────────────────────────────────────────────────

  return (
    <div style={{ display: "flex", height: "100%", width: "100%", overflow: "hidden", background: "#fff" }}>
      <div style={{ flex: 1, display: "flex", flexDirection: "column", height: "100%", minWidth: 0, transition: "all 0.4s cubic-bezier(0.4,0,0.2,1)" }}>

        {historyLoading ? (
          <div style={{ flex: 1 }} />
        ) : isWelcomeOnly ? (
          <WelcomeScreen
            onSelectPrompt={prompt => {
              if (activeDb) {
                setMessages(prev => [
                  ...prev.filter(m => m.id !== "welcome"),
                  { id: Date.now().toString(), role: "user", content: prompt },
                ]);
                send(prompt);
              } else {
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
              }
            }}
            inputElement={inputBox}
            recommendations={recommendations}
            loading={recsLoading}
          />
        ) : (
          <div style={{
            flex: 1,
            overflowY: "auto",
            padding: compact ? "16px 0" : "28px 0",
            display: "flex",
            flexDirection: "column",
            gap: 20,
            opacity: isTransitioning ? 0 : 1,
            transition: isTransitioning ? "none" : "opacity 0.15s ease-in-out",
          }}>
            <div style={{
              width: "100%", maxWidth: compact ? "100%" : 1000,
              margin: "0 auto", padding: compact ? "0 14px" : "0 40px",
              display: "flex", flexDirection: "column", gap: 22,
            }}>
              <AnimatePresence>
                {messages.filter(m => m.id !== "welcome").map((m, idx, arr) => (
                  <MessageBubble
                    key={m.id}
                    m={m}
                    isLast={idx === arr.length - 1 && m.role === "assistant"}
                    onExpandChart={onExpandChart}
                    onFollowUpSelect={(q) => {
                      setMessages(prev => [
                        ...prev.filter(m => m.id !== "welcome"),
                        { id: Date.now().toString(), role: "user", content: q },
                      ]);
                      send(q);
                    }}
                    onEditSubmit={(messageId, newContent) => {
                      setMessages(prev => {
                        const idx = prev.findIndex(msg => msg.id === messageId);
                        if (idx === -1) return prev;
                        const updatedMsg = { ...prev[idx], content: newContent };
                        return [...prev.slice(0, idx), updatedMsg];
                      });
                      send(newContent, undefined, messageId);
                    }}
                  />
                ))}
              </AnimatePresence>

              {loading && (
                <div style={{ padding: "2px 0" }}>
                  <ReasoningDropdown steps={progress} active={true} />
                </div>
              )}
              <div ref={endRef} />
            </div>
          </div>
        )}

        {!isWelcomeOnly && (
          <div style={{ padding: compact ? "10px 12px 14px" : "14px 40px 24px", background: "#fff", flexShrink: 0 }}>
            <div style={{ maxWidth: compact ? "100%" : 760, margin: "0 auto" }}>
              {inputBox}
            </div>
          </div>
        )}
      </div>
    </div>
  );
}
