"use client";

/**
 * DB Registration Wizard — 4 steps:
 *  1. Select DB type
 *  2. Enter connection credentials
 *  3. Test connection → fetch schemas → pick schema
 *  4. Confirm & register
 */

import React, { useState } from "react";
import { motion, AnimatePresence } from "framer-motion";
import {
  X, ChevronRight, ChevronLeft, Database, CheckCircle2,
  AlertCircle, Loader2, Wifi, WifiOff, Server, Lock, Eye, EyeOff,
  UploadCloud, FileUp,
} from "lucide-react";
import { testConnection, getSchemas, registerDatabase, uploadDatasets } from "@/lib/api";
import type { DBCredentials } from "@/lib/api";

/* ── types ──────────────────────────────────────────────────────────────── */

interface WizardProps {
  orgId: string;          // default / pre-filled value
  onClose: () => void;
  onSuccess: (displayName: string, usedOrgId: string) => void;
}

type Step = "choose" | "type" | "creds" | "schema" | "done" | "upload";

interface FormState {
  org_id: string;
  display_name: string;
  db_type: string;
  host: string;
  port: string;
  database_name: string;
  username: string;
  password: string;
  ssl_mode: boolean;
  schema_name: string;
}

const INIT: FormState = {
  org_id: "", display_name: "", db_type: "postgresql",
  host: "", port: "5432", database_name: "",
  username: "", password: "",
  ssl_mode: true, schema_name: "",
};

const DB_TYPES = [
  { id: "postgresql", label: "PostgreSQL", desc: "Open-source RDBMS", port: "5432", color: "#336791" },
  { id: "mysql", label: "MySQL", desc: "World's most popular DB", port: "3306", color: "#4479a1" },
  { id: "oracle", label: "Oracle", desc: "Enterprise database", port: "1521", color: "#f80000" },
  { id: "sqlite", label: "SQLite", desc: "Embedded file-based database", port: "0", color: "#003b57" },
];

const STEP_LABELS: Record<Step, string> = {
  choose: "Select Source",
  type: "Select Type",
  creds: "Connection",
  schema: "Schema",
  done: "Done",
  upload: "Upload Dataset",
};
const STEPS: Step[] = ["type", "creds", "schema", "done"];

/* ── helpers ────────────────────────────────────────────────────────────── */

function StepDot({ active, done, label }: { active: boolean; done: boolean; label: string }) {
  return (
    <div style={{ display: "flex", flexDirection: "column", alignItems: "center", gap: 4 }}>
      <div style={{
        width: 28, height: 28, borderRadius: "50%", display: "flex", alignItems: "center", justifyContent: "center",
        border: `2px solid ${done ? "var(--primary)" : active ? "var(--primary)" : "var(--card-border)"}`,
        background: done ? "var(--primary)" : active ? "rgba(46,125,50,0.12)" : "transparent",
        transition: "all 0.25s",
      }}>
        {done
          ? <CheckCircle2 size={14} color="white" />
          : <span style={{ fontSize: "0.72rem", fontWeight: 700, color: active ? "var(--primary)" : "var(--muted)" }}>
            {label === "Select Type" ? 1 : label === "Connection" ? 2 : label === "Schema" ? 3 : 4}
          </span>
        }
      </div>
      <span style={{ fontSize: "0.65rem", color: active ? "var(--primary)" : "var(--muted)", fontWeight: active ? 600 : 400 }}>
        {label}
      </span>
    </div>
  );
}

/* ── wizard ─────────────────────────────────────────────────────────────── */

