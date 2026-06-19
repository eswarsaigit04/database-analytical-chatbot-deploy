"use client";

import { useState, useEffect, useCallback } from "react";
import { motion, AnimatePresence } from "framer-motion";
import {
  Database, RefreshCw, Search, Table as TableIcon,
  AlertCircle, Loader2, RotateCcw, Columns,
} from "lucide-react";
import Sidebar from "@/components/layout/Sidebar";
import AuthGuard from "@/components/shared/AuthGuard";
import { inspectSchema, syncSchema, resetSchema } from "@/lib/api";
import { useApp } from "@/context/AppContext";
import { useAuth } from "@/context/AuthContext";
import { NotificationBell } from "@/components/notifications/NotificationBell";
import { ConfirmDialog, CONFIRM_CLOSED, type ConfirmDialogState } from "@/components/ui/ConfirmDialog";
import { ToastContainer, useToast } from "@/components/ui";

interface ColMeta {
  name: string;
  type?: string;
  description?: string;
  is_pk?: boolean;
  foreign_key_table?: string;
}
interface TableMeta {
  table_name: string;
  db_id: string;
  table_details: { description?: string; columns?: ColMeta[] | Record<string, ColMeta>; };
}

function normaliseColumns(raw: ColMeta[] | Record<string, ColMeta> | undefined): ColMeta[] {
  if (!raw) return [];
  if (Array.isArray(raw)) {
    return raw.map((col, idx) => ({
      ...col,
      name: col.name ?? String(idx)
    }));
  }
  // Record format: { col_name: { type } } or { "0": { name: "col_name" } }
  return Object.entries(raw).map(([colName, meta]) => {
    const name = meta.name || colName;
    return { ...meta, name };
  });
}

