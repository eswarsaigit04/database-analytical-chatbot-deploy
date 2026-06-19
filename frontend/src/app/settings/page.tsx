"use client";

import React, { useEffect, useState } from "react";
import { getOrgSettings, updateOrgSettings, OrgSettings } from "@/lib/api";
import { Settings, Save, RotateCcw, AlertCircle } from "lucide-react";
import Sidebar from "@/components/layout/Sidebar";
import AuthGuard from "@/components/shared/AuthGuard";
import { useAuth } from "@/context/AuthContext";
import { NotificationBell } from "@/components/notifications/NotificationBell";
import { Card } from "@/components/ui/Card";
import { Button } from "@/components/ui/Button";
import { ToastContainer, useToast } from "@/components/ui";
import { ConfirmDialog, CONFIRM_CLOSED, type ConfirmDialogState } from "@/components/ui/ConfirmDialog";

const FORMAT_OPTIONS = [
  { value: "",          label: "Default (auto)",  desc: "Let the AI decide the best format based on data complexity." },
  { value: "bullets",   label: "Bullet Points",   desc: "Results will always be formatted as a concise list." },
  { value: "paragraph", label: "Paragraph",       desc: "Results will be presented in clear, descriptive prose." },
  { value: "table",     label: "Table",           desc: "Structured data will be shown in a markdown table." },
];

