"use client";
import React, { useState } from "react";
import { Table2, Search } from "lucide-react";

interface DynamicDataTableProps {
  title: string;
  rows?: Record<string, unknown>[];
  columns?: string[];
  error?: string | null;
}

function cellStr(v: unknown): string {
  if (v === null || v === undefined) return "—";
  if (typeof v === "object") return JSON.stringify(v);
  return String(v);
}

function isNumeric(v: unknown): boolean {
  return typeof v === "number" || (typeof v === "string" && !isNaN(parseFloat(v)) && v.trim() !== "");
}

/** Returns false for blank, purely-numeric, "*", or "INVALID VALUE" columns */
function isValidCol(name: string): boolean {
  if (!name || name.trim() === "" || name === "*") return false;
  if (/^\d+$/.test(name.trim())) return false;
  if (name.toLowerCase().includes("invalid value")) return false;
  return true;
}

const ROW_OPTIONS = [10, 20, 30, 40, 50, 100];

export function DynamicDataTable({ title, rows = [], columns = [], error }: DynamicDataTableProps) {
  const [search,   setSearch]   = useState("");
  const [pageSize, setPageSize] = useState(20);

  if (error || !rows.length) return null;
  const rawCols = columns.length ? columns : rows.length ? Object.keys(rows[0]) : [];
  const cols = rawCols.filter(isValidCol);

  // Determine per-column alignment by inspecting the first non-null value
  const colAlign: Record<string, "left" | "right"> = {};
  for (const col of cols) {
    const sample = rows.find(r => r[col] != null)?.[col];
    colAlign[col] = isNumeric(sample) ? "right" : "left";
  }

  const filtered = search.trim()
    ? rows.filter(row =>
        Object.values(row).some(v =>
          String(v ?? "").toLowerCase().includes(search.toLowerCase())
        )
      )
    : rows;

  const displayed = filtered.slice(0, pageSize);

  return (
    <div className="chart-card" style={{ overflow: "hidden", height: "100%", display: "flex", flexDirection: "column" }}>
      {/* Header */}
      <div className="chart-card-header" style={{ flexShrink: 0 }}>
        <div style={{ display: "flex", alignItems: "center", gap: 8, flex: 1, minWidth: 0 }}>
          <Table2 size={14} color="var(--primary)" style={{ flexShrink: 0 }} />
          <span className="chart-title" style={{ overflow: "hidden", textOverflow: "ellipsis", whiteSpace: "nowrap" }}>
            {title}
          </span>
        </div>
        {!error && rows.length > 0 && (
          <div style={{ display: "flex", alignItems: "center", gap: 6, flexShrink: 0 }}>
            {/* Row-count dropdown */}
            <select
              value={pageSize}
              onChange={e => setPageSize(Number(e.target.value))}
              style={{
                fontSize: "0.68rem", fontWeight: 600, color: "var(--primary)",
                background: "var(--primary-bg)", padding: "2px 6px",
                borderRadius: 6, border: "1px solid rgba(22,151,160,0.2)",
                cursor: "pointer", outline: "none",
              }}
            >
              {ROW_OPTIONS.map(n => (
                <option key={n} value={n}>{n} rows</option>
              ))}
            </select>
            <span style={{ fontSize: "0.68rem", color: "var(--muted)" }}>
              {search.trim() ? `${filtered.length} / ${rows.length} total` : `${rows.length} total`}
            </span>
          </div>
        )}
      </div>

      {/* Search bar */}
      {!error && rows.length > 0 && (
        <div style={{ padding: "8px 14px 6px", borderBottom: "1px solid var(--card-border)", flexShrink: 0 }}>
          <div style={{
            display: "flex", alignItems: "center", gap: 7,
            background: "rgba(0,0,0,0.03)", borderRadius: 6,
            border: "1px solid rgba(0,0,0,0.07)",
            padding: "5px 10px",
          }}>
            <Search size={11} color="var(--muted)" style={{ flexShrink: 0 }} />
            <input
              type="text"
              placeholder="Search…"
              value={search}
              onChange={e => setSearch(e.target.value)}
              style={{
                border: "none", outline: "none", background: "transparent",
                fontSize: "0.72rem", color: "var(--foreground)",
                width: "100%", minWidth: 0,
              }}
            />
            {search && (
              <button
                onClick={() => setSearch("")}
                style={{ border: "none", background: "none", cursor: "pointer", color: "var(--muted)", padding: 0, fontSize: "0.72rem", lineHeight: 1 }}
              >
                ✕
              </button>
            )}
          </div>
        </div>
      )}

      {/* Body */}
      {!displayed.length ? (
        <div style={{
          flex: 1, display: "flex", alignItems: "center", justifyContent: "center",
          color: "var(--muted)", fontSize: "0.78rem", padding: "28px 18px",
        }}>
          No rows match the search
        </div>
      ) : (
        <div style={{ overflowX: "auto", overflowY: "auto", flex: 1 }}>
          <table style={{ width: "100%", borderCollapse: "collapse", fontSize: "0.76rem" }}>
            <thead>
              <tr style={{ background: "var(--bg)", borderBottom: "1px solid var(--card-border)", position: "sticky", top: 0, zIndex: 1 }}>
                {cols.map(col => (
                  <th key={col} style={{
                    padding: "8px 16px", textAlign: colAlign[col] ?? "left",
                    fontWeight: 600, color: "var(--muted)",
                    whiteSpace: "nowrap",
                    fontSize: "0.67rem", textTransform: "uppercase", letterSpacing: "0.05em",
                    background: "var(--bg)",
                  }}>
                    {col.replace(/_/g, " ")}
                  </th>
                ))}
              </tr>
            </thead>
            <tbody>
              {displayed.map((row, i) => (
                <tr
                  key={i}
                  style={{ borderBottom: "1px solid var(--card-border)", transition: "background 0.12s" }}
                  onMouseEnter={e => (e.currentTarget.style.background = "var(--bg)")}
                  onMouseLeave={e => (e.currentTarget.style.background = "transparent")}
                >
                  {cols.map(col => {
                    const v = row[col];
                    const align = colAlign[col] ?? "left";
                    const numeric = align === "right";
                    return (
                      <td key={col} style={{
                        padding: "9px 16px",
                        color: "var(--foreground)",
                        textAlign: align,
                        whiteSpace: "nowrap",
                        maxWidth: 200, overflow: "hidden", textOverflow: "ellipsis",
                        fontVariantNumeric: numeric ? "tabular-nums" : undefined,
                        fontWeight: numeric ? 500 : 400,
                      }}>
                        {cellStr(v)}
                      </td>
                    );
                  })}
                </tr>
              ))}
            </tbody>
          </table>
          {filtered.length > pageSize && (
            <div style={{ padding: "8px 16px", fontSize: "0.68rem", color: "var(--muted)", borderTop: "1px solid var(--card-border)" }}>
              Showing first {pageSize} of {filtered.length} rows — increase rows above to see more
            </div>
          )}
        </div>
      )}
    </div>
  );
}
