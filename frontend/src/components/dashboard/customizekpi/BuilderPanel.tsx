"use client";
import React, { useState, useRef, useEffect } from "react";
import {
  Database,
  Save,
  Loader2,
  Eye,
  Info,
  X,
  BarChart3,
  LineChart,
  PieChart,
  Table,
  Activity,
  TrendingUp
} from "lucide-react";
import type { DashboardComponentType, DashboardComponentSize } from "@/lib/types";
import type { BuilderState } from "./useWidgetBuilder";
import { ConfigureColumns } from "./configurecolumns";
import { KpiCard } from "../dynamic/KpiCard";
import { DynamicChart } from "../dynamic/DynamicChart";
import { DynamicDataTable } from "../dynamic/DynamicDataTable";

type Props = BuilderState;

const isChartType = (t: string) => t !== "kpi_card" && t !== "data_table";

const WIDGET_ICONS: Record<string, React.ComponentType<any>> = {
  kpi_card: Activity,
  bar_chart: BarChart3,
  pie_chart: PieChart,
  donut_chart: PieChart,
  line_chart: LineChart,
  multi_line_chart: LineChart,
  data_table: Table,
  histogram: BarChart3,
  scatter_chart: TrendingUp
};

interface SearchableSelectProps {
  options: { qualified: string; displayName?: string; type?: string }[];
  value: string;
  onChange: (val: string) => void;
  placeholder?: string;
}

export function SearchableSelect({ options, value, onChange, placeholder }: SearchableSelectProps) {
  const [isOpen, setIsOpen] = useState(false);
  const [search, setSearch] = useState("");
  const containerRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    if (!isOpen) {
      setSearch(options.find(o => o.qualified === value)?.displayName || value || "");
    }
  }, [value, isOpen, options]);

  useEffect(() => {
    const handleOutsideClick = (e: MouseEvent) => {
      if (containerRef.current && !containerRef.current.contains(e.target as Node)) {
        setIsOpen(false);
      }
    };
    document.addEventListener("mousedown", handleOutsideClick);
    return () => document.removeEventListener("mousedown", handleOutsideClick);
  }, []);

  const filtered = options.filter(opt =>
    (opt.displayName || opt.qualified).toLowerCase().includes(search.toLowerCase()) ||
    opt.qualified.toLowerCase().includes(search.toLowerCase())
  );

  return (
    <div ref={containerRef} style={{ position: "relative", width: "100%" }}>
      <input
        type="text"
        placeholder={placeholder || "Search & select column..."}
        value={isOpen ? search : (options.find(o => o.qualified === value)?.displayName || value || "")}
        onFocus={() => {
          setIsOpen(true);
          setSearch("");
        }}
        onChange={e => setSearch(e.target.value)}
        style={{
          width: "100%",
          padding: "8px 12px",
          borderRadius: 8,
          border: "1.5px solid var(--input-border, #cbd5e1)",
          fontSize: "0.72rem",
          outline: "none",
          background: "var(--input-bg, #ffffff)",
          fontFamily: "inherit",
          transition: "border-color 0.15s ease",
        }}
      />
      {isOpen && (
        <div style={{
          position: "absolute",
          top: "100%",
          left: 0,
          right: 0,
          zIndex: 1000,
          marginTop: 4,
          maxHeight: 200,
          overflowY: "auto",
          background: "#ffffff",
          border: "1px solid rgba(0,0,0,0.1)",
          borderRadius: 8,
          boxShadow: "0 4px 12px rgba(0,0,0,0.08)",
          padding: 4,
          display: "flex",
          flexDirection: "column",
          gap: 2,
        }}>
          {filtered.length === 0 ? (
            <div style={{ padding: "8px 12px", fontSize: "0.72rem", color: "var(--muted)", textAlign: "center" }}>
              No columns found
            </div>
          ) : (
            filtered.map(opt => (
              <div
                key={opt.qualified}
                onMouseDown={() => {
                  onChange(opt.qualified);
                  setIsOpen(false);
                }}
                style={{
                  padding: "8px 12px",
                  fontSize: "0.72rem",
                  borderRadius: 6,
                  cursor: "pointer",
                  background: value === opt.qualified ? "var(--primary-bg, rgba(99,102,241,0.06))" : "transparent",
                  color: value === opt.qualified ? "var(--primary)" : "var(--foreground)",
                  fontWeight: value === opt.qualified ? 600 : 500,
                  display: "flex",
                  justifyContent: "space-between",
                  alignItems: "center",
                  transition: "background 0.1s ease",
                }}
                onMouseEnter={e => {
                  if (value !== opt.qualified) e.currentTarget.style.background = "#f1f5f9";
                }}
                onMouseLeave={e => {
                  if (value !== opt.qualified) e.currentTarget.style.background = "transparent";
                }}
              >
                <span>{opt.displayName || opt.qualified}</span>
                {opt.type && <span style={{ fontSize: "0.6rem", color: "var(--muted)" }}>{opt.type}</span>}
              </div>
            ))
          )}
        </div>
      )}
    </div>
  );
}

