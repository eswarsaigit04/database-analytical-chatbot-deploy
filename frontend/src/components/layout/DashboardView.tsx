"use client";

import React, { useEffect, useState } from "react";
import { Database, RefreshCw, Sparkles } from "lucide-react";
import { useAuth } from "@/context/AuthContext";
import { useApp } from "@/context/AppContext";
import { listDatabases, type DatabaseRecord } from "@/lib/api";
import { Button } from "@/components/ui/Button";
import DynamicDashboard from "@/components/dashboard/dynamic/DynamicDashboard";

// ── Helpers ───────────────────────────────────────────────────────────────────

function getGreeting() {
  const h = new Date().getHours();
  if (h < 12) return "Good morning";
  if (h < 18) return "Good afternoon";
  return "Good evening";
}

function isSyncedDb(db: DatabaseRecord) {
  return db.sync_status === "synced" || db.sync_status === "completed";
}

// ── EmptyState ────────────────────────────────────────────────────────────────

function EmptyState({ hasDBs, onAskAI }: { hasDBs: boolean; onAskAI: () => void }) {
  return (
    <div style={{
      display: "flex", flexDirection: "column", alignItems: "center",
      justifyContent: "center", gap: 16, padding: "64px 32px", textAlign: "center",
    }}>
      <div style={{
        width: 56, height: 56, borderRadius: 16,
        background: "var(--primary-bg)",
        display: "flex", alignItems: "center", justifyContent: "center",
      }}>
        <Database size={26} color="var(--primary)" />
      </div>
      <div style={{ display: "flex", flexDirection: "column", gap: 6 }}>
        <p style={{ fontSize: "1rem", fontWeight: 700, color: "var(--foreground)", margin: 0 }}>
          {hasDBs ? "Select a database to view insights" : "Add a database for insights and reports"}
        </p>
        <p style={{ fontSize: "0.8rem", color: "var(--muted)", margin: 0, maxWidth: 360, lineHeight: 1.6 }}>
          {hasDBs
            ? "Choose a database from the dropdown above to generate your AI-powered dashboard."
            : "Connect a database and sync its schema — the AI will automatically generate KPI cards, charts, and reports tailored to your data."}
        </p>
      </div>
      {!hasDBs && (
        <Button variant="primary" size="sm" icon={<Sparkles size={13} />} onClick={onAskAI}>
          Get started
        </Button>
      )}
    </div>
  );
}

// ── SyncingState ──────────────────────────────────────────────────────────────

function SyncingState({ dbName }: { dbName: string }) {
  return (
    <div style={{
      display: "flex", flexDirection: "column", alignItems: "center",
      justifyContent: "center", gap: 14, padding: "64px 32px", textAlign: "center",
    }}>
      <RefreshCw size={28} color="var(--primary)" style={{ animation: "spin 1.4s linear infinite" }} />
      <div>
        <p style={{ fontSize: "0.95rem", fontWeight: 700, color: "var(--foreground)", margin: "0 0 4px" }}>
          Syncing {dbName}
        </p>
        <p style={{ fontSize: "0.78rem", color: "var(--muted)", margin: 0 }}>
          Schema indexing in progress — dashboard will appear when sync completes.
        </p>
      </div>
      <style>{`@keyframes spin { to { transform: rotate(360deg); } }`}</style>
    </div>
  );
}

// ── DashboardView ─────────────────────────────────────────────────────────────

