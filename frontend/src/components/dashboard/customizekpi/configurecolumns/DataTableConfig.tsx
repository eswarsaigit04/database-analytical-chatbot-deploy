"use client";
import React, { Dispatch, SetStateAction } from "react";
import { X } from "lucide-react";
import type { ColMeta } from "../colHelpers";
import type { SelectedColConfig } from "../useWidgetBuilder";
import type { TableCondition } from "@/lib/api/dashboard";
import { isNumericCol, isValidColumnName } from "../colHelpers";

interface Props {
  allCols: ColMeta[];
  tableCols: ColMeta[];
  selectedTable: string;

  selectedCols: SelectedColConfig[];
  setSelectedCols: Dispatch<SetStateAction<SelectedColConfig[]>>;

  tableAggMode: boolean;
  setTableAggMode: Dispatch<SetStateAction<boolean>>;
  tableAggCol: string;
  setTableAggCol: (v: string) => void;
  tableAggFunc: string;
  setTableAggFunc: (v: string) => void;

  condCol: string;
  setCondCol: (v: string) => void;
  condOp: string;
  setCondOp: (v: string) => void;
  condVal: string;
  setCondVal: (v: string) => void;
  condValMin: string;
  setCondValMin: (v: string) => void;
  condValMax: string;
  setCondValMax: (v: string) => void;
  isRange: boolean;
  setIsRange: (v: boolean) => void;
  appliedConditions: TableCondition[];
  setAppliedConditions: Dispatch<SetStateAction<TableCondition[]>>;
  handleApplyCondition: () => void;
}

const SEL: React.CSSProperties = {
  width: "100%", padding: "6px 8px", borderRadius: 6,
  border: "1px solid #cbd5e1", fontSize: "0.72rem", outline: "none",
};
const INP: React.CSSProperties = { ...SEL };

