"use client";
import { useState, useEffect, Dispatch, SetStateAction } from "react";
import type { DashboardComponentType, DashboardComponentResult, DashboardComponentSize } from "@/lib/types";
import { ColMeta, isNumericCol as _isNumericCol, normaliseColumns, isValidColumnName, isIdCol, isAuditCol, applyL1GlobalFilter } from "./colHelpers";
import { WIDGET_CONFIG } from "./widgetConfig";
import { useApp } from "@/context/AppContext";
import { inspectSchema } from "@/lib/api";
import { buildWidget, buildCustomTable, fetchEligibleColumns } from "@/lib/api/dashboard";
import type { TableCondition } from "@/lib/api/dashboard";
import type { DonutOperation } from "./configurecolumns/DonutOperationConfig";

// ── Histogram bin auto-suggestion helpers ─────────────────────────────────────

/** Round raw bin width to the nearest "nice" number (1, 2, 5 × power-of-10). */
function _niceNumber(raw: number): number {
  if (raw <= 0) return 1;
  const mag  = Math.pow(10, Math.floor(Math.log10(raw)));
  const n    = raw / mag;
  const nice = n <= 1 ? 1 : n <= 2 ? 2 : n <= 5 ? 5 : 10;
  return Math.round(nice * mag * 1000) / 1000; // strip floating-point noise
}

/**
 * Derive a suggested bin interval using Sturges' rule:
 *   bins = ceil(log₂(n) + 1)  clamped to [5, 50]
 *   bin_width = (max - min) / bins → rounded to a nice number.
 *
 * n = totalRows when available (table-level), otherwise falls back to distinct_count.
 * Returns "" when min/max are unavailable or the range is non-positive.
 */
function _suggestInterval(col: ColMeta, totalRows?: number): string {
  const min = parseFloat(String(col.min_value ?? ""));
  const max = parseFloat(String(col.max_value ?? ""));
  if (isNaN(min) || isNaN(max) || max <= min) return "";
  const n          = (totalRows && totalRows > 1) ? totalRows : (col.distinct_count ?? 0);
  const sturgeBins = n > 1
    ? Math.min(50, Math.max(5, Math.ceil(Math.log2(n) + 1)))
    : 10;
  return String(_niceNumber((max - min) / sturgeBins));
}

interface SchemaTable {
  table_name: string;
  // total_rows lives inside table_details (the full JSON blob from the schema store)
  table_details?: { description?: string; columns?: unknown; total_rows?: number };
}

export interface BuilderState {
  schemaTables: SchemaTable[];
  schemaLoading: boolean;
  getColumnsForTable: (name: string) => ColMeta[];

  widgetType: DashboardComponentType;
  setWidgetType: (t: DashboardComponentType) => void;
  selectedTable: string;
  setSelectedTable: (t: string) => void;

  selectedAgg: string;
  setSelectedAgg: (v: string) => void;
  selectedValCol: string;
  setSelectedValCol: (v: string) => void;
  selectedXCol: string;
  setSelectedXCol: (v: string) => void;
  selectedYCol: string;
  setSelectedYCol: (v: string) => void;
  selectedCols: string[];
  setSelectedCols: Dispatch<SetStateAction<string[]>>;

  selectedIcon: string;
  setSelectedIcon: (v: string) => void;
  showIconPicker: boolean;
  setShowIconPicker: (v: boolean) => void;

  // Donut-specific state (Rules 13–23)
  donutOperation: DonutOperation;
  setDonutOperation: (v: DonutOperation) => void;
  donutMeasureCol: string;
  setDonutMeasureCol: (v: string) => void;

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

  tableAggMode: boolean;
  setTableAggMode: Dispatch<SetStateAction<boolean>>;
  tableAggCol: string;
  setTableAggCol: (v: string) => void;
  tableAggFunc: string;
  setTableAggFunc: (v: string) => void;

  histogramInterval: string;
  setHistogramInterval: (v: string) => void;
  suggestedHistogramInterval: string;

