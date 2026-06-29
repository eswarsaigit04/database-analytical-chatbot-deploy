"use client";
import React from "react";
import type { BuilderState } from "../useWidgetBuilder";
import { WIDGET_CONFIG } from "../widgetConfig";
import { XColDropdown } from "./XColDropdown";
import { ValColDropdown } from "./ValColDropdown";
import { YColDropdown } from "./YColDropdown";
import { AggFuncDropdown } from "./AggFuncDropdown";
import { IconPicker } from "./IconPicker";
import { BinSizeInput } from "./BinSizeInput";
import { DataTableConfig } from "./DataTableConfig";

type Props = Pick<BuilderState,
  | "widgetType" | "selectedTable" | "getColumnsForTable" | "getTableCols"
  | "getXCols" | "getXColWarnings" | "getYCols" | "getKpiValCols" | "getDonutMeasureCols"
  | "selectedXCol" | "setSelectedXCol"
  | "selectedYCol" | "setSelectedYCol"
  | "selectedValCol" | "setSelectedValCol"
  | "selectedAgg" | "setSelectedAgg"
  | "selectedIcon" | "setSelectedIcon"
  | "showIconPicker" | "setShowIconPicker"
  | "histogramInterval" | "setHistogramInterval" | "suggestedHistogramInterval"
  | "donutMeasureCol" | "setDonutMeasureCol"
  | "selectedCols" | "setSelectedCols"
  | "tableAggMode" | "setTableAggMode"
  | "tableAggCol" | "setTableAggCol"
  | "tableAggFunc" | "setTableAggFunc"
  | "condCol" | "setCondCol"
  | "condOp" | "setCondOp"
  | "condVal" | "setCondVal"
  | "condValMin" | "setCondValMin"
  | "condValMax" | "setCondValMax"
  | "isRange" | "setIsRange"
  | "appliedConditions" | "setAppliedConditions"
  | "handleApplyCondition"
>;

// L1 — "No eligible columns" message when the category dropdown would be empty
function NoColumnsMessage({ widgetType }: { widgetType: string }) {
  const hint = widgetType === "donut_chart"
    ? "Donut charts need categorical text / boolean columns with 2–20 unique values that are not IDs, audit fields, dates, or continuous decimals."
    : "No eligible columns found for this chart type in the selected table.";
  return (
    <div style={{
      padding: "10px 12px", borderRadius: 7,
      background: "rgba(245,158,11,0.07)", border: "1px solid rgba(245,158,11,0.25)",
      fontSize: "0.68rem", color: "#92400e", lineHeight: 1.5,
    }}>
      <strong>No eligible columns found.</strong>
      <br />{hint}
    </div>
  );
}

