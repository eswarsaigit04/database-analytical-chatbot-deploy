"use client";

import { useState, useEffect, useCallback, useRef, Suspense } from "react";
import { useRouter, useSearchParams } from "next/navigation";
import { useAuth } from "@/context/AuthContext";
import { motion, AnimatePresence } from "framer-motion";
import {
  Database, Plus, RefreshCw, Trash2,
  Table as TableIcon, Search, Columns, AlertCircle, Loader2, RotateCcw, ArrowLeft,
  MoreVertical, Pencil, X, Star, FileSpreadsheet,
} from "lucide-react";
import Sidebar from "@/components/layout/Sidebar";
import RegisterWizard from "@/components/database/RegisterWizard";
import AuthGuard from "@/components/shared/AuthGuard";
import {
  listDatabases, smartSync, resetDatabase, deleteDatabase, updateDatabase, setDefaultDatabase,
  getSyncStatus, inspectSchema, syncSchema, resetSchema, getTableData,
  type DatabaseRecord,
} from "@/lib/api";
import { useApp } from "@/context/AppContext";

import { Button, Badge, SyncBadge, ToastContainer, useToast, PageSpinner } from "@/components/ui";
import { NotificationBell } from "@/components/notifications/NotificationBell";
import { ConfirmDialog, CONFIRM_CLOSED, type ConfirmDialogState } from "@/components/ui/ConfirmDialog";
import { inferProvider } from "@/lib/dbUtils";

/* ── Schema types ─────────────────────────────────────────────────────── */
interface ColMeta {
  name?: string;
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
  if (Array.isArray(raw)) return raw.map((col, i) => ({ ...col, name: col.name ?? String(i) }));
  return Object.entries(raw).map(([key, meta]) => ({ ...meta, name: meta.name || key }));
}

