"use client";

import React, { useState, useRef, useEffect } from "react";
import { motion, AnimatePresence } from "framer-motion";
import {
  Loader2, Table, BarChart2, Code,
  Check, ThumbsUp, ThumbsDown, Copy, RotateCcw, Maximize2, Database, FileText,
  Lightbulb, ArrowRight, Brain, ChevronDown, ChevronUp, CheckCircle2, AlertCircle,
  Terminal, Pencil,
} from "lucide-react";
import type { Message } from "./types";
import MarkdownRenderer from "./MarkdownRenderer";

// ── Helpers ──────────────────────────────────────────────────────────────────

export const isValidChartHtml = (html: string): boolean => {
  if (!html || html.length < 100) return false;
  if (
    html.includes("Chart data could not be rendered") ||
    html.includes("data: []") ||
    (!html.includes("plotly") && !html.includes("chart") && !html.includes("Plotly"))
  ) return false;
  return true;
};

export const injectChartAnimation = (html: string): string => {
  const css = `
    <style>
      @keyframes graphEntry {
        from { transform: scale(0.85); opacity: 0; }
        to   { transform: scale(1);    opacity: 1; }
      }
      html, body {
        margin: 0; padding: 0; overflow: hidden; width: 100%; height: 100%;
        background: transparent !important;
        animation: graphEntry 1.5s cubic-bezier(0.16, 1, 0.3, 1) forwards;
        transform-origin: center center;
      }
      .plotly-graph-div { margin: 0 auto; width: 100% !important; height: 100vh !important; }
      /* Title shown in card header — hide duplicate inside iframe */
      .gtitle { display: none !important; }
      /* Hide free-floating text annotation overlays (LLM summary text injected by Python) */
      .annotation { display: none !important; }
    </style>
  `;

  const js = `
    <script>
    (function () {
      function fixCharts() {
        var divs = document.querySelectorAll('.js-plotly-plot');
        if (!divs.length) { setTimeout(fixCharts, 60); return; }

        divs.forEach(function (div) {
          var fullData   = div._fullData   || [];
          var fullLayout = div._fullLayout || {};

          // ── Trace index collection ──────────────────────────────────────
          var barIdx = [], pieIdx = [];
          fullData.forEach(function (trace, i) {
            var t = trace.type || '';
            if (t === 'bar' || t === 'histogram') barIdx.push(i);
            if (t === 'pie' || t === 'funnelarea' || t === 'donut') pieIdx.push(i);
          });

          // Pie charts: legend always shows category names — show only percent
          // inside slices. A single pie trace can have many slices (fullData.length===1)
          // so we cannot rely on fullData.length to detect a legend.
          var hasPie = pieIdx.length > 0;

          // Multi-trace bar/scatter charts need right-side legend room
          var hasBarLegend = fullLayout.showlegend !== false && fullData.length > 1 && !hasPie;

          // ── Layout fixes ────────────────────────────────────────────────
          if (hasPie) {
            // Pie: place legend vertically inside the right portion of the chart.
            // Do NOT use x>1 (outside iframe) — it clips. Keep inside at ~0.78.
            try {
              Plotly.relayout(div, {
                'margin.t': 20, 'margin.b': 20, 'margin.l': 10, 'margin.r': 10,
                'legend.orientation': 'v',
                'legend.x':           0.78,
                'legend.y':           0.5,
                'legend.xanchor':     'left',
                'legend.yanchor':     'middle',
              });
            } catch (e) {}
          } else {
            // Bar / scatter / line: push x-axis title clear of tick labels,
            // and anchor legend to the right with enough margin so it's never clipped.
            try {
              Plotly.relayout(div, {
                'margin.r': hasBarLegend ? 160 : 20,
                'margin.b': 90,
                'xaxis.title.standoff': 20,
                'legend.x':       1.02,
                'legend.y':       0.5,
                'legend.xanchor': 'left',
                'legend.yanchor': 'middle',
              });
            } catch (e) {}
          }

          // ── Trace-level fixes ───────────────────────────────────────────

          // Bar / histogram: move value labels to inside-middle of each bar
          if (barIdx.length) {
            try {
              Plotly.restyle(div, {
                textposition:     'inside',
                insidetextanchor: 'middle',
                insidetextfont:   { color: '#ffffff', size: 12 },
              }, barIdx);
            } catch (e) {}
          }

          // Pie / donut: show only percentage inside slices — name is in legend
          if (hasPie) {
            try {
              Plotly.restyle(div, {
                textinfo:     'percent',
                textposition: 'inside',
              }, pieIdx);
            } catch (e) {}
          }
        });
      }

      if (document.readyState === 'loading') {
        document.addEventListener('DOMContentLoaded', function(){ setTimeout(fixCharts, 150); });
      } else {
        setTimeout(fixCharts, 200);
      }
    })();
    <\/script>
  `;

  let out = html;
  if (out.includes("</head>")) {
    out = out.replace("</head>", `${css}</head>`);
  } else {
    out = css + out;
  }
  if (out.includes("</body>")) {
    out = out.replace("</body>", `${js}</body>`);
  } else {
    out = out + js;
  }
  return out;
};