export function ConfigureColumns(s: Props) {
  const dropdowns = WIDGET_CONFIG[s.widgetType]?.dropdowns ?? [];
  const xCols = s.getXCols();
  const warnings = s.getXColWarnings();

  return (
    <div style={{ display: "flex", flexDirection: "column", gap: 10, background: "rgba(0,0,0,0.02)", padding: "10px", borderRadius: 8 }}>
      <span style={{ fontSize: "0.7rem", fontWeight: 700, color: "var(--primary)", textTransform: "uppercase" }}>Configure Columns</span>

      {/* KPI Card: agg_func → val_col → icon */}
      {dropdowns.includes("agg_func") && s.widgetType === "kpi_card" && (
        <AggFuncDropdown selectedAgg={s.selectedAgg} onChange={s.setSelectedAgg} />
      )}
      {dropdowns.includes("val_col") && (
        <ValColDropdown valCols={s.getKpiValCols()} selectedValCol={s.selectedValCol} onChange={s.setSelectedValCol} />
      )}
      {dropdowns.includes("icon") && (
        <IconPicker
          selectedIcon={s.selectedIcon}
          showPicker={s.showIconPicker}
          onToggle={() => s.setShowIconPicker(!s.showIconPicker)}
          onSelect={name => { s.setSelectedIcon(name); s.setShowIconPicker(false); }}
        />
      )}

      {/* X column — with L1 empty-state guard and soft-warn indicators */}
      {dropdowns.includes("x_col") && (
        xCols.length === 0
          ? <NoColumnsMessage widgetType={s.widgetType} />
          : <XColDropdown
              widgetType={s.widgetType}
              xCols={xCols}
              selectedXCol={s.selectedXCol}
              onChange={v => {
                s.setSelectedXCol(v);
                if (v && v === s.selectedYCol) s.setSelectedYCol("");
              }}
              warnings={warnings}
            />
      )}

      {/* Donut / Pie: optional value column — slices sized by SUM(col) if selected, COUNT(*) otherwise */}
      {(s.widgetType === "donut_chart" || s.widgetType === "pie_chart") && xCols.length > 0 && (
        <div style={{ display: "flex", flexDirection: "column", gap: 4 }}>
          <label style={{ fontSize: "0.7rem", fontWeight: 600, color: "var(--foreground)" }}>
            Value Column
            <span style={{ fontWeight: 400, color: "var(--muted)", marginLeft: 4 }}>(optional)</span>
          </label>
          <select
            value={s.donutMeasureCol}
            disabled={!s.selectedXCol}
            onChange={e => s.setDonutMeasureCol(e.target.value)}
            style={{
              width: "100%", padding: "7px 10px", borderRadius: 8,
              border: "1px solid var(--input-border, #cbd5e1)",
              background: "var(--input-bg, #ffffff)",
              fontSize: "0.75rem", outline: "none", fontFamily: "inherit",
              opacity: s.selectedXCol ? 1 : 0.5,
              cursor: s.selectedXCol ? "auto" : "not-allowed",
            }}
          >
            <option value="">None — use row count</option>
            {s.getDonutMeasureCols().map(c => (
              <option key={c.name} value={c.name}>{c.name} ({c.type || "numeric"})</option>
            ))}
          </select>
        </div>
      )}

      {/* Charts with Y axis */}
      {dropdowns.includes("y_col") && (
        <YColDropdown yCols={s.getYCols()} selectedYCol={s.selectedYCol} onChange={v => {
          s.setSelectedYCol(v);
          if (v && v === s.selectedXCol) s.setSelectedXCol("");
        }} />
      )}

      {/* Rule 14 — Flat Y: selected Y column has no variation (min === max) */}
      {dropdowns.includes("y_col") && s.selectedYCol && (() => {
        const yCol = s.getYCols().find(c => c.name === s.selectedYCol);
        if (!yCol || yCol.min_value === undefined || yCol.max_value === undefined) return null;
        if (String(yCol.min_value) !== String(yCol.max_value)) return null;
        return (
          <div style={{ padding: "7px 10px", borderRadius: 7, background: "rgba(239,68,68,0.07)", border: "1px solid rgba(239,68,68,0.2)", fontSize: "0.68rem", color: "#b91c1c", lineHeight: 1.45 }}>
            <strong>Flat line:</strong> <strong>{s.selectedYCol}</strong> has no variation (all values are <strong>{String(yCol.min_value)}</strong>). The chart will render as a flat horizontal line.
          </div>
        );
      })()}

      {/* Agg func for bar/line — only when Y is a real column */}
      {dropdowns.includes("agg_func") && s.widgetType !== "kpi_card" && s.selectedYCol && s.selectedYCol !== "*" && (
        <AggFuncDropdown selectedAgg={s.selectedAgg} onChange={s.setSelectedAgg} />
      )}

      {/* Histogram bin size */}
      {dropdowns.includes("bin_size") && (() => {
        const xCol = s.getXCols().find(c => c.name === s.selectedXCol);
        return (
          <BinSizeInput
            value={s.histogramInterval}
            onChange={s.setHistogramInterval}
            suggested={s.suggestedHistogramInterval}
            minValue={xCol?.min_value}
            maxValue={xCol?.max_value}
          />
        );
      })()}

      {/* Data table — full custom UI */}
      {s.widgetType === "data_table" && (
        <DataTableConfig
          allCols={s.getColumnsForTable(s.selectedTable)}
          tableCols={s.getTableCols()}
          selectedTable={s.selectedTable}
          selectedCols={s.selectedCols}
          setSelectedCols={s.setSelectedCols}
          tableAggMode={s.tableAggMode}
          setTableAggMode={s.setTableAggMode}
          tableAggCol={s.tableAggCol}
          setTableAggCol={s.setTableAggCol}
          tableAggFunc={s.tableAggFunc}
          setTableAggFunc={s.setTableAggFunc}
          condCol={s.condCol}
          setCondCol={s.setCondCol}
          condOp={s.condOp}
          setCondOp={s.setCondOp}
          condVal={s.condVal}
          setCondVal={s.setCondVal}
          condValMin={s.condValMin}
          setCondValMin={s.setCondValMin}
          condValMax={s.condValMax}
          setCondValMax={s.setCondValMax}
          isRange={s.isRange}
          setIsRange={s.setIsRange}
          appliedConditions={s.appliedConditions}
          setAppliedConditions={s.setAppliedConditions}
          handleApplyCondition={s.handleApplyCondition}
        />
      )}
    </div>
  );
}
