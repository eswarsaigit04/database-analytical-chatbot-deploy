"use client";

import { useEffect, useState } from "react";
import { useRouter } from "next/navigation";
import { Database, RefreshCw, Sparkles } from "lucide-react";
import { useAuth } from "@/context/AuthContext";
import { useApp } from "@/context/AppContext";
import { listDatabases, type DatabaseRecord } from "@/lib/api";
import { Button } from "@/components/ui/Button";
import { NotificationBell } from "@/components/notifications/NotificationBell";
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

function EmptyState({ hasDBs, onAddDatabase, onGetStarted }: { hasDBs: boolean; onAddDatabase: () => void; onGetStarted?: () => void }) {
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
        <Button
          variant="primary"
          size="sm"
          icon={<Sparkles size={13} />}
          onClick={onGetStarted || onAddDatabase}
        >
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

export default function DashboardView({ onAskAI, onGetStarted, isVisible = true }: { onAskAI: () => void; onGetStarted?: () => void; isVisible?: boolean }) {
  const router = useRouter();
  const { user }  = useAuth();
  const { orgId, setActiveDb } = useApp();

  const [allDbs,     setAllDbs]     = useState<DatabaseRecord[]>([]);
  const [selectedDb, setSelectedDb] = useState<DatabaseRecord | null>(null);
  const [dbsLoaded,  setDbsLoaded]  = useState(false);

  // Single unified effect: loads DB list when visible.
  // Fires on initial mount (isVisible=true) and on every reveal after being hidden.
  // Skips entirely while hidden — prevents background loads when display:none.
  useEffect(() => {
    if (!orgId || !isVisible) return;
    let cancelled = false;

    listDatabases(orgId)
      .catch(() => ({ success: false, databases: [] as DatabaseRecord[] }))
      .then(r => {
        if (cancelled || !r.success) return;
        const dbs: DatabaseRecord[] = r.databases;
        setAllDbs(dbs);

        if (!dbsLoaded) {
          // First load — pick default/synced/first
          const picked =
            dbs.find(d => d.is_default) ??
            dbs.find(d => isSyncedDb(d)) ??
            dbs[0] ??
            null;
          setSelectedDb(picked);
          if (picked) setActiveDb(picked);
        } else {
          // Revisit — only update selectedDb if something meaningful changed
          const current = dbs.find(d => d.db_id === selectedDb?.db_id);
          if (current) {
            const changed =
              current.sync_status  !== selectedDb?.sync_status  ||
              current.display_name !== selectedDb?.display_name ||
              current.is_default   !== selectedDb?.is_default;
            if (changed) { setSelectedDb(current); setActiveDb(current); }
          } else {
            const pick = dbs.find(d => d.is_default) ?? dbs.find(d => isSyncedDb(d)) ?? dbs[0] ?? null;
            setSelectedDb(pick);
            if (pick) setActiveDb(pick);
          }
        }
      })
      .finally(() => { if (!cancelled) setDbsLoaded(true); });

    return () => { cancelled = true; };
  }, [orgId, isVisible]); // eslint-disable-line

  // Poll sync status if the currently selected DB is syncing
  useEffect(() => {
    if (!orgId || !selectedDb || isSyncedDb(selectedDb)) return;

    const pollId = setInterval(() => {
      listDatabases(orgId)
        .then(r => {
          if (r.success) {
            const updatedList = r.databases;
            setAllDbs(updatedList);
            const current = updatedList.find(d => d.db_id === selectedDb.db_id);
            if (current) {
              setSelectedDb(current);
              setActiveDb(current);
            }
          }
        })
        .catch(() => {});
    }, 4000);

    return () => clearInterval(pollId);
  }, [selectedDb?.db_id, selectedDb?.sync_status, orgId, setActiveDb]);


  const [reviewMode, setReviewMode] = useState(false);

  const db       = selectedDb;
  const synced   = db ? isSyncedDb(db) : false;
  const syncing  = db && !synced;
  const firstName = user?.name?.split(" ")[0] ?? "there";

  useEffect(() => {
    if (synced) {
      setReviewMode(true);
    } else {
      setReviewMode(false);
    }
  }, [synced]);

  return (
    <div style={{ flex: 1, overflowY: "auto", paddingBottom: 40 }}>

      {/* Header */}
      <div className="dash-header">
        <h2 style={{ fontSize: "1.3rem", fontWeight: 800, color: "var(--foreground)" }}>
          Dashboard
        </h2>

        <div style={{ display: "flex", alignItems: "center", gap: 8 }}>
          <NotificationBell orgId={user?.org_id ?? ""} userId={user?.user_id ?? ""} />
          <Button variant="primary" size="sm" icon={<Sparkles size={13} />} onClick={onAskAI}>
            Ask AI
          </Button>
        </div>
      </div>

      <div style={{ padding: "20px 28px", display: "flex", flexDirection: "column", gap: 20 }}>

        {/* Greeting */}
        <div>
          <h1 className="dash-greeting-head">{getGreeting()}, {firstName}</h1>
          <div style={{ display: "flex", alignItems: "center", gap: 8, marginTop: 8 }}>
            <p style={{
              fontSize: "0.7rem", color: "var(--muted)", margin: 0,
              textTransform: "uppercase", letterSpacing: "0.06em", fontWeight: 600,
            }}>
              Overview · Today
            </p>
            {reviewMode && (
              <span style={{
                background: "rgba(245,158,11,0.2)",
                color: "#d97706",
                border: "1px solid rgba(245,158,11,0.5)",
                padding: "2px 8px", borderRadius: "12px",
                fontSize: "0.62rem", fontWeight: 700,
                textTransform: "uppercase", letterSpacing: "0.04em",
                display: "inline-flex", alignItems: "center", gap: "4px",
              }}>
                <span style={{
                  width: 6, height: 6, borderRadius: "50%",
                  background: "#f59e0b", display: "inline-block",
                  boxShadow: "0 0 6px #f59e0b",
                }} />
                Review Mode
              </span>
            )}
          </div>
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
            onReviewConfirmed={() => setReviewMode(false)}
            onToggleReviewMode={() => setReviewMode(r => !r)}
          />
        ) : syncing ? (
          <SyncingState dbName={db!.display_name} />
        ) : (
          <EmptyState
            hasDBs={allDbs.length > 0}
            onAddDatabase={() => router.push("/databases?wizard=1")}
            onGetStarted={onGetStarted}
          />
        )}

      </div>
    </div>
  );
}