export function SchemaPageContent({ embedded = false }: { embedded?: boolean } = {}) {
  const { orgId, activeDb } = useApp();
  const { user } = useAuth();
  const dbId = activeDb?.db_id ?? "default";

  const [tables, setTables] = useState<TableMeta[]>([]);
  const [loading, setLoading] = useState(true);
  const [syncing, setSyncing] = useState(false);
  const [search, setSearch] = useState("");
  const [confirmState, setConfirmState] = useState<ConfirmDialogState>(CONFIRM_CLOSED);
  const { toasts, showToast, dismiss } = useToast();
  const [selected, setSelected] = useState<string | null>(null);
  const [sidebarCollapsed, setSidebarCollapsed] = useState(false);

  const load = useCallback(async () => {
    setLoading(true);
    try {
      const r = await inspectSchema(orgId, dbId);
      if (r.success) setTables(r.tables as unknown as TableMeta[]);
      else showToast("error", "Failed to load schema.");
    } catch (e: unknown) {
      showToast("error", e instanceof Error ? e.message : "Failed to load schema.");
    }
    setLoading(false);
  }, [orgId, dbId]);

  useEffect(() => { load(); }, [load]);

  const handleSync = async () => {
    setSyncing(true);
    try {
      const r = await syncSchema({ org_id: orgId, db_id: dbId });
      if (r.success) { showToast("success", r.message ?? "Schema sync complete."); load(); }
      else showToast("error", r.message ?? "Sync failed.");
    } catch (e: unknown) {
      showToast("error", e instanceof Error ? e.message : "Sync failed.");
    } finally { setSyncing(false); }
  };

  const handleReset = () => {
    setConfirmState({
      open: true,
      title: "Rebuild index?",
      message: "This will clear all cached schema data and rebuild the index from scratch.",
      detail: "Your actual database and all its data remain completely untouched.",
      variant: "reset",
      confirmLabel: "Yes, Rebuild",
      onConfirm: async () => {
        setConfirmState(CONFIRM_CLOSED);
        setSyncing(true);
        try {
          const r = await resetSchema({ org_id: orgId, db_id: dbId });
          if (r.success) { showToast("success", r.message ?? "Reset complete."); load(); }
          else showToast("error", r.message ?? "Reset failed.");
        } catch (e: unknown) {
          showToast("error", e instanceof Error ? e.message : "Reset failed.");
        } finally { setSyncing(false); }
      },
    });
  };

  const filtered = tables.filter(t => t.table_name.toLowerCase().includes(search.toLowerCase()));

  const inner = (
    <>
      <ConfirmDialog {...confirmState} onCancel={() => setConfirmState(CONFIRM_CLOSED)} />
      <ToastContainer toasts={toasts} onClose={dismiss} />
      {!embedded && <Sidebar collapsed={sidebarCollapsed} onToggle={() => setSidebarCollapsed(v => !v)} />}
      <main>
        <div className="page-header">
          <div>
            <h2 style={{ fontSize: "1rem", fontWeight: 700 }}>Database Schema</h2>
            <p style={{ fontSize: "0.75rem", color: "var(--muted)" }}>
              {activeDb ? `${activeDb.display_name} · ${tables.length} tables indexed` : "No database selected"}
            </p>
          </div>
          <div style={{ display: "flex", alignItems: "center", gap: 10 }}>
            <button className="btn btn-danger" onClick={handleReset} disabled={syncing || !activeDb}
              style={{ fontSize: "0.8rem", padding: "7px 13px" }}>
              <RotateCcw size={13} /> Reset
            </button>
            <button className="btn btn-primary" onClick={handleSync} disabled={syncing || !activeDb}
              style={{ fontSize: "0.8rem", padding: "7px 16px" }}>
              {syncing ? <><Loader2 size={13} className="spin" /> Syncing…</> : <><RefreshCw size={13} /> Sync Schema</>}
            </button>
            <NotificationBell orgId={user?.org_id ?? ""} userId={user?.user_id ?? ""} />
          </div>
        </div>

        <div className="page-body">
          {!activeDb && (
            <div className="alert alert-warn">
              <AlertCircle size={14} />
              No active database. Go to <a href="/databases" style={{ color: "var(--primary)", fontWeight: 600, marginLeft: 4 }}>Databases</a> to select one.
            </div>
          )}

          {/* Search */}
          <div style={{ position: "relative" }}>
            <Search size={15} style={{ position: "absolute", left: 12, top: "50%", transform: "translateY(-50%)", color: "var(--muted)" }} />
            <input type="text" placeholder="Search tables…" value={search} onChange={e => setSearch(e.target.value)}
              style={{ width: "100%", padding: "11px 12px 11px 36px", borderRadius: 10, border: "1px solid var(--card-border)", background: "var(--card-bg)", color: "var(--foreground)", fontSize: "0.88rem", outline: "none", fontFamily: "inherit" }} />
          </div>

          {/* Grid */}
          {loading ? (
            <div style={{ display: "flex", justifyContent: "center", padding: 60 }}>
              <Loader2 size={32} className="spin" style={{ color: "var(--primary)" }} />
            </div>
          ) : (
            <div style={{ display: "grid", gridTemplateColumns: "repeat(auto-fill,minmax(280px,1fr))", gap: 14 }}>
              {filtered.map((table, idx) => {
                const cols = normaliseColumns(table.table_details?.columns);
                const colCount = cols.length;
                const tableId = `${table.db_id}-${table.table_name}`;
                const isSel = selected === tableId;
                return (
                  <motion.div key={tableId} className="card"
                    initial={{ opacity: 0, scale: 0.96 }} animate={{ opacity: 1, scale: 1 }} transition={{ delay: idx * 0.025 }}
                    onClick={() => {
                      const nextSel = isSel ? null : tableId;
                      setSelected(nextSel);
                      if (nextSel) {
                        console.log(`[schema-debug] Clicked table "${table.table_name}". Schema data:`, {
                          table_name: table.table_name,
                          description: table.table_details?.description,
                          columns: cols,
                        });
                      }
                    }}
                    style={{ cursor: "pointer", border: `1px solid ${isSel ? "var(--primary)" : "var(--card-border)"}`, boxShadow: isSel ? "0 0 0 3px var(--primary-glow)" : "var(--shadow-sm)", transition: "all 0.2s", overflow: "hidden" }}
                    onMouseEnter={e => { if (!isSel) { e.currentTarget.style.borderColor = "var(--primary)"; e.currentTarget.style.transform = "translateY(-3px)"; } }}
                    onMouseLeave={e => { if (!isSel) { e.currentTarget.style.borderColor = "var(--card-border)"; e.currentTarget.style.transform = "none"; } }}>

                    <div style={{ padding: "16px 18px" }}>
                      <div style={{ display: "flex", gap: 11, alignItems: "flex-start", marginBottom: 10 }}>
                        <div style={{ padding: 8, borderRadius: 8, background: "rgba(46,125,50,0.09)", flexShrink: 0 }}>
                          <TableIcon size={17} color="var(--primary)" />
                        </div>
                        <h3 style={{ fontWeight: 700, fontSize: "0.9rem", margin: 0, wordBreak: "break-word", overflowWrap: "break-word", minWidth: 0 }}>{table.table_name}</h3>
                      </div>
                      <p style={{ fontSize: "0.77rem", color: "var(--muted)", lineHeight: 1.5, marginBottom: 10 }}>
                        {table.table_details?.description ?? "No description available."}
                      </p>
                      <div style={{ display: "flex", alignItems: "center", gap: 5, fontSize: "0.73rem", color: colCount > 0 ? "var(--primary)" : "#d97706", fontWeight: 600 }}>
                        {colCount > 0 ? <Columns size={12} /> : <AlertCircle size={12} />}
                        {colCount > 0 ? `${colCount} columns` : "0 columns (Please contact Admin)"}
                      </div>
                    </div>

                    {/* Column detail */}
                    <AnimatePresence>
                      {isSel && colCount > 0 && (
                        <motion.div initial={{ height: 0, opacity: 0 }} animate={{ height: "auto", opacity: 1 }} exit={{ height: 0, opacity: 0 }}
                          style={{ borderTop: "1px solid var(--card-border)", padding: "12px 18px", background: "rgba(46,125,50,0.025)", overflow: "hidden" }}>
                          <div style={{ display: "flex", flexDirection: "column", gap: 5 }}>
                            {cols.map(col => (
                              <div key={col.name} style={{ display: "flex", justifyContent: "space-between", alignItems: "center", fontSize: "0.75rem" }}>
                                <span style={{ fontFamily: "monospace", color: "var(--foreground)" }}>
                                  {col.name}
                                  {col.is_pk && <span style={{ marginLeft: 5, fontSize: "0.65rem", color: "var(--primary)", fontWeight: 700 }}>PK</span>}
                                  {col.foreign_key_table && <span style={{ marginLeft: 5, fontSize: "0.65rem", color: "var(--muted)" }}>→ {col.foreign_key_table}</span>}
                                </span>
                                <span style={{ color: "var(--muted)", background: "rgba(46,125,50,0.06)", padding: "2px 8px", borderRadius: 5 }}>
                                  {col.type ?? "—"}
                                </span>
                              </div>
                            ))}
                          </div>
                        </motion.div>
                      )}
                    </AnimatePresence>
                  </motion.div>
                );
              })}
            </div>
          )}

          {!loading && filtered.length === 0 && (
            <div style={{ textAlign: "center", padding: "60px 20px", color: "var(--muted)" }}>
              <Database size={44} style={{ marginBottom: 14, opacity: 0.18 }} />
              <p>{search ? "No tables match your search." : "No tables indexed. Click Sync Schema."}</p>
            </div>
          )}
        </div>
      </main>
    </>
  );

  if (embedded) return inner;
  return <AuthGuard>{inner}</AuthGuard>;
}

export default SchemaPageContent;