function isColumnEligibleForCharts(col: any): boolean {
  if (col.is_identifier) {
    return col.is_categorical === true;
  }
  const colType = String(col.type || "").toLowerCase();
  
  const dateTypes = ["date", "time", "timestamp", "datetime", "timestamptz", "interval"];
  const numericTypes = ["int", "integer", "real", "double", "bigint", "smallint", "float", "decimal", "numeric", "double precision", "tinyint", "mediumint"];
  const stringTypes = ["character varying", "varchar", "text", "char", "varying", "nvarchar", "string"];

  const isNumeric = numericTypes.some(nt => colType.includes(nt));
  const isDate = dateTypes.some(dt => colType.includes(dt));
  const isString = stringTypes.some(st => colType.includes(st));

  if (col.is_categorical) return true;

  const kpiSemantics = [
    "number", "measure", "count", "quantity", "score", "percentage", "ratio",
    "currency", "price", "cost", "profit", "loss", "discount", "tax", "duration", "age"
  ];
  const scatterSemantics = [
    "number", "measure", "quantity", "score", "percentage", "ratio",
    "currency", "price", "cost", "profit", "loss", "discount", "tax", "age", "duration"
  ];
  const barSemantics = [
    "number", "measure", "count", "quantity", "score", "rank", "percentage", "ratio",
    "currency", "price", "cost", "profit", "loss", "discount", "tax", "duration", "age"
  ];

  if (isNumeric && (
    kpiSemantics.includes(col.semantic_type || "") ||
    scatterSemantics.includes(col.semantic_type || "") ||
    barSemantics.includes(col.semantic_type || "")
  )) {
    return true;
  }

  if (isDate) return true;

  if (isNumeric) {
    try {
      const minVal = parseInt(String(col.min_value ?? ""));
      const maxVal = parseInt(String(col.max_value ?? ""));
      if (!isNaN(minVal) && !isNaN(maxVal)) {
        if ((minVal === 1 && maxVal === 12) ||
            (minVal === 1 && maxVal === 4) ||
            (minVal === 1 && maxVal === 7) ||
            (minVal === 1 && (maxVal === 52 || maxVal === 53)) ||
            (1900 <= minVal && minVal <= 2100 && 1900 <= maxVal && maxVal <= 2100)) {
          return true;
        }
      }
    } catch {}
  }

  if (isString) {
    const colNameLower = col.column.toLowerCase();
    const timeKeywords = ["year", "month", "week", "day", "quarter", "date"];
    const hasKeyword = timeKeywords.some(kw => colNameLower.includes(kw));
    const dcVal = parseInt(String(col.distinct_count ?? ""));
    if (hasKeyword && !isNaN(dcVal) && [4, 7, 12, 52, 53].includes(dcVal)) {
      return true;
    }
  }

  return false;
}