export function SettingsPageContent({ embedded = false }: { embedded?: boolean } = {}) {
  const { user } = useAuth();
  const [loading,   setLoading]   = useState(true);
  const [saving,    setSaving]    = useState(false);
  const [sidebarCollapsed, setSidebarCollapsed] = useState(false);
  const [confirmState, setConfirmState] = useState<ConfirmDialogState>(CONFIRM_CLOSED);
  const { toasts, showToast, dismiss } = useToast();

  const [rowLimit,           setRowLimit]           = useState("");
  const [answerFormat,       setAnswerFormat]       = useState("");
  const [customInstructions, setCustomInstructions] = useState("");

  useEffect(() => {
    getOrgSettings()
      .then(r => {
        if (r.success && r.settings) {
          setRowLimit(r.settings.row_limit != null ? String(r.settings.row_limit) : "");
          setAnswerFormat(r.settings.answer_format ?? "");
          setCustomInstructions(r.settings.custom_instructions ?? "");
        }
      })
      .catch(() => {})
      .finally(() => setLoading(false));
  }, []);

  const handleSave = async (e: React.FormEvent) => {
    e.preventDefault();
    setSaving(true);
    try {
      const payload: OrgSettings = {
        row_limit: rowLimit !== "" ? parseInt(rowLimit, 10) : null,
        answer_format: (answerFormat as OrgSettings["answer_format"]) || null,
        custom_instructions: customInstructions.trim() || null,
      };
      const res = await updateOrgSettings(payload);
      if (res.success) showToast("success", "Personalization settings updated successfully.");
      else             showToast("error", res.message || res.error || "Failed to update settings.");
    } catch (err: any) {
      showToast("error", err?.message || "An unexpected error occurred.");
    } finally {
      setSaving(false);
    }
  };

  const handleReset = () => {
    setConfirmState({
      open: true,
      title: "Reset to defaults?",
      message: "All personalization settings will be cleared and restored to their default values.",
      variant: "default",
      confirmLabel: "Reset",
      onConfirm: () => {
        setConfirmState(CONFIRM_CLOSED);
        setRowLimit(""); setAnswerFormat(""); setCustomInstructions("");
      },
    });
  };

  const inner = (
    <>
      <ConfirmDialog {...confirmState} onCancel={() => setConfirmState(CONFIRM_CLOSED)} />
      {!embedded && <Sidebar collapsed={sidebarCollapsed} onToggle={() => setSidebarCollapsed(v => !v)} />}

      <main style={{ flex: 1, display: "flex", flexDirection: "column", height: "100vh", background: "var(--bg)" }}>

        {/* Page header */}
        <div className="page-header">
          <div style={{ display: "flex", alignItems: "center", gap: 14 }}>
            <div style={{
              width: 36, height: 36, borderRadius: 10,
              background: "linear-gradient(135deg, var(--primary), var(--accent))",
              display: "flex", alignItems: "center", justifyContent: "center",
              boxShadow: "0 4px 12px var(--primary-glow)",
            }}>
              <Settings size={18} color="#fff" />
            </div>
            <div>
              <h1 style={{ fontSize: "1rem", fontWeight: 800, color: "var(--foreground)", margin: 0 }}>
                Organization Personalization
              </h1>
              <p style={{ fontSize: "0.72rem", color: "var(--muted)", margin: "2px 0 0" }}>
                Control how the AI agents behave for your workspace
              </p>
            </div>
          </div>
          <NotificationBell orgId={user?.org_id ?? ""} userId={user?.user_id ?? ""} />
        </div>

        <ToastContainer toasts={toasts} onClose={dismiss} />

        <div className="page-body" style={{ overflowY: "auto" }}>
          <div style={{ maxWidth: 820, margin: "0 auto", width: "100%", paddingBottom: 60 }}>
            {loading ? (
              <div style={{ textAlign: "center", padding: "80px 0", color: "var(--muted)" }}>
                <Settings size={36} className="spin" style={{ opacity: 0.2, marginBottom: 14 }} />
                <p style={{ fontSize: "0.88rem", fontWeight: 500 }}>Fetching preferences…</p>
              </div>
            ) : (
              <form onSubmit={handleSave} style={{ display: "flex", flexDirection: "column", gap: 24 }}>

                {/* Row Limit */}
                <Card title="Data Extraction Limit" description="Restrict the maximum number of rows returned by the AI to optimize performance and readability.">
                  <div style={{ display: "flex", alignItems: "center", gap: 14 }}>
                    <input
                      type="number" min={1} max={10000}
                      value={rowLimit} onChange={e => setRowLimit(e.target.value)}
                      placeholder="e.g. 50"
                      style={{
                        width: 160, padding: "10px 14px", borderRadius: 10,
                        border: "1px solid var(--card-border)", background: "var(--input-bg)",
                        outline: "none", fontSize: "0.9rem", fontWeight: 600, fontFamily: "inherit",
                        color: "var(--foreground)",
                      }}
                    />
                    <span style={{ fontSize: "0.85rem", color: "var(--muted)", fontWeight: 500 }}>records per query</span>
                  </div>
                  {rowLimit && (
                    <p style={{ fontSize: "0.74rem", color: "var(--primary)", marginTop: 10, fontWeight: 600 }}>
                      Agents will append "LIMIT {rowLimit}" to all generated SQL queries.
                    </p>
                  )}
                </Card>

                {/* Answer Format */}
                <Card title="Response Formatting" description="Define the default visual structure for the AI's natural language answers.">
                  <div style={{ display: "grid", gridTemplateColumns: "repeat(auto-fit, minmax(220px, 1fr))", gap: 12 }}>
                    {FORMAT_OPTIONS.map(opt => (
                      <label key={opt.value} style={{
                        display: "flex", flexDirection: "column", gap: 8,
                        padding: "16px", borderRadius: 14, cursor: "pointer",
                        border: `2px solid ${answerFormat === opt.value ? "var(--primary)" : "transparent"}`,
                        background: answerFormat === opt.value ? "var(--secondary)" : "var(--sidebar-bg)",
                        boxShadow: answerFormat === opt.value ? "0 4px 12px var(--primary-glow)" : "none",
                        transition: "all 0.2s cubic-bezier(0.4, 0, 0.2, 1)",
                      }}
                        onMouseEnter={e => { if (answerFormat !== opt.value) e.currentTarget.style.background = "var(--sidebar-hover)"; }}
                        onMouseLeave={e => { if (answerFormat !== opt.value) e.currentTarget.style.background = "var(--sidebar-bg)"; }}
                      >
                        <div style={{ display: "flex", alignItems: "center", justifyContent: "space-between" }}>
                          <span style={{ fontSize: "0.9rem", fontWeight: 700, color: answerFormat === opt.value ? "var(--primary)" : "var(--foreground)" }}>
                            {opt.label}
                          </span>
                          <input
                            type="radio" name="answer_format" value={opt.value}
                            checked={answerFormat === opt.value}
                            onChange={() => setAnswerFormat(opt.value)}
                            style={{ accentColor: "var(--primary)", width: 17, height: 17 }}
                          />
                        </div>
                        <span style={{ fontSize: "0.76rem", color: "var(--muted)", lineHeight: 1.5 }}>{opt.desc}</span>
                      </label>
                    ))}
                  </div>
                </Card>

                {/* Custom Instructions */}
                <Card title="Agent Guidelines" description="Global instructions that agents must incorporate into their system prompts for every interaction.">
                  <textarea
                    value={customInstructions}
                    onChange={e => setCustomInstructions(e.target.value)}
                    rows={5}
                    placeholder="Example: 'Always conclude with a recommendation' or 'Use formal tone'."
                    style={{
                      width: "100%", padding: "14px", borderRadius: 12,
                      border: "1px solid var(--card-border)", background: "var(--input-bg)",
                      outline: "none", fontSize: "0.88rem", lineHeight: 1.6,
                      resize: "vertical", minHeight: 110, fontFamily: "inherit",
                      color: "var(--foreground)",
                    }}
                  />
                  <div style={{ display: "flex", alignItems: "center", gap: 7, marginTop: 10, color: "var(--muted)" }}>
                    <AlertCircle size={13} />
                    <span style={{ fontSize: "0.73rem" }}>These rules are injected directly into the agent pipelines.</span>
                  </div>
                </Card>

                {/* Actions */}
                <div style={{
                  display: "flex", alignItems: "center", justifyContent: "space-between",
                  padding: "20px 0", borderTop: "1px solid var(--card-border)",
                }}>
                  <Button type="button" variant="outline" onClick={handleReset} icon={<RotateCcw size={15} />}>
                    Reset Defaults
                  </Button>
                  <Button type="submit" variant="primary" loading={saving} icon={<Save size={16} />} style={{ boxShadow: "0 8px 20px var(--primary-glow)" }}>
                    Apply Settings
                  </Button>
                </div>
              </form>
            )}
          </div>
        </div>
      </main>
    </>
  );

  if (embedded) return inner;
  return <AuthGuard>{inner}</AuthGuard>;
}

export default SettingsPageContent;