/* ── Inline Schema View ───────────────────────────────────────────────── */
function SchemaView({
  db, orgId, onBack, showToast,
}: {
  db: DatabaseRecord; orgId: string; onBack: () => void;
  showToast: (type: "success" | "error" | "warning" | "info", msg: string) => void;
}) {
  const { user } = useAuth();
  const [tables, setTables] = useState<TableMeta[]>([]);
  const [loading, setLoading] = useState(true);
  const [syncing, setSyncing] = useState(false);
  const [search, setSearch] = useState("");
  const [confirmState, setConfirmState] = useState<ConfirmDialogState>(CONFIRM_CLOSED);
  const [numCols, setNumCols] = useState(4);
  const masonryRef = useRef<HTMLDivElement>(null);

  // Popup Modal state
  const [modalTable, setModalTable] = useState<TableMeta | null>(null);
  const [sampleRows, setSampleRows] = useState<Record<string, any>[]>([]);
  const [sampleLoading, setSampleLoading] = useState(false);
  const [sampleError, setSampleError] = useState<string | null>(null);
  const [activeModalTab, setActiveModalTab] = useState<"columns" | "sample">("columns");

  useEffect(() => {
    if (!masonryRef.current) return;
    const observer = new ResizeObserver(entries => {
      const width = entries[0].contentRect.width;
      setNumCols(Math.max(1, Math.floor(width / 309)));
    });
    observer.observe(masonryRef.current);
    return () => observer.disconnect();
  }, []);

  const load = useCallback(async () => {
    setLoading(true);
    try {
      const r = await inspectSchema(orgId, db.db_id);
      if (r.success) setTables(r.tables as unknown as TableMeta[]);
      else showToast("error", "Failed to load schema.");
    } catch (e: unknown) {
      showToast("error", e instanceof Error ? e.message : "Failed to load schema.");
    }
    setLoading(false);
  }, [orgId, db.db_id]); // eslint-disable-line

  useEffect(() => { load(); }, [load]);

  const handleSync = async () => {
    setSyncing(true);
    try {
      const r = db.is_local
        ? await smartSync({ db_id: db.db_id, org_id: orgId })
        : await syncSchema({ org_id: orgId, db_id: db.db_id });
      if (r.success) { showToast("success", (r as { message?: string }).message ?? "Schema sync complete."); load(); }
      else showToast("error", (r as { message?: string }).message ?? "Sync failed.");
    } catch (e: unknown) {
      showToast("error", e instanceof Error ? e.message : "Sync failed.");
    } finally { setSyncing(false); }
  };

  const handleReset = () => {
    setConfirmState({
      open: true,
      title: db.is_local ? "Rebuild local dataset index?" : "Reset vector index?",
      message: db.is_local
        ? "This will delete all local metadata and re-run schema extraction from your uploaded files. This cannot be undone."
        : "This will wipe the vector index for this database and re-index everything from scratch. This cannot be undone.",
      variant: "danger",
      confirmLabel: "Reset",
      onConfirm: async () => {
        setConfirmState(CONFIRM_CLOSED);
        setSyncing(true);
        try {
          const r = db.is_local
            ? await resetDatabase({ db_id: db.db_id, org_id: orgId })
            : await resetSchema({ org_id: orgId, db_id: db.db_id });
          if (r.success) { showToast("success", (r as { message?: string }).message ?? "Reset complete."); load(); }
          else showToast("error", (r as { message?: string }).message ?? "Reset failed.");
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

  const filtered = tables.filter(t =>
    t.table_name.toLowerCase().includes(search.toLowerCase())
  );

  return (
    <>
      {/* Header */}
      <div className="page-header">
        <div style={{ display: "flex", alignItems: "center", gap: 12, flex: 1 }}>
          <button
            onClick={onBack}
            style={{
              display: "flex", alignItems: "center",
              background: "none", border: "1px solid var(--card-border)",
              borderRadius: 8, padding: "6px 8px", cursor: "pointer",
              color: "var(--muted)", fontFamily: "inherit",
              transition: "all 0.15s",
            }}
            onMouseEnter={e => { e.currentTarget.style.borderColor = "var(--primary)"; e.currentTarget.style.color = "var(--primary)"; }}
            onMouseLeave={e => { e.currentTarget.style.borderColor = "var(--card-border)"; e.currentTarget.style.color = "var(--muted)"; }}
          >
            <ArrowLeft size={14} />
          </button>
          {/* Breadcrumb: db_name / schema_name */}
          <div style={{ display: "flex", alignItems: "baseline", gap: 6 }}>
            <h2 style={{ fontSize: "1rem", fontWeight: 700, margin: 0 }}>
              {db.display_name}
            </h2>
            <span style={{ color: "var(--muted)", fontSize: "0.85rem" }}>/</span>
            <span style={{ fontSize: "0.9rem", fontWeight: 600, color: "var(--primary)" }}>
              {db.schema_name}
            </span>
          </div>
          <span style={{ fontSize: "0.73rem", color: "var(--muted)" }}>
            {loading ? "Loading…" : `${tables.length} tables indexed`}
          </span>
        </div>
        <div style={{ display: "flex", alignItems: "center", gap: 10 }}>
          <Button
            variant="danger"
            size="sm"
            icon={<RotateCcw size={12} />}
            onClick={handleReset}
            disabled={syncing}
          >
            Reset
          </Button>
          <Button
            variant="primary"
            size="sm"
            icon={<RefreshCw size={12} />}
            loading={syncing}
            onClick={handleSync}
          >
            {syncing ? "Syncing…" : "Sync Schema"}
          </Button>
          <NotificationBell orgId={orgId} userId={user?.user_id ?? ""} />
        </div>
      </div>

      <div className="page-body" style={{ overflowY: "auto" }}>
        {/* Search */}
        <div style={{ position: "relative", marginBottom: 16 }}>
          <Search size={15} style={{ position: "absolute", left: 12, top: "50%", transform: "translateY(-50%)", color: "var(--muted)" }} />
          <input
            type="text"
            placeholder="Search tables…"
            value={search}
            onChange={e => setSearch(e.target.value)}
            style={{
              width: "100%", padding: "11px 12px 11px 36px", borderRadius: 10,
              border: "1px solid var(--card-border)", background: "var(--card-bg)",
              color: "var(--foreground)", fontSize: "0.88rem", outline: "none", fontFamily: "inherit",
            }}
          />
        </div>

        {/* Table grid */}
        {loading ? (
          <div style={{ display: "flex", justifyContent: "center", padding: 60 }}>
            <Loader2 size={32} style={{ color: "var(--primary)", animation: "spin 1s linear infinite" }} />
          </div>
        ) : filtered.length === 0 ? (
          <div style={{ textAlign: "center", padding: "60px 20px", color: "var(--muted)" }}>
            <Database size={44} style={{ marginBottom: 14, opacity: 0.18 }} />
            <p>{search ? "No tables match your search." : "No tables indexed. Click Sync Schema."}</p>
          </div>
        ) : (
          <div ref={masonryRef} style={{ display: "flex", gap: 14, alignItems: "flex-start" }}>
            {Array.from({ length: numCols }, (_, colIdx) =>
              filtered.filter((_, i) => i % numCols === colIdx)
            ).map((colTables, colIdx) => (
              <div key={colIdx} style={{ flex: 1, minWidth: 0, display: "flex", flexDirection: "column", gap: 14 }}>
                {colTables.map((table, idx) => {
                  const cols = normaliseColumns(table.table_details?.columns);
                  const colCount = cols.length;
                  const tableId = `${table.db_id}-${table.table_name}`;
                  const globalIdx = colIdx + idx * numCols;
                  return (
                    <motion.div
                      key={tableId}
                      className="card"
                      initial={{ opacity: 0, scale: 0.96 }}
                      animate={{ opacity: 1, scale: 1 }}
                      transition={{ delay: globalIdx * 0.025, duration: 0.2 }}
                      onClick={(e) => { e.stopPropagation(); openTableModal(table); }}
                      style={{
                        cursor: "pointer",
                        border: "1px solid var(--card-border)",
                        boxShadow: "var(--shadow-sm)",
                        transition: "border-color 0.2s, box-shadow 0.2s", overflow: "hidden",
                      }}
                      onMouseEnter={e => { e.currentTarget.style.borderColor = "var(--primary)"; }}
                      onMouseLeave={e => { e.currentTarget.style.borderColor = "var(--card-border)"; }}
                    >
                      <div style={{ padding: "16px 18px", height: 160, display: "flex", flexDirection: "column" }}>
                        <div style={{ display: "flex", gap: 11, alignItems: "center", marginBottom: 10 }}>
                          <div style={{ padding: 8, borderRadius: 8, background: "rgba(46,125,50,0.09)", flexShrink: 0 }}>
                            <TableIcon size={17} color="var(--primary)" />
                          </div>
                          <h3 style={{ fontWeight: 700, fontSize: "0.9rem", margin: 0, wordBreak: "break-word", overflowWrap: "break-word", minWidth: 0 }}>{table.table_name}</h3>
                        </div>
                        <p style={{
                          fontSize: "0.77rem", color: "var(--muted)", lineHeight: 1.5, marginBottom: 10, flex: 1,
                          display: "-webkit-box", WebkitLineClamp: 3, WebkitBoxOrient: "vertical", overflow: "hidden",
                        } as React.CSSProperties}>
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
            ))}
          </div>
        )}
      </div>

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

      <style>{`@keyframes spin { to { transform: rotate(360deg); } }`}</style>
      <ConfirmDialog {...confirmState} onCancel={() => setConfirmState(CONFIRM_CLOSED)} />
    </>
  );
}

/* ── DB Card ──────────────────────────────────────────────────────────── */
const DB_TYPE_LABEL: Record<string, string> = {
  postgresql: "PostgreSQL",
  mysql: "MySQL",
  sqlite: "SQLite",
  oracledb: "Oracle",
  oracle: "Oracle",
};


function DBCard({
  db, isActive, onActivate, onSync, onReset, onViewSchema, onEdit, onDelete, onSetDefault,
}: {
  db: DatabaseRecord; isActive: boolean;
  onActivate(): void; onSync(): void; onReset(): void; onViewSchema(): void;
  onEdit(): void; onDelete(): void; onSetDefault(): void;
}) {
  const [menuOpen, setMenuOpen] = useState(false);
  const provider = db.provider && db.provider !== "Self-hosted"
    ? db.provider
    : inferProvider(db.host);
  const typeLabel = DB_TYPE_LABEL[db.db_type] ?? db.db_type;

  return (
    <motion.div
      className="card"
      initial={{ opacity: 0, y: 12 }}
      animate={{ opacity: 1, y: 0 }}
      style={{
        border: `1px solid ${isActive ? "var(--primary)" : "var(--card-border)"}`,
        boxShadow: isActive ? `0 0 0 3px var(--primary-glow), var(--shadow-md)` : "var(--shadow-sm)",
        overflow: "hidden",
        borderRadius: 14,
      }}
    >
      <div style={{ padding: "20px 22px", display: "flex", flexDirection: "column", height: 220 }}>
        {/* Top row */}
        <div style={{ display: "flex", alignItems: "flex-start", gap: 12 }}>
          <div style={{ padding: 8, borderRadius: 10, background: isActive ? "var(--primary)" : "var(--primary-bg)", display: "flex", alignItems: "center", justifyContent: "center", flexShrink: 0, marginTop: 2 }}>
            {(db.is_local || db.provider === "local_upload")
              ? <FileSpreadsheet size={16} color={isActive ? "white" : "var(--primary)"} />
              : <Database size={16} color={isActive ? "white" : "var(--primary)"} />}
          </div>

          <div style={{ flex: 1, minWidth: 0, display: "flex", flexDirection: "column", gap: 5 }}>
            <h3 style={{
              fontWeight: 700, fontSize: "0.92rem", margin: 0, color: "var(--foreground)", lineHeight: 1.3,
              display: "-webkit-box", WebkitLineClamp: 2, WebkitBoxOrient: "vertical", overflow: "hidden",
            } as React.CSSProperties}>
              {db.display_name}
            </h3>
            <div style={{ display: "flex", alignItems: "center", gap: 6, flexWrap: "wrap" }}>
              <SyncBadge status={db.sync_status} />
              {isActive && <Badge variant="green">● Active</Badge>}
              {db.is_default && (
                <span style={{
                  display: "inline-flex", alignItems: "center", gap: 4,
                  fontSize: "0.65rem", fontWeight: 700, color: "#f59e0b",
                  background: "rgba(245,158,11,0.1)", border: "1px solid rgba(245,158,11,0.25)",
                  borderRadius: 99, padding: "2px 7px",
                }}>
                  <Star size={10} fill="#f59e0b" color="#f59e0b" />
                  Default
                </span>
              )}
            </div>
          </div>

          {/* ⋮ menu */}
          <div style={{ position: "relative", flexShrink: 0 }}>
            <button
              onClick={() => setMenuOpen(v => !v)}
              style={{ background: "none", border: "none", cursor: "pointer", color: "var(--muted)", display: "flex", padding: 4, borderRadius: 6, transition: "background 0.15s" }}
              onMouseEnter={e => (e.currentTarget.style.background = "var(--sidebar-hover)")}
              onMouseLeave={e => (e.currentTarget.style.background = "none")}
            >
              <MoreVertical size={15} />
            </button>
            <AnimatePresence>
              {menuOpen && (
                <>
                  <div style={{ position: "fixed", inset: 0, zIndex: 49 }} onClick={() => setMenuOpen(false)} />
                  <motion.div
                    initial={{ opacity: 0, scale: 0.92, y: -4 }}
                    animate={{ opacity: 1, scale: 1, y: 0 }}
                    exit={{ opacity: 0, scale: 0.92, y: -4 }}
                    transition={{ duration: 0.12 }}
                    style={{
                      position: "absolute", top: "calc(100% + 4px)", right: 0, zIndex: 50,
                      background: "var(--card-bg)", border: "1px solid var(--card-border)",
                      borderRadius: 10, boxShadow: "0 8px 24px rgba(0,0,0,0.12)",
                      minWidth: 140, overflow: "hidden",
                    }}
                  >
                    {[
                      { icon: <Pencil size={13} />, label: "Edit details", action: () => { setMenuOpen(false); onEdit(); }, color: "var(--foreground)" },
                      ...(!db.is_default ? [{ icon: <Star size={13} />, label: "Set as Default", action: () => { setMenuOpen(false); onSetDefault(); }, color: "var(--foreground)" }] : []),
                      { icon: <Trash2 size={13} />, label: "Delete", action: () => { setMenuOpen(false); onDelete(); }, color: "#ef4444" },
                    ].map(item => (
                      <button
                        key={item.label}
                        onClick={item.action}
                        style={{
                          width: "100%", display: "flex", alignItems: "center", gap: 8,
                          padding: "9px 14px", background: "none", border: "none",
                          cursor: "pointer", fontSize: "0.78rem", fontWeight: 600,
                          color: item.color, textAlign: "left", transition: "background 0.12s",
                        }}
                        onMouseEnter={e => (e.currentTarget.style.background = "var(--sidebar-hover)")}
                        onMouseLeave={e => (e.currentTarget.style.background = "none")}
                      >
                        {item.icon}{item.label}
                      </button>
                    ))}
                  </motion.div>
                </>
              )}
            </AnimatePresence>
          </div>
        </div>

        {/* Info rows */}
        <div style={{ marginTop: 10, display: "flex", flexDirection: "column", gap: 4 }}>
          {(db.is_local || db.provider === "local_upload") ? (
            [
              { label: "Type", value: "File Upload (CSV / Excel)" },
              { label: "Uploaded", value: db.created_at ? new Date(db.created_at).toLocaleDateString(undefined, { day: "numeric", month: "short", year: "numeric" }) : "—" },
              { label: "Last sync", value: db.last_synced_at ? new Date(db.last_synced_at).toLocaleDateString(undefined, { day: "numeric", month: "short", year: "numeric" }) : "Never" },
            ].map(({ label, value }) => (
              <div key={label} style={{ display: "flex", gap: 6, fontSize: "0.76rem" }}>
                <span style={{ color: "var(--muted)", minWidth: 62 }}>{label}:</span>
                <span style={{ color: "var(--foreground)", fontWeight: 600 }}>{value}</span>
              </div>
            ))
          ) : (
            [
              { label: "Type", value: typeLabel },
              { label: "Provider", value: provider },
              { label: "Schema", value: db.schema_name },
            ].map(({ label, value }) => (
              <div key={label} style={{ display: "flex", gap: 6, fontSize: "0.76rem" }}>
                <span style={{ color: "var(--muted)", minWidth: 62 }}>{label}:</span>
                <span style={{ color: "var(--foreground)", fontWeight: 600, wordBreak: "break-all" }}>{value || "—"}</span>
              </div>
            ))
          )}
        </div>

        {/* Actions */}
        <div style={{ display: "flex", gap: 8, marginTop: "auto", flexWrap: "nowrap", overflow: "hidden" }}>
          <Button variant={isActive ? "primary" : "outline"} size="sm" onClick={onActivate}>
            {isActive ? "Active" : "Set as Active"}
          </Button>
          <Button variant="outline" size="sm" icon={<TableIcon size={12} />} onClick={onViewSchema}>
            Schema
          </Button>
          <Button variant="outline" size="sm" icon={<RefreshCw size={12} />} onClick={onSync}>
            Sync
          </Button>
          <Button variant="danger" size="sm" icon={<RotateCcw size={12} />} onClick={onReset}>
            Full Reset
          </Button>
        </div>
      </div>

    </motion.div>
  );
}

/* ── Page ─────────────────────────────────────────────────────────────── */
export function DatabasesPageContent({ dbId, schemaName, embedded = false }: { dbId?: string | null; schemaName?: string | null; embedded?: boolean }) {
  const { orgId, activeDb, setActiveDb } = useApp();
  const { user } = useAuth();
  const router = useRouter();
  const searchParams = useSearchParams();

  const [dbs, setDbs] = useState<DatabaseRecord[]>([]);
  const [loading, setLoading] = useState(true);
  const [showWiz, setShowWiz] = useState(searchParams.get("wizard") === "1");
  const [wizKey, setWizKey] = useState(0);
  const [schemaDb, setSchemaDb] = useState<DatabaseRecord | null>(null);
  const [sidebarCollapsed, setSidebarCollapsed] = useState(false);

  // Sync schemaDb state with dbId prop from URL
  useEffect(() => {
    if (dbId && dbs.length > 0) {
      const found = dbs.find(d => d.db_id === dbId);
      if (found) {
        setSchemaDb(found);
      } else {
        setSchemaDb(null);
      }
    } else {
      setSchemaDb(null);
    }
  }, [dbId, dbs]);
  const [confirmState, setConfirmState] = useState<ConfirmDialogState>(CONFIRM_CLOSED);
  const [editDb, setEditDb] = useState<DatabaseRecord | null>(null);
  const [editName, setEditName] = useState("");
  const [editDashboardMode, setEditDashboardMode] = useState<"static" | "realtime">("static");
  const [editSaving, setEditSaving] = useState(false);
  const { toasts, showToast, dismiss } = useToast();

  // Stable fetch — only recreated when orgId changes (never on activeDb change)
  const load = useCallback(async (overrideOrg?: string) => {
    setLoading(true);
    try {
      const targetOrg = overrideOrg ?? orgId;
      const r = await listDatabases(targetOrg);
      setDbs(r.success ? [...r.databases] : []);
    } catch { /* ignore */ }
    setLoading(false);
  }, [orgId]); // activeDb removed — was causing duplicate fetches on localStorage rehydration

  // Single fetch on mount (fires exactly once per orgId)
  useEffect(() => { load(); }, [load]);

  // Clear stale activeDb if it was deleted — runs after dbs loads, separate from fetch
  useEffect(() => {
    if (activeDb && dbs.length > 0 && !dbs.find(d => d.db_id === activeDb.db_id)) {
      setActiveDb(null);
    }
  }, [dbs]); // eslint-disable-line

  // Poll syncing & uploading DBs every 4s — updates only the changed card, no full re-fetch
  useEffect(() => {
    const activeSyncing = dbs.filter(d => d.sync_status === "syncing" || d.sync_status === "uploading");
    if (!activeSyncing.length) return;

    const pollId = setInterval(async () => {
      for (const db of activeSyncing) {
        const s = await getSyncStatus(db.db_id).catch(() => null);
        if (s?.status && s.status !== db.sync_status) {
          const newStatus = s.status;
          setDbs(prev => prev.map(d => d.db_id === db.db_id ? { ...d, sync_status: newStatus } : d));
        }
      }
    }, 4000);

    return () => clearInterval(pollId);
  }, [dbs]); // load removed — polling no longer triggers a full list re-fetch

  const handleSync = async (db: DatabaseRecord) => {
    try {
      await smartSync({ db_id: db.db_id, org_id: orgId });
      showToast("info", `Sync started for "${db.display_name}"`);
      load();
    } catch (e: unknown) {
      showToast("error", e instanceof Error ? e.message : "Sync failed");
    }
  };

  const handleReset = (db: DatabaseRecord) => {
    setConfirmState({
      open: true,
      title: `Rebuild index for "${db.display_name}"?`,
      message: "This will clear all stored schema data. The database schema will be re-created.",
      detail: "Your actual database and all its data remain completely untouched.",
      variant: "reset",
      confirmLabel: "Yes, Rebuild",
      onConfirm: async () => {
        setConfirmState(CONFIRM_CLOSED);
        try {
          await resetDatabase({ db_id: db.db_id, org_id: orgId });
          showToast("info", `Full reset started for "${db.display_name}"`);
          load();
        } catch (e: unknown) {
          showToast("error", e instanceof Error ? e.message : "Reset failed");
        }
      },
    });
  };

  const handleActivate = (db: DatabaseRecord) => {
    setActiveDb(db);
    showToast("success", `"${db.display_name}" is now active for chat.`);
  };

  const handleDelete = (db: DatabaseRecord) => {
    if (db.is_default) {
      showToast("error", `"${db.display_name}" is the default database and cannot be deleted. Set another database as default first and try again.`);
      return;
    }
    setConfirmState({
      open: true,
      title: `Remove "${db.display_name}"?`,
      message: "This will remove the connection along with all associated saved dashboards and settings. You will need to reconnect to use this database.",
      detail: "Your actual database and all its data remain completely untouched.",
      variant: "danger",
      confirmLabel: "Yes, Remove",
      onConfirm: async () => {
        setConfirmState(CONFIRM_CLOSED);
        try {
          await deleteDatabase({ db_id: db.db_id, org_id: orgId });
          if (activeDb?.db_id === db.db_id) setActiveDb(null as any);
          showToast("success", `"${db.display_name}" deleted.`);
          load();
        } catch (e: unknown) {
          showToast("error", e instanceof Error ? e.message : "Delete failed.");
        }
      },
    });
  };

  const handleSetDefault = async (db: DatabaseRecord) => {
    try {
      const res = await setDefaultDatabase({ db_id: db.db_id, org_id: orgId });
      if (!res.success) throw new Error(res.error ?? "Failed to set default.");
      showToast("success", `"${db.display_name}" is now the default database.`);
      load();
    } catch (e: unknown) {
      showToast("error", e instanceof Error ? e.message : "Failed to set default.");
    }
  };

  const handleEditSave = async () => {
    if (!editDb || !editName.trim()) return;
    setEditSaving(true);
    try {
      await updateDatabase({ db_id: editDb.db_id, org_id: orgId, display_name: editName.trim(), dashboard_mode: editDashboardMode });
      showToast("success", "Database updated.");
      setEditDb(null);
      await load();
    } catch (e: unknown) {
      showToast("error", e instanceof Error ? e.message : "Update failed.");
    } finally {
      setEditSaving(false);
    }
  };

  const inner = (
    <>
      <ConfirmDialog {...confirmState} onCancel={() => setConfirmState(CONFIRM_CLOSED)} />
      <ToastContainer toasts={toasts} onClose={dismiss} />
      {!embedded && <Sidebar collapsed={sidebarCollapsed} onToggle={() => setSidebarCollapsed(v => !v)} />}
      <main style={{ flex: 1, display: "flex", flexDirection: "column", height: "100vh", background: "var(--bg)" }}>

        {schemaDb ? (
          /* ── Schema view ──────────────────────────────────────────── */
          <SchemaView
            db={schemaDb}
            orgId={orgId}
            onBack={() => router.push(`/${orgId}/${user?.user_id}/databases`)}
            showToast={showToast}
          />
        ) : (
          /* ── Database list ────────────────────────────────────────── */
          <>
            <div className="page-header">
              <div style={{ display: "flex", alignItems: "center", gap: 16, flex: 1 }}>
                <div>
                  <h2 style={{ fontSize: "1rem", fontWeight: 700 }}>Databases</h2>
                  <p style={{ fontSize: "0.75rem", color: "var(--muted)" }}>
                    {dbs.length} registered · {user?.org_name}
                  </p>
                </div>
              </div>
              <div style={{ display: "flex", alignItems: "center", gap: 10 }}>
                <Button variant="outline" size="sm" icon={<RefreshCw size={13} />} onClick={() => load()}>
                  Refresh
                </Button>
                <Button variant="primary" size="sm" icon={<Plus size={13} />} onClick={() => { setWizKey(k => k + 1); setShowWiz(true); }}>
                  Add Database
                </Button>
                <NotificationBell orgId={orgId} userId={user?.user_id ?? ""} />
              </div>
            </div>

            <div className="page-body" style={{ overflowY: "auto" }}>

              {loading ? (
                <PageSpinner label="Fetching registered databases..." />
              ) : dbs.length === 0 ? (
                <div style={{ textAlign: "center", padding: "80px 20px" }}>
                  <Database size={48} style={{ color: "var(--muted-light)", opacity: 0.5, marginBottom: 16 }} />
                  <h3 style={{ fontSize: "1.02rem", fontWeight: 700, marginBottom: 8, color: "var(--foreground)" }}>
                    No databases yet
                  </h3>
                  <p style={{ fontSize: "0.82rem", color: "var(--muted)", marginBottom: 20 }}>
                    Register a database to start querying it with AI.
                  </p>
                  <Button variant="primary" icon={<Plus size={14} />} onClick={() => { setWizKey(k => k + 1); setShowWiz(true); }} style={{ margin: "0 auto" }}>
                    Add First Database
                  </Button>
                </div>
              ) : (
                <div style={{ display: "grid", gap: 14, gridTemplateColumns: "repeat(auto-fill, minmax(390px, 445px))", alignItems: "start" }}>
                  {dbs.map(db => (
                    <DBCard
                      key={db.db_id}
                      db={db}
                      isActive={activeDb?.db_id === db.db_id}
                      onActivate={() => handleActivate(db)}
                      onSync={() => handleSync(db)}
                      onReset={() => handleReset(db)}
                      onViewSchema={() => router.push(`/${orgId}/${user?.user_id}/databases/${db.db_id}/${db.schema_name}`)}
                      onEdit={() => { setEditDb(db); setEditName(db.display_name); setEditDashboardMode(db.dashboard_mode ?? "static"); }}
                      onDelete={() => handleDelete(db)}
                      onSetDefault={() => handleSetDefault(db)}
                    />
                  ))}
                </div>
              )}
            </div>
          </>
        )}

        {showWiz && (
          <RegisterWizard
            key={wizKey}
            orgId={orgId}
            onClose={() => setShowWiz(false)}
            onSuccess={async (name) => {
              setShowWiz(false);
              const isFirst = dbs.length === 0;
              if (isFirst) {
                try {
                  const r = await listDatabases(orgId);
                  if (r.success && r.databases.length === 1) {
                    const first = r.databases[0];
                    await setDefaultDatabase({ db_id: first.db_id, org_id: orgId });
                    setActiveDb(first);
                    await load();
                    showToast("success", `"${name}" registered and set as default!`);
                    return;
                  }
                } catch { /* fall through */ }
              }
              await load();
              showToast("success", `"${name}" registered!`);
            }}
          />
        )}
      </main>

      {/* ── Edit modal ── */}
      {editDb && (
        <div
          style={{ position: "fixed", inset: 0, zIndex: 300, background: "rgba(0,0,0,0.35)", backdropFilter: "blur(4px)", display: "flex", alignItems: "center", justifyContent: "center" }}
          onClick={e => { if (e.target === e.currentTarget) setEditDb(null); }}
        >
          <motion.div
            initial={{ opacity: 0, scale: 0.94, y: 14 }}
            animate={{ opacity: 1, scale: 1, y: 0 }}
            style={{ background: "var(--card-bg)", border: "1px solid var(--card-border)", borderRadius: 16, boxShadow: "var(--shadow-lg)", width: 580, maxWidth: "94vw", display: "flex", flexDirection: "column", overflow: "hidden", fontFamily: "'Inter', system-ui, sans-serif" }}
          >
            {/* Header */}
            <div style={{ padding: "20px 24px 16px", borderBottom: "1px solid var(--card-border)", display: "flex", justifyContent: "space-between", alignItems: "center" }}>
              <h3 style={{ fontSize: "0.95rem", fontWeight: 700, margin: 0 }}>Edit Database</h3>
              <button onClick={() => setEditDb(null)} style={{ background: "none", border: "none", cursor: "pointer", color: "var(--muted)", display: "flex" }}>
                <X size={17} />
              </button>
            </div>

            {/* Body */}
            <div style={{ padding: "23px 24px", display: "flex", flexDirection: "column", gap: 14 }}>
              {/* Editable name */}
              <div style={{ display: "flex", gap: 8, alignItems: "center", fontSize: "0.8rem" }}>
                <label style={{ color: "var(--muted)", minWidth: 88, fontWeight: 500, flexShrink: 0 }}>Display Name:</label>
                <input
                  autoFocus
                  value={editName}
                  onChange={e => setEditName(e.target.value)}
                  onKeyDown={e => { if (e.key === "Enter") handleEditSave(); if (e.key === "Escape") setEditDb(null); }}
                  placeholder="e.g. Production DB"
                  style={{ flex: 1, padding: "8px 10px", borderRadius: 7, border: "1px solid var(--input-border)", background: "var(--input-bg)", color: "var(--foreground)", fontSize: "0.8rem", fontFamily: "inherit", outline: "none" }}
                />
              </div>


              {/* Dashboard mode */}
              <div style={{ display: "flex", gap: 8, alignItems: "flex-start", fontSize: "0.8rem" }}>
                <span style={{ color: "var(--muted)", minWidth: 88, fontWeight: 500, flexShrink: 0, paddingTop: 2 }}>Dashboard:</span>
                <div style={{ display: "flex", flexDirection: "column", gap: 6 }}>
                  <div style={{
                    display: "inline-flex", borderRadius: 8, overflow: "hidden",
                    border: "1px solid var(--card-border)", width: "fit-content",
                  }}>
                    {(["static", "realtime"] as const).map(mode => {
                      const active = editDashboardMode === mode;
                      return (
                        <button
                          key={mode}
                          type="button"
                          onClick={() => setEditDashboardMode(mode)}
                          style={{
                            padding: "6px 16px", border: "none", cursor: "pointer",
                            fontSize: "0.75rem", fontWeight: 600, fontFamily: "inherit",
                            transition: "background 0.15s, color 0.15s",
                            background: active ? "var(--primary)" : "transparent",
                            color: active ? "#fff" : "var(--muted)",
                          }}
                        >
                          {mode === "static" ? "Static" : "Real-time"}
                        </button>
                      );
                    })}
                  </div>
                  <span style={{ fontSize: "0.72rem", color: "var(--muted)", lineHeight: 1.4 }}>
                    {editDashboardMode === "realtime"
                      ? "Numbers and charts refresh automatically every 30s"
                      : "Data is fetched once and reused until manually refreshed"}
                  </span>
                </div>
              </div>

              {/* Read-only details */}
              <div style={{ paddingTop: 0, display: "flex", flexDirection: "column", gap: 8 }}>
                {[
                  { label: "Type", value: DB_TYPE_LABEL[editDb.db_type] ?? editDb.db_type },
                  { label: "Provider", value: inferProvider(editDb.host) },
                  { label: "Host", value: `${editDb.host}:${editDb.port}` },
                  { label: "Database", value: editDb.database_name },
                  { label: "Schema", value: editDb.schema_name },
                  { label: "DB ID", value: editDb.db_id },
                  { label: "Created", value: editDb.created_at ? new Date(editDb.created_at).toLocaleString() : "—" },
                  { label: "Last sync", value: editDb.last_synced_at ? new Date(editDb.last_synced_at).toLocaleString() : "Never" },
                ].map(({ label, value }) => (
                  <div key={label} style={{ display: "flex", gap: 8, fontSize: "0.8rem" }}>
                    <span style={{ color: "var(--muted)", minWidth: 88, fontWeight: 500 }}>{label}:</span>
                    <span style={{ color: "var(--foreground)", fontWeight: 600, wordBreak: "break-all" }}>{value || "—"}</span>
                  </div>
                ))}
              </div>
            </div>

            {/* Footer */}
            <div style={{ padding: "14px 24px", borderTop: "1px solid var(--card-border)", display: "flex", gap: 8, justifyContent: "flex-end" }}>
              <Button variant="outline" size="sm" onClick={() => setEditDb(null)}>Cancel</Button>
              <Button variant="primary" size="sm" loading={editSaving} disabled={!editName.trim() || editSaving} onClick={handleEditSave}>Save</Button>
            </div>
          </motion.div>
        </div>
      )}
    </>
  );

  if (embedded) return inner;
  return <AuthGuard>{inner}</AuthGuard>;
}

export default function DatabasesPage() {
  const router = useRouter();
  const { user } = useAuth();

  useEffect(() => {
    if (user?.org_id && user?.user_id) {
      router.replace(`/${user.org_id}/${user.user_id}/databases`);
    }
  }, [user, router]);

  return (
    <Suspense fallback={<PageSpinner label="Loading..." />}>
      <DatabasesPageContent />
    </Suspense>
  );
}
