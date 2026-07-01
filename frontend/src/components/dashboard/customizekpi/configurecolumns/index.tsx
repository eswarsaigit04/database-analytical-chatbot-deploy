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
  | "yColsConfig" | "setYColsConfig"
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
  const [tempCol, setTempCol] = React.useState("");
  const [tempAgg, setTempAgg] = React.useState("COUNT");
  const dropdowns = WIDGET_CONFIG[s.widgetType]?.dropdowns ?? [];
  const xCols = s.getXCols();
  const warnings = s.getXColWarnings();

  const availableCols = React.useMemo(() => {
    if (!dropdowns.includes("y_cols_multi")) return [];
    return s.getYCols().filter(
      c => !s.yColsConfig.some(item => item.column === c.name)
    );
  }, [dropdowns, s.getYCols(), s.yColsConfig]);

  React.useEffect(() => {
    if (!dropdowns.includes("y_cols_multi")) return;
    if (availableCols.length > 0) {
      if (!tempCol || !availableCols.some(c => c.name === tempCol)) {
        setTempCol(availableCols[0].name);
      }
    } else {
      setTempCol("");
    }
  }, [availableCols, tempCol, dropdowns]);

  if (dropdowns.includes("x_col") && xCols.length === 0) {
    return (
      <div style={{ display: "flex", flexDirection: "column", gap: 10, background: "rgba(0,0,0,0.02)", padding: "10px", borderRadius: 8 }}>
        <span style={{ fontSize: "0.7rem", fontWeight: 700, color: "var(--primary)", textTransform: "uppercase" }}>Configure Columns</span>
        <NoColumnsMessage widgetType={s.widgetType} />
      </div>
    );
  }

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

      {/* Charts with Y axis */}
      {dropdowns.includes("y_col") && (
        <YColDropdown
          yCols={s.getYCols()}
          selectedYCol={s.selectedYCol}
          widgetType={s.widgetType}
          onChange={v => {
            s.setSelectedYCol(v);
            if (v && v === s.selectedXCol) s.setSelectedXCol("");
          }}
        />
      )}

      {/* Multi Line Y axis columns */}
      {dropdowns.includes("y_cols_multi") && (() => {
        const handleAdd = () => {
          if (!tempCol) return;
          s.setYColsConfig([...s.yColsConfig, { column: tempCol, agg: tempAgg }]);
          setTempAgg("COUNT");
        };

        const handleRemove = (index: number) => {
          s.setYColsConfig(s.yColsConfig.filter((_, i) => i !== index));
        };

        const selStyle: React.CSSProperties = {
          width: "100%", padding: "6px 8px", borderRadius: 6,
          border: "1px solid #cbd5e1", fontSize: "0.72rem", outline: "none",
          background: "#ffffff", height: "29px"
        };

        return (
          <div style={{ display: "flex", flexDirection: "column", gap: 10 }}>
            <label style={{ fontSize: "0.68rem", fontWeight: 600, color: "var(--muted)" }}>
              Configure Value Columns (Y-Axis / Metrics)
            </label>

            {/* Added columns list */}
            {s.yColsConfig.length > 0 && (
              <div style={{ display: "flex", flexDirection: "column", gap: 6, padding: "10px", background: "#ffffff", border: "1px solid #e2e8f0", borderRadius: 8 }}>
                {s.yColsConfig.map((item, idx) => (
                  <div key={idx} style={{
                    display: "flex", alignItems: "center", justifyContent: "space-between", fontSize: "0.72rem",
                    padding: "4px 8px", background: "rgba(0,0,0,0.02)", borderRadius: 6, border: "1px solid rgba(0,0,0,0.04)"
                  }}>
                    <span style={{ fontWeight: 600, color: "var(--foreground)" }}>
                      {item.agg}({item.column})
                    </span>
                    
                    <div style={{ display: "flex", alignItems: "center", gap: 10 }}>
                      <label style={{ display: "flex", alignItems: "center", gap: 4, fontSize: "0.65rem", color: "var(--muted)", cursor: "pointer", fontWeight: 500 }}>
                        <input
                          type="checkbox"
                          checked={!!item.secondary}
                          onChange={e => {
                            const next = [...s.yColsConfig];
                            next[idx] = { ...item, secondary: e.target.checked };
                            s.setYColsConfig(next);
                          }}
                        />
                        Right Y-Axis
                      </label>
                      <span
                        onClick={() => handleRemove(idx)}
                        style={{ cursor: "pointer", fontWeight: "bold", fontSize: "0.8rem", color: "#ef4444", padding: "0 2px" }}
                        title="Remove"
                      >
                        &times;
                      </span>
                    </div>
                  </div>
                ))}
              </div>
            )}

            {/* Add new column form */}
            {availableCols.length > 0 ? (
              <div style={{ display: "flex", gap: 6, alignItems: "flex-end" }}>
                <div style={{ flex: 1, display: "flex", flexDirection: "column", gap: 3 }}>
                  <span style={{ fontSize: "0.62rem", color: "var(--muted)", fontWeight: 500 }}>Column</span>
                  <select
                    value={tempCol}
                    onChange={e => setTempCol(e.target.value)}
                    style={selStyle}
                  >
                    {availableCols.map(c => (
                      <option key={c.name} value={c.name}>{c.name}</option>
                    ))}
                  </select>
                </div>

                <div style={{ width: "90px", display: "flex", flexDirection: "column", gap: 3 }}>
                  <span style={{ fontSize: "0.62rem", color: "var(--muted)", fontWeight: 500 }}>Aggregation</span>
                  <select
                    value={tempAgg}
                    onChange={e => setTempAgg(e.target.value)}
                    style={selStyle}
                  >
                    <option value="SUM">SUM</option>
                    <option value="AVG">AVG</option>
                    <option value="MIN">MIN</option>
                    <option value="MAX">MAX</option>
                    <option value="COUNT">COUNT</option>
                  </select>
                </div>

                <button
                  type="button"
                  onClick={handleAdd}
                  style={{
                    padding: "6px 12px", borderRadius: 6, border: "none",
                    background: "var(--primary)", color: "#ffffff", fontSize: "0.7rem",
                    fontWeight: 600, cursor: "pointer", height: "29px"
                  }}
                >
                  Add
                </button>
              </div>
            ) : (
              <span style={{ fontSize: "0.65rem", color: "var(--muted)", fontStyle: "italic" }}>
                All available numeric columns configured.
              </span>
            )}

            {s.yColsConfig.length < 2 && (
              <span style={{ fontSize: "0.62rem", color: "#e11d48", fontWeight: 500 }}>
                Please add at least 2 aggregated columns.
              </span>
            )}
          </div>
        );
      })()}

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
