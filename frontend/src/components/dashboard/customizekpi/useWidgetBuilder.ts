"use client";
import { useState, useEffect, Dispatch, SetStateAction } from "react";
import type { DashboardComponentType, DashboardComponentResult, DashboardComponentSize } from "@/lib/types";
import { ColMeta, isNumericCol as _isNumericCol, normaliseColumns, isValidColumnName, isIdCol, isAuditCol, applyL1GlobalFilter } from "./colHelpers";
import { WIDGET_CONFIG } from "./widgetConfig";
import { useApp } from "@/context/AppContext";
import { inspectSchema } from "@/lib/api";
import { buildWidget, buildCustomTable, fetchEligibleColumns, shortlistCharts } from "@/lib/api/dashboard";
import type { TableCondition, ShortlistedChart } from "@/lib/api/dashboard";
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

export interface SelectedColConfig {
  column: string;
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
  selectedCols: SelectedColConfig[];
  setSelectedCols: Dispatch<SetStateAction<SelectedColConfig[]>>;
  addColumn: (qualified?: string) => void;
  removeColumn: (index: number) => void;
  selectedJoinInfo: any;
  setSelectedJoinInfo: (v: any) => void;
  shortlistReason: string | null;
  setShortlistReason: (v: string | null) => void;
  yColsConfig: { column: string; agg: string; secondary?: boolean }[];
  setYColsConfig: Dispatch<SetStateAction<{ column: string; agg: string; secondary?: boolean }[]>>;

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
  shortlistedCharts: ShortlistedChart[];
  setShortlistedCharts: Dispatch<SetStateAction<ShortlistedChart[]>>;
  selectedChartConfig: ShortlistedChart | null;
  applyChartConfig: (cfg: ShortlistedChart) => void;
  fetchShortlistedCharts: () => Promise<void>;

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
  const [selectedCols, setSelectedCols] = useState<SelectedColConfig[]>([
    { column: "" },
    { column: "" }
  ]);
  const [selectedJoinInfo, setSelectedJoinInfo] = useState<any>(null);
  const [shortlistReason, setShortlistReason] = useState<string | null>(null);

  const [yColsConfig, setYColsConfig] = useState<{ column: string; agg: string; secondary?: boolean }[]>([]);
  const [saveGenerating, setSaveGenerating] = useState(false);
  const [eligibleXColNames, setEligibleXColNames] = useState<string[] | null>(null);
  const [eligibleYColNames, setEligibleYColNames] = useState<string[] | null>(null);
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

  const [shortlistedCharts, setShortlistedCharts] = useState<ShortlistedChart[]>([]);
  const [selectedChartConfig, setSelectedChartConfig] = useState<ShortlistedChart | null>(null);

  // Keep selectedTable in sync with the first selected column
  useEffect(() => {
    const firstCol = selectedCols.find(c => c.column);
    if (firstCol) {
      const [t1] = firstCol.column.split(".");
      setSelectedTable(t1);
    } else {
      setSelectedTable("");
    }
  }, [selectedCols]);

  const addColumn = (qualified = "") => {
    setSelectedCols(prev => [...prev, { column: qualified }]);
  };

  const removeColumn = (index: number) => {
    setSelectedCols(prev => {
      if (prev.length <= 2) {
        const updated = [...prev];
        updated[index] = { column: "" };
        return updated;
      }
      return prev.filter((_, i) => i !== index);
    });
  };


  // Automatically fetch shortlisted charts on columns selection change (debounced)
  useEffect(() => {
    const validCols = selectedCols.filter(c => c.column);
    if (validCols.length === 0 || !selectedTable) {
      setShortlistedCharts([]);
      setSelectedChartConfig(null);
      setShortlistReason(null);
      setPreviewWidget(null);
      return;
    }

    const timer = setTimeout(async () => {
      setPreviewError(null);
      setShortlistReason(null);
      try {
        const res = await shortlistCharts({
          db_id: dbId,
          db_type: dbType,
          schema_name: schemaName,
          table_name: selectedTable,
          selected_columns: validCols.map(c => ({ column: c.column })),
        });
        if (res.success) {
          if ((res as any).reason) {
            setShortlistReason((res as any).reason);
            setShortlistedCharts([]);
            setSelectedChartConfig(null);
            setPreviewWidget(null);
          } else if (res.charts) {
            // Sort shortlisted charts so that data_table is at the end
            const sortedCharts = [...res.charts].sort((a, b) => {
              if (a.widget_type === "data_table") return 1;
              if (b.widget_type === "data_table") return -1;
              return 0;
            });
            setShortlistedCharts(sortedCharts);
            
            if (sortedCharts.length > 0) {
              // Apply the first config automatically
              applyChartConfig(sortedCharts[0]);
            } else {
              setSelectedChartConfig(null);
              setPreviewWidget(null);
            }
          }
        } else {
          setShortlistedCharts([]);
          setSelectedChartConfig(null);
          setPreviewWidget(null);
          setPreviewError(res.message || "Failed to shortlist charts.");
        }
      } catch (err) {
        console.error("Shortlist fetch failed:", err);
        setShortlistedCharts([]);
        setSelectedChartConfig(null);
        setPreviewWidget(null);
        setPreviewError(String(err));
      }
    }, 350); // 350ms debounce shortlist

    return () => clearTimeout(timer);
  }, [selectedCols.map(c => c.column).join(","), selectedTable, dbId, dbType, schemaName]);