export function DataTableConfig({
  allCols, tableCols,
  selectedCols, setSelectedCols,
  tableAggMode, setTableAggMode, tableAggCol, setTableAggCol, tableAggFunc, setTableAggFunc,
  condCol, setCondCol, condOp, setCondOp,
  condVal, setCondVal, condValMin, setCondValMin, condValMax, setCondValMax,
  isRange, setIsRange, appliedConditions, setAppliedConditions, handleApplyCondition,
}: Props) {
  const numericCols = allCols.filter(isNumericCol).map(c => c.name);
  const categoricalCols = allCols.filter(c => c.is_categorical === true).map(c => c.name);
  const CATEGORICAL_FUNCS = ["COUNT", "COUNT DISTINCT", "MODE"];

  const isCategoricalCol = tableAggCol
    ? categoricalCols.includes(tableAggCol) && !numericCols.includes(tableAggCol)
    : false;

  return (
    <div style={{ display: "flex", flexDirection: "column", gap: 6 }}>

      {/* Aggregation Toggle */}
      <div
        onClick={() => {
          setTableAggMode(prev => !prev);
          setTableAggCol("");
          setTableAggFunc("COUNT");
          setSelectedCols([
            { column: "" },
            { column: "" }
          ]);
          setAppliedConditions([]);
        }}
        style={{
          display: "flex", alignItems: "center", justifyContent: "space-between",
          padding: "8px 12px", borderRadius: 8, cursor: "pointer", transition: "all 0.2s",
          background: tableAggMode ? "rgba(99,102,241,0.08)" : "rgba(0,0,0,0.03)",
          border: `1px solid ${tableAggMode ? "rgba(99,102,241,0.25)" : "rgba(0,0,0,0.07)"}`,
        }}
      >
        <span style={{ fontSize: "0.72rem", fontWeight: 700, letterSpacing: "0.03em", color: tableAggMode ? "var(--primary, #6366f1)" : "var(--muted)" }}>
          Σ Aggregation Mode
        </span>
        <div style={{ width: 34, height: 18, borderRadius: 9, position: "relative", flexShrink: 0, transition: "background 0.2s", background: tableAggMode ? "var(--primary, #6366f1)" : "#cbd5e1" }}>
          <div style={{ position: "absolute", top: 2, left: tableAggMode ? 16 : 2, width: 14, height: 14, borderRadius: "50%", background: "#fff", boxShadow: "0 1px 3px rgba(0,0,0,0.25)", transition: "left 0.2s" }} />
        </div>
      </div>

      {tableAggMode ? (
        <div style={{ display: "flex", flexDirection: "column", gap: 8, padding: "6px 0" }}>
          {/* Agg Function */}
          <div style={{ display: "flex", flexDirection: "column", gap: 4 }}>
            <label style={{ fontSize: "0.68rem", fontWeight: 600, color: "var(--muted)" }}>Aggregation Function</label>
            <select
              value={tableAggFunc}
              onChange={e => {
                const nf = e.target.value;
                setTableAggFunc(nf);
                if (isCategoricalCol && !CATEGORICAL_FUNCS.includes(nf)) setTableAggCol("");
              }}
              style={SEL}
            >
              {isCategoricalCol ? (
                <>
                  <option value="COUNT">COUNT — frequency per category</option>
                  <option value="COUNT DISTINCT">COUNT DISTINCT — unique count</option>
                  <option value="MODE">MODE — most frequent value</option>
                </>
              ) : (
                <>
                  <option value="COUNT">COUNT — total rows</option>
                  <option value="COUNT DISTINCT">COUNT DISTINCT — unique values</option>
                  <option value="SUM">SUM — total sum</option>
                  <option value="AVG">AVG — average</option>
                  <option value="MIN">MIN — minimum</option>
                  <option value="MAX">MAX — maximum</option>
                  <option value="PRODUCT">PRODUCT — product of values</option>
                </>
              )}
            </select>
          </div>

          {/* Column */}
          <div style={{ display: "flex", flexDirection: "column", gap: 4 }}>
            <label style={{ fontSize: "0.68rem", fontWeight: 600, color: "var(--muted)" }}>Select Column</label>
            <select
              value={tableAggCol}
              onChange={e => {
                const nc = e.target.value;
                const ncIsCat = nc ? categoricalCols.includes(nc) && !numericCols.includes(nc) : false;
                setTableAggCol(nc);
                if (ncIsCat && !CATEGORICAL_FUNCS.includes(tableAggFunc)) setTableAggFunc("COUNT");
              }}
              style={SEL}
            >
              <option value="">-- Choose Column --</option>
              {numericCols.length > 0 && (
                <optgroup label="📊 Numeric Columns">
                  {numericCols.map(name => <option key={name} value={name}>{name}</option>)}
                </optgroup>
              )}
              {(tableAggFunc === "COUNT" || tableAggFunc === "COUNT DISTINCT" || tableAggFunc === "MODE") && categoricalCols.length > 0 && (
                <optgroup label="🏷 Categorical Columns">
                  {categoricalCols.map(name => <option key={name} value={name}>{name}</option>)}
                </optgroup>
              )}
            </select>
            {isCategoricalCol && tableAggFunc === "COUNT" && (
              <span style={{ fontSize: "0.6rem", color: "var(--primary, #6366f1)", marginTop: 2 }}>
                ✦ Will group by {tableAggCol} and show count per category
              </span>
            )}
          </div>
        </div>
      ) : (
        <>
          {/* Column Checkboxes */}
          <label style={{ fontSize: "0.68rem", fontWeight: 600, color: "var(--muted)" }}>Select Columns to Display</label>
          <div style={{ maxHeight: 120, overflowY: "auto", border: "1px solid #cbd5e1", borderRadius: 6, background: "#fff", padding: "6px 10px", display: "flex", flexDirection: "column", gap: 5 }}>
            {tableCols.map(c => {
              const isChecked = selectedCols.some(col => col.column === c.name);
              return (
                <label key={c.name} style={{ display: "flex", alignItems: "center", gap: 6, fontSize: "0.7rem", cursor: "pointer" }}>
                  <input
                    type="checkbox"
                    checked={isChecked}
                    onChange={() => setSelectedCols(prev => isChecked 
                      ? (prev.length <= 2 
                          ? prev.map(col => col.column === c.name ? { ...col, column: "" } : col)
                          : prev.filter(col => col.column !== c.name)
                        )
                      : (prev.some(col => !col.column)
                          ? prev.map((col, i) => !col.column && prev.findIndex(x => !x.column) === i ? { ...col, column: c.name } : col)
                          : [...prev, { column: c.name, aggregation: "COUNT" }]
                        )
                    )}
                  />
                  <span style={{ fontFamily: "monospace" }}>{c.name}</span>
                </label>
              );
            })}
          </div>

          {/* WHERE Condition Builder */}
          <div style={{ display: "flex", flexDirection: "column", gap: 10, marginTop: 10, borderTop: "1px solid rgba(0,0,0,0.06)", paddingTop: 10 }}>
            <span style={{ fontSize: "0.7rem", fontWeight: 700, color: "var(--primary)", textTransform: "uppercase" }}>Configure Where Conditions</span>

            <div style={{ display: "flex", flexDirection: "column", gap: 4 }}>
              <label style={{ fontSize: "0.68rem", fontWeight: 600, color: "var(--muted)" }}>Select Column</label>
              <select
                value={condCol}
                onChange={e => { setCondCol(e.target.value); setCondVal(""); setCondValMin(""); setCondValMax(""); setIsRange(false); setCondOp("="); }}
                style={SEL}
              >
                <option value="">-- Choose Column --</option>
                {allCols.filter(c => isValidColumnName(c.name)).map(c => (
                  <option key={c.name} value={c.name}>{c.name}</option>
                ))}
              </select>
            </div>

            {condCol && (() => {
              const colMeta = allCols.find(c => c.name === condCol);
              if (!colMeta) return null;
              const isCategorical = colMeta.is_categorical === true;
              const isNumericType = !isCategorical && colMeta.type && ["int","float","decimal","numeric","double","real","money","number","bigint","smallint","tinyint"].some(t => colMeta.type!.toLowerCase().includes(t));
              const isDateType = !isCategorical && colMeta.type && ["date","time","stamp"].some(t => colMeta.type!.toLowerCase().includes(t));

              return (
                <div style={{ display: "flex", flexDirection: "column", gap: 8 }}>
                  {isCategorical && (
                    <div style={{ display: "flex", gap: 6 }}>
                      <div style={{ flex: 1, display: "flex", flexDirection: "column", gap: 4 }}>
                        <label style={{ fontSize: "0.65rem", fontWeight: 600, color: "var(--muted)" }}>Condition</label>
                        <select value={condOp} onChange={e => setCondOp(e.target.value)} style={SEL}>
                          <option value="=">=</option>
                          <option value="!=">!=</option>
                        </select>
                      </div>
                      <div style={{ flex: 2, display: "flex", flexDirection: "column", gap: 4 }}>
                        <label style={{ fontSize: "0.65rem", fontWeight: 600, color: "var(--muted)" }}>Value</label>
                        <select value={condVal} onChange={e => setCondVal(e.target.value)} style={SEL}>
                          <option value="">-- Choose Category --</option>
                          {colMeta.unique_values?.map(val => <option key={val} value={val}>{val}</option>)}
                        </select>
                      </div>
                    </div>
                  )}

                  {isNumericType && (
                    <>
                      <div style={{ display: "flex", alignItems: "center", gap: 8 }}>
                        <input type="checkbox" id="isRangeToggle" checked={isRange} onChange={e => { setIsRange(e.target.checked); setCondVal(""); setCondValMin(""); setCondValMax(""); }} style={{ width: 13, height: 13, cursor: "pointer" }} />
                        <label htmlFor="isRangeToggle" style={{ fontSize: "0.68rem", fontWeight: 600, cursor: "pointer", userSelect: "none" }}>Range Option (Min &amp; Max)</label>
                      </div>
                      {isRange ? (
                        <div style={{ display: "flex", gap: 6 }}>
                          <div style={{ flex: 1, display: "flex", flexDirection: "column", gap: 4 }}>
                            <label style={{ fontSize: "0.65rem", fontWeight: 600, color: "var(--muted)" }}>Min Value</label>
                            <input type="number" value={condValMin} onChange={e => setCondValMin(e.target.value)} placeholder={colMeta.min_value !== undefined ? `Min: ${colMeta.min_value}` : "Minimum"} style={INP} />
                          </div>
                          <div style={{ flex: 1, display: "flex", flexDirection: "column", gap: 4 }}>
                            <label style={{ fontSize: "0.65rem", fontWeight: 600, color: "var(--muted)" }}>Max Value</label>
                            <input type="number" value={condValMax} onChange={e => setCondValMax(e.target.value)} placeholder={colMeta.max_value !== undefined ? `Max: ${colMeta.max_value}` : "Maximum"} style={INP} />
                          </div>
                        </div>
                      ) : (
                        <div style={{ display: "flex", gap: 6 }}>
                          <div style={{ flex: 1, display: "flex", flexDirection: "column", gap: 4 }}>
                            <label style={{ fontSize: "0.65rem", fontWeight: 600, color: "var(--muted)" }}>Condition</label>
                            <select value={condOp} onChange={e => setCondOp(e.target.value)} style={SEL}>
                              <option value="=">=</option><option value="<">&lt;</option><option value=">">&gt;</option>
                              <option value="<=">&lt;=</option><option value=">=">&gt;=</option><option value="!=">!=</option>
                            </select>
                          </div>
                          <div style={{ flex: 2, display: "flex", flexDirection: "column", gap: 4 }}>
                            <label style={{ fontSize: "0.65rem", fontWeight: 600, color: "var(--muted)" }}>Value</label>
                            <input type="number" value={condVal} onChange={e => setCondVal(e.target.value)} placeholder={colMeta.min_value !== undefined && colMeta.max_value !== undefined ? `${colMeta.min_value}–${colMeta.max_value}` : "Enter value"} style={INP} />
                          </div>
                        </div>
                      )}
                    </>
                  )}

                  {isDateType && (
                    <>
                      <div style={{ display: "flex", alignItems: "center", gap: 8 }}>
                        <input type="checkbox" id="isDateRangeToggle" checked={isRange} onChange={e => { setIsRange(e.target.checked); setCondVal(""); setCondValMin(""); setCondValMax(""); }} style={{ width: 13, height: 13, cursor: "pointer" }} />
                        <label htmlFor="isDateRangeToggle" style={{ fontSize: "0.68rem", fontWeight: 600, cursor: "pointer", userSelect: "none" }}>Range Option (Min &amp; Max)</label>
                      </div>
                      {isRange ? (
                        <div style={{ display: "flex", gap: 6 }}>
                          <div style={{ flex: 1, display: "flex", flexDirection: "column", gap: 4 }}>
                            <label style={{ fontSize: "0.65rem", fontWeight: 600, color: "var(--muted)" }}>Min Date/Time</label>
                            <input type={colMeta.type?.toLowerCase().includes("time") || colMeta.type?.toLowerCase().includes("stamp") ? "datetime-local" : "date"} value={condValMin} onChange={e => setCondValMin(e.target.value)} style={INP} />
                            {colMeta.first_date && <span style={{ fontSize: "0.58rem", color: "var(--muted)" }}>Min: {colMeta.first_date.slice(0, 16)}</span>}
                          </div>
                          <div style={{ flex: 1, display: "flex", flexDirection: "column", gap: 4 }}>
                            <label style={{ fontSize: "0.65rem", fontWeight: 600, color: "var(--muted)" }}>Max Date/Time</label>
                            <input type={colMeta.type?.toLowerCase().includes("time") || colMeta.type?.toLowerCase().includes("stamp") ? "datetime-local" : "date"} value={condValMax} onChange={e => setCondValMax(e.target.value)} style={INP} />
                            {colMeta.last_date && <span style={{ fontSize: "0.58rem", color: "var(--muted)" }}>Max: {colMeta.last_date.slice(0, 16)}</span>}
                          </div>
                        </div>
                      ) : (
                        <div style={{ display: "flex", gap: 6 }}>
                          <div style={{ flex: 1, display: "flex", flexDirection: "column", gap: 4 }}>
                            <label style={{ fontSize: "0.65rem", fontWeight: 600, color: "var(--muted)" }}>Condition</label>
                            <select value={condOp} onChange={e => setCondOp(e.target.value)} style={SEL}>
                              <option value="=">=</option><option value="<">&lt;</option><option value=">">&gt;</option>
                              <option value="<=">&lt;=</option><option value=">=">&gt;=</option><option value="!=">!=</option>
                            </select>
                          </div>
                          <div style={{ flex: 2, display: "flex", flexDirection: "column", gap: 4 }}>
                            <label style={{ fontSize: "0.65rem", fontWeight: 600, color: "var(--muted)" }}>Value</label>
                            <input type={colMeta.type?.toLowerCase().includes("time") || colMeta.type?.toLowerCase().includes("stamp") ? "datetime-local" : "date"} value={condVal} onChange={e => setCondVal(e.target.value)} style={INP} />
                            {(colMeta.first_date || colMeta.last_date) && <span style={{ fontSize: "0.58rem", color: "var(--muted)" }}>Range: {colMeta.first_date?.slice(0, 10) || "?"} to {colMeta.last_date?.slice(0, 10) || "?"}</span>}
                          </div>
                        </div>
                      )}
                    </>
                  )}

                  {!isCategorical && !isNumericType && !isDateType && (
                    <div style={{ display: "flex", gap: 6 }}>
                      <div style={{ flex: 1, display: "flex", flexDirection: "column", gap: 4 }}>
                        <label style={{ fontSize: "0.65rem", fontWeight: 600, color: "var(--muted)" }}>Condition</label>
                        <select value={condOp} onChange={e => setCondOp(e.target.value)} style={SEL}>
                          <option value="=">=</option><option value="!=">!=</option><option value="LIKE">LIKE</option>
                        </select>
                      </div>
                      <div style={{ flex: 2, display: "flex", flexDirection: "column", gap: 4 }}>
                        <label style={{ fontSize: "0.65rem", fontWeight: 600, color: "var(--muted)" }}>Value</label>
                        <input type="text" value={condVal} onChange={e => setCondVal(e.target.value)} placeholder="Enter text value" style={INP} />
                      </div>
                    </div>
                  )}

                  <button
                    type="button"
                    onClick={handleApplyCondition}
                    style={{ padding: "6px 10px", borderRadius: 6, border: "none", background: "rgba(99,102,241,0.06)", color: "var(--primary, #6366f1)", fontSize: "0.72rem", fontWeight: 600, cursor: "pointer", marginTop: 4 }}
                  >
                    Apply Condition
                  </button>
                </div>
              );
            })()}

            {appliedConditions.length > 0 && (
              <div style={{ display: "flex", flexDirection: "column", gap: 4, marginTop: 4 }}>
                <label style={{ fontSize: "0.65rem", fontWeight: 700, color: "var(--muted)", textTransform: "uppercase" }}>Applied Conditions</label>
                <div style={{ display: "flex", flexWrap: "wrap", gap: 6 }}>
                  {appliedConditions.map((cond, idx) => {
                    const desc = cond.isRange
                      ? `${cond.columnName} BETWEEN ${cond.valueMin} AND ${cond.valueMax}`
                      : `${cond.columnName} ${cond.operator} ${cond.value}`;
                    return (
                      <div key={idx} style={{ display: "flex", alignItems: "center", gap: 6, background: "rgba(99,102,241,0.06)", color: "var(--primary, #6366f1)", padding: "3px 6px", borderRadius: 5, fontSize: "0.68rem", fontWeight: 600, border: "1px solid rgba(99,102,241,0.12)" }}>
                        <span>{desc}</span>
                        <button type="button" onClick={() => setAppliedConditions(prev => prev.filter((_, i) => i !== idx))} style={{ background: "none", border: "none", color: "var(--primary, #6366f1)", cursor: "pointer", padding: 0, display: "flex", alignItems: "center", fontWeight: 800 }}>
                          <X size={10} />
                        </button>
                      </div>
                    );
                  })}
                </div>
              </div>
            )}
          </div>
        </>
      )}
    </div>
  );
}