  selectedSize: DashboardComponentSize;
  setSelectedSize: (s: DashboardComponentSize) => void;

  saveGenerating: boolean;
  previewWidget: DashboardComponentResult | null;
  previewError: string | null;
  previewGenerating: boolean;
  // L1 Rule 1 — total rows in the selected table (0 if unknown or table empty)
  totalRows: number;

  getKpiValCols: () => ColMeta[];
  getXCols: () => ColMeta[];
  getXColWarnings: () => Record<string, string>;
  getYCols: () => ColMeta[];
  getTableCols: () => ColMeta[];
  getDonutMeasureCols: () => ColMeta[];

  handlePreviewWidget: () => Promise<void>;
  handleSaveWidget: () => Promise<void>;
  clearPreview: () => void;
  resetSelections: () => void;
}

interface Options {
  dbId: string;
  dbType: string;
  schemaName: string;
  onWidgetCreated: (widget: DashboardComponentResult) => void;
}

export function useWidgetBuilder({ dbId, dbType, schemaName, onWidgetCreated }: Options): BuilderState {
  const { orgId } = useApp();

  const [schemaTables, setSchemaTables] = useState<SchemaTable[]>([]);
  const [schemaLoading, setSchemaLoading] = useState(false);

  const [widgetType, setWidgetType] = useState<DashboardComponentType>("kpi_card");
  const [selectedTable, setSelectedTable] = useState("");
  const [selectedAgg, setSelectedAgg] = useState("COUNT");
  const [selectedValCol, setSelectedValCol] = useState("*");
  const [selectedXCol, setSelectedXCol] = useState("");
  const [selectedYCol, setSelectedYCol] = useState("");
  const [selectedCols, setSelectedCols] = useState<string[]>([]);
  const [saveGenerating, setSaveGenerating] = useState(false);
  const [eligibleXColNames, setEligibleXColNames] = useState<string[]>([]);
  const [eligibleYColNames, setEligibleYColNames] = useState<string[]>([]);
  const [selectedIcon, setSelectedIcon] = useState("activity");
  const [showIconPicker, setShowIconPicker] = useState(false);

  // Donut-specific state
  const [donutOperation, setDonutOperation] = useState<DonutOperation>("count");
  const [donutMeasureCol, setDonutMeasureCol] = useState("");

  const [condCol, setCondCol] = useState("");
  const [condOp, setCondOp] = useState("=");
  const [condVal, setCondVal] = useState("");
  const [condValMin, setCondValMin] = useState("");
  const [condValMax, setCondValMax] = useState("");
  const [isRange, setIsRange] = useState(false);
  const [appliedConditions, setAppliedConditions] = useState<TableCondition[]>([]);

  const [tableAggMode, setTableAggMode] = useState(false);
  const [tableAggCol, setTableAggCol] = useState("");
  const [tableAggFunc, setTableAggFunc] = useState("COUNT");

  const [histogramInterval, setHistogramInterval] = useState("");
  const [selectedSize, setSelectedSize] = useState<DashboardComponentSize>("medium");
  const [previewWidget, setPreviewWidget] = useState<DashboardComponentResult | null>(null);
  const [previewError, setPreviewError] = useState<string | null>(null);
  const [previewGenerating, setPreviewGenerating] = useState(false);

  useEffect(() => {
    if (!dbId) return;
    setSchemaLoading(true);
    inspectSchema(orgId || "default", dbId)
      .then(res => { if (res.success && res.tables) setSchemaTables(res.tables); })
      .catch(err => console.error("Failed to load schema:", err))
      .finally(() => setSchemaLoading(false));
  }, [dbId, orgId]);

  // Fetch eligible columns from the backend whenever the table or widget type changes
  useEffect(() => {
    if (!selectedTable || !dbId) {
      setEligibleXColNames([]);
      setEligibleYColNames([]);
      return;
    }

    fetchEligibleColumns({
      db_id: dbId,
      db_type: dbType,
      schema_name: schemaName,
      table_name: selectedTable,
      widget_type: widgetType,
    }).then(res => {
      if (res.success && res.x_axis_eligible && res.y_axis_eligible) {
        setEligibleXColNames(res.x_axis_eligible);
        setEligibleYColNames(res.y_axis_eligible);
      }
    }).catch(err => {
      console.error("Failed to fetch eligible columns:", err);
    });
  }, [selectedTable, widgetType, dbId, dbType, schemaName]);

  // Auto-suggest bin interval whenever the histogram X column or widget type changes
  useEffect(() => {
    if (widgetType !== "histogram" || !selectedXCol || !selectedTable) return;
    const col = schemaTables
      .find(t => t.table_name === selectedTable)
      ?.table_details?.columns;
    if (!col) return;
    const colMeta = normaliseColumns(col).find(c => c.name === selectedXCol);
    if (!colMeta) return;
    const suggested = _suggestInterval(colMeta, getTotalRows());
    if (suggested) setHistogramInterval(suggested);
  }, [selectedXCol, widgetType]); // eslint-disable-line

  const getColumnsForTable = (tableName: string): ColMeta[] => {
    const tbl = schemaTables.find(t => t.table_name === tableName);
    if (!tbl) return [];
    return normaliseColumns(tbl.table_details?.columns);
  };

  const _allCols  = () => getColumnsForTable(selectedTable);
  const _cfg      = () => WIDGET_CONFIG[widgetType];

  // L1 — total rows for the selected table (used for row-count gate and null-ratio)
  const getTotalRows = () => {
    const tbl = schemaTables.find(t => t.table_name === selectedTable);
    return tbl?.table_details?.total_rows ?? 0;
  };

  // L1 pre-filtered columns — applied before every getter
  const _l1Cols = () => applyL1GlobalFilter(_allCols(), getTotalRows());

  // Chart-level filter — L1 + uniqueness ratio gate (distinct_count / total_rows ≥ 0.98
  // on tables with ≥ 100 rows). Columns that are nearly 100% unique are ID-like and
  // meaningless as chart axes. Data table keeps using _l1Cols directly.
  const _chartCols = () => {
    const totalRows = getTotalRows();
    return _l1Cols().filter(c => {
      if (totalRows >= 100 && c.distinct_count !== undefined) {
        if (c.distinct_count / totalRows >= 0.98) return false;
      }
      return true;
    });
  };

  const getKpiValCols    = () => _cfg()?.valueCols?.(_chartCols()) ?? _chartCols().filter(_isNumericCol);
  const getXCols         = () => {
    const all = _chartCols();
    if (eligibleXColNames.length > 0) {
      return all.filter(c => eligibleXColNames.includes(c.name));
    }
    const cols = _cfg()?.xCols?.(all) ?? all;
    return selectedYCol ? cols.filter(c => c.name !== selectedYCol) : cols;
  };
  const getXColWarnings  = () => _cfg()?.xColWarnings?.(_chartCols()) ?? {};
  const getYCols         = () => {
    const all = _chartCols();
    if (eligibleYColNames.length > 0) {
      return all.filter(c => eligibleYColNames.includes(c.name));
    }
    const cols = _cfg()?.yCols?.(all) ?? all;
    return selectedXCol ? cols.filter(c => c.name !== selectedXCol) : cols;
  };
  const getTableCols     = () => {
    const all = _l1Cols().filter(c => isValidColumnName(c.name));
    return _cfg()?.tableCols?.(all) ?? all;
  };

  // Chart-filtered numeric cols for donut measure
  const getDonutMeasureCols = () =>
    _chartCols().filter(c =>
      _isNumericCol(c) &&
      !isIdCol(c) &&
      !isAuditCol(c) &&
      c.name !== selectedXCol
    );

  const resetSelections = () => {
    setSelectedValCol("*");
    setSelectedXCol("");
    setSelectedYCol("");
    setSelectedCols([]);
    setCondCol("");
    setCondVal("");
    setCondValMin("");
    setCondValMax("");
    setAppliedConditions([]);
    setIsRange(false);
    setTableAggMode(false);
    setTableAggCol("");
    setTableAggFunc("COUNT");
    setDonutOperation("count");
    setDonutMeasureCol("");
    setSelectedSize("medium");
    setPreviewWidget(null);
    setPreviewError(null);
  };

  const handleApplyCondition = () => {
    if (!condCol) return;
    const colMeta = getColumnsForTable(selectedTable).find(c => c.name === condCol);
    if (!colMeta) return;

    let type = "text";
    if (colMeta.is_categorical) { type = "categorical"; }
    else if (colMeta.type && ["int","float","decimal","numeric","double","real","money","number","bigint","smallint","tinyint"].some(t => colMeta.type!.toLowerCase().includes(t))) { type = "numeric"; }
    else if (colMeta.type && ["date","time","stamp"].some(t => colMeta.type!.toLowerCase().includes(t))) { type = "date"; }

    if (isRange) {
      if (!condValMin.trim() || !condValMax.trim()) { alert("Please enter both Min and Max values."); return; }
    } else {
      if (!condVal.trim()) { alert("Please enter a value for the condition."); return; }
    }

    setAppliedConditions(prev => [...prev, {
      columnName: condCol,
      operator: isRange ? "BETWEEN" : condOp,
      value: isRange ? "" : condVal,
      valueMin: isRange ? condValMin : undefined,
      valueMax: isRange ? condValMax : undefined,
      type,
      isRange,
    }]);
    setCondCol(""); setCondVal(""); setCondValMin(""); setCondValMax(""); setIsRange(false); setCondOp("=");
  };

  // Shared: calls the API and returns the built widget without side effects
  const _buildWidgetResult = async (): Promise<DashboardComponentResult | null> => {
    if (!selectedTable) return null;
    let res;
    if (widgetType === "data_table") {
      let finalConditions = [...appliedConditions];
      if (condCol) {
        const colMeta = getColumnsForTable(selectedTable).find(c => c.name === condCol);
        if (colMeta) {
          let type = "text";
          if (colMeta.is_categorical) { type = "categorical"; }
          else if (colMeta.type && ["int","float","decimal","numeric","double","real","money","number","bigint","smallint","tinyint"].some(t => colMeta.type!.toLowerCase().includes(t))) { type = "numeric"; }
          else if (colMeta.type && ["date","time","stamp"].some(t => colMeta.type!.toLowerCase().includes(t))) { type = "date"; }
          const isValid = isRange ? (condValMin.trim() && condValMax.trim()) : condVal.trim();
          const isAlreadyApplied = appliedConditions.some(c =>
            c.columnName === condCol &&
            c.operator === (isRange ? "BETWEEN" : condOp) &&
            (isRange ? (c.valueMin === condValMin && c.valueMax === condValMax) : c.value === condVal)
          );
          if (isValid && !isAlreadyApplied) {
            finalConditions.push({
              columnName: condCol, operator: isRange ? "BETWEEN" : condOp,
              value: isRange ? "" : condVal,
              valueMin: isRange ? condValMin : undefined,
              valueMax: isRange ? condValMax : undefined,
              type, isRange,
            });
          }
        }
      }
      res = await buildCustomTable(
        tableAggMode
          ? { db_id: dbId, db_type: dbType, schema_name: schemaName, table_name: selectedTable, columns: [], conditions: [], agg_mode: true, agg_col: tableAggCol, agg_func: tableAggFunc, agg_col_is_categorical: tableAggCol ? (getColumnsForTable(selectedTable).find(c => c.name === tableAggCol)?.is_categorical === true) : false }
          : { db_id: dbId, db_type: dbType, schema_name: schemaName, table_name: selectedTable, columns: selectedCols.length > 0 ? selectedCols : ["*"], conditions: finalConditions }
      );
    } else {
      const isSliceChart   = widgetType === "donut_chart" || widgetType === "pie_chart";
      const effectiveYCol  = isSliceChart ? (donutMeasureCol || "*") : (selectedYCol || selectedValCol);
      const effectiveAgg   = isSliceChart ? (donutMeasureCol ? "SUM" : "COUNT") : selectedAgg;
      res = await buildWidget({
        db_id: dbId, db_type: dbType, schema_name: schemaName,
        widget_type: widgetType, table_name: selectedTable,
        x_col: selectedXCol, y_col: effectiveYCol, agg: effectiveAgg,
        icon: widgetType === "kpi_card" ? selectedIcon : undefined,
        interval: widgetType === "histogram" ? histogramInterval : undefined,
      });
    }
    if (!res.success || !res.component) { console.error("[buildWidget] failed:", res.message); return null; }
    const newId = res.component.id || `custom_${Date.now()}`;
    return { ...res.component, id: newId, icon: res.component.icon ?? (widgetType === "kpi_card" ? selectedIcon : undefined) };
  };

  // Preview: builds and overwrites the same preview slot (never adds to the list).
  // Stamps the current size so the preview reflects the size chosen at that moment.
  // Backend errors are surfaced as previewError (shown in BuilderPanel) not in the card.
  const handlePreviewWidget = async () => {
    if (!selectedTable) return;
    setPreviewGenerating(true);
    setPreviewError(null);
    setPreviewWidget(null);
    try {
      const result = await _buildWidgetResult();
      if (!result) {
        setPreviewError("Failed to build widget — check your selections and try again.");
        return;
      }
      if (result.error) {
        setPreviewError(result.error);
        return;
      }
      setPreviewWidget({
        ...result,
        id:   "builder_preview",
        size: widgetType === "kpi_card" ? "small" : selectedSize,
      });
    } catch (err) {
      setPreviewError(String(err));
    } finally {
      setPreviewGenerating(false);
    }
  };

  // Save: stamps the previewed widget with a fresh ID + chosen size, sends to dashboard
  const handleSaveWidget = async () => {
    if (!previewWidget) return;
    setSaveGenerating(true);
    try {
      const result: DashboardComponentResult = {
        ...previewWidget,
        id: `custom_${Date.now()}`,
        size: widgetType === "kpi_card" ? "small" : selectedSize,
      };
      onWidgetCreated(result);
      resetSelections();
      setSelectedTable("");
    } catch (err) {
      console.error("[saveWidget] exception:", err);
    } finally {
      setSaveGenerating(false);
    }
  };


  const clearPreview = () => setPreviewWidget(null);

  return {
    schemaTables, schemaLoading, getColumnsForTable,
    widgetType, setWidgetType, selectedTable, setSelectedTable,
    selectedAgg, setSelectedAgg, selectedValCol, setSelectedValCol,
    selectedXCol, setSelectedXCol, selectedYCol, setSelectedYCol,
    selectedCols, setSelectedCols,
    selectedIcon, setSelectedIcon, showIconPicker, setShowIconPicker,
    donutOperation, setDonutOperation, donutMeasureCol, setDonutMeasureCol,
    condCol, setCondCol, condOp, setCondOp,
    condVal, setCondVal, condValMin, setCondValMin, condValMax, setCondValMax,
    isRange, setIsRange, appliedConditions, setAppliedConditions, handleApplyCondition,
    tableAggMode, setTableAggMode, tableAggCol, setTableAggCol, tableAggFunc, setTableAggFunc,
    histogramInterval, setHistogramInterval,
    suggestedHistogramInterval: (() => {
      if (widgetType !== "histogram" || !selectedXCol || !selectedTable) return "";
      const col = normaliseColumns(
        schemaTables.find(t => t.table_name === selectedTable)?.table_details?.columns
      ).find(c => c.name === selectedXCol);
      return col ? _suggestInterval(col, getTotalRows()) : "";
    })(),
    selectedSize, setSelectedSize,
    saveGenerating, previewWidget, previewError, previewGenerating,
    totalRows: getTotalRows(),
    getKpiValCols, getXCols, getXColWarnings, getYCols, getTableCols, getDonutMeasureCols,
    handlePreviewWidget, handleSaveWidget, clearPreview, resetSelections,
  };
}