  // Re-generate preview widget when active selections change (debounced)
  useEffect(() => {
    if (!selectedTable || !selectedChartConfig) {
      setPreviewWidget(null);
      return;
    }

    const timer = setTimeout(async () => {
      setPreviewGenerating(true);
      setPreviewError(null);
      try {
        const result = await _buildWidgetResult();
        if (result) {
          if (result.error) {
            setPreviewError(result.error);
            setPreviewWidget(null);
          } else {
            setPreviewWidget({
              ...result,
              id: "builder_preview",
              size: widgetType === "kpi_card" ? "small" : selectedSize,
            });
          }
        } else {
          setPreviewWidget(null);
        }
      } catch (err) {
        setPreviewError(String(err));
        setPreviewWidget(null);
      } finally {
        setPreviewGenerating(false);
      }
    }, 450); // 450ms debounce preview

    return () => clearTimeout(timer);
  }, [
    selectedChartConfig,
    widgetType,
    selectedTable,
    selectedXCol,
    selectedYCol,
    selectedValCol,
    selectedAgg,
    selectedJoinInfo,
    yColsConfig,
    selectedIcon,
    histogramInterval,
    appliedConditions,
    selectedSize
  ]);



  const applyChartConfig = (cfg: ShortlistedChart) => {
    setSelectedChartConfig(cfg);
    setWidgetType(cfg.widget_type);
    setSelectedJoinInfo(cfg.join_info || null);
    if (cfg.widget_type === "kpi_card") {
      setSelectedValCol(cfg.val_col || "*");
      setSelectedAgg("COUNT");
    } else if (cfg.widget_type === "multi_line_chart") {
      setSelectedXCol(cfg.x_col || "");
      setYColsConfig((cfg.y_cols || []).map(c => ({ column: c, agg: "COUNT" })));
    } else {
      setSelectedXCol(cfg.x_col || "");
      setSelectedYCol(cfg.y_col || "");
      setSelectedValCol(cfg.y_col || "*");
      setSelectedAgg("COUNT");
    }
  };