// ── LazyIframe ────────────────────────────────────────────────────────────────

export function LazyIframe({
  srcDoc,
  title,
  height = 320,
}: {
  srcDoc: string;
  title: string;
  height?: number;
}) {
  const [visible, setVisible] = useState(false);
  const ref = useRef<HTMLDivElement>(null);

  useEffect(() => {
    const el = ref.current;
    if (!el) return;
    const obs = new IntersectionObserver(
      ([entry]) => { if (entry.isIntersecting) { setVisible(true); obs.disconnect(); } },
      { rootMargin: "300px" },
    );
    obs.observe(el);
    return () => obs.disconnect();
  }, []);

  return (
    <div ref={ref} style={{ width: "100%", height }}>
      {visible ? (
        <iframe
          srcDoc={srcDoc}
          style={{ width: "100%", height: "100%", border: "none", display: "block" }}
          title={title}
          sandbox="allow-scripts"
        />
      ) : (
        <div style={{
          width: "100%", height: "100%",
          display: "flex", alignItems: "center", justifyContent: "center",
          background: "rgba(0,0,0,0.02)", borderRadius: 8,
        }}>
          <Loader2 size={16} className="spin" style={{ color: "var(--muted)" }} />
        </div>
      )}
    </div>
  );
}

// ── DataTable ─────────────────────────────────────────────────────────────────