export default function DashboardView({ onAskAI }: { onAskAI: () => void }) {
  const { user }  = useAuth();
  const { orgId, setActiveDb } = useApp();

  const [allDbs,     setAllDbs]     = useState<DatabaseRecord[]>([]);
  const [selectedDb, setSelectedDb] = useState<DatabaseRecord | null>(null);
  const [dbsLoaded,  setDbsLoaded]  = useState(false);

  useEffect(() => {
    if (!orgId) return;
    listDatabases(orgId)
      .catch(() => ({ success: false, databases: [] as DatabaseRecord[] }))
      .then(r => {
      const combined: DatabaseRecord[] = r.success ? [...r.databases] : [];

      setAllDbs(combined);
      // Default selection: is_default → first synced → null
      const picked =
        combined.find(d => d.is_default) ??
        combined.find(d => isSyncedDb(d)) ??
        combined[0] ??
        null;
      setSelectedDb(picked);
      if (picked) setActiveDb(picked);
    }).finally(() => setDbsLoaded(true));
  }, [orgId]);

  const [reviewMode, setReviewMode] = useState(true);

  const db       = selectedDb;
  const synced   = db ? isSyncedDb(db) : false;
  const syncing  = db && !synced;
  const firstName = user?.name?.split(" ")[0] ?? "there";

  return (
    <div style={{ flex: 1, overflowY: "auto", paddingBottom: 40 }}>

      {/* Header */}
      <div className="dash-header">
        <h2 style={{ fontSize: "1.1rem", fontWeight: 800, color: "var(--foreground)" }}>
          Dashboard
        </h2>

        <div style={{ display: "flex", alignItems: "center", gap: 10 }}>
          <div style={{
            display: "flex", alignItems: "center", gap: 6,
            fontSize: "0.73rem", color: "var(--success)", fontWeight: 600,
          }}>
            <span style={{
              width: 7, height: 7, borderRadius: "50%",
              background: "var(--success)", display: "inline-block",
            }} />
            All systems operational
          </div>

          <Button variant="primary" size="sm" icon={<Sparkles size={13} />} onClick={onAskAI}>
            Ask AI
          </Button>
        </div>
      </div>

      <div style={{ padding: "20px 28px", display: "flex", flexDirection: "column", gap: 20 }}>

        {/* Greeting */}
        <div>
          <div style={{ display: "flex", alignItems: "center", gap: 8, marginBottom: 4 }}>
            <p style={{
              fontSize: "0.7rem", color: "var(--muted)", margin: 0,
              textTransform: "uppercase", letterSpacing: "0.06em", fontWeight: 600,
            }}>
              Overview · Today
            </p>
            <button
              onClick={() => setReviewMode(!reviewMode)}
              style={{
                background: reviewMode ? "rgba(245, 158, 11, 0.2)" : "rgba(245, 158, 11, 0.08)",
                color: "#d97706",
                border: reviewMode ? "1px solid rgba(245, 158, 11, 0.5)" : "1px solid rgba(245, 158, 11, 0.25)",
                padding: "2px 8px",
                borderRadius: "12px",
                fontSize: "0.62rem",
                fontWeight: 700,
                textTransform: "uppercase",
                letterSpacing: "0.04em",
                display: "inline-flex",
                alignItems: "center",
                gap: "4px",
                cursor: "pointer",
                outline: "none",
                transition: "all 0.15s ease",
              }}
            >
              <span style={{
                width: 6,
                height: 6,
                borderRadius: "50%",
                background: reviewMode ? "#f59e0b" : "rgba(245, 158, 11, 0.4)",
                display: "inline-block",
                boxShadow: reviewMode ? "0 0 6px #f59e0b" : "none",
                transition: "all 0.15s ease",
              }} />
              Review Mode
            </button>
          </div>
          <h1 className="dash-greeting-head">{getGreeting()}, {firstName}</h1>
        </div>

        {/* Main content — key forces full remount on DB switch so snapshot is re-read correctly */}
        {!dbsLoaded ? null : synced ? (
          <DynamicDashboard
            key={db!.db_id}
            orgId={orgId}
            dbId={db!.db_id}
            dbType={db!.db_type}
            schemaName={db!.schema_name}
            dbName={db!.display_name}
            userId={user?.user_id}
            reviewMode={reviewMode}
            dashboardMode={db!.dashboard_mode ?? "static"}
            allDatabases={allDbs}
            selectedDb={selectedDb}
            onDbChange={(db) => { setSelectedDb(db); if (db) setActiveDb(db); }}
          />
        ) : syncing ? (
          <SyncingState dbName={db!.display_name} />
        ) : (
          <EmptyState hasDBs={allDbs.length > 0} onAskAI={onAskAI} />
        )}

      </div>
    </div>
  );
}