  const fetchShortlistedCharts = async () => {
    const validCols = selectedCols.filter(c => c.column);
    if (validCols.length === 0) {
      setShortlistedCharts([]);
      setSelectedChartConfig(null);
      setShortlistReason(null);
      return;
    }
    setPreviewError(null);
    setShortlistReason(null);
    try {
      const res = await shortlistCharts({
        db_id: dbId,
        db_type: dbType,
        schema_name: schemaName,
        table_name: selectedTable,
        selected_columns: validCols.map(c => ({ column: c.column })),
      });
      if (res.success) {
        if ((res as any).reason) {
          setShortlistReason((res as any).reason);
          setShortlistedCharts([]);
          setSelectedChartConfig(null);
        } else if (res.charts) {
          setShortlistedCharts(res.charts);
          if (res.charts.length > 0) {
            applyChartConfig(res.charts[0]);
          } else {
            setSelectedChartConfig(null);
          }
        }
      } else {
        setShortlistedCharts([]);
        setSelectedChartConfig(null);
        setPreviewError(res.message || "Failed to shortlist charts.");
      }
    } catch (err) {
      console.error("Failed to shortlist charts:", err);
      setShortlistedCharts([]);
      setSelectedChartConfig(null);
      setPreviewError(String(err));
    }
  };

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
      setEligibleXColNames(null);
      setEligibleYColNames(null);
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
      } else {
        setEligibleXColNames([]);
        setEligibleYColNames([]);
      }
    }).catch(err => {
      console.error("Failed to fetch eligible columns:", err);
      setEligibleXColNames([]);
      setEligibleYColNames([]);
    });
  }, [selectedTable, widgetType, dbId, dbType, schemaName]);

  // Auto-suggest bin interval whenever the histogram X column or widget type changes.
  // Supports both plain column names and fully-qualified "table.column" names.
  useEffect(() => {
    if (widgetType !== "histogram" || !selectedXCol) return;
    // Support qualified names like "orders_medium.price"
    const [tblPart, colPart] = selectedXCol.includes(".")
      ? selectedXCol.split(".", 2)
      : [selectedTable, selectedXCol];
    const tbl = schemaTables.find(t => t.table_name === tblPart);
    if (!tbl?.table_details?.columns) return;
    const colMeta = normaliseColumns(tbl.table_details.columns).find(c => c.name === colPart);
    if (!colMeta) return;
    const rows = tbl.table_details?.total_rows ?? getTotalRows();
    const suggested = _suggestInterval(colMeta, rows);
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

  const getKpiValCols    = () => {
    const all = _chartCols();
    if (eligibleYColNames !== null) {
      return all.filter(c => eligibleYColNames.includes(c.name));
    }
    return _cfg()?.valueCols?.(all) ?? all.filter(_isNumericCol);
  };
  const getXCols         = () => {
    const all = _chartCols();
    if (eligibleXColNames !== null) {
      return all.filter(c => eligibleXColNames.includes(c.name));
    }
    const cols = _cfg()?.xCols?.(all) ?? all;
    return selectedYCol ? cols.filter(c => c.name !== selectedYCol) : cols;
  };
  const getXColWarnings  = () => _cfg()?.xColWarnings?.(_chartCols()) ?? {};
  const getYCols         = () => {
    const all = _chartCols();
    if (eligibleYColNames !== null) {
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
    setSelectedCols([
      { column: "" },
      { column: "" }
    ]);
    setSelectedJoinInfo(null);
    setShortlistReason(null);
    setYColsConfig([]);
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
    setShortlistedCharts([]);
    setSelectedChartConfig(null);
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
          ? { db_id: dbId, db_type: dbType, schema_name: schemaName, table_name: selectedTable, columns: [], conditions: [], agg_mode: true, agg_col: tableAggCol, agg_func: tableAggFunc, agg_col_is_categorical: tableAggCol ? (getColumnsForTable(selectedTable).find(c => c.name === tableAggCol)?.is_categorical === true) : false, join_info: selectedJoinInfo }
          : { db_id: dbId, db_type: dbType, schema_name: schemaName, table_name: selectedTable, columns: selectedCols.filter(c => c.column).length > 0 ? selectedCols.filter(c => c.column).map(c => c.column) : ["*"], conditions: finalConditions, join_info: selectedJoinInfo }
      );
    } else {
      const effectiveYCol  = selectedYCol || selectedValCol;
      const effectiveAgg   = (effectiveYCol === "*") ? "COUNT" : selectedAgg;
      res = await buildWidget({
        db_id: dbId, db_type: dbType, schema_name: schemaName,
        widget_type: widgetType, table_name: selectedTable,
        x_col: selectedXCol,
        y_col: widgetType === "multi_line_chart" ? "" : effectiveYCol,
        y_cols_config: widgetType === "multi_line_chart" ? yColsConfig : undefined,
        agg: effectiveAgg,
        icon: widgetType === "kpi_card" ? selectedIcon : undefined,
        interval: widgetType === "histogram" ? histogramInterval : undefined,
        join_info: selectedJoinInfo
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


  const onSaveSpecificWidget = async (widget: DashboardComponentResult) => {
    try {
      const defaultSize: Record<string, DashboardComponentSize> = {
        kpi_card: "small",
        data_table: "large",
      };
      const result: DashboardComponentResult = {
        ...widget,
        id: `custom_${Date.now()}`,
        size: defaultSize[widget.type] || "medium",
      };
      onWidgetCreated(result);
    } catch (err) {
      console.error("[saveWidget] exception:", err);
    }
  };

  const clearPreview = () => setPreviewWidget(null);

  return {
    schemaTables, schemaLoading, getColumnsForTable,
    widgetType, setWidgetType, selectedTable, setSelectedTable,
    selectedAgg, setSelectedAgg, selectedValCol, setSelectedValCol,
    selectedXCol, setSelectedXCol, selectedYCol, setSelectedYCol,
    selectedCols, setSelectedCols, addColumn, removeColumn,
    selectedJoinInfo, setSelectedJoinInfo,
    shortlistReason, setShortlistReason,
    yColsConfig, setYColsConfig,
    selectedIcon, setSelectedIcon, showIconPicker, setShowIconPicker,
    donutOperation, setDonutOperation, donutMeasureCol, setDonutMeasureCol,
    condCol, setCondCol, condOp, setCondOp,
    condVal, setCondVal, condValMin, setCondValMin, condValMax, setCondValMax,
    isRange, setIsRange, appliedConditions, setAppliedConditions, handleApplyCondition,
    tableAggMode, setTableAggMode, tableAggCol, setTableAggCol, tableAggFunc, setTableAggFunc,
    histogramInterval, setHistogramInterval,
    suggestedHistogramInterval: (() => {
      if (widgetType !== "histogram" || !selectedXCol) return "";
      // Support qualified names like "orders_medium.price"
      const [tblPart, colPart] = selectedXCol.includes(".")
        ? selectedXCol.split(".", 2)
        : [selectedTable, selectedXCol];
      const tbl = schemaTables.find(t => t.table_name === tblPart);
      if (!tbl?.table_details?.columns) return "";
      const col = normaliseColumns(tbl.table_details.columns).find(c => c.name === colPart);
      const rows = tbl.table_details?.total_rows ?? getTotalRows();
      return col ? _suggestInterval(col, rows) : "";
    })(),
    selectedSize, setSelectedSize,
    saveGenerating, previewWidget, previewError, previewGenerating,
    totalRows: getTotalRows(),
    getKpiValCols, getXCols, getXColWarnings, getYCols, getTableCols, getDonutMeasureCols,
    handlePreviewWidget, handleSaveWidget, clearPreview, resetSelections,
    shortlistedCharts, setShortlistedCharts, selectedChartConfig, applyChartConfig, fetchShortlistedCharts,
  };
}