export function DataTable({
  data,
  title = "Query Results",
}: {
  data: Record<string, unknown>[];
  title?: string;
}) {
  if (!data || data.length === 0) return null;

  const headers = Object.keys(data[0]);
  const displayData = data.slice(0, 5);

  const openFullView = () => {
    const csvRows = [
      headers.join(","),
      ...data.map(row =>
        headers.map(h => {
          const v = row[h] ?? "";
          const s = typeof v === "object" ? JSON.stringify(v) : String(v);
          return `"${s.replace(/"/g, '""')}"`;
        }).join(","),
      ),
    ].join("\\n");

    const tableHtml = `<!DOCTYPE html><html>
<head><title>${title}</title>
<style>
  body{font-family:-apple-system,BlinkMacSystemFont,"Segoe UI",Roboto,sans-serif;padding:40px;color:#333;background:#fcfcfc}
  .header{display:flex;justify-content:space-between;align-items:center;margin-bottom:24px}
  h2{margin:0;color:#111;font-size:1.5rem}
  .btn{background:#2e7d32;color:#fff;border:none;padding:10px 20px;border-radius:8px;cursor:pointer;font-weight:600;font-size:.9rem;box-shadow:0 2px 4px rgba(0,0,0,.1);transition:background .2s}
  .btn:hover{background:#1b5e20}
  table{width:100%;border-collapse:collapse;box-shadow:0 1px 3px rgba(0,0,0,.1);border-radius:12px;overflow:hidden;background:#fff}
  th{background:#f8f9fa;padding:14px 18px;text-align:left;border-bottom:2px solid #dee2e6;color:#495057;font-weight:700;font-size:.9rem}
  td{padding:12px 18px;border-bottom:1px solid #eee;white-space:nowrap;font-size:.85rem}
  tr:hover{background:#f9f9f9}
</style></head>
<body>
<div class="header">
  <h2>${title} <span style="color:#888;font-weight:400;font-size:1rem">(${data.length} records)</span></h2>
  <button class="btn" onclick="downloadCsv()">Download CSV</button>
</div>
<div style="overflow-x:auto;border-radius:12px;border:1px solid #eee">
  <table>
    <thead><tr>${headers.map(h => `<th>${h}</th>`).join("")}</tr></thead>
    <tbody>${data.map(row => `<tr>${headers.map(h => {
      const v = row[h];
      const d = typeof v === "object" ? JSON.stringify(v) : String(v ?? "");
      return `<td>${d.replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;")}</td>`;
    }).join("")}</tr>`).join("")}</tbody>
  </table>
</div>
<script>
function downloadCsv(){
  const csv=\`${csvRows}\`;
  const blob=new Blob([csv],{type:"text/csv;charset=utf-8;"});
  const url=URL.createObjectURL(blob);
  const a=document.createElement("a");
  a.href=url;a.setAttribute("download","${title.replace(/\s+/g, "_")}.csv");
  document.body.appendChild(a);a.click();document.body.removeChild(a);
}
</script>
</body></html>`;

    const blob = new Blob([tableHtml], { type: "text/html" });
    window.open(URL.createObjectURL(blob), "_blank");
  };

  const downloadCsv = () => {
    const csvContent = [
      headers.join(","),
      ...data.map(row =>
        headers.map(h => {
          const v = row[h] ?? "";
          const s = typeof v === "object" ? JSON.stringify(v) : String(v);
          return `"${s.replace(/"/g, '""')}"`;
        }).join(","),
      ),
    ].join("\n");
    const blob = new Blob([csvContent], { type: "text/csv;charset=utf-8;" });
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.setAttribute("download", "query_results.csv");
    document.body.appendChild(a);
    a.click();
    document.body.removeChild(a);
  };

  return (
    <div className="card" style={{
      marginTop: 12, overflow: "hidden", background: "#fff",
      display: "flex", flexDirection: "column",
      border: "1px solid var(--card-border)", borderRadius: 12,
    }}>
      <div style={{
        padding: "10px 16px", borderBottom: "1px solid var(--card-border)",
        display: "flex", alignItems: "center", justifyContent: "space-between",
        background: "rgba(0,0,0,0.02)",
      }}>
        <div style={{ display: "flex", alignItems: "center", gap: 10 }}>
          <Table size={14} color="var(--primary)" />
          <span style={{ fontSize: "0.8rem", fontWeight: 700, color: "var(--foreground)" }}>
            {title} ({data.length} rows)
          </span>
        </div>
        <div style={{ display: "flex", gap: 8 }}>
          {data.length > 5 && (
            <button onClick={openFullView} className="btn btn-outline"
              style={{ padding: "4px 10px", fontSize: "0.7rem", gap: 5, borderColor: "var(--primary)", color: "var(--primary)" }}>
              <Maximize2 size={12} />Full View
            </button>
          )}
          <button onClick={downloadCsv} className="btn btn-outline"
            style={{ padding: "4px 10px", fontSize: "0.7rem", gap: 5 }}>
            <Database size={12} />Download CSV
          </button>
        </div>
      </div>
      <div style={{ padding: 0, overflowX: "auto" }}>
        <table style={{ width: "100%", borderCollapse: "collapse", fontSize: "0.8rem", textAlign: "left" }}>
          <thead style={{ background: "rgba(0,0,0,0.01)", borderBottom: "1px solid var(--card-border)" }}>
            <tr>
              {headers.map((h, i) => (
                <th key={i} style={{ padding: "10px 14px", fontWeight: 600, color: "var(--muted)", whiteSpace: "nowrap" }}>
                  {h}
                </th>
              ))}
            </tr>
          </thead>
          <tbody>
            {displayData.map((row, i) => (
              <tr key={i}
                style={{ borderBottom: "1px solid var(--card-border)", transition: "background 0.15s" }}
                onMouseEnter={e => (e.currentTarget.style.background = "rgba(0,0,0,0.02)")}
                onMouseLeave={e => (e.currentTarget.style.background = "none")}
              >
                {headers.map((h, j) => {
                  const v = row[h];
                  const d = typeof v === "object" ? JSON.stringify(v) : String(v ?? "");
                  return <td key={j} style={{ padding: "10px 14px", whiteSpace: "nowrap" }}>{d}</td>;
                })}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </div>
  );
}

export function ReasoningDropdown({
  steps = [],
  duration,
  active = false,
}: {
  steps?: any[];
  duration?: number;
  active?: boolean;
}) {
  const [isOpen, setIsOpen] = useState(false);
  const [expandedSteps, setExpandedSteps] = useState<Record<number, boolean>>({});

  if (!active && (!steps || steps.length === 0)) return null;

  // Filter steps to show only the latest status for each unique step
  const stepMap = new Map<string, any>();
  steps.forEach(s => {
    if (s && s.step) {
      stepMap.set(s.step, s);
    }
  });
  const filteredSteps = Array.from(stepMap.values());

  // Add virtual "Done" step if completed successfully and no errors
  const isCompleted = !active && filteredSteps.length > 0 && !filteredSteps.some(s => s.error || s.status === "retry");
  if (isCompleted) {
    filteredSteps.push({
      step: "done",
      label: "Done",
      status: "done",
    });
  }

  // Count commands and files
  let sqlCount = 0;
  let pythonCount = 0;
  let fileCount = 0;

  filteredSteps.forEach(s => {
    if (s.step === "sql" || s.step === "execute") sqlCount++;
    if (s.step === "analyze") pythonCount++;
    if (s.step === "retrieve") fileCount++;
  });

  const summaryParts = [];
  if (sqlCount > 0) summaryParts.push(`Ran ${sqlCount} SQL query${sqlCount > 1 ? "ies" : ""}`);
  if (pythonCount > 0) summaryParts.push(`executed ${pythonCount} analysis script${pythonCount > 1 ? "s" : ""}`);
  if (fileCount > 0) summaryParts.push(`viewed ${fileCount} schema${fileCount > 1 ? "s" : ""}`);

  const summaryText = summaryParts.length > 0 
    ? summaryParts.join(", ") 
    : "Processed query pipeline";

  const toggleStepExpand = (idx: number) => {
    setExpandedSteps(prev => ({
      ...prev,
      [idx]: !prev[idx]
    }));
  };

  return (
    <div style={{
      width: "100%",
      maxWidth: 680,
      marginBottom: 10,
      overflow: "hidden",
      transition: "all 0.2s ease",
    }}>
      {/* Collapsed Header */}
      <div
        onClick={() => setIsOpen(v => !v)}
        style={{
          display: "inline-flex",
          alignItems: "center",
          gap: 6,
          cursor: "pointer",
          userSelect: "none",
          padding: "4px 0",
        }}
      >
        <span style={{ display: "flex", alignItems: "center", color: "var(--muted, #6b7280)", transition: "color 0.15s" }}>
          <Brain size={13} />
        </span>
        <span style={{
          fontWeight: 400,
          fontSize: "0.78rem",
          color: "var(--muted, #6b7280)",
          transition: "color 0.15s",
        }}
        onMouseEnter={e => {
          e.currentTarget.style.color = "var(--foreground, #1f2937)";
        }}
        onMouseLeave={e => {
          e.currentTarget.style.color = "var(--muted, #6b7280)";
        }}
        >
          {active ? "Thinking..." : `Thought for ${duration ? Number(duration).toFixed(1) : "0.0"}s`}
        </span>
        {active && (
          <Loader2 size={11} className="spin" style={{ color: "var(--primary)" }} />
        )}
      </div>

      <AnimatePresence>
        {isOpen && (
          <motion.div
            initial={{ height: 0, opacity: 0 }}
            animate={{ height: "auto", opacity: 1 }}
            exit={{ height: 0, opacity: 0 }}
            transition={{ duration: 0.2, ease: "easeInOut" }}
            style={{ overflow: "hidden" }}
          >
            <div style={{
              padding: "8px 0 0",
              background: "transparent",
            }}>
              {/* Summary text like Claude Code */}
              <div style={{
                fontSize: "0.78rem",
                color: "var(--muted, #6b7280)",
                fontWeight: 400,
                marginBottom: 8,
              }}>
                {summaryText}
              </div>

              {/* Timeline list */}
              <div style={{ position: "relative", display: "flex", flexDirection: "column" }}>
                {/* Vertical line connecting steps */}
                {filteredSteps.length > 1 && (
                  <div style={{
                    position: "absolute",
                    left: 9,
                    top: 10,
                    bottom: 10,
                    width: 2,
                    background: "var(--card-border, #e5e7eb)",
                    zIndex: 1,
                  }} />
                )}

                {filteredSteps.map((s, idx) => {
                  const isStart = s.status === "start";
                  const isRetry = s.status === "retry";
                  const isDone = s.status === "done";

                  // Check if step is expandable (has SQL or Python code)
                  const hasSql = (s.step === "sql" || s.step === "execute") && s.sql;
                  const hasCode = s.step === "analyze" && s.code;
                  const isExpandable = hasSql || hasCode;
                  const isStepExpanded = !!expandedSteps[idx];

                  // Determine Icon
                  let StepIcon = FileText;
                  let iconColor = "var(--muted, #6b7280)";
                  let isSuccessIcon = false;

                  if (s.step === "classify" || s.step === "understand") {
                    StepIcon = Brain;
                  } else if (s.step === "retrieve") {
                    StepIcon = Database;
                  } else if (s.step === "sql" || s.step === "execute" || s.step === "analyze") {
                    StepIcon = Terminal;
                  } else if (s.step === "done") {
                    StepIcon = Check;
                    iconColor = "var(--success, #10b981)";
                    isSuccessIcon = true;
                  }

                  let extraText = "";
                  if (s.intent) extraText = `Intent: ${s.intent}`;
                  else if (s.count !== undefined) extraText = `Split into ${s.count} sub-question${s.count !== 1 ? "s" : ""}`;
                  else if (s.tables !== undefined) extraText = `Identified ${s.tables} relevant table${s.tables !== 1 ? "s" : ""}`;
                  else if (s.category) extraText = `Category: ${s.category}`;
                  else if (s.rows !== undefined) extraText = `Returned ${s.rows} row${s.rows !== 1 ? "s" : ""}`;
                  else if (s.approved !== undefined) extraText = s.approved ? "Approved by SQL critic" : "Rejected by SQL critic";
                  else if (s.error) extraText = `Error: ${s.error}`;

                  return (
                    <div
                      key={idx}
                      style={{
                        position: "relative",
                        display: "flex",
                        flexDirection: "column",
                        zIndex: 2,
                      }}
                    >
                      {/* Timeline Row */}
                      <div
                        onClick={() => isExpandable && toggleStepExpand(idx)}
                        style={{
                          display: "flex",
                          alignItems: "flex-start",
                          gap: 10,
                          padding: "4px 0",
                          cursor: isExpandable ? "pointer" : "default",
                          borderRadius: 6,
                          transition: "background-color 0.15s ease",
                        }}
                      >
                        {/* Icon Wrapper */}
                        <div style={{
                          width: 20,
                          height: 20,
                          borderRadius: "50%",
                          background: isSuccessIcon ? "var(--success-bg, #ecfdf5)" : "var(--bg-active, #fafafa)",
                          border: `1px solid ${isSuccessIcon ? "var(--success, #10b981)" : "var(--card-border, #e5e7eb)"}`,
                          display: "flex",
                          alignItems: "center",
                          justifyContent: "center",
                          flexShrink: 0,
                          zIndex: 3,
                          color: iconColor,
                        }}>
                          {isStart && !isSuccessIcon ? (
                            <Loader2 size={10} className="spin" style={{ color: "var(--primary)" }} />
                          ) : (
                            <StepIcon size={10} />
                          )}
                        </div>

                        {/* Details */}
                        <div style={{
                          flex: 1,
                          display: "flex",
                          alignItems: "center",
                          justifyContent: "space-between",
                          paddingTop: 2,
                          gap: 10,
                        }}>
                          <div style={{ display: "flex", alignItems: "center", gap: 6 }}>
                            <span style={{
                              fontSize: "0.8rem",
                              color: isSuccessIcon ? "var(--foreground, #1f2937)" : "var(--foreground, #374151)",
                              fontWeight: isSuccessIcon ? 500 : 400,
                            }}>
                              {s.label}
                            </span>
                            {hasSql && (
                              <span style={{
                                fontSize: "0.62rem",
                                fontWeight: 500,
                                background: "var(--bg-active, #f3f4f6)",
                                color: "var(--muted, #4b5563)",
                                padding: "1px 4px",
                                borderRadius: 4,
                                border: "1px solid rgba(0,0,0,0.05)",
                              }}>
                                SQL
                              </span>
                            )}
                            {hasCode && (
                              <span style={{
                                fontSize: "0.62rem",
                                fontWeight: 500,
                                background: "var(--bg-active, #f3f4f6)",
                                color: "var(--muted, #4b5563)",
                                padding: "1px 4px",
                                borderRadius: 4,
                                border: "1px solid rgba(0,0,0,0.05)",
                              }}>
                                Script
                              </span>
                            )}
                          </div>
                        </div>
                      </div>

                      {/* Expandable Code block */}
                      {isExpandable && isStepExpanded && (
                        <div style={{
                          paddingLeft: 30,
                          marginBottom: 6,
                        }}>
                          <div style={{
                            position: "relative",
                            background: "var(--code-bg, #f8fafc)",
                            border: "1px solid var(--card-border, rgba(0,0,0,0.08))",
                            borderRadius: 8,
                            marginTop: 4,
                            fontFamily: "var(--font-mono, monospace)",
                            fontSize: "0.78rem",
                            overflow: "hidden",
                          }}>
                            <div style={{
                              display: "flex",
                              justifyContent: "space-between",
                              alignItems: "center",
                              padding: "4px 12px",
                              background: "rgba(0,0,0,0.03)",
                              borderBottom: "1px solid var(--card-border, rgba(0,0,0,0.08))",
                              fontSize: "0.7rem",
                              color: "var(--muted, #6b7280)",
                              fontWeight: 600,
                            }}>
                              <span>{hasSql ? "SQL Query" : "Python Script"}</span>
                              <button
                                onClick={(e) => {
                                  e.stopPropagation();
                                  navigator.clipboard.writeText(hasSql ? s.sql : s.code);
                                }}
                                style={{
                                  background: "none",
                                  border: "none",
                                  color: "var(--primary)",
                                  cursor: "pointer",
                                  fontSize: "0.7rem",
                                  fontWeight: 600,
                                }}
                              >
                                Copy
                              </button>
                            </div>
                            <pre style={{
                              padding: 12,
                              margin: 0,
                              overflowX: "auto",
                              whiteSpace: "pre-wrap",
                              wordBreak: "break-all",
                              color: "var(--foreground, #334155)",
                              lineHeight: 1.5,
                            }}>
                              {hasSql ? s.sql : s.code}
                            </pre>
                          </div>
                        </div>
                      )}
                    </div>
                  );
                })}
              </div>
            </div>
          </motion.div>
        )}
      </AnimatePresence>
    </div>
  );
}

// ── MessageActions ────────────────────────────────────────────────────────────

export function MessageActions({
  content,
  onRegenerate,
  onExpand,
  hasCharts,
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
      <button
        className={`msg-action-btn${liked === "up" ? " active" : ""}`}
        onClick={() => setLiked(v => (v === "up" ? null : "up"))}
        title="Good response"
      >
        <ThumbsUp size={14} />
      </button>
      <button
        className={`msg-action-btn${liked === "down" ? " active" : ""}`}
        onClick={() => setLiked(v => (v === "down" ? null : "down"))}
        title="Bad response"
      >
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
        <button
          className="msg-action-btn"
          onClick={onExpand}
          title="Expand Chart View"
          style={{ color: "var(--primary)" }}
        >
          <Maximize2 size={14} />
          <span style={{ marginLeft: 4, fontSize: "0.7rem", fontWeight: 600 }}>Expand</span>
        </button>
      )}
    </div>
  );
}

// ── MessageBubble ─────────────────────────────────────────────────────────────

const MODULE_LOAD_TIME = Date.now();

export default function MessageBubble({
  m,
  isLast,
  onRegenerate,
  onExpandChart,
  onFollowUpSelect,
  onEditSubmit,
}: {
  m: Message;
  isLast?: boolean;
  onRegenerate?: () => void;
  onExpandChart?: (html: string, title: string) => void;
  onFollowUpSelect?: (question: string) => void;
  onEditSubmit?: (messageId: string, content: string) => void;
}) {
  const [showSql, setShowSql] = useState(false);
  const [showRaw, setShowRaw] = useState(false);
  const [displayedContent, setDisplayedContent] = useState(m.content);
  const [isAnimating, setIsAnimating] = useState(false);
  const timerRef = useRef<ReturnType<typeof setInterval> | null>(null);

  const [isEditing, setIsEditing] = useState(false);
  const [editValue, setEditValue] = useState(m.content);
  const [isHovered, setIsHovered] = useState(false);
  const [copied, setCopied] = useState(false);

  const handleCopy = async () => {
    await navigator.clipboard.writeText(m.content);
    setCopied(true);
    setTimeout(() => setCopied(false), 2000);
  };

  const isUser = m.role === "user";

  useEffect(() => {
    // Only animate if this is an assistant message, it's the last message,
    // and the message is explicitly flagged for animation.
    if (m.role === "assistant" && isLast && m.animate && m.content) {
      setIsAnimating(true);

      const fullText = m.content;
      // Split by spaces and newlines, capturing them so we can preserve formatting
      const tokens = fullText.split(/(\s+)/);
      setDisplayedContent("");

      let currentTokenIdx = 0;
      
      if (timerRef.current) {
        clearInterval(timerRef.current);
      }

      timerRef.current = setInterval(() => {
        // Increment by 2 to reveal a word and its trailing space in one step
        currentTokenIdx += 2;
        if (currentTokenIdx >= tokens.length) {
          if (timerRef.current) {
            clearInterval(timerRef.current);
            timerRef.current = null;
          }
          setDisplayedContent(fullText);
          setIsAnimating(false);
          return;
        }
        setDisplayedContent(tokens.slice(0, currentTokenIdx).join(""));
      }, 25); // 25ms per word/token step for a natural, smooth speed

      return () => {
        if (timerRef.current) {
          clearInterval(timerRef.current);
          timerRef.current = null;
        }
      };
    } else {
      setDisplayedContent(m.content);
      setIsAnimating(false);
    }
  }, [m.id, isLast, m.role, m.animate]);

  const handleSkipAnimation = () => {
    if (timerRef.current) {
      clearInterval(timerRef.current);
      timerRef.current = null;
    }
    if (isAnimating) {
      setIsAnimating(false);
      setDisplayedContent(m.content);
    }
  };

  return (
    <motion.div
      initial={{ opacity: 0, y: 8 }}
      animate={{ opacity: 1, y: 0 }}
      transition={{ duration: 0.2 }}
      className={isUser ? undefined : "msg-actions-wrap"}
      onClick={handleSkipAnimation}
      onMouseEnter={() => setIsHovered(true)}
      onMouseLeave={() => setIsHovered(false)}
      style={{
        display: "flex",
        flexDirection: "column",
        alignItems: isUser ? "flex-end" : "flex-start",
        width: "100%",
        padding: "0",
      }}
    >
      {isUser ? (
        isEditing ? (
          <div style={{ display: "flex", flexDirection: "column", alignItems: "flex-end", gap: 8, width: "100%", maxWidth: "85%" }}>
            <textarea
              value={editValue}
              onChange={(e) => setEditValue(e.target.value)}
              style={{
                width: "100%",
                minHeight: "80px",
                padding: "10px 12px",
                borderRadius: 12,
                border: "1px solid var(--primary)",
                outline: "none",
                resize: "vertical",
                fontSize: "0.92rem",
                lineHeight: 1.5,
                background: "#fff",
                color: "var(--foreground)",
                fontFamily: "inherit",
              }}
            />
            <div style={{ display: "flex", gap: 8 }}>
              <button
                onClick={() => setIsEditing(false)}
                style={{
                  padding: "6px 12px",
                  borderRadius: 8,
                  border: "1px solid var(--card-border)",
                  background: "#fff",
                  color: "var(--muted)",
                  fontSize: "0.8rem",
                  fontWeight: 600,
                  cursor: "pointer",
                }}
              >
                Cancel
              </button>
              <button
                onClick={() => {
                  if (editValue.trim() && onEditSubmit) {
                    onEditSubmit(m.id, editValue.trim());
                    setIsEditing(false);
                  }
                }}
                disabled={!editValue.trim()}
                style={{
                  padding: "6px 12px",
                  borderRadius: 8,
                  border: "none",
                  background: "var(--primary)",
                  color: "#fff",
                  fontSize: "0.8rem",
                  fontWeight: 600,
                  cursor: editValue.trim() ? "pointer" : "not-allowed",
                  opacity: editValue.trim() ? 1 : 0.6,
                }}
              >
                Save & Submit
              </button>
            </div>
          </div>
        ) : (
          <div style={{ display: "flex", flexDirection: "column", alignItems: "flex-end", gap: 4, maxWidth: "85%" }}>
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
            {isHovered && (
              <div style={{ display: "flex", gap: 6, marginTop: 2, alignItems: "center" }}>
                <button
                  onClick={handleCopy}
                  title={copied ? "Copied!" : "Copy message"}
                  style={{
                    width: 26,
                    height: 26,
                    borderRadius: 6,
                    border: "none",
                    background: "transparent",
                    color: "var(--muted)",
                    display: "flex",
                    alignItems: "center",
                    justifyContent: "center",
                    cursor: "pointer",
                    transition: "all 0.15s",
                  }}
                  onMouseEnter={(e) => {
                    e.currentTarget.style.color = "var(--foreground)";
                    e.currentTarget.style.background = "rgba(0,0,0,0.04)";
                  }}
                  onMouseLeave={(e) => {
                    e.currentTarget.style.color = "var(--muted)";
                    e.currentTarget.style.background = "transparent";
                  }}
                >
                  {copied ? <Check size={11} /> : <Copy size={11} />}
                </button>
                {onEditSubmit && (
                  <button
                    onClick={() => {
                      setEditValue(m.content);
                      setIsEditing(true);
                    }}
                    title="Edit message"
                    style={{
                      width: 26,
                      height: 26,
                      borderRadius: 6,
                      border: "none",
                      background: "transparent",
                      color: "var(--muted)",
                      display: "flex",
                      alignItems: "center",
                      justifyContent: "center",
                      cursor: "pointer",
                      transition: "all 0.15s",
                    }}
                    onMouseEnter={(e) => {
                      e.currentTarget.style.color = "var(--foreground)";
                      e.currentTarget.style.background = "rgba(0,0,0,0.04)";
                    }}
                    onMouseLeave={(e) => {
                      e.currentTarget.style.color = "var(--muted)";
                      e.currentTarget.style.background = "transparent";
                    }}
                  >
                    <Pencil size={11} />
                  </button>
                )}
              </div>
            )}
          </div>
        )
      ) : (
        <div style={{ width: "100%" }}>
          {/* Reasoning / Thinking steps dropdown */}
          {m.steps && m.steps.length > 0 && (
            <ReasoningDropdown steps={m.steps} duration={m.duration} />
          )}

          {/* AI text — always rendered above charts and tables */}
          <MarkdownRenderer
            content={displayedContent + (isAnimating ? " ▍" : "")}
            markdownType={m.markdown_type}
            isError={m.isError}
            hasData={!!m.data && m.data.length > 0}
          />

          {/* Raw LLM output debug panel */}
          {!isAnimating && !m.streaming && (
            <div style={{ marginTop: 8 }}>
              <button
                onClick={() => setShowRaw(v => !v)}
                style={{
                  padding: "3px 8px", fontSize: "0.7rem", gap: 4,
                  color: "var(--muted)", display: "inline-flex", alignItems: "center",
                  border: "1px dashed var(--card-border)", borderRadius: 5,
                  background: showRaw ? "rgba(0,0,0,0.04)" : "transparent",
                  cursor: "pointer", fontFamily: "monospace",
                }}
              >
                <FileText size={11} />
                {showRaw ? "hide raw" : "raw"}
                {m.markdown_type && (
                  <span style={{ marginLeft: 4, color: "var(--primary)", fontWeight: 600 }}>
                    [{m.markdown_type}]
                  </span>
                )}
              </button>
              {showRaw && (
                <pre style={{
                  marginTop: 6, padding: "10px 12px",
                  background: "#f8f8f8", border: "1px dashed var(--card-border)",
                  borderRadius: 7, fontSize: "0.78rem", fontFamily: "monospace",
                  whiteSpace: "pre-wrap", wordBreak: "break-word",
                  color: "#444", lineHeight: 1.55, maxHeight: 300, overflowY: "auto",
                }}>
                  {m.content}
                </pre>
              )}
            </div>
          )}

          {/* SQL toggle */}
          {!isAnimating && m.sql && (
            <div style={{ marginTop: 12 }}>
              <button
                onClick={() => setShowSql(v => !v)}
                className="btn btn-outline"
                style={{
                  padding: "4px 10px", fontSize: "0.75rem", gap: 5,
                  color: "var(--muted)", display: "inline-flex", alignItems: "center",
                  border: "1px solid var(--card-border)", borderRadius: 6,
                  background: showSql ? "rgba(0,0,0,0.04)" : "transparent", cursor: "pointer",
                }}
              >
                <Code size={12} />
                {showSql ? "Hide SQL" : "View SQL"}
              </button>
              {showSql && (
                <div style={{
                  marginTop: 8, padding: 12,
                  background: "rgba(0,0,0,0.03)", border: "1px solid var(--card-border)",
                  color: "var(--foreground)", borderRadius: 8,
                  fontSize: "0.85rem", fontFamily: "monospace",
                  whiteSpace: "pre-wrap", overflowX: "auto",
                }}>
                  {m.sql}
                </div>
              )}
            </div>
          )}

          {/* Data table */}
          {!isAnimating && m.data && m.data.length > 0 && (
            <DataTable data={m.data} title="Data Results" />
          )}

          {/* Charts */}
          {!isAnimating && m.charts && m.charts.length > 0 && (() => {
            const valid = m.charts.filter(isValidChartHtml);
            if (valid.length === 0) return null;
            return (
              <div style={{ marginTop: 12, display: "flex", flexDirection: "column", gap: 14 }}>
                {valid.map((html, idx) => {
                  // Prefer Plotly layout title over generic HTML <title> tag
                  const plotlyTitle =
                    html.match(/"title"\s*:\s*\{\s*"text"\s*:\s*"([^"]+)"/)  ||
                    html.match(/"title"\s*:\s*"([^"]+)"/)                     ||
                    html.match(/title:\s*\{\s*text:\s*['"]([^'"]+)['"]/);
                  const htmlTitle = html.match(/<title>(.*?)<\/title>/i);
                  // Discard generic HTML titles like "Chart 1", "Plotly", empty
                  const htmlTitleVal = htmlTitle?.[1];
                  const isGenericHtml = !htmlTitleVal || /^chart\s*\d*$/i.test(htmlTitleVal.trim()) || htmlTitleVal.trim().toLowerCase() === "plotly";
                  const chartTitle = plotlyTitle?.[1] || (!isGenericHtml ? htmlTitleVal! : `Chart ${idx + 1}`);

                  return (
                    <div key={idx} className="card" style={{ overflow: "hidden", background: "#fff", display: "flex", flexDirection: "column" }}>
                      {/* Card header */}
                      <div style={{
                        padding: "10px 16px", borderBottom: "1px solid var(--card-border)",
                        display: "flex", alignItems: "center", justifyContent: "space-between",
                        background: "rgba(0,0,0,0.02)",
                      }}>
                        <div style={{ display: "flex", alignItems: "center", gap: 10 }}>
                          <BarChart2 size={14} color="var(--primary)" />
                          <span style={{ fontSize: "0.8rem", fontWeight: 700, color: "var(--foreground)" }}>
                            {chartTitle}
                          </span>
                        </div>
                        <button
                          onClick={() => onExpandChart?.(html, chartTitle)}
                          className="btn btn-outline"
                          title="Analyze in Full View"
                          style={{ padding: "4px 10px", fontSize: "0.7rem", gap: 5 }}
                        >
                          <Maximize2 size={12} />Full View
                        </button>
                      </div>

                      {/* Chart iframe */}
                      <div style={{ padding: 12 }}>
                        <LazyIframe srcDoc={injectChartAnimation(html)} title={chartTitle} height={320} />
                      </div>
                    </div>
                  );
                })}
              </div>
            );
          })()}

          {/* Action bar — only after streaming completes */}
          {!isAnimating && !m.streaming && (() => {
            const valid = m.charts?.filter(isValidChartHtml) ?? [];
            return (
              <MessageActions
                content={m.content}
                onRegenerate={isLast ? onRegenerate : undefined}
                hasCharts={valid.length > 0}
                onExpand={() => valid[0] && onExpandChart?.(valid[0], "Chart Analysis")}
              />
            );
          })()}

          {/* Follow-up question chips — only on the latest response; old responses show action bar only */}
          {!isAnimating && !m.streaming && isLast && m.follow_up_questions && m.follow_up_questions.length > 0 && (
            <div style={{ marginTop: 14 }}>
              <div style={{
                display: "flex", alignItems: "center", gap: 6,
                marginBottom: 8,
              }}>
                <Lightbulb size={12} color="var(--muted)" />
                <span style={{ fontSize: "0.72rem", color: "var(--muted)", fontWeight: 600, letterSpacing: "0.03em" }}>
                  Try these questions
                </span>
              </div>
              <div style={{ display: "flex", flexDirection: "column", gap: 6 }}>
                {m.follow_up_questions.map((q, i) => (
                  <button
                    key={i}
                    onClick={() => onFollowUpSelect?.(q)}
                    style={{
                      display: "flex", alignItems: "center", justifyContent: "space-between",
                      gap: 10, width: "100%", textAlign: "left",
                      padding: "8px 12px", borderRadius: 10,
                      border: "1px solid var(--card-border)",
                      background: "#fafafa", cursor: "pointer",
                      fontSize: "0.82rem", color: "var(--foreground)",
                      lineHeight: 1.4, transition: "all 0.15s ease",
                    }}
                    onMouseEnter={e => {
                      e.currentTarget.style.borderColor = "var(--primary)";
                      e.currentTarget.style.background = "rgba(46,125,50,0.04)";
                      e.currentTarget.style.color = "var(--primary)";
                    }}
                    onMouseLeave={e => {
                      e.currentTarget.style.borderColor = "var(--card-border)";
                      e.currentTarget.style.background = "#fafafa";
                      e.currentTarget.style.color = "var(--foreground)";
                    }}
                  >
                    <span>{q}</span>
                    <ArrowRight size={13} style={{ flexShrink: 0, opacity: 0.5 }} />
                  </button>
                ))}
              </div>
            </div>
          )}
        </div>
      )}
    </motion.div>
  );
}
