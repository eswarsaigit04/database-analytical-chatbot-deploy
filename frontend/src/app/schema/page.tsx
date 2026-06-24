"use client";

import { useState, useEffect, useCallback } from "react";
import { motion, AnimatePresence } from "framer-motion";
import {
  Database, RefreshCw, Search, Table as TableIcon,
  AlertCircle, Loader2, RotateCcw, Columns, X
} from "lucide-react";
import Sidebar from "@/components/layout/Sidebar";
import AuthGuard from "@/components/shared/AuthGuard";
import { inspectSchema, syncSchema, resetSchema, getTableData } from "@/lib/api";
import { useApp } from "@/context/AppContext";
import { useAuth } from "@/context/AuthContext";
import { NotificationBell } from "@/components/notifications/NotificationBell";
import { ConfirmDialog, CONFIRM_CLOSED, type ConfirmDialogState } from "@/components/ui/ConfirmDialog";
import { ToastContainer, useToast, Button } from "@/components/ui";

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
  const [sidebarCollapsed, setSidebarCollapsed] = useState(false);

  // Popup Modal state
  const [modalTable, setModalTable] = useState<TableMeta | null>(null);
  const [sampleRows, setSampleRows] = useState<Record<string, any>[]>([]);
  const [sampleLoading, setSampleLoading] = useState(false);
  const [sampleError, setSampleError] = useState<string | null>(null);
  const [activeModalTab, setActiveModalTab] = useState<"columns" | "sample">("columns");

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

  const openTableModal = async (table: TableMeta) => {
    setModalTable(table);
    setActiveModalTab("columns");
    setSampleRows([]);
    setSampleLoading(true);
    setSampleError(null);
    try {
      const res = await getTableData({
        db_id: table.db_id,
        org_id: orgId,
        table_name: table.table_name,
      });
      if (res.success) {
        setSampleRows(res.rows);
      } else {
        setSampleError(res.error ?? "Failed to fetch sample rows.");
      }
    } catch (err) {
      setSampleError(err instanceof Error ? err.message : "Failed to fetch sample rows.");
    } finally {
      setSampleLoading(false);
    }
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
                return (
                  <motion.div key={tableId} className="card"
                    initial={{ opacity: 0, scale: 0.96 }} animate={{ opacity: 1, scale: 1 }} transition={{ delay: idx * 0.025 }}
                    onClick={(e) => { e.stopPropagation(); openTableModal(table); }}
                    style={{ cursor: "pointer", border: "1px solid var(--card-border)", boxShadow: "var(--shadow-sm)", transition: "all 0.2s", overflow: "hidden" }}
                    onMouseEnter={e => { e.currentTarget.style.borderColor = "var(--primary)"; e.currentTarget.style.transform = "translateY(-3px)"; }}
                    onMouseLeave={e => { e.currentTarget.style.borderColor = "var(--card-border)"; e.currentTarget.style.transform = "none"; }}>

                    <div style={{ padding: "16px 18px" }}>
                      <div style={{ display: "flex", gap: 11, alignItems: "flex-start", marginBottom: 10 }}>
                        <div style={{ padding: 8, borderRadius: 8, background: "rgba(46,125,50,0.09)", flexShrink: 0 }}>
                          <TableIcon size={17} color="var(--primary)" />
                        </div>
                        <h3 style={{ fontWeight: 700, fontSize: "0.9rem", margin: 0, wordBreak: "break-word", overflowWrap: "break-word", minWidth: 0 }}>{table.table_name}</h3>
                      </div>
                      <p style={{ fontSize: "0.77rem", color: "var(--muted)", lineHeight: 1.5, marginBottom: 10, display: "-webkit-box", WebkitLineClamp: 3, WebkitBoxOrient: "vertical", overflow: "hidden" } as React.CSSProperties}>
                        {table.table_details?.description ?? "No description available."}
                      </p>
                      <div style={{ display: "flex", alignItems: "center", gap: 5, fontSize: "0.73rem", color: colCount > 0 ? "var(--primary)" : "#d97706", fontWeight: 600 }}>
                        {colCount > 0 ? <Columns size={12} /> : <AlertCircle size={12} />}
                        {colCount > 0 ? `${colCount} columns` : "0 columns (Please contact Admin)"}
                      </div>
                    </div>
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

      {/* Table details popup modal */}
      {modalTable && (() => {
        const cols = normaliseColumns(modalTable.table_details?.columns);
        return (
          <div
            style={{ position: "fixed", inset: 0, zIndex: 300, background: "rgba(0,0,0,0.35)", backdropFilter: "blur(4px)", display: "flex", alignItems: "center", justifyContent: "center" }}
            onClick={e => { if (e.target === e.currentTarget) setModalTable(null); }}
          >
            <motion.div
              initial={{ opacity: 0, scale: 0.94, y: 14 }}
              animate={{ opacity: 1, scale: 1, y: 0 }}
              style={{ background: "var(--card-bg)", border: "1px solid var(--card-border)", borderRadius: 16, boxShadow: "var(--shadow-lg)", width: 850, maxWidth: "94vw", display: "flex", flexDirection: "column", maxHeight: "90vh", overflow: "hidden", fontFamily: "'Inter', system-ui, sans-serif" }}
            >
              {/* Header */}
              <div style={{ padding: "20px 24px 16px", borderBottom: "1px solid var(--card-border)", display: "flex", justifyContent: "space-between", alignItems: "center", flexShrink: 0 }}>
                <div>
                  <h3 style={{ fontSize: "1.05rem", fontWeight: 700, margin: 0, color: "var(--foreground)" }}>{modalTable.table_name}</h3>
                  <span style={{ fontSize: "0.75rem", color: "var(--muted)" }}>Table Schema & Sample Data</span>
                </div>
                <button onClick={() => setModalTable(null)} style={{ background: "none", border: "none", cursor: "pointer", color: "var(--muted)", display: "flex", padding: 4, borderRadius: 6, transition: "background 0.15s" }} onMouseEnter={e => e.currentTarget.style.background = "var(--sidebar-hover)"} onMouseLeave={e => e.currentTarget.style.background = "none"}>
                  <X size={18} />
                </button>
              </div>

              {/* Scrollable Content */}
              <div style={{ padding: "24px", display: "flex", flexDirection: "column", gap: 20, overflowY: "auto", flex: 1 }}>
                
                {/* Table Description */}
                <div style={{
                  padding: "14px 18px",
                  background: "rgba(0, 0, 0, 0.02)",
                  borderRadius: 10,
                  border: "1px solid var(--card-border)",
                  fontSize: "0.85rem",
                  color: "var(--foreground)",
                  lineHeight: 1.5,
                }}>
                  <div style={{ fontWeight: 600, color: "var(--muted)", fontSize: "0.75rem", textTransform: "uppercase", letterSpacing: "0.05em", marginBottom: 6 }}>
                    Description
                  </div>
                  <p style={{ margin: 0 }}>
                    {modalTable.table_details?.description || "No description available."}
                  </p>
                </div>

                {/* Tab Switcher */}
                <div style={{ display: "flex", borderBottom: "1px solid var(--card-border)", gap: 8 }}>
                  <button
                    onClick={() => setActiveModalTab("columns")}
                    style={{
                      display: "flex",
                      alignItems: "center",
                      gap: 6,
                      padding: "10px 16px",
                      fontSize: "0.85rem",
                      fontWeight: 600,
                      background: "none",
                      border: "none",
                      borderBottom: activeModalTab === "columns" ? "2px solid var(--primary)" : "2px solid transparent",
                      color: activeModalTab === "columns" ? "var(--primary)" : "var(--muted)",
                      cursor: "pointer",
                      transition: "all 0.15s",
                      outline: "none",
                      marginBottom: "-1px"
                    }}
                  >
                    <Columns size={14} />
                    Column Schema ({cols.length})
                  </button>
                  <button
                    onClick={() => setActiveModalTab("sample")}
                    style={{
                      display: "flex",
                      alignItems: "center",
                      gap: 6,
                      padding: "10px 16px",
                      fontSize: "0.85rem",
                      fontWeight: 600,
                      background: "none",
                      border: "none",
                      borderBottom: activeModalTab === "sample" ? "2px solid var(--primary)" : "2px solid transparent",
                      color: activeModalTab === "sample" ? "var(--primary)" : "var(--muted)",
                      cursor: "pointer",
                      transition: "all 0.15s",
                      outline: "none",
                      marginBottom: "-1px"
                    }}
                  >
                    <TableIcon size={14} />
                    Sample Data
                  </button>
                </div>

                {/* Conditional Tab Content */}
                {activeModalTab === "columns" && (
                  <div style={{ display: "flex", flexDirection: "column", gap: 12 }}>
                    <div style={{ maxHeight: "350px", overflowY: "auto", border: "1px solid var(--card-border)", borderRadius: 8 }}>
                      <table style={{ width: "100%", borderCollapse: "collapse", textAlign: "left", fontSize: "0.82rem" }}>
                        <thead style={{ position: "sticky", top: 0, background: "var(--card-bg)", zIndex: 1, boxShadow: "0 1px 0 var(--card-border)" }}>
                          <tr>
                            <th style={{ padding: "10px 14px", color: "var(--muted)", fontWeight: 600 }}>Column Name</th>
                            <th style={{ padding: "10px 14px", color: "var(--muted)", fontWeight: 600 }}>Data Type</th>
                          </tr>
                        </thead>
                        <tbody>
                          {cols.map((col, idx) => (
                            <tr key={col.name ?? idx} style={{ borderBottom: "1px solid var(--card-border)", background: idx % 2 === 0 ? "rgba(0,0,0,0.01)" : "transparent" }}>
                              <td style={{ padding: "8px 14px", fontWeight: 600, fontFamily: "monospace", color: "var(--foreground)" }}>
                                {col.name}
                                {col.is_pk && <span style={{ marginLeft: 6, fontSize: "0.62rem", color: "var(--primary)", fontWeight: 700, background: "rgba(46,125,50,0.09)", padding: "1px 5px", borderRadius: 4 }}>PK</span>}
                                {col.foreign_key_table && <span style={{ marginLeft: 6, fontSize: "0.62rem", color: "var(--muted)" }}>→ {col.foreign_key_table}</span>}
                              </td>
                              <td style={{ padding: "8px 14px", color: "var(--muted)" }}>
                                <span style={{ background: "rgba(46,125,50,0.05)", color: "var(--primary)", padding: "2px 8px", borderRadius: 4, fontSize: "0.73rem", fontWeight: 500 }}>
                                  {col.type ?? "—"}
                                </span>
                              </td>
                            </tr>
                          ))}
                        </tbody>
                      </table>
                    </div>
                  </div>
                )}

                {activeModalTab === "sample" && (
                  <div style={{ display: "flex", flexDirection: "column", gap: 12 }}>
                    <div style={{ overflowX: "auto", border: "1px solid var(--card-border)", borderRadius: 8, background: "rgba(0,0,0,0.015)", minHeight: "150px" }}>
                      {sampleLoading ? (
                        <div style={{ display: "flex", flexDirection: "column", alignItems: "center", justifyContent: "center", padding: 60, gap: 10 }}>
                          <Loader2 size={24} style={{ color: "var(--primary)", animation: "spin 1s linear infinite" }} />
                          <span style={{ fontSize: "0.78rem", color: "var(--muted)" }}>Fetching sample rows from database...</span>
                        </div>
                      ) : sampleError ? (
                        <div style={{ display: "flex", alignItems: "center", gap: 10, padding: "20px 24px", color: "#ef4444", fontSize: "0.8rem" }}>
                          <AlertCircle size={16} />
                          <span>{sampleError}</span>
                        </div>
                      ) : sampleRows.length === 0 ? (
                        <div style={{ textAlign: "center", padding: 60, color: "var(--muted)", fontSize: "0.8rem" }}>
                          No sample data available for this table.
                        </div>
                      ) : (
                        <table style={{ width: "100%", borderCollapse: "collapse", fontSize: "0.78rem", textAlign: "left" }}>
                          <thead>
                            <tr style={{ background: "var(--card-bg)", borderBottom: "2px solid var(--card-border)" }}>
                              {Object.keys(sampleRows[0]).map(k => (
                                <th key={k} style={{ padding: "10px 14px", fontWeight: 600, color: "var(--muted)", whiteSpace: "nowrap" }}>
                                  {k}
                                </th>
                              ))}
                            </tr>
                          </thead>
                          <tbody>
                            {sampleRows.map((row, rIdx) => (
                              <tr key={rIdx} style={{ borderBottom: "1px solid var(--card-border)", background: rIdx % 2 === 1 ? "var(--card-bg)" : "transparent" }}>
                                {Object.values(row).map((val: any, cIdx) => (
                                  <td key={cIdx} style={{ padding: "10px 14px", whiteSpace: "nowrap", color: "var(--foreground)", overflow: "hidden", textOverflow: "ellipsis", maxWidth: 220 }}>
                                    {val === null || val === undefined ? (
                                      <span style={{ color: "var(--muted)", fontStyle: "italic", fontSize: "0.7rem" }}>NULL</span>
                                    ) : typeof val === "boolean" ? (
                                      String(val)
                                    ) : (
                                      String(val)
                                    )}
                                  </td>
                                ))}
                              </tr>
                            ))}
                          </tbody>
                        </table>
                      )}
                    </div>
                  </div>
                )}

              </div>
              
              {/* Footer */}
              <div style={{ padding: "14px 24px", borderTop: "1px solid var(--card-border)", display: "flex", justifyContent: "flex-end", background: "var(--card-bg)", flexShrink: 0 }}>
                <Button variant="outline" size="sm" onClick={() => setModalTable(null)}>
                  Close
                </Button>
              </div>
            </motion.div>
          </div>
        );
      })()}
    </>
  );

  if (embedded) return inner;
  return <AuthGuard>{inner}</AuthGuard>;
}

export default SchemaPageContent;