export function BuilderPanel(s: Props) {
  // Extract all columns across all tables in the database (excluding identifiers)
  const rawDbColumns = s.schemaTables.flatMap(t => {
    const cols = s.getColumnsForTable(t.table_name);
    return cols
      .filter((c: any) => !c.is_identifier)
      .map((c: any) => ({
        table: t.table_name,
        column: c.name,
        qualified: `${t.table_name}.${c.name}`,
        type: c.type,
        is_identifier: c.is_identifier,
        is_categorical: c.is_categorical,
        semantic_type: c.semantic_type,
        distinct_count: c.distinct_count,
        min_value: c.min_value,
        max_value: c.max_value
      }));
  });

  const formatTitle = (name: string) => name.split('_').map(w => w.charAt(0).toUpperCase() + w.slice(1)).join(' ');

  const columnCounts = rawDbColumns.reduce((acc, curr) => {
    acc[curr.column] = (acc[curr.column] || 0) + 1;
    return acc;
  }, {} as Record<string, number>);

  const allDbColumns = rawDbColumns.map(col => {
    const title = formatTitle(col.column);
    const tableTitle = formatTitle(col.table);
    const displayName = columnCounts[col.column] > 1 ? `${title} (${tableTitle})` : title;
    return { ...col, displayName };
  });

  // L1 Rule 1: table must have at least 1 row
  const tableEmpty = s.selectedTable && s.totalRows === 0;
  // L2A Rule 1: charts need ≥ 2 rows
  const tooFewForChart = s.selectedTable && s.totalRows === 1 && isChartType(s.widgetType);

  const isDisabled =
    !s.selectedTable || s.saveGenerating ||
    Boolean(tableEmpty) ||
    Boolean(tooFewForChart) ||
    !s.selectedChartConfig ||
    (isChartType(s.widgetType) && !s.selectedXCol) ||
    (s.widgetType === "multi_line_chart" && s.yColsConfig.length < 2) ||
    (s.widgetType === "data_table" && s.tableAggMode && !s.tableAggCol);

  const isSaveDisabled = isDisabled || !s.previewWidget;

  return (
    <div style={{ background: "#ffffff", border: "1px solid rgba(0,0,0,0.06)", borderRadius: 14, padding: "16px", boxShadow: "var(--shadow-sm)", display: "flex", flexDirection: "column", gap: 12 }}>
      <div style={{ display: "flex", alignItems: "center", gap: 8, borderBottom: "1px solid rgba(0,0,0,0.05)", paddingBottom: 8 }}>
        <Database size={15} style={{ color: "var(--primary)" }} />
        <span style={{ fontSize: "0.85rem", fontWeight: 700, color: "var(--foreground)" }}>Manual Widget Builder</span>
      </div>

      {/* Database Columns Section */}
      <div style={{ display: "flex", flexDirection: "column", gap: 12 }}>
        <label style={{ fontSize: "0.75rem", fontWeight: 700, color: "var(--foreground)" }}>
          Database Columns
        </label>
        
        {s.schemaLoading ? (
          <div style={{ fontSize: "0.72rem", color: "var(--muted)", display: "flex", alignItems: "center", gap: 5, padding: 8 }}>
            <Loader2 size={12} className="spin" /> Loading database schema...
          </div>
        ) : (
          <div style={{ display: "flex", flexDirection: "column", gap: 10 }}>
            {s.selectedCols.map((colConfig, idx) => {
              const labelNum = idx + 1;
              const isCol2OrMore = idx >= 1;
              let options = isCol2OrMore ? allDbColumns.filter(isColumnEligibleForCharts) : allDbColumns;

              const selectedOtherColumns = s.selectedCols
                .filter((_, i) => i !== idx)
                .map(c => c.column)
                .filter(Boolean);
              
              options = options.filter(opt => !selectedOtherColumns.includes(opt.qualified));

              return (
                <div
                  key={idx}
                  style={{
                    display: "flex",
                    flexDirection: "column",
                    gap: 6,
                    padding: "10px 12px",
                    borderRadius: 10,
                    border: "1px solid rgba(0,0,0,0.06)",
                    background: "#fcfcfc",
                    position: "relative"
                  }}
                >
                  <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center" }}>
                    <span style={{ fontSize: "0.7rem", fontWeight: 700, color: "var(--primary)" }}>
                      Column {labelNum}
                    </span>
                    {idx >= 2 && (
                      <button
                        onClick={() => s.removeColumn(idx)}
                        style={{
                          border: "none",
                          background: "transparent",
                          cursor: "pointer",
                          color: "var(--muted)",
                          padding: 2,
                          display: "flex",
                          alignItems: "center"
                        }}
                        title="Remove column option"
                      >
                        <X size={14} />
                      </button>
                    )}
                  </div>

                  <SearchableSelect
                    options={options}
                    value={colConfig.column}
                    onChange={(val) => {
                      const updated = [...s.selectedCols];
                      updated[idx] = { column: val };
                      s.setSelectedCols(updated);
                    }}
                    placeholder={`Select column ${labelNum}...`}
                  />
                </div>
              );
            })}
          </div>
        )}

        {/* Add more column option button */}
        {!s.schemaLoading && (
          <button
            onClick={() => s.addColumn()}
            style={{
              display: "flex",
              alignItems: "center",
              justifyContent: "center",
              gap: 6,
              padding: "8px 12px",
              borderRadius: 8,
              border: "1.5px dashed rgba(99,102,241,0.4)",
              background: "rgba(99,102,241,0.02)",
              color: "var(--primary)",
              fontSize: "0.72rem",
              fontWeight: 700,
              cursor: "pointer",
              transition: "all 0.15s ease",
            }}
          >
            <span style={{ fontSize: "1.1rem", lineHeight: 1 }}>+</span>
            Add Column Option
          </button>
        )}
      </div>

      {/* Warning display */}
      {s.shortlistReason && (
        <div style={{ padding: "10px 14px", borderRadius: 8, background: "rgba(239,68,68,0.07)", border: "1px solid rgba(239,68,68,0.25)", fontSize: "0.72rem", color: "#b91c1c", display: "flex", flexDirection: "column", gap: 4 }}>
          <div style={{ fontWeight: 700 }}>Unable to show the charts.</div>
          <div>Reason: {s.shortlistReason}</div>
        </div>
      )}

      {/* L1 Rule 1 — table is empty */}
      {tableEmpty && (
        <div style={{ padding: "8px 12px", borderRadius: 7, background: "rgba(239,68,68,0.07)", border: "1px solid rgba(239,68,68,0.2)", fontSize: "0.68rem", color: "#b91c1c" }}>
          This table has 0 rows — no widgets can be built from an empty table.
        </div>
      )}

      {/* L2A Rule 1 — too few rows for a chart */}
      {tooFewForChart && (
        <div style={{ padding: "8px 12px", borderRadius: 7, background: "rgba(245,158,11,0.07)", border: "1px solid rgba(245,158,11,0.2)", fontSize: "0.68rem", color: "#92400e" }}>
          Charts need at least 2 rows. This table has 1 row — use a KPI Card or Data Table instead.
        </div>
      )}
      {/* Save Button */}
      {s.selectedTable && !tableEmpty && s.previewWidget && (
        <button
          onClick={s.handleSaveWidget}
          disabled={s.saveGenerating}
          style={{
            width: "100%",
            padding: "10px",
            borderRadius: 8,
            border: "none",
            background: "var(--primary, #6366f1)",
            color: "#ffffff",
            fontWeight: 700,
            fontSize: "0.75rem",
            cursor: "pointer",
            marginTop: "16px",
            display: "flex",
            alignItems: "center",
            justifyContent: "center",
            gap: 6,
            transition: "all 0.2s ease",
            boxShadow: "0 2px 4px rgba(99,102,241,0.15)"
          }}
        >
          {s.saveGenerating ? (
            <>
              <Loader2 size={12} className="spin" />
              <span>Saving...</span>
            </>
          ) : (
            <>
              <Save size={12} />
              <span>Save to Dashboard</span>
            </>
          )}
        </button>
      )}
    </div>
  );
}