export default function RegisterWizard({ orgId, onClose, onSuccess }: WizardProps) {
  // Pre-fill org_id from context prop
  const [step, setStep] = useState<Step>("choose");
  const [form, setForm] = useState<FormState>({ ...INIT, org_id: orgId });
  const [schemas, setSchemas] = useState<string[]>([]);
  const [testStatus, setTestStatus] = useState<"idle" | "testing" | "ok" | "fail">("idle");
  const [testMsg, setTestMsg] = useState("");
  const [registering, setRegistering] = useState(false);
  const [error, setError] = useState("");
  const [showPw, setShowPw] = useState(false);

  // File upload states
  const [selectedFiles, setSelectedFiles] = useState<File[]>([]);
  const [dragActive, setDragActive] = useState(false);
  const [uploadStatus, setUploadStatus] = useState<"idle" | "uploading" | "success" | "fail">("idle");
  const [uploadMessage, setUploadMessage] = useState("");

  const set = (k: keyof FormState, v: string | boolean) =>
    setForm(f => ({ ...f, [k]: v }));

  const creds = (): DBCredentials => ({
    db_type: form.db_type, host: form.host,
    port: Number(form.port), database_name: form.database_name,
    username: form.username, password: form.password,
    ssl_mode: form.ssl_mode,
  });

  /* ── Dataset File Upload Handlers & Views ── */
  const handleDrag = (e: React.DragEvent) => {
    e.preventDefault();
    e.stopPropagation();
    if (e.type === "dragenter" || e.type === "dragover") {
      setDragActive(true);
    } else if (e.type === "dragleave") {
      setDragActive(false);
    }
  };

  const handleDrop = (e: React.DragEvent) => {
    e.preventDefault();
    e.stopPropagation();
    setDragActive(false);
    if (e.dataTransfer.files && e.dataTransfer.files.length > 0) {
      const files = Array.from(e.dataTransfer.files);
      const validFiles = files.filter(f => {
        const ext = f.name.split('.').pop()?.toLowerCase();
        return ext === 'csv' || ext === 'xlsx' || ext === 'xls';
      });
      if (validFiles.length < files.length) {
        setError("Only .csv and .xlsx files are supported.");
      } else {
        setError("");
      }
      setSelectedFiles(prev => [...prev, ...validFiles]);
    }
  };

  const handleFileChange = (e: React.ChangeEvent<HTMLInputElement>) => {
    if (e.target.files && e.target.files.length > 0) {
      const files = Array.from(e.target.files);
      const validFiles = files.filter(f => {
        const ext = f.name.split('.').pop()?.toLowerCase();
        return ext === 'csv' || ext === 'xlsx' || ext === 'xls';
      });
      if (validFiles.length < files.length) {
        setError("Only .csv and .xlsx files are supported.");
      } else {
        setError("");
      }
      setSelectedFiles(prev => [...prev, ...validFiles]);
    }
  };

  const removeFile = (idx: number) => {
    setSelectedFiles(prev => prev.filter((_, i) => i !== idx));
  };

  const handleUploadSubmit = async () => {
    if (selectedFiles.length === 0) return;
    setUploadStatus("uploading");
    setUploadMessage("");
    setError("");
    try {
      const res = await uploadDatasets(selectedFiles, form.display_name, form.database_name);
      if (res.success) {
        const uploadedName  = form.display_name;
        const uploadedOrgId = form.org_id || orgId;
        setUploadStatus("success");
        setUploadMessage(res.message || "Files uploaded successfully!");
        setSelectedFiles([]);
        set("display_name", "");
        set("database_name", "");
        onSuccess(uploadedName, uploadedOrgId);
      } else {
        throw new Error(res.message || "Upload failed");
      }
    } catch (err: any) {
      setUploadStatus("fail");
      setUploadMessage(err.message || "An error occurred during upload");
      setError(err.message || "An error occurred during upload");
    }
  };

  const renderChoose = () => (
    <div style={{ display: "flex", flexDirection: "column", gap: 20, padding: "10px 0" }}>
      <p style={{ fontSize: "0.85rem", color: "var(--muted)", lineHeight: 1.5, textAlign: "center", marginBottom: 6 }}>
        Select one of the options below to add data to start querying with AI.
      </p>

      <div style={{ display: "flex", flexDirection: "column", gap: 14 }}>
        {/* Option 1: Upload dataset */}
        <button
          onClick={() => setStep("upload")}
          style={{
            display: "flex",
            alignItems: "flex-start",
            gap: 16,
            padding: "20px 18px",
            borderRadius: 14,
            border: "1px solid var(--card-border)",
            background: "var(--card-bg)",
            cursor: "pointer",
            textAlign: "left",
            width: "100%",
            boxShadow: "var(--shadow-sm)",
            transition: "all 0.2s ease-in-out",
          }}
          onMouseEnter={e => {
            e.currentTarget.style.borderColor = "var(--primary)";
            e.currentTarget.style.transform = "translateY(-2px)";
            e.currentTarget.style.boxShadow = "var(--shadow-md)";
          }}
          onMouseLeave={e => {
            e.currentTarget.style.borderColor = "var(--card-border)";
            e.currentTarget.style.transform = "none";
            e.currentTarget.style.boxShadow = "var(--shadow-sm)";
          }}
        >
          <div style={{
            width: 44, height: 44, borderRadius: 10, flexShrink: 0,
            background: "var(--primary-bg)",
            display: "flex", alignItems: "center", justifyContent: "center",
          }}>
            <UploadCloud size={20} color="var(--primary)" />
          </div>
          <div style={{ flex: 1 }}>
            <h4 style={{ fontWeight: 700, fontSize: "0.92rem", color: "var(--foreground)" }}>Upload Local Dataset</h4>
            <p style={{ fontSize: "0.76rem", color: "var(--muted)", marginTop: 3, lineHeight: 1.4 }}>
              Upload CSV or Excel sheets (.csv, .xlsx) directly from your computer.
            </p>
          </div>
        </button>

        {/* Option 2: Connect Database */}
        <button
          onClick={() => setStep("type")}
          style={{
            display: "flex",
            alignItems: "flex-start",
            gap: 16,
            padding: "20px 18px",
            borderRadius: 14,
            border: "1px solid var(--card-border)",
            background: "var(--card-bg)",
            cursor: "pointer",
            textAlign: "left",
            width: "100%",
            boxShadow: "var(--shadow-sm)",
            transition: "all 0.2s ease-in-out",
          }}
          onMouseEnter={e => {
            e.currentTarget.style.borderColor = "var(--primary)";
            e.currentTarget.style.transform = "translateY(-2px)";
            e.currentTarget.style.boxShadow = "var(--shadow-md)";
          }}
          onMouseLeave={e => {
            e.currentTarget.style.borderColor = "var(--card-border)";
            e.currentTarget.style.transform = "none";
            e.currentTarget.style.boxShadow = "var(--shadow-sm)";
          }}
        >
          <div style={{
            width: 44, height: 44, borderRadius: 10, flexShrink: 0,
            background: "rgba(34, 197, 94, 0.08)",
            display: "flex", alignItems: "center", justifyContent: "center",
          }}>
            <Database size={20} color="#22c55e" />
          </div>
          <div style={{ flex: 1 }}>
            <h4 style={{ fontWeight: 700, fontSize: "0.92rem", color: "var(--foreground)" }}>Connect Database</h4>
            <p style={{ fontSize: "0.76rem", color: "var(--muted)", marginTop: 3, lineHeight: 1.4 }}>
              Connect live databases like PostgreSQL, MySQL, Oracle, or SQLite directly.
            </p>
          </div>
        </button>
      </div>
    </div>
  );

  const renderUpload = () => (
    <div style={{ display: "flex", flexDirection: "column", gap: 16 }}>
      {uploadStatus === "success" ? (
        <div style={{ textAlign: "center", padding: "20px 10px" }}>
          <div style={{
            width: 50, height: 50, borderRadius: "50%", background: "rgba(34, 197, 94, 0.1)",
            display: "flex", alignItems: "center", justifyContent: "center", margin: "0 auto 16px",
          }}>
            <CheckCircle2 size={24} color="#22c55e" />
          </div>
          <h3 style={{ fontSize: "1.02rem", fontWeight: 700, marginBottom: 6, color: "var(--foreground)" }}>Upload Successful!</h3>
          <p style={{ fontSize: "0.8rem", color: "var(--muted)", lineHeight: 1.5, marginBottom: 16 }}>
            {uploadMessage}
          </p>
          <button className="btn btn-primary" onClick={() => { setUploadStatus("idle"); setUploadMessage(""); }} style={{ margin: "0 auto" }}>
            Upload More Files
          </button>
        </div>
      ) : (
        <>
          <div className="field">
            <label>Organization ID *</label>
            <input
              value={form.org_id}
              onChange={e => set("org_id", e.target.value)}
              placeholder="e.g. org_acme or my-company"
              disabled={!!orgId}
              style={orgId ? { opacity: 0.7, cursor: "not-allowed", background: "var(--sidebar-hover)" } : {}}
            />
          </div>

          <div className="field">
            <label>Display Name *</label>
            <input
              value={form.display_name}
              onChange={e => set("display_name", e.target.value)}
              placeholder="e.g. Sales Q1 Dataset"
            />
          </div>

          <div className="field">
            <label>Database Name *</label>
            <input
              value={form.database_name}
              onChange={e => set("database_name", e.target.value)}
              placeholder="e.g. sales_q1"
            />
          </div>

          <div
            onDragEnter={handleDrag}
            onDragOver={handleDrag}
            onDragLeave={handleDrag}
            onDrop={handleDrop}
            onClick={() => document.getElementById("file-input-select")?.click()}
            style={{
              border: `2px dashed ${dragActive ? "var(--primary)" : "var(--card-border)"}`,
              borderRadius: 12,
              padding: "32px 16px",
              textAlign: "center",
              background: dragActive ? "var(--sidebar-hover)" : "rgba(22, 151, 160, 0.01)",
              cursor: "pointer",
              transition: "all 0.15s ease-in-out",
            }}
          >
            <input
              id="file-input-select"
              type="file"
              multiple
              accept=".csv,.xlsx,.xls"
              onChange={handleFileChange}
              style={{ display: "none" }}
            />
            <div style={{ display: "flex", flexDirection: "column", alignItems: "center", gap: 8 }}>
              <UploadCloud size={28} color="var(--primary)" style={{ opacity: 0.8 }} />
              <div>
                <p style={{ fontSize: "0.85rem", fontWeight: 600, color: "var(--foreground)" }}>
                  Drag & drop files here or <span style={{ color: "var(--primary)" }}>browse</span>
                </p>
                <p style={{ fontSize: "0.72rem", color: "var(--muted)", marginTop: 3 }}>
                  CSV, XLSX up to 50MB (multiple files allowed)
                </p>
              </div>
            </div>
          </div>

          {selectedFiles.length > 0 && (
            <div style={{ display: "flex", flexDirection: "column", gap: 6 }}>
              <p style={{ fontSize: "0.75rem", fontWeight: 600, color: "var(--muted)" }}>
                Selected Files ({selectedFiles.length})
              </p>
              <div style={{
                maxHeight: 120, overflowY: "auto", display: "flex", flexDirection: "column", gap: 5,
                paddingRight: 4,
              }}>
                {selectedFiles.map((file, idx) => (
                  <div key={idx} style={{
                    display: "flex", alignItems: "center", justifyContent: "space-between",
                    padding: "6px 10px", borderRadius: 8, background: "var(--input-bg)",
                    border: "1px solid var(--card-border)", fontSize: "0.78rem",
                  }}>
                    <div style={{ display: "flex", alignItems: "center", gap: 6, minWidth: 0 }}>
                      <FileUp size={13} color="var(--primary)" style={{ flexShrink: 0 }} />
                      <span style={{
                        overflow: "hidden", textOverflow: "ellipsis", whiteSpace: "nowrap",
                        fontWeight: 500, color: "var(--foreground)"
                      }}>
                        {file.name}
                      </span>
                      <span style={{ fontSize: "0.68rem", color: "var(--muted-light)", flexShrink: 0 }}>
                        ({(file.size / 1024).toFixed(1)} KB)
                      </span>
                    </div>
                    <button
                      type="button"
                      onClick={(e) => { e.stopPropagation(); removeFile(idx); }}
                      style={{
                        background: "none", border: "none", cursor: "pointer",
                        color: "var(--danger)", display: "flex", padding: 2,
                      }}
                    >
                      <X size={13} />
                    </button>
                  </div>
                ))}
              </div>
            </div>
          )}

          <button
            className="btn btn-primary"
            onClick={handleUploadSubmit}
            disabled={selectedFiles.length === 0 || uploadStatus === "uploading" || !form.org_id.trim() || !form.display_name.trim() || !form.database_name.trim()}
            style={{ width: "100%", justifyContent: "center", marginTop: 6 }}
          >
            {uploadStatus === "uploading" ? (
              <>
                <Loader2 size={14} className="spin" />
                Uploading…
              </>
            ) : (
              <>
                <UploadCloud size={14} />
                Upload Dataset
              </>
            )}
          </button>
        </>
      )}
    </div>
  );

  /* ── Step 1: pick type + org ── */
  const renderType = () => (
    <div style={{ display: "flex", flexDirection: "column", gap: 16 }}>

      {/* Org ID field */}
      <div className="field">
        <label>Organization ID *</label>
        <input
          value={form.org_id}
          onChange={e => set("org_id", e.target.value)}
          placeholder="e.g. org_acme or my-company"
          disabled={!!orgId}
          style={orgId ? { opacity: 0.7, cursor: "not-allowed", background: "var(--sidebar-hover)" } : {}}
        />
        <span style={{ fontSize: "0.72rem", color: "var(--muted)", marginTop: 2 }}>
          All databases and queries are scoped to this org ID.
        </span>
      </div>

      {/* Divider */}
      <div style={{ borderTop: "1px solid var(--card-border)", paddingTop: 14 }}>
        <p style={{ fontSize: "0.78rem", color: "var(--muted)", marginBottom: 12, fontWeight: 600, textTransform: "uppercase", letterSpacing: "0.05em" }}>
          Database Engine
        </p>
        <div style={{ display: "flex", flexDirection: "column", gap: 10 }}>
          {DB_TYPES.map(db => (
            <button key={db.id} onClick={() => { set("db_type", db.id); set("port", db.port); }}
              style={{
                display: "flex", alignItems: "center", gap: 16, padding: "14px 16px",
                borderRadius: 12, border: `2px solid ${form.db_type === db.id ? "var(--primary)" : "var(--card-border)"}`,
                background: form.db_type === db.id ? "rgba(46,125,50,0.06)" : "var(--card-bg)",
                cursor: "pointer", textAlign: "left", width: "100%", transition: "all 0.18s",
              }}>
              <div style={{
                width: 40, height: 40, borderRadius: 10, flexShrink: 0,
                background: `${db.color}18`, border: `1px solid ${db.color}33`,
                display: "flex", alignItems: "center", justifyContent: "center",
              }}>
                <Database size={19} color={db.color} />
              </div>
              <div>
                <p style={{ fontWeight: 700, fontSize: "0.9rem" }}>{db.label}</p>
                <p style={{ fontSize: "0.75rem", color: "var(--muted)", marginTop: 2 }}>{db.desc} · port {db.port}</p>
              </div>
              {form.db_type === db.id && (
                <CheckCircle2 size={18} color="var(--primary)" style={{ marginLeft: "auto" }} />
              )}
            </button>
          ))}
        </div>
      </div>
    </div>
  );

  /* ── Step 2: credentials ── */
  const handleTestConn = async () => {
    setError(""); setTestStatus("testing"); setTestMsg("");
    try {
      const r = await testConnection(creds());
      if (!r.success) throw new Error(r.error ?? "Connection failed");

      setTestStatus("ok"); setTestMsg("Connection successful!");
      // Fetch schemas
      const s = await getSchemas(creds());
      const list = s.schemas?.length ? s.schemas : ["public"];
      setSchemas(list);
      if (!form.schema_name) set("schema_name", list[0]);
    } catch (e: unknown) {
      setTestStatus("fail");
      setTestMsg(e instanceof Error ? e.message : "Connection failed");
      setError(e instanceof Error ? e.message : "Connection failed");
    }
  };

  const canTest =
    form.host.trim() && form.database_name.trim() &&
    form.username.trim() && form.password.trim() &&
    form.display_name.trim();

  const renderCreds = () => (
    <div style={{ display: "flex", flexDirection: "column", gap: 14 }}>
      <div className="field">
        <label>Display Name *</label>
        <input value={form.display_name} onChange={e => set("display_name", e.target.value)}
          placeholder="e.g. Production DB" />
      </div>

      <div style={{ display: "grid", gridTemplateColumns: "1fr auto", gap: 12 }}>
        <div className="field">
          <label>Host *</label>
          <input value={form.host} onChange={e => set("host", e.target.value)}
            placeholder="db.example.com" />
        </div>
        <div className="field" style={{ width: 96 }}>
          <label>Port</label>
          <input type="number" value={form.port} onChange={e => set("port", e.target.value)} />
        </div>
      </div>

      <div className="field">
        <label>Database Name *</label>
        <input value={form.database_name} onChange={e => set("database_name", e.target.value)}
          placeholder="mydb" />
      </div>

      <div style={{ display: "grid", gridTemplateColumns: "1fr 1fr", gap: 12 }}>
        <div className="field">
          <label>Username *</label>
          <input value={form.username} onChange={e => set("username", e.target.value)}
            placeholder="postgres" />
        </div>
        <div className="field">
          <label>Password *</label>
          <div style={{ position: "relative" }}>
            <input type={showPw ? "text" : "password"} value={form.password}
              onChange={e => set("password", e.target.value)}
              placeholder="••••••••"
              style={{ width: "100%", paddingRight: 36 }} />
            <button type="button" onClick={() => setShowPw(v => !v)}
              style={{ position: "absolute", right: 10, top: "50%", transform: "translateY(-50%)", background: "none", border: "none", cursor: "pointer", color: "var(--muted)", display: "flex" }}>
              {showPw ? <EyeOff size={15} /> : <Eye size={15} />}
            </button>
          </div>
        </div>
      </div>

      <label style={{ display: "flex", alignItems: "center", gap: 8, cursor: "pointer", fontSize: "0.83rem", color: "var(--muted)" }}>
        <input type="checkbox" checked={form.ssl_mode} onChange={e => set("ssl_mode", e.target.checked)} />
        <Lock size={13} /> Enable SSL / TLS
      </label>

      {/* Test button */}
      <button className={`btn ${testStatus === "ok" ? "btn-outline" : "btn-primary"}`}
        onClick={handleTestConn} disabled={!canTest || testStatus === "testing"}
        style={{ width: "100%", justifyContent: "center" }}>
        {testStatus === "testing"
          ? <><Loader2 size={15} className="spin" /> Testing connection…</>
          : testStatus === "ok"
            ? <><Wifi size={15} /> Re-test Connection</>
            : <><Wifi size={15} /> Test Connection</>}
      </button>

      {/* Status */}
      {testStatus === "ok" && (
        <div className="alert alert-success"><CheckCircle2 size={15} />{testMsg} — {schemas.length} schema(s) found.</div>
      )}
      {testStatus === "fail" && (
        <div className="alert alert-error"><WifiOff size={15} />{testMsg}</div>
      )}
    </div>
  );

  /* ── Step 3: schema ── */
  const renderSchema = () => (
    <div style={{ display: "flex", flexDirection: "column", gap: 16 }}>
      <div className="alert alert-success" style={{ marginBottom: 4 }}>
        <CheckCircle2 size={15} />
        Connected to <strong>{form.database_name}</strong> on {form.host}
      </div>

      <p style={{ fontSize: "0.85rem", color: "var(--muted)" }}>
        Select the database schema that contains your tables.
      </p>

      <div style={{ display: "flex", flexDirection: "column", gap: 8 }}>
        {schemas.map(s => (
          <button key={s} onClick={() => set("schema_name", s)}
            style={{
              display: "flex", alignItems: "center", justifyContent: "space-between",
              padding: "14px 16px", borderRadius: 10,
              border: `2px solid ${form.schema_name === s ? "var(--primary)" : "var(--card-border)"}`,
              background: form.schema_name === s ? "rgba(46,125,50,0.06)" : "var(--card-bg)",
              cursor: "pointer", transition: "all 0.18s",
            }}>
            <div style={{ display: "flex", alignItems: "center", gap: 10 }}>
              <Server size={16} color={form.schema_name === s ? "var(--primary)" : "var(--muted)"} />
              <span style={{ fontWeight: form.schema_name === s ? 700 : 500, fontSize: "0.9rem" }}>{s}</span>
            </div>
            {form.schema_name === s && <CheckCircle2 size={16} color="var(--primary)" />}
          </button>
        ))}
      </div>

      <div className="field">
        <label>Or enter schema name manually</label>
        <input value={form.schema_name} onChange={e => set("schema_name", e.target.value)} placeholder="public" />
      </div>
    </div>
  );

  /* ── Step 4: done ── */
  const renderDone = () => (
    <div style={{ textAlign: "center", padding: "20px 10px" }}>
      <div style={{
        width: 64, height: 64, borderRadius: "50%", background: "rgba(46,125,50,0.1)",
        display: "flex", alignItems: "center", justifyContent: "center", margin: "0 auto 16px",
      }}>
        <CheckCircle2 size={32} color="var(--primary)" />
      </div>
      <h3 style={{ fontSize: "1.1rem", fontWeight: 700, marginBottom: 8 }}>Database Registered!</h3>
      <p style={{ fontSize: "0.85rem", color: "var(--muted)", lineHeight: 1.6 }}>
        <strong>{form.display_name}</strong> has been registered under org{" "}
        <code style={{ background: "rgba(46,125,50,0.08)", padding: "1px 6px", borderRadius: 4 }}>{form.org_id}</code>.<br />
        The metadata pipeline is running in the background.<br />
        Go to Databases to set it as active and start querying.
      </p>
    </div>
  );

  /* ── navigation ── */
  const canProceed: Record<Step, boolean> = {
    choose: true,
    type: !!form.db_type && !!form.org_id.trim(),
    creds: testStatus === "ok",
    schema: !!form.schema_name,
    done: true,
    upload: true,
  };

  const handleNext = async () => {
    setError("");
    if (step === "type") return setStep("creds");
    if (step === "creds") return setStep("schema");
    if (step === "schema") {
      setRegistering(true);
      try {
        const r = await registerDatabase({
          ...creds(),
          org_id: form.org_id.trim(),
          display_name: form.display_name,
          schema_name: form.schema_name || "public",
        });
        if (!r.success) throw new Error(r.error ?? "Registration failed");
        setStep("done");
      } catch (e: unknown) {
        setError(e instanceof Error ? e.message : "Registration failed");
      }
      setRegistering(false);
      return;
    }
    if (step === "done") {
      onSuccess(form.display_name, form.org_id.trim());
    }
  };

  const handleBack = () => {
    if (step === "creds") setStep("type");
    if (step === "schema") { setStep("creds"); setTestStatus("ok"); }
  };

  const stepIdx = STEPS.indexOf(step);
  const isDone = step === "done";

  return (
    <div style={{
      position: "fixed", inset: 0, zIndex: 200,
      background: "rgba(10,20,10,0.4)",
      display: "flex", alignItems: "center", justifyContent: "center",
      backdropFilter: "blur(6px)",
    }}
      onClick={e => { if (e.target === e.currentTarget) onClose(); }}>

      <motion.div initial={{ opacity: 0, scale: 0.94, y: 20 }} animate={{ opacity: 1, scale: 1, y: 0 }}
        style={{
          background: "var(--card-bg)", borderRadius: 18,
          border: "1px solid var(--card-border)",
          boxShadow: "var(--shadow-lg)",
          width: 500, maxWidth: "96vw",
          maxHeight: "92vh", overflow: "hidden",
          display: "flex", flexDirection: "column",
        }}>

        {/* Header */}
        <div style={{ padding: "22px 24px 16px", borderBottom: "1px solid var(--card-border)", flexShrink: 0 }}>
          <div style={{ display: "flex", justifyContent: "space-between", alignItems: "flex-start" }}>
            <div>
              <h2 style={{ fontSize: "1.1rem", fontWeight: 700 }}>
                {step === "choose" ? "Add Data Source" : step === "upload" ? "Upload Dataset Files" : "Register Database"}
              </h2>
              <p style={{ fontSize: "0.78rem", color: "var(--muted)", marginTop: 3 }}>
                {step === "choose"
                  ? "Choose how you want to bring your data into the analytical assistant."
                  : step === "upload"
                    ? "Upload local CSV or Excel sheets (.csv, .xlsx)"
                    : `Step ${stepIdx + 1} of ${STEPS.length} — ${STEP_LABELS[step]}`}
              </p>
            </div>
            <button onClick={onClose} style={{ background: "none", border: "none", cursor: "pointer", color: "var(--muted)", display: "flex", padding: 4 }}>
              <X size={20} />
            </button>
          </div>

          {/* Progress bar */}
          {step !== "choose" && step !== "upload" && (
            <div style={{ marginTop: 14, display: "flex", alignItems: "center", gap: 0 }}>
              {STEPS.map((s, i) => (
                <React.Fragment key={s}>
                  <div style={{
                    width: 28, height: 28, borderRadius: "50%", flexShrink: 0,
                    display: "flex", alignItems: "center", justifyContent: "center",
                    background: i < stepIdx ? "var(--primary)" : i === stepIdx ? "rgba(46,125,50,0.12)" : "transparent",
                    border: `2px solid ${i <= stepIdx ? "var(--primary)" : "var(--card-border)"}`,
                    fontSize: "0.68rem", fontWeight: 700,
                    color: i < stepIdx ? "white" : i === stepIdx ? "var(--primary)" : "var(--muted)",
                    transition: "all 0.25s",
                  }}>
                    {i < stepIdx ? <CheckCircle2 size={13} color="white" /> : i + 1}
                  </div>
                  {i < STEPS.length - 1 && (
                    <div style={{ flex: 1, height: 2, background: i < stepIdx ? "var(--primary)" : "var(--card-border)", transition: "background 0.3s", margin: "0 2px" }} />
                  )}
                </React.Fragment>
              ))}
            </div>
          )}
        </div>

        {/* Body */}
        <div style={{ flex: 1, overflowY: "auto", padding: "22px 24px" }}>
          {error && (
            <div className="alert alert-error" style={{ marginBottom: 16 }}>
              <AlertCircle size={15} />{error}
            </div>
          )}
          <AnimatePresence mode="wait">
            <motion.div key={step} initial={{ opacity: 0, x: 18 }} animate={{ opacity: 1, x: 0 }} exit={{ opacity: 0, x: -18 }} transition={{ duration: 0.18 }}>
              {step === "choose" && renderChoose()}
              {step === "upload" && renderUpload()}
              {step === "type" && renderType()}
              {step === "creds" && renderCreds()}
              {step === "schema" && renderSchema()}
              {step === "done" && renderDone()}
            </motion.div>
          </AnimatePresence>
        </div>

        {/* Footer */}
        {step === "choose" ? (
          <div style={{ padding: "16px 24px", borderTop: "1px solid var(--card-border)", display: "flex", justifyContent: "flex-end", flexShrink: 0 }}>
            <button className="btn btn-outline" onClick={onClose}>
              Cancel
            </button>
          </div>
        ) : step === "upload" ? (
          <div style={{ padding: "16px 24px", borderTop: "1px solid var(--card-border)", display: "flex", justifyContent: "space-between", gap: 10, flexShrink: 0 }}>
            <button className="btn btn-outline" onClick={() => { setStep("choose"); setError(""); setUploadStatus("idle"); setSelectedFiles([]); }}>
              <ChevronLeft size={15} /> Back
            </button>
            <button className="btn btn-primary" onClick={onClose} style={{ minWidth: 100, justifyContent: "center" }}>
              Close
            </button>
          </div>
        ) : (
          <div style={{ padding: "16px 24px", borderTop: "1px solid var(--card-border)", display: "flex", justifyContent: "space-between", gap: 10, flexShrink: 0 }}>
            {!isDone && step !== "type" ? (
              <button className="btn btn-outline" onClick={handleBack}>
                <ChevronLeft size={15} /> Back
              </button>
            ) : <div />}

            <button className="btn btn-primary" onClick={handleNext}
              disabled={!canProceed[step] || registering}
              style={{ minWidth: 130, justifyContent: "center" }}>
              {registering
                ? <><Loader2 size={15} className="spin" /> Registering…</>
                : isDone
                  ? "Go to Databases"
                  : step === "schema"
                    ? "Register Database"
                    : <><span>Continue</span><ChevronRight size={15} /></>}
            </button>
          </div>
        )}
      </motion.div>
    </div>
  );
}