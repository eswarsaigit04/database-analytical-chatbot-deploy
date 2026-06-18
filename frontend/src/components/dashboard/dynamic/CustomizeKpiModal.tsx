"use client";
import React, { useState, useEffect } from "react";
import { X, Settings, Plus, Play, Trash2, Sparkles, Database, Wand2, Loader2, XCircle } from "lucide-react";
import type { DashboardComponentResult, DashboardComponentType, DashboardComponentSize, KpiReview } from "@/lib/types";
import { RejectedKpiTab } from "./RejectedKpiTab";
import iconMap from "@/lib/iconMap.json";
import { previewChart, buildWidget, buildCustomTable } from "@/lib/api/dashboard";
import type { TableCondition } from "@/lib/api/dashboard";
import { KpiCard } from "./KpiCard";
import { DynamicChart } from "./DynamicChart";
import { DynamicDataTable } from "./DynamicDataTable";
import { useApp } from "@/context/AppContext";
import { inspectSchema, chatQuery, generateCustomWidget, fetchEligibleColumns } from "@/lib/api";

interface ColMeta {
  name: string;
  type?: string;
  description?: string;
  is_pk?: boolean;
  is_categorical?: boolean;
  unique_values?: string[];
  min_value?: string | number;
  max_value?: string | number;
  first_date?: string;
  last_date?: string;
}

interface SchemaTable {
  table_name: string;
  table_details?: {
    description?: string;
    columns?: unknown;
  };
}

function normaliseColumns(raw: unknown): ColMeta[] {
  if (!raw) return [];
  if (Array.isArray(raw)) {
    return raw.map((col, idx) => {
      const c = col as Record<string, unknown> | null | undefined;
      return {
        name: typeof c?.name === "string" ? c.name : String(idx),
        type: typeof c?.type === "string" ? c.type : undefined,
        description: typeof c?.description === "string" ? c.description : undefined,
        is_pk: typeof c?.is_pk === "boolean" ? c.is_pk : undefined,
        is_categorical: typeof c?.is_categorical === "boolean" ? c.is_categorical : undefined,
        unique_values: Array.isArray(c?.unique_values) ? c.unique_values.map(String) : undefined,
        min_value: (typeof c?.min_value === "string" || typeof c?.min_value === "number") ? c.min_value : undefined,
        max_value: (typeof c?.max_value === "string" || typeof c?.max_value === "number") ? c.max_value : undefined,
        first_date: typeof c?.first_date === "string" ? c.first_date : undefined,
        last_date: typeof c?.last_date === "string" ? c.last_date : undefined,
      };
    });
  }
  if (typeof raw === "object") {
    return Object.entries(raw as Record<string, Record<string, unknown> | null | undefined>).map(([colName, meta]) => {
      return {
        name: typeof meta?.name === "string" ? meta.name : colName,
        type: typeof meta?.type === "string" ? meta.type : undefined,
        description: typeof meta?.description === "string" ? meta.description : undefined,
        is_pk: typeof meta?.is_pk === "boolean" ? meta.is_pk : undefined,
        is_categorical: typeof meta?.is_categorical === "boolean" ? meta.is_categorical : undefined,
        unique_values: Array.isArray(meta?.unique_values) ? (meta.unique_values as unknown[]).map(String) : undefined,
        min_value: (typeof meta?.min_value === "string" || typeof meta?.min_value === "number") ? meta.min_value : undefined,
        max_value: (typeof meta?.max_value === "string" || typeof meta?.max_value === "number") ? meta.max_value : undefined,
        first_date: typeof meta?.first_date === "string" ? meta.first_date : undefined,
        last_date: typeof meta?.last_date === "string" ? meta.last_date : undefined,
      };
    });
  }
  return [];
}

// Guard: skip columns whose name is empty, purely numeric (index fallback), or "*"
function isValidColumnName(name: string): boolean {
  if (!name || name.trim() === "" || name === "*") return false;
  // Reject purely-numeric names that arise from array-index fallbacks
  if (/^\d+$/.test(name.trim())) return false;
  return true;
}

interface CustomizeKpiModalProps {
  components:   DashboardComponentResult[];
  selectedIds:  Set<string>;
  dbId:         string;
  dbType:       string;
  schemaName:   string;
  onClose:      () => void;
  onSave:       (selectedIds: Set<string>, updatedComponents: DashboardComponentResult[]) => void;
  // review mode
  reviewMode?:         boolean;
  kpiReviews?:         Record<string, KpiReview>;
  onRestoreKpi?:       (componentId: string) => void;
  onToggleReviewMode?: () => void;
}

export function CustomizeKpiModal({
  components,
  selectedIds,
  dbId,
  dbType,
  schemaName,
  onClose,
  onSave,
  reviewMode  = false,
  kpiReviews  = {},
  onRestoreKpi,
  onToggleReviewMode,
}: CustomizeKpiModalProps) {
  const [activeTab, setActiveTab] = useState<"customize" | "rejected">("customize");
  const [localComponents, setLocalComponents] = useState<DashboardComponentResult[]>(() =>
    components.map(c => ({ ...c }))
  );
  const [localSelectedIds, setLocalSelectedIds] = useState<Set<string>>(() => new Set(selectedIds));
  const [editingId, setEditingId] = useState<string | null>(null);
  const [runningQueries, setRunningQueries] = useState<Record<string, boolean>>({});

  const { orgId } = useApp();
  const [schemaTables, setSchemaTables] = useState<SchemaTable[]>([]);
  const [schemaLoading, setSchemaLoading] = useState(false);

  // AI Creator states
  const [aiPrompt, setAiPrompt] = useState("");
  const [aiGenerating, setAiGenerating] = useState(false);
  const [aiError, setAiError] = useState("");

  // Manual Builder states
  const [widgetType, setWidgetType] = useState<DashboardComponentType>("kpi_card");
  const [selectedTable, setSelectedTable] = useState("");
  const [selectedAgg, setSelectedAgg] = useState("COUNT");
  const [selectedValCol, setSelectedValCol] = useState("*");
  const [selectedXCol, setSelectedXCol] = useState("");
  const [selectedYCol, setSelectedYCol] = useState("");
  const [selectedCols, setSelectedCols] = useState<string[]>([]);
  const [manualGenerating, setManualGenerating] = useState(false);
  const [selectedIcon, setSelectedIcon] = useState("activity");
  const [showIconPicker, setShowIconPicker] = useState(false);

  const groupedIcons = React.useMemo(() => {
    const groups: Record<string, string[]> = {};
    Object.entries(iconMap).forEach(([name, path]) => {
      const category = path.split("/")[0] || "generic";
      if (!groups[category]) {
        groups[category] = [];
      }
      groups[category].push(name);
    });
    return groups;
  }, []);

  // Custom Table Condition states
  const [condCol, setCondCol] = useState("");
  const [condOp, setCondOp] = useState("=");
  const [condVal, setCondVal] = useState("");
  const [condValMin, setCondValMin] = useState("");
  const [condValMax, setCondValMax] = useState("");
  const [isRange, setIsRange] = useState(false);
  const [appliedConditions, setAppliedConditions] = useState<TableCondition[]>([]);

  // Data Table — Aggregation mode states
  const [tableAggMode, setTableAggMode] = useState(false);
  const [tableAggCol, setTableAggCol] = useState("");
  const [tableAggFunc, setTableAggFunc] = useState("COUNT");

  // Histogram state
  const [histogramInterval, setHistogramInterval] = useState("");

  useEffect(() => {
    const fetchSchema = async () => {
      if (!dbId) return;
      setSchemaLoading(true);
      try {
        const res = await inspectSchema(orgId || "default", dbId);
        if (res.success && res.tables) {
          setSchemaTables(res.tables);
        }
      } catch (err) {
        console.error("Failed to load schema inside CustomizeKpiModal:", err);
      } finally {
        setSchemaLoading(false);
      }
    };
    fetchSchema();
  }, [dbId, orgId]);

  const getColumnsForTable = (tableName: string) => {
    const tbl = schemaTables.find(t => t.table_name === tableName);
    if (!tbl) return [];
    return normaliseColumns(tbl.table_details?.columns);
  };

  // Eligible columns state (based on backend hybrid filters)
  const [eligibleColumns, setEligibleColumns] = useState<{
    x_axis_eligible?: string[];
    y_axis_eligible?: string[];
    kpi_value_eligible?: string[];
    table_eligible?: string[];
    donut_eligible?: string[];
    line_x_eligible?: string[];
    line_y_eligible?: string[];
    bar_x_eligible?: string[];
    bar_y_eligible?: string[];
    donut_value_eligible?: string[];
    table_agg_categorical_eligible?: string[];
    table_agg_numeric_eligible?: string[];
  } | null>(null);

  useEffect(() => {
    const fetchEligibility = async () => {
      if (!dbId || !selectedTable) {
        setEligibleColumns(null);
        return;
      }
      try {
        console.log("Fetching eligible columns for table:", selectedTable, "dbId:", dbId);
        const res = await fetchEligibleColumns({
          db_id: dbId,
          db_type: dbType,
          schema_name: schemaName,
          table_name: selectedTable,
          org_id: orgId || "default",
          widget_type: widgetType,
        });
        console.log("Eligible columns response:", res);
        if (res.success) {
          setEligibleColumns(res);
        } else {
          console.warn("Failed to fetch eligible columns:", res.message);
          setEligibleColumns(null);
        }
      } catch (err) {
        console.error("Failed to fetch eligible columns:", err);
        setEligibleColumns(null);
      }
    };
    fetchEligibility();
  }, [dbId, selectedTable, dbType, schemaName, orgId, widgetType]);

  const getKpiValCols = () => {
    const all = getColumnsForTable(selectedTable);
    if (!eligibleColumns || !eligibleColumns.kpi_value_eligible) return all;
    return all.filter(c => eligibleColumns.kpi_value_eligible!.includes(c.name));
  };

  const getXCols = () => {
    const all = getColumnsForTable(selectedTable);
    if (!eligibleColumns) return all;
    if (widgetType === "donut_chart") {
      if (!eligibleColumns.donut_eligible) return all;
      return all.filter(c => eligibleColumns.donut_eligible!.includes(c.name));
    }
    if (widgetType === "bar_chart") {
      if (!eligibleColumns.bar_x_eligible) return all;
      return all.filter(c => eligibleColumns.bar_x_eligible!.includes(c.name));
    }
    if (widgetType === "line_chart") {
      if (!eligibleColumns.line_x_eligible) return all;
      return all.filter(c => eligibleColumns.line_x_eligible!.includes(c.name));
    }
    if (!eligibleColumns.x_axis_eligible) return all;
    return all.filter(c => eligibleColumns.x_axis_eligible!.includes(c.name));
  };

  const getYCols = () => {
    const all = getColumnsForTable(selectedTable);
    if (!eligibleColumns) return all;
    if (widgetType === "donut_chart") {
      if (!eligibleColumns.donut_value_eligible) return all;
      return all.filter(c => eligibleColumns.donut_value_eligible!.includes(c.name));
    }
    if (widgetType === "bar_chart") {
      if (!eligibleColumns.bar_y_eligible) return all;
      return all.filter(c => eligibleColumns.bar_y_eligible!.includes(c.name));
    }
    if (widgetType === "line_chart") {
      if (!eligibleColumns.line_y_eligible) return all;
      return all.filter(c => eligibleColumns.line_y_eligible!.includes(c.name));
    }
    if (!eligibleColumns.y_axis_eligible) return all;
    return all.filter(c => eligibleColumns.y_axis_eligible!.includes(c.name));
  };

  const getTableCols = () => {
    const all = getColumnsForTable(selectedTable).filter(c => isValidColumnName(c.name));
    if (!eligibleColumns || !eligibleColumns.table_eligible) return all;
    return all.filter(c => eligibleColumns.table_eligible!.includes(c.name));
  };

  const generateLocalSql = (params: {
    type: DashboardComponentType;
    table: string;
    schema: string;
    agg: string;
    valueCol?: string;
    xCol?: string;
    yCol?: string;
    selectedCols?: string[];
  }): string => {
    if (!params.table) return "";
    // Quote identifiers and schema-qualify table so PostgreSQL finds it regardless of search_path
    const q = (id: string) => `"${id}"`;
    const tableRef = params.schema ? `${q(params.schema)}.${q(params.table)}` : q(params.table);
    const agg = params.agg || "COUNT";
    const valCol = params.valueCol || "*";

    if (params.type === "kpi_card") {
      const colStr = valCol === "*" ? "*" : q(valCol);
      return `SELECT ${agg}(${colStr}) AS value FROM ${tableRef}`;
    }

    if (params.type === "data_table") {
      const cols = params.selectedCols && params.selectedCols.length > 0
        ? params.selectedCols.map(q).join(", ")
        : "*";
      return `SELECT ${cols} FROM ${tableRef} LIMIT 100`;
    }

    // Charts (line, bar, donut) — use column-name-based aliases so they match build_from_selections() axis keys
    const x = params.xCol || "id";
    const y = params.yCol || "*";
    const xAlias = x.toLowerCase().replace(/ /g, "_").replace(/\//g, "_").replace(/-/g, "_");
    const yColClean = (y && y !== "*") ? y.toLowerCase().replace(/ /g, "_").replace(/\//g, "_").replace(/-/g, "_") : "";
    if (agg.toUpperCase() === "NONE") {
      const yAlias = yColClean || "value";
      return `SELECT ${q(x)} AS ${q(xAlias)}, ${q(y)} AS ${q(yAlias)} FROM ${tableRef} ORDER BY ${q(x)} ASC LIMIT 200`;
    }
    const useDistinct = (params.type === "line_chart" || params.type === "bar_chart" || params.type === "donut_chart") && agg.toUpperCase() === "COUNT";
    const yAlias = yColClean
      ? (useDistinct ? `${yColClean}_distinct_count` : `${yColClean}_${agg.toLowerCase()}`)
      : (useDistinct ? "distinct_count" : agg.toLowerCase());
    const yAggStr = y === "*"
      ? "COUNT(*)"
      : (useDistinct ? `COUNT(DISTINCT ${q(y)})` : `${agg}(${q(y)})`);
    return `SELECT ${q(x)} AS ${q(xAlias)}, ${yAggStr} AS ${q(yAlias)} FROM ${tableRef} GROUP BY ${q(x)} ORDER BY ${q(x)} ASC LIMIT 200`;
  };

  const handleApplyCondition = () => {
    if (!condCol) return;
    
    const colMeta = getColumnsForTable(selectedTable).find(c => c.name === condCol);
    if (!colMeta) return;

    let type = "text";
    if (colMeta.is_categorical) {
      type = "categorical";
    } else if (colMeta.type && ["int", "float", "decimal", "numeric", "double", "real", "money", "number", "bigint", "smallint", "tinyint"].some(t => colMeta.type!.toLowerCase().includes(t))) {
      type = "numeric";
    } else if (colMeta.type && ["date", "time", "stamp"].some(t => colMeta.type!.toLowerCase().includes(t))) {
      type = "date";
    }

    if (isRange) {
      if (!condValMin.trim() || !condValMax.trim()) {
        alert("Please enter both Min and Max values.");
        return;
      }
    } else {
      if (!condVal.trim()) {
        alert("Please enter a value for the condition.");
        return;
      }
    }

    const newCondition: TableCondition = {
      columnName: condCol,
      operator: isRange ? "BETWEEN" : condOp,
      value: isRange ? "" : condVal,
      valueMin: isRange ? condValMin : undefined,
      valueMax: isRange ? condValMax : undefined,
      type,
      isRange,
    };

    setAppliedConditions(prev => [...prev, newCondition]);
    
    // Reset condition inputs for next add
    setCondCol("");
    setCondVal("");
    setCondValMin("");
    setCondValMax("");
    setIsRange(false);
    setCondOp("=");
  };

  const handleCreateManualWidget = async () => {
    if (!selectedTable) return;
    setManualGenerating(true);

    try {
      let res;
      if (widgetType === "data_table") {
        let finalConditions = [...appliedConditions];
        if (condCol) {
          const colMeta = getColumnsForTable(selectedTable).find(c => c.name === condCol);
          if (colMeta) {
            let type = "text";
            if (colMeta.is_categorical) {
              type = "categorical";
            } else if (colMeta.type && ["int", "float", "decimal", "numeric", "double", "real", "money", "number", "bigint", "smallint", "tinyint"].some(t => colMeta.type!.toLowerCase().includes(t))) {
              type = "numeric";
            } else if (colMeta.type && ["date", "time", "stamp"].some(t => colMeta.type!.toLowerCase().includes(t))) {
              type = "date";
            }

            let isValid = false;
            if (isRange) {
              if (condValMin.trim() && condValMax.trim()) {
                isValid = true;
              }
            } else {
              if (condVal.trim()) {
                isValid = true;
              }
            }

            const isAlreadyApplied = appliedConditions.some(c => 
              c.columnName === condCol && 
              c.operator === (isRange ? "BETWEEN" : condOp) && 
              (isRange ? (c.valueMin === condValMin && c.valueMax === condValMax) : c.value === condVal)
            );

            if (isValid && !isAlreadyApplied) {
              finalConditions.push({
                columnName: condCol,
                operator: isRange ? "BETWEEN" : condOp,
                value: isRange ? "" : condVal,
                valueMin: isRange ? condValMin : undefined,
                valueMax: isRange ? condValMax : undefined,
                type,
                isRange,
              });
            }
          }
        }

        res = await buildCustomTable(
          tableAggMode
            ? {
                db_id: dbId,
                db_type: dbType,
                schema_name: schemaName,
                table_name: selectedTable,
                columns: [],
                conditions: [],
                agg_mode: true,
                agg_col: tableAggCol,
                agg_func: tableAggFunc,
                agg_col_is_categorical: tableAggCol ? (eligibleColumns?.table_agg_categorical_eligible?.includes(tableAggCol) && !eligibleColumns?.table_agg_numeric_eligible?.includes(tableAggCol)) : false,
              }
            : {
                db_id: dbId,
                db_type: dbType,
                schema_name: schemaName,
                table_name: selectedTable,
                columns: selectedCols.length > 0 ? selectedCols : ["*"],
                conditions: finalConditions,
              }
        );
      } else {
        // Send selections to backend: LLM writes SQL → _execute_component renders it
        res = await buildWidget({
          db_id:       dbId,
          db_type:     dbType,
          schema_name: schemaName,
          widget_type: widgetType,
          table_name:  selectedTable,
          x_col:       selectedXCol,
          y_col:       selectedYCol || selectedValCol,
          agg:         selectedAgg,
          icon:        widgetType === "kpi_card" ? selectedIcon : undefined,
          interval:    widgetType === "histogram" ? histogramInterval : undefined,
        });
      }

      if (!res.success || !res.component) {
        console.error("[buildWidget/buildCustomTable] failed:", res.message);
        setManualGenerating(false);
        return;
      }

      // Use the id the backend assigned (or mint a stable one)
      const newId = res.component.id || `custom_${Date.now()}`;
      const newWidget: DashboardComponentResult = {
        ...res.component,
        id: newId,
        // Ensure the icon field is present for kpi_card widgets
        icon: res.component.icon ?? (widgetType === "kpi_card" ? selectedIcon : undefined),
      };

      setLocalComponents(prev => [...prev, newWidget]);
      setLocalSelectedIds(prev => {
        const next = new Set(prev);
        next.add(newId);
        return next;
      });

      // Reset conditions after creation
      setAppliedConditions([]);
      setCondCol("");
      setCondVal("");
      setCondValMin("");
      setCondValMax("");
      setIsRange(false);
    } catch (err) {
      console.error("[buildWidget] exception:", err);
    } finally {
      setManualGenerating(false);
    }
  };

  const parseAiResponse = (text: string) => {
    let clean = text.trim();
    if (clean.includes("```")) {
      const match = clean.match(/```(?:json)?\s*([\s\S]+?)\s*```/);
      if (match) clean = match[1];
    }
    try {
      const obj = JSON.parse(clean);
      return {
        sql: obj.sql || "",
        type: (obj.type || "kpi_card") as DashboardComponentType,
        title: obj.title || "AI Widget"
      };
    } catch {
      const sqlMatch = text.match(/(SELECT[\s\S]+)/i) || text.match(/(WITH[\s\S]+)/i);
      const sql = sqlMatch ? sqlMatch[1].trim() : "";
      
      let type: DashboardComponentType = "kpi_card";
      if (text.toLowerCase().includes("line_chart") || text.toLowerCase().includes("line chart")) {
        type = "line_chart";
      } else if (text.toLowerCase().includes("bar_chart") || text.toLowerCase().includes("bar chart")) {
        type = "bar_chart";
      } else if (text.toLowerCase().includes("donut_chart") || text.toLowerCase().includes("donut chart")) {
        type = "donut_chart";
      } else if (text.toLowerCase().includes("data_table") || text.toLowerCase().includes("data table") || text.toLowerCase().includes("table")) {
        type = "data_table";
      }

      let title = "AI Generated Widget";
      const titleMatch = text.match(/"title"\s*:\s*"([^"]+)"/);
      if (titleMatch) title = titleMatch[1];

      return { sql, type, title };
    }
  };

  const handleCreateAiWidget = async () => {
    if (!aiPrompt.trim()) return;
    setAiGenerating(true);
    setAiError("");
    
    try {
      const res = await generateCustomWidget({
        prompt: aiPrompt,
        db_id: dbId,
        db_type: dbType,
        schema_name: schemaName,
        org_id: orgId || "default",
      });

      if (!res.success || !res.widget) {
        throw new Error(res.message || "Failed to generate widget from AI.");
      }

      const parsed = res.widget;

      if (!parsed.sql) {
        throw new Error("AI did not return a valid SQL query.");
      }

      const newId = `custom_${Date.now()}`;
      const newWidget: DashboardComponentResult = {
        id: newId,
        type: parsed.type,
        title: parsed.title || "AI Widget",
        size: parsed.type === "kpi_card" ? "small" : "medium",
        kpi_value: 0,
        kpi_format: "number",
        icon: parsed.type === "kpi_card" ? "activity" : undefined,
        _sql: parsed.sql,
      };

      setLocalComponents(prev => [...prev, newWidget]);
      setLocalSelectedIds(prev => {
        const next = new Set(prev);
        next.add(newId);
        return next;
      });

      setAiPrompt("");

      setTimeout(() => {
        runQueryPreview(newId);
      }, 100);

    } catch (err) {
      console.error("AI KPI Generation failed:", err);
      setAiError(err instanceof Error ? err.message : "AI KPI Generation failed.");
    } finally {
      setAiGenerating(false);
    }
  };

  const toggleSelect = (id: string) => {
    setLocalSelectedIds(prev => {
      const next = new Set(prev);
      if (next.has(id)) {
        if (next.size <= 1) return prev;
        next.delete(id);
      } else {
        next.add(id);
      }
      return next;
    });
  };

  const handleTitleChange = (id: string, newTitle: string) => {
    setLocalComponents(prev => prev.map(c => c.id === id ? { ...c, title: newTitle } : c));
  };

  const handleTypeChange = (id: string, newType: DashboardComponentType) => {
    setLocalComponents(prev => prev.map(c => c.id === id ? { ...c, type: newType } : c));
  };

  const handleSizeChange = (id: string, newSize: DashboardComponentSize) => {
    setLocalComponents(prev => prev.map(c => c.id === id ? { ...c, size: newSize } : c));
  };

  const handleSqlChange = (id: string, newSql: string) => {
    setLocalComponents(prev => prev.map(c => c.id === id ? { ...c, _sql: newSql } : c));
  };

  const handleFormatChange = (id: string, format: "number" | "currency" | "percent" | "decimal") => {
    setLocalComponents(prev => prev.map(c => c.id === id ? { ...c, kpi_format: format } : c));
  };

  const handleIconChange = (id: string, iconName: string) => {
    setLocalComponents(prev => prev.map(c => c.id === id ? { ...c, icon: iconName } : c));
  };

  const runQueryPreview = async (id: string) => {
    const comp = localComponents.find(c => c.id === id);
    if (!comp) return;

    setRunningQueries(prev => ({ ...prev, [id]: true }));
    try {
      const res = await previewChart({
        db_id: dbId,
        db_type: dbType,
        schema_name: schemaName,
        component: comp,
        type: comp.type,
      });

      if (res.success && res.component) {
        setLocalComponents(prev =>
          prev.map(c =>
            c.id === id
              ? {
                  ...c,
                  kpi_value: res.component?.kpi_value,
                  kpi_format: res.component?.kpi_format,
                  plotly_html: res.component?.plotly_html,
                  table_data: res.component?.table_data,
                  table_columns: res.component?.table_columns,
                  error: null,
                }
              : c
          )
        );
      } else {
        setLocalComponents(prev =>
          prev.map(c =>
            c.id === id
              ? { ...c, error: res.message || "Failed to execute query." }
              : c
          )
        );
      }
    } catch (err) {
      setLocalComponents(prev =>
        prev.map(c =>
          c.id === id
            ? { ...c, error: String(err) }
            : c
        )
      );
    } finally {
      setRunningQueries(prev => ({ ...prev, [id]: false }));
    }
  };


  const handleDeleteWidget = (id: string) => {
    setLocalComponents(prev => prev.filter(c => c.id !== id));
    setLocalSelectedIds(prev => {
      const next = new Set(prev);
      next.delete(id);
      return next;
    });
    if (editingId === id) {
      setEditingId(null);
    }
  };

  const handleSave = () => {
    onSave(localSelectedIds, localComponents);
  };

  const kpisList = localComponents.filter(c => c.type === "kpi_card" && c.id.startsWith("custom_"));
  const chartsList = localComponents.filter(c => c.type !== "kpi_card" && c.type !== "data_table" && c.id.startsWith("custom_"));
  const tablesList = localComponents.filter(c => c.type === "data_table" && c.id.startsWith("custom_"));

  const selectedKpis = localComponents.filter(c => c.type === "kpi_card" && localSelectedIds.has(c.id) && c.id.startsWith("custom_"));
  const selectedChartsAndTables = localComponents.filter(c => c.type !== "kpi_card" && localSelectedIds.has(c.id) && c.id.startsWith("custom_"));

  return (
    <div
      onClick={onClose}
      style={{
        position: "fixed", top: 0, left: 0, right: 0, bottom: 0,
        background: "rgba(15,23,42,0.55)",
        backdropFilter: "blur(6px)",
        display: "flex", alignItems: "center", justifyContent: "center",
        zIndex: 1000,
        animation: "fadeIn 0.2s ease-out",
      }}
    >
      <div
        onClick={e => e.stopPropagation()}
        style={{
          background: "var(--card-bg, #ffffff)",
          border: "1px solid rgba(0,0,0,0.08)",
          borderRadius: 18,
          boxShadow: "0 24px 64px -8px rgba(0,0,0,0.22), 0 8px 24px -4px rgba(0,0,0,0.08)",
          width: "94%",
          maxWidth: 1200,
          height: "88vh",
          display: "flex",
          flexDirection: "column",
          overflow: "hidden",
          animation: "modalSlideIn 0.28s cubic-bezier(0.16,1,0.3,1)",
        }}
      >
        {/* Header */}
        <div style={{
          padding: "14px 20px 0",
          borderBottom: "1px solid rgba(0,0,0,0.06)",
          display: "flex", justifyContent: "space-between", alignItems: "flex-end",
          flexShrink: 0,
        }}>
          <div style={{ display: "flex", flexDirection: "column", gap: 10 }}>
            <span style={{ fontSize: "0.95rem", fontWeight: 700, color: "var(--foreground)" }}>
              Configure &amp; Customize Dashboard Widgets
            </span>
            {/* Tabs */}
            <div style={{ display: "flex", gap: 0 }}>
              {(["customize", "rejected"] as const).map(tab => {
                // Count only rejections whose component still exists in the current dashboard.
                // kpiReviews can contain stale entries from a previous generation, so a raw
                // Object.values().filter() count diverges from the list which cross-references
                // against components[].
                const rejectedCount = localComponents.filter(
                  c => kpiReviews[c.id]?.status === "rejected"
                ).length;
                const isActive = activeTab === tab;
                return (
                  <button
                    key={tab}
                    onClick={() => setActiveTab(tab)}
                    style={{
                      fontSize: "0.74rem", fontWeight: 600,
                      padding: "6px 14px",
                      border: "none", borderBottom: isActive ? "2px solid var(--primary)" : "2px solid transparent",
                      background: "transparent",
                      color: isActive ? "var(--primary)" : "var(--muted)",
                      cursor: "pointer", transition: "all 0.15s",
                      display: "flex", alignItems: "center", gap: 5,
                    }}
                  >
                    {tab === "customize" ? (
                      <><Settings size={12} /> Customize</>
                    ) : (
                      <>
                        <XCircle size={12} />
                        Rejected
                        {rejectedCount > 0 && (
                          <span style={{
                            fontSize: "0.6rem", fontWeight: 700,
                            background: isActive ? "rgba(220,38,38,0.12)" : "rgba(0,0,0,0.07)",
                            color: isActive ? "#dc2626" : "var(--muted)",
                            borderRadius: 99, padding: "1px 5px",
                          }}>
                            {rejectedCount}
                          </span>
                        )}
                      </>
                    )}
                  </button>
                );
              })}
            </div>
          </div>
          <div style={{ display: "flex", alignItems: "center", gap: 8, marginBottom: 8 }}>
            {onToggleReviewMode && (
              <div style={{ display: "flex", alignItems: "center", gap: 7 }}>
                <span style={{
                  fontSize: "0.72rem", fontWeight: 600,
                  color: reviewMode ? "#d97706" : "var(--muted)",
                  transition: "color 0.15s",
                }}>
                  Review Mode
                </span>
                {/* Toggle switch */}
                <div
                  onClick={onToggleReviewMode}
                  title={reviewMode ? "Turn off review mode" : "Turn on review mode"}
                  style={{
                    width: 34, height: 18, borderRadius: 99, cursor: "pointer",
                    background: reviewMode ? "#f59e0b" : "rgba(0,0,0,0.15)",
                    position: "relative", flexShrink: 0,
                    transition: "background 0.2s",
                  }}
                >
                  <span style={{
                    position: "absolute",
                    top: 2, left: reviewMode ? 18 : 2,
                    width: 14, height: 14, borderRadius: "50%",
                    background: "#fff",
                    boxShadow: "0 1px 3px rgba(0,0,0,0.2)",
                    transition: "left 0.2s",
                  }} />
                </div>
              </div>
            )}
            <button
              onClick={onClose}
              style={{
                background: "rgba(0,0,0,0.05)", border: "none", borderRadius: "50%",
                width: 28, height: 28, cursor: "pointer",
                display: "flex", alignItems: "center", justifyContent: "center",
                color: "var(--muted)", transition: "background 0.15s",
              }}
            >
              <X size={14} />
            </button>
          </div>
        </div>

        {/* Rejected tab body */}
        {activeTab === "rejected" && (
          <div style={{ flex: 1, display: "flex", overflow: "hidden", minHeight: 0 }}>
            <RejectedKpiTab
              components={localComponents}
              kpiReviews={kpiReviews}
              onRestore={onRestoreKpi ?? (() => {})}
            />
          </div>
        )}

        {/* Body Split layout — customize tab */}
        {activeTab === "customize" && (
        <div style={{ flex: 1, display: "flex", overflow: "hidden", minHeight: 0 }}>
          {/* Left panel: selection & editing */}
          <div style={{
            width: 380,
            flexShrink: 0,
            borderRight: "1px solid rgba(0,0,0,0.08)",
            background: "#f8f9fb",
            display: "flex",
            flexDirection: "column",
            overflowY: "auto",
            padding: "16px",
            gap: 16,
          }}>
            {/* 1. Design KPI with AI Section (Hidden for now) */}
            {/*
            <div style={{
              background: "linear-gradient(135deg, #4f46e5 0%, #3730a3 100%)",
              borderRadius: 14,
              padding: "16px",
              color: "#ffffff",
              boxShadow: "0 4px 20px rgba(79, 70, 229, 0.15)",
              display: "flex",
              flexDirection: "column",
              gap: 12,
              position: "relative",
              overflow: "hidden",
            }}>
              <div style={{
                position: "absolute",
                top: "-20%",
                right: "-20%",
                width: "80px",
                height: "80px",
                background: "rgba(255,255,255,0.12)",
                borderRadius: "50%",
                filter: "blur(20px)",
                pointerEvents: "none"
              }} />

              <div style={{ display: "flex", alignItems: "center", gap: 8 }}>
                <Sparkles size={16} style={{ color: "#a5b4fc" }} />
                <span style={{ fontSize: "0.85rem", fontWeight: 700, letterSpacing: "0.02em" }}>Create KPI with AI</span>
              </div>
              <p style={{ fontSize: "0.72rem", color: "#c7d2fe", margin: 0, lineHeight: 1.4 }}>
                Describe what you want to visualize, and AI will write the SQL and configure the widget in the background.
              </p>
              
              <textarea
                value={aiPrompt}
                onChange={e => setAiPrompt(e.target.value)}
                placeholder="e.g., Show me average purchase value by region for the last 6 months as a line chart"
                style={{
                  width: "100%",
                  height: "72px",
                  borderRadius: 8,
                  border: "1px solid rgba(255,255,255,0.2)",
                  background: "rgba(255,255,255,0.1)",
                  color: "#ffffff",
                  fontSize: "0.75rem",
                  padding: "8px 10px",
                  resize: "none",
                  outline: "none",
                  fontFamily: "inherit",
                }}
                disabled={aiGenerating}
              />

              {aiError && (
                <div style={{ fontSize: "0.7rem", color: "#fca5a5", background: "rgba(220,38,38,0.2)", padding: "6px 10px", borderRadius: 6 }}>
                  {aiError}
                </div>
              )}

              <button
                onClick={handleCreateAiWidget}
                disabled={aiGenerating || !aiPrompt.trim()}
                style={{
                  width: "100%",
                  padding: "8px 12px",
                  borderRadius: 8,
                  border: "none",
                  background: "#ffffff",
                  color: "#4f46e5",
                  fontWeight: 700,
                  fontSize: "0.76rem",
                  cursor: aiGenerating || !aiPrompt.trim() ? "not-allowed" : "pointer",
                  display: "flex",
                  alignItems: "center",
                  justifyContent: "center",
                  gap: 6,
                  opacity: aiGenerating || !aiPrompt.trim() ? 0.7 : 1,
                  transition: "all 0.2s ease",
                  boxShadow: "0 2px 8px rgba(0,0,0,0.1)",
                }}
              >
                {aiGenerating ? (
                  <>
                    <Loader2 size={13} className="spin" /> Designing Widget...
                  </>
                ) : (
                  <>
                    <Wand2 size={13} /> Design Widget
                  </>
                )}
              </button>
            </div>
            */}

            {/* 2. Manual Schema Builder Section */}
            <div style={{
              background: "#ffffff",
              border: "1px solid rgba(0,0,0,0.06)",
              borderRadius: 14,
              padding: "16px",
              boxShadow: "var(--shadow-sm)",
              display: "flex",
              flexDirection: "column",
              gap: 12,
            }}>
              <div style={{ display: "flex", alignItems: "center", gap: 8, borderBottom: "1px solid rgba(0,0,0,0.05)", paddingBottom: 8 }}>
                <Database size={15} style={{ color: "var(--primary)" }} />
                <span style={{ fontSize: "0.85rem", fontWeight: 700, color: "var(--foreground)" }}>Manual Widget Builder</span>
              </div>

              {/* Step 1: Widget Type */}
              <div style={{ display: "flex", flexDirection: "column", gap: 4 }}>
                <label style={{ fontSize: "0.7rem", fontWeight: 600, color: "var(--muted)" }}>1. Select Widget Type</label>
                <select
                  value={widgetType}
                  onChange={e => {
                    const type = e.target.value as DashboardComponentType;
                    setWidgetType(type);
                    setSelectedValCol("");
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
                  }}
                  style={{
                    width: "100%",
                    padding: "7px 10px",
                    borderRadius: 8,
                    border: "1px solid var(--input-border, #cbd5e1)",
                    background: "var(--input-bg, #ffffff)",
                    fontSize: "0.75rem",
                    outline: "none",
                    fontFamily: "inherit",
                    fontWeight: 600,
                  }}
                >
                  <option value="kpi_card">KPI Card (Single Value)</option>
                  <option value="line_chart">Line Chart</option>
                  <option value="bar_chart">Bar Chart</option>
                  <option value="donut_chart">Donut/Pie Chart</option>
                  <option value="data_table">Data Table</option>
                  <option value="histogram">Histogram</option>
                </select>
              </div>

              {/* Step 2: Target Table */}
              <div style={{ display: "flex", flexDirection: "column", gap: 4 }}>
                <label style={{ fontSize: "0.7rem", fontWeight: 600, color: "var(--muted)" }}>2. Select Table</label>
                {schemaLoading ? (
                  <div style={{ fontSize: "0.72rem", color: "var(--muted)", display: "flex", alignItems: "center", gap: 5 }}>
                    <Loader2 size={12} className="spin" /> Loading tables...
                  </div>
                ) : (
                  <select
                    value={selectedTable}
                    onChange={e => {
                      setSelectedTable(e.target.value);
                      setSelectedValCol("");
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
                    }}
                    style={{
                      width: "100%",
                      padding: "7px 10px",
                      borderRadius: 8,
                      border: "1px solid var(--input-border, #cbd5e1)",
                      background: "var(--input-bg, #ffffff)",
                      fontSize: "0.75rem",
                      outline: "none",
                      fontFamily: "inherit",
                    }}
                  >
                    <option value="">-- Choose a table --</option>
                    {schemaTables.map(t => (
                      <option key={t.table_name} value={t.table_name}>{t.table_name}</option>
                    ))}
                  </select>
                )}
              </div>

              {/* Step 3: Column Mapping based on Widget Type */}
              {selectedTable && (
                <div style={{ display: "flex", flexDirection: "column", gap: 10, background: "rgba(0,0,0,0.02)", padding: "10px", borderRadius: 8 }}>
                  <span style={{ fontSize: "0.7rem", fontWeight: 700, color: "var(--primary)", textTransform: "uppercase" }}>Configure Columns</span>

                  {widgetType === "kpi_card" && (
                    <>
                      <div style={{ display: "flex", flexDirection: "column", gap: 4 }}>
                        <label style={{ fontSize: "0.68rem", fontWeight: 600, color: "var(--muted)" }}>Aggregation Function</label>
                        <select
                          value={selectedAgg}
                          onChange={e => setSelectedAgg(e.target.value)}
                          style={{ width: "100%", padding: "6px 8px", borderRadius: 6, border: "1px solid #cbd5e1", fontSize: "0.72rem" }}
                        >
                          <option value="COUNT">COUNT (Total items)</option>
                          <option value="SUM">SUM (Total value)</option>
                          <option value="AVG">AVG (Average value)</option>
                          <option value="MIN">MIN (Minimum value)</option>
                          <option value="MAX">MAX (Maximum value)</option>
                        </select>
                      </div>

                      <div style={{ display: "flex", flexDirection: "column", gap: 4 }}>
                        <label style={{ fontSize: "0.68rem", fontWeight: 600, color: "var(--muted)" }}>Value Column</label>
                        <select
                          value={selectedValCol}
                          onChange={e => setSelectedValCol(e.target.value)}
                          style={{ width: "100%", padding: "6px 8px", borderRadius: 6, border: "1px solid #cbd5e1", fontSize: "0.72rem" }}
                        >
                          <option value="*">All Columns (*)</option>
                          {getKpiValCols().map(c => (
                            <option key={c.name} value={c.name}>{c.name} ({c.type || "unknown"})</option>
                          ))}
                        </select>
                      </div>

                      <div style={{ display: "flex", flexDirection: "column", gap: 4 }}>
                        <label style={{ fontSize: "0.68rem", fontWeight: 600, color: "var(--muted)" }}>Select Icon</label>
                        <div style={{ position: "relative" }}>
                          <button
                            type="button"
                            onClick={() => setShowIconPicker(!showIconPicker)}
                            style={{
                              display: "flex",
                              alignItems: "center",
                              gap: 8,
                              width: "100%",
                              padding: "6px 8px",
                              borderRadius: 6,
                              border: "1px solid #cbd5e1",
                              background: "#fff",
                              fontSize: "0.72rem",
                              cursor: "pointer",
                              textAlign: "left",
                              justifyContent: "space-between",
                            }}
                          >
                            <div style={{ display: "flex", alignItems: "center", gap: 8 }}>
                              <span style={{
                                display: "inline-block",
                                width: 14, height: 14,
                                backgroundColor: "var(--primary, #6366f1)",
                                mask: `url(/kpi/${(iconMap as Record<string, string>)[selectedIcon]}) no-repeat center / contain`,
                                WebkitMask: `url(/kpi/${(iconMap as Record<string, string>)[selectedIcon]}) no-repeat center / contain`
                              }} />
                              <span style={{ textTransform: "capitalize" }}>{selectedIcon.replace("-", " ")}</span>
                            </div>
                            <span style={{ fontSize: "0.6rem", color: "var(--muted)" }}>▼</span>
                          </button>

                          {showIconPicker && (
                            <div style={{
                              position: "absolute",
                              top: "100%",
                              left: 0,
                              right: 0,
                              zIndex: 50,
                              marginTop: 4,
                              maxHeight: 220,
                              overflowY: "auto",
                              background: "#fff",
                              border: "1px solid #cbd5e1",
                              borderRadius: 8,
                              boxShadow: "0 10px 15px -3px rgba(0, 0, 0, 0.1), 0 4px 6px -2px rgba(0, 0, 0, 0.05)",
                              padding: "8px 10px",
                              display: "flex",
                              flexDirection: "column",
                              gap: 10,
                            }}>
                              {Object.entries(groupedIcons).map(([cat, icons]) => (
                                <div key={cat} style={{ display: "flex", flexDirection: "column", gap: 4 }}>
                                  <div style={{ fontSize: "0.58rem", fontWeight: 700, color: "var(--muted)", textTransform: "uppercase", letterSpacing: "0.05em", borderBottom: "1px solid rgba(0,0,0,0.04)", paddingBottom: 2 }}>
                                    {cat}
                                  </div>
                                  <div style={{ display: "grid", gridTemplateColumns: "repeat(6, 1fr)", gap: 4 }}>
                                    {icons.map(iconName => {
                                      const isSelected = selectedIcon === iconName;
                                      return (
                                        <button
                                          key={iconName}
                                          type="button"
                                          title={iconName}
                                          onClick={() => {
                                            setSelectedIcon(iconName);
                                            setShowIconPicker(false);
                                          }}
                                          style={{
                                            display: "flex",
                                            alignItems: "center",
                                            justifyContent: "center",
                                            padding: 6,
                                            borderRadius: 4,
                                            border: isSelected ? "1px solid var(--primary, #6366f1)" : "1px solid transparent",
                                            background: isSelected ? "rgba(99,102,241,0.08)" : "transparent",
                                            color: isSelected ? "var(--primary, #6366f1)" : "#475569",
                                            cursor: "pointer",
                                            transition: "background 0.15s",
                                          }}
                                        >
                                          <span style={{
                                            display: "inline-block",
                                            width: 14, height: 14,
                                            backgroundColor: "currentColor",
                                            mask: `url(/kpi/${(iconMap as Record<string, string>)[iconName]}) no-repeat center / contain`,
                                            WebkitMask: `url(/kpi/${(iconMap as Record<string, string>)[iconName]}) no-repeat center / contain`
                                          }} />
                                        </button>
                                      );
                                    })}
                                  </div>
                                </div>
                              ))}
                            </div>
                          )}
                        </div>
                      </div>
                    </>
                  )}

                  {(widgetType === "line_chart" || widgetType === "bar_chart" || widgetType === "donut_chart") && (
                    <>
                      <div style={{ display: "flex", flexDirection: "column", gap: 4 }}>
                        <label style={{ fontSize: "0.68rem", fontWeight: 600, color: "var(--muted)" }}>
                          {widgetType === "donut_chart" ? "Label Column (Category)" : "Label Column (X-Axis/Category)"}
                        </label>
                        <select
                          value={selectedXCol}
                          onChange={e => setSelectedXCol(e.target.value)}
                          style={{ width: "100%", padding: "6px 8px", borderRadius: 6, border: "1px solid #cbd5e1", fontSize: "0.72rem" }}
                        >
                          <option value="">-- Select Column --</option>
                          {getXCols().map(c => (
                            <option key={c.name} value={c.name}>{c.name}</option>
                          ))}
                        </select>
                      </div>

                      <div style={{ display: "flex", flexDirection: "column", gap: 4 }}>
                        <label style={{ fontSize: "0.68rem", fontWeight: 600, color: "var(--muted)" }}>
                          {widgetType === "donut_chart" ? "Value Column (Metric)" : "Value Column (Y-Axis/Metric)"}
                        </label>
                        <select
                          value={selectedYCol}
                          onChange={e => setSelectedYCol(e.target.value)}
                          style={{ width: "100%", padding: "6px 8px", borderRadius: 6, border: "1px solid #cbd5e1", fontSize: "0.72rem" }}
                        >
                          <option value="*">Count (*)</option>
                          {getYCols().map(c => (
                            <option key={c.name} value={c.name}>{c.name}</option>
                          ))}
                        </select>
                      </div>

                      {selectedYCol && selectedYCol !== "*" && (
                        <div style={{ display: "flex", flexDirection: "column", gap: 4 }}>
                          <label style={{ fontSize: "0.68rem", fontWeight: 600, color: "var(--muted)" }}>Aggregation Function</label>
                          <select
                            value={selectedAgg}
                            onChange={e => setSelectedAgg(e.target.value)}
                            style={{ width: "100%", padding: "6px 8px", borderRadius: 6, border: "1px solid #cbd5e1", fontSize: "0.72rem" }}
                          >
                            <option value="COUNT">COUNT (Unique occurrences)</option>
                            <option value="SUM">SUM (Total sum)</option>
                            <option value="AVG">AVG (Average)</option>
                            <option value="MIN">MIN (Minimum)</option>
                            <option value="MAX">MAX (Maximum)</option>
                          </select>
                        </div>
                      )}
                    </>
                  )}

                  {widgetType === "histogram" && (
                    <>
                      <div style={{ display: "flex", flexDirection: "column", gap: 4 }}>
                        <label style={{ fontSize: "0.68rem", fontWeight: 600, color: "var(--muted)" }}>
                          Numeric Column (X-Axis)
                        </label>
                        <select
                          value={selectedXCol}
                          onChange={e => setSelectedXCol(e.target.value)}
                          style={{ width: "100%", padding: "6px 8px", borderRadius: 6, border: "1px solid #cbd5e1", fontSize: "0.72rem" }}
                        >
                          <option value="">-- Select Numeric Column --</option>
                          {(eligibleColumns?.table_agg_numeric_eligible ?? getColumnsForTable(selectedTable).map(c => c.name)).map(c => (
                            <option key={c} value={c}>{c}</option>
                          ))}
                        </select>
                      </div>

                      <div style={{ display: "flex", flexDirection: "column", gap: 4 }}>
                        <label style={{ fontSize: "0.68rem", fontWeight: 600, color: "var(--muted)" }}>
                          Interval Range (Bin Size)
                        </label>
                        <input
                          type="number"
                          min="1"
                          step="any"
                          value={histogramInterval}
                          onChange={e => setHistogramInterval(e.target.value)}
                          style={{ width: "100%", padding: "6px 8px", borderRadius: 6, border: "1px solid #cbd5e1", fontSize: "0.72rem" }}
                          placeholder="e.g. 5 or 10"
                        />
                      </div>
                    </>
                  )}

                  {widgetType === "data_table" && (
                    <div style={{ display: "flex", flexDirection: "column", gap: 6 }}>

                      {/* ── Aggregation Toggle ───────────────────────────── */}
                      <div style={{
                        display: "flex",
                        alignItems: "center",
                        justifyContent: "space-between",
                        padding: "8px 12px",
                        borderRadius: 8,
                        background: tableAggMode ? "rgba(99,102,241,0.08)" : "rgba(0,0,0,0.03)",
                        border: `1px solid ${tableAggMode ? "rgba(99,102,241,0.25)" : "rgba(0,0,0,0.07)"}`,
                        cursor: "pointer",
                        transition: "all 0.2s",
                      }}
                        onClick={() => {
                          setTableAggMode(prev => !prev);
                          setTableAggCol("");
                          setTableAggFunc("COUNT");
                          setSelectedCols([]);
                          setAppliedConditions([]);
                        }}
                      >
                        <span style={{ fontSize: "0.72rem", fontWeight: 700, color: tableAggMode ? "var(--primary, #6366f1)" : "var(--muted)", letterSpacing: "0.03em" }}>
                          Σ Aggregation Mode
                        </span>
                        <div style={{
                          width: 34, height: 18,
                          borderRadius: 9,
                          background: tableAggMode ? "var(--primary, #6366f1)" : "#cbd5e1",
                          position: "relative",
                          transition: "background 0.2s",
                          flexShrink: 0,
                        }}>
                          <div style={{
                            position: "absolute",
                            top: 2, left: tableAggMode ? 16 : 2,
                            width: 14, height: 14,
                            borderRadius: "50%",
                            background: "#fff",
                            boxShadow: "0 1px 3px rgba(0,0,0,0.25)",
                            transition: "left 0.2s",
                          }} />
                        </div>
                      </div>

                      {/* ── Aggregation Mode UI ───────────────────────────── */}
                      {tableAggMode ? (() => {
                        const numericCols = eligibleColumns?.table_agg_numeric_eligible ?? [];
                        const categoricalCols = eligibleColumns?.table_agg_categorical_eligible ?? [];
                        // A column is considered purely categorical if it's in categorical list but NOT in numeric
                        const isCategoricalCol = tableAggCol
                          ? categoricalCols.includes(tableAggCol) && !numericCols.includes(tableAggCol)
                          : false;
                        const CATEGORICAL_FUNCS = ["COUNT", "COUNT DISTINCT", "MODE"];
                        const NUMERIC_FUNCS = ["COUNT", "COUNT DISTINCT", "SUM", "AVG", "MIN", "MAX", "PRODUCT"];
                        return (
                          <div style={{ display: "flex", flexDirection: "column", gap: 8, padding: "6px 0" }}>

                            {/* Aggregation Function dropdown — shown FIRST so user picks func before col */}
                            <div style={{ display: "flex", flexDirection: "column", gap: 4 }}>
                              <label style={{ fontSize: "0.68rem", fontWeight: 600, color: "var(--muted)" }}>
                                Aggregation Function
                              </label>
                              <select
                                value={tableAggFunc}
                                onChange={e => {
                                  const newFunc = e.target.value;
                                  setTableAggFunc(newFunc);
                                  // If current col is categorical and new func is not valid for it, reset col
                                  if (isCategoricalCol && !CATEGORICAL_FUNCS.includes(newFunc)) {
                                    setTableAggCol("");
                                  }
                                }}
                                style={{ width: "100%", padding: "6px 8px", borderRadius: 6, border: "1px solid #cbd5e1", fontSize: "0.72rem", outline: "none" }}
                              >
                                {isCategoricalCol ? (
                                  // Categorical column selected — restrict to COUNT, COUNT DISTINCT, MODE
                                  <>
                                    <option value="COUNT">COUNT — frequency per category</option>
                                    <option value="COUNT DISTINCT">COUNT DISTINCT — unique count</option>
                                    <option value="MODE">MODE — most frequent value</option>
                                  </>
                                ) : (
                                  // Numeric column selected (or none yet) — show all functions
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

                            {/* Column dropdown */}
                            <div style={{ display: "flex", flexDirection: "column", gap: 4 }}>
                              <label style={{ fontSize: "0.68rem", fontWeight: 600, color: "var(--muted)" }}>Select Column</label>
                              <select
                                value={tableAggCol}
                                onChange={e => {
                                  const newCol = e.target.value;
                                  const newColIsCategorical = newCol
                                    ? categoricalCols.includes(newCol) && !numericCols.includes(newCol)
                                    : false;
                                  setTableAggCol(newCol);
                                  // Auto-reset func if switching from numeric → categorical and func is not valid
                                  if (newColIsCategorical && !CATEGORICAL_FUNCS.includes(tableAggFunc)) {
                                    setTableAggFunc("COUNT");
                                  }
                                }}
                                style={{ width: "100%", padding: "6px 8px", borderRadius: 6, border: "1px solid #cbd5e1", fontSize: "0.72rem", outline: "none" }}
                              >
                                <option value="">-- Choose Column --</option>
                                {numericCols.length > 0 && (
                                  <optgroup label="📊 Numeric Columns">
                                    {numericCols.map(name => (
                                      <option key={name} value={name}>{name}</option>
                                    ))}
                                  </optgroup>
                                )}
                                {/* Categorical cols only shown if func supports them */}
                                {(tableAggFunc === "COUNT" || tableAggFunc === "COUNT DISTINCT" || tableAggFunc === "MODE") && categoricalCols.length > 0 && (
                                  <optgroup label="🏷 Categorical Columns">
                                    {categoricalCols.map(name => (
                                      <option key={name} value={name}>{name}</option>
                                    ))}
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
                        );
                      })() : (
                        /* ── Normal Mode: Configure Columns + Where Conditions ─── */
                        <>

                      <label style={{ fontSize: "0.68rem", fontWeight: 600, color: "var(--muted)" }}>Select Columns to Display</label>
                      <div style={{
                        maxHeight: "120px",
                        overflowY: "auto",
                        border: "1px solid #cbd5e1",
                        borderRadius: 6,
                        background: "#fff",
                        padding: "6px 10px",
                        display: "flex",
                        flexDirection: "column",
                        gap: 5,
                      }}>
                        {getTableCols().map(c => {
                          const isChecked = selectedCols.includes(c.name);
                          return (
                            <label key={c.name} style={{ display: "flex", alignItems: "center", gap: 6, fontSize: "0.7rem", cursor: "pointer" }}>
                              <input
                                type="checkbox"
                                checked={isChecked}
                                onChange={() => {
                                  setSelectedCols(prev =>
                                    isChecked ? prev.filter(col => col !== c.name) : [...prev, c.name]
                                  );
                                }}
                              />
                              <span style={{ fontFamily: "monospace" }}>{c.name}</span>
                            </label>
                          );
                        })}
                      </div>

                      {/* Condition Builder UI */}
                      <div style={{ display: "flex", flexDirection: "column", gap: 10, marginTop: 10, borderTop: "1px solid rgba(0,0,0,0.06)", paddingTop: 10 }}>
                        <span style={{ fontSize: "0.7rem", fontWeight: 700, color: "var(--primary)", textTransform: "uppercase" }}>Configure Where Conditions</span>
                        
                        <div style={{ display: "flex", flexDirection: "column", gap: 4 }}>
                          <label style={{ fontSize: "0.68rem", fontWeight: 600, color: "var(--muted)" }}>Select Column</label>
                          <select
                            value={condCol}
                            onChange={e => {
                              setCondCol(e.target.value);
                              setCondVal("");
                              setCondValMin("");
                              setCondValMax("");
                              setIsRange(false);
                              setCondOp("=");
                            }}
                            style={{ width: "100%", padding: "6px 8px", borderRadius: 6, border: "1px solid #cbd5e1", fontSize: "0.72rem", outline: "none" }}
                          >
                            <option value="">-- Choose Column --</option>
                            {getColumnsForTable(selectedTable)
                              .filter(c => isValidColumnName(c.name))
                              .map(c => (
                                <option key={c.name} value={c.name}>{c.name}</option>
                              ))}
                          </select>
                        </div>

                        {condCol && (() => {
                          const colMeta = getColumnsForTable(selectedTable).find(c => c.name === condCol);
                          if (!colMeta) return null;
                          
                          const isCategorical = colMeta.is_categorical === true;
                          const isNumeric = !isCategorical && colMeta.type && ["int", "float", "decimal", "numeric", "double", "real", "money", "number", "bigint", "smallint", "tinyint"].some(t => colMeta.type!.toLowerCase().includes(t));
                          const isDate = !isCategorical && colMeta.type && ["date", "time", "stamp"].some(t => colMeta.type!.toLowerCase().includes(t));

                          return (
                            <div style={{ display: "flex", flexDirection: "column", gap: 8 }}>
                              {isCategorical && (
                                <div style={{ display: "flex", gap: 6 }}>
                                  <div style={{ flex: 1, display: "flex", flexDirection: "column", gap: 4 }}>
                                    <label style={{ fontSize: "0.65rem", fontWeight: 600, color: "var(--muted)" }}>Condition</label>
                                    <select
                                      value={condOp}
                                      onChange={e => setCondOp(e.target.value)}
                                      style={{ width: "100%", padding: "6px 8px", borderRadius: 6, border: "1px solid #cbd5e1", fontSize: "0.72rem", outline: "none" }}
                                    >
                                      <option value="=">=</option>
                                      <option value="!=">!=</option>
                                    </select>
                                  </div>
                                  <div style={{ flex: 2, display: "flex", flexDirection: "column", gap: 4 }}>
                                    <label style={{ fontSize: "0.65rem", fontWeight: 600, color: "var(--muted)" }}>Value</label>
                                    <select
                                      value={condVal}
                                      onChange={e => setCondVal(e.target.value)}
                                      style={{ width: "100%", padding: "6px 8px", borderRadius: 6, border: "1px solid #cbd5e1", fontSize: "0.72rem", outline: "none" }}
                                    >
                                      <option value="">-- Choose Category --</option>
                                      {colMeta.unique_values?.map(val => (
                                        <option key={val} value={val}>{val}</option>
                                      ))}
                                    </select>
                                  </div>
                                </div>
                              )}

                              {isNumeric && (
                                <>
                                  <div style={{ display: "flex", alignItems: "center", gap: 8, marginTop: 2 }}>
                                    <input
                                      type="checkbox"
                                      id="isRangeToggle"
                                      checked={isRange}
                                      onChange={e => {
                                        setIsRange(e.target.checked);
                                        setCondVal("");
                                        setCondValMin("");
                                        setCondValMax("");
                                      }}
                                      style={{ width: 13, height: 13, cursor: "pointer" }}
                                    />
                                    <label htmlFor="isRangeToggle" style={{ fontSize: "0.68rem", fontWeight: 600, cursor: "pointer", color: "var(--foreground)", userSelect: "none" }}>
                                      Range Option (Min &amp; Max)
                                    </label>
                                  </div>

                                  {isRange ? (
                                    <div style={{ display: "flex", gap: 6 }}>
                                      <div style={{ flex: 1, display: "flex", flexDirection: "column", gap: 4 }}>
                                        <label style={{ fontSize: "0.65rem", fontWeight: 600, color: "var(--muted)" }}>Min Value</label>
                                        <input
                                          type="number"
                                          value={condValMin}
                                          onChange={e => setCondValMin(e.target.value)}
                                          placeholder={colMeta.min_value !== undefined ? `Min: ${colMeta.min_value}` : "Minimum"}
                                          style={{ width: "100%", padding: "6px 8px", borderRadius: 6, border: "1px solid #cbd5e1", fontSize: "0.72rem", outline: "none" }}
                                        />
                                      </div>
                                      <div style={{ flex: 1, display: "flex", flexDirection: "column", gap: 4 }}>
                                        <label style={{ fontSize: "0.65rem", fontWeight: 600, color: "var(--muted)" }}>Max Value</label>
                                        <input
                                          type="number"
                                          value={condValMax}
                                          onChange={e => setCondValMax(e.target.value)}
                                          placeholder={colMeta.max_value !== undefined ? `Max: ${colMeta.max_value}` : "Maximum"}
                                          style={{ width: "100%", padding: "6px 8px", borderRadius: 6, border: "1px solid #cbd5e1", fontSize: "0.72rem", outline: "none" }}
                                        />
                                      </div>
                                    </div>
                                  ) : (
                                    <div style={{ display: "flex", gap: 6 }}>
                                      <div style={{ flex: 1, display: "flex", flexDirection: "column", gap: 4 }}>
                                        <label style={{ fontSize: "0.65rem", fontWeight: 600, color: "var(--muted)" }}>Condition</label>
                                        <select
                                          value={condOp}
                                          onChange={e => setCondOp(e.target.value)}
                                          style={{ width: "100%", padding: "6px 8px", borderRadius: 6, border: "1px solid #cbd5e1", fontSize: "0.72rem", outline: "none" }}
                                        >
                                          <option value="=">=</option>
                                          <option value="<">&lt;</option>
                                          <option value=">">&gt;</option>
                                          <option value="<=">&lt;=</option>
                                          <option value=">=">&gt;=</option>
                                          <option value="!=">!=</option>
                                        </select>
                                      </div>
                                      <div style={{ flex: 2, display: "flex", flexDirection: "column", gap: 4 }}>
                                        <label style={{ fontSize: "0.65rem", fontWeight: 600, color: "var(--muted)" }}>Value</label>
                                        <input
                                          type="number"
                                          value={condVal}
                                          onChange={e => setCondVal(e.target.value)}
                                          placeholder={
                                            colMeta.min_value !== undefined && colMeta.max_value !== undefined
                                              ? `Min: ${colMeta.min_value}, Max: ${colMeta.max_value}`
                                              : "Enter value"
                                          }
                                          style={{ width: "100%", padding: "6px 8px", borderRadius: 6, border: "1px solid #cbd5e1", fontSize: "0.72rem", outline: "none" }}
                                        />
                                      </div>
                                    </div>
                                  )}
                                </>
                              )}

                              {isDate && (
                                <>
                                  <div style={{ display: "flex", alignItems: "center", gap: 8, marginTop: 2 }}>
                                    <input
                                      type="checkbox"
                                      id="isDateRangeToggle"
                                      checked={isRange}
                                      onChange={e => {
                                        setIsRange(e.target.checked);
                                        setCondVal("");
                                        setCondValMin("");
                                        setCondValMax("");
                                      }}
                                      style={{ width: 13, height: 13, cursor: "pointer" }}
                                    />
                                    <label htmlFor="isDateRangeToggle" style={{ fontSize: "0.68rem", fontWeight: 600, cursor: "pointer", color: "var(--foreground)", userSelect: "none" }}>
                                      Range Option (Min &amp; Max)
                                    </label>
                                  </div>

                                  {isRange ? (
                                    <div style={{ display: "flex", gap: 6 }}>
                                      <div style={{ flex: 1, display: "flex", flexDirection: "column", gap: 4 }}>
                                        <label style={{ fontSize: "0.65rem", fontWeight: 600, color: "var(--muted)" }}>Min Date/Time</label>
                                        <input
                                          type={colMeta.type?.toLowerCase().includes("time") || colMeta.type?.toLowerCase().includes("stamp") ? "datetime-local" : "date"}
                                          value={condValMin}
                                          onChange={e => setCondValMin(e.target.value)}
                                          style={{ width: "100%", padding: "6px 8px", borderRadius: 6, border: "1px solid #cbd5e1", fontSize: "0.72rem", outline: "none" }}
                                        />
                                        {colMeta.first_date && (
                                          <span style={{ fontSize: "0.58rem", color: "var(--muted)" }}>Min: {colMeta.first_date.slice(0, 16)}</span>
                                        )}
                                      </div>
                                      <div style={{ flex: 1, display: "flex", flexDirection: "column", gap: 4 }}>
                                        <label style={{ fontSize: "0.65rem", fontWeight: 600, color: "var(--muted)" }}>Max Date/Time</label>
                                        <input
                                          type={colMeta.type?.toLowerCase().includes("time") || colMeta.type?.toLowerCase().includes("stamp") ? "datetime-local" : "date"}
                                          value={condValMax}
                                          onChange={e => setCondValMax(e.target.value)}
                                          style={{ width: "100%", padding: "6px 8px", borderRadius: 6, border: "1px solid #cbd5e1", fontSize: "0.72rem", outline: "none" }}
                                        />
                                        {colMeta.last_date && (
                                          <span style={{ fontSize: "0.58rem", color: "var(--muted)" }}>Max: {colMeta.last_date.slice(0, 16)}</span>
                                        )}
                                      </div>
                                    </div>
                                  ) : (
                                    <div style={{ display: "flex", gap: 6 }}>
                                      <div style={{ flex: 1, display: "flex", flexDirection: "column", gap: 4 }}>
                                        <label style={{ fontSize: "0.65rem", fontWeight: 600, color: "var(--muted)" }}>Condition</label>
                                        <select
                                          value={condOp}
                                          onChange={e => setCondOp(e.target.value)}
                                          style={{ width: "100%", padding: "6px 8px", borderRadius: 6, border: "1px solid #cbd5e1", fontSize: "0.72rem", outline: "none" }}
                                        >
                                          <option value="=">=</option>
                                          <option value="<">&lt;</option>
                                          <option value=">">&gt;</option>
                                          <option value="<=">&lt;=</option>
                                          <option value=">=">&gt;=</option>
                                          <option value="!=">!=</option>
                                        </select>
                                      </div>
                                      <div style={{ flex: 2, display: "flex", flexDirection: "column", gap: 4 }}>
                                        <label style={{ fontSize: "0.65rem", fontWeight: 600, color: "var(--muted)" }}>Value</label>
                                        <input
                                          type={colMeta.type?.toLowerCase().includes("time") || colMeta.type?.toLowerCase().includes("stamp") ? "datetime-local" : "date"}
                                          value={condVal}
                                          onChange={e => setCondVal(e.target.value)}
                                          style={{ width: "100%", padding: "6px 8px", borderRadius: 6, border: "1px solid #cbd5e1", fontSize: "0.72rem", outline: "none" }}
                                        />
                                        {(colMeta.first_date || colMeta.last_date) && (
                                          <span style={{ fontSize: "0.58rem", color: "var(--muted)" }}>
                                            Range: {colMeta.first_date?.slice(0, 10) || "?"} to {colMeta.last_date?.slice(0, 10) || "?"}
                                          </span>
                                        )}
                                      </div>
                                    </div>
                                  )}
                                </>
                              )}

                              {!isCategorical && !isNumeric && !isDate && (
                                <div style={{ display: "flex", gap: 6 }}>
                                  <div style={{ flex: 1, display: "flex", flexDirection: "column", gap: 4 }}>
                                    <label style={{ fontSize: "0.65rem", fontWeight: 600, color: "var(--muted)" }}>Condition</label>
                                    <select
                                      value={condOp}
                                      onChange={e => setCondOp(e.target.value)}
                                      style={{ width: "100%", padding: "6px 8px", borderRadius: 6, border: "1px solid #cbd5e1", fontSize: "0.72rem", outline: "none" }}
                                    >
                                      <option value="=">=</option>
                                      <option value="!=">!=</option>
                                      <option value="LIKE">LIKE</option>
                                    </select>
                                  </div>
                                  <div style={{ flex: 2, display: "flex", flexDirection: "column", gap: 4 }}>
                                    <label style={{ fontSize: "0.65rem", fontWeight: 600, color: "var(--muted)" }}>Value</label>
                                    <input
                                      type="text"
                                      value={condVal}
                                      onChange={e => setCondVal(e.target.value)}
                                      placeholder="Enter text value"
                                      style={{ width: "100%", padding: "6px 8px", borderRadius: 6, border: "1px solid #cbd5e1", fontSize: "0.72rem", outline: "none" }}
                                    />
                                  </div>
                                </div>
                              )}

                              <button
                                type="button"
                                onClick={handleApplyCondition}
                                style={{
                                  padding: "6px 10px",
                                  borderRadius: 6,
                                  border: "none",
                                  background: "rgba(99,102,241,0.06)",
                                  color: "var(--primary, #6366f1)",
                                  fontSize: "0.72rem",
                                  fontWeight: 600,
                                  cursor: "pointer",
                                  marginTop: 4,
                                  transition: "background 0.2s"
                                }}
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
                                let desc = "";
                                if (cond.isRange) {
                                  desc = `${cond.columnName} BETWEEN ${cond.valueMin} AND ${cond.valueMax}`;
                                } else {
                                  desc = `${cond.columnName} ${cond.operator} ${cond.value}`;
                                }
                                return (
                                  <div
                                    key={idx}
                                    style={{
                                      display: "flex",
                                      alignItems: "center",
                                      gap: 6,
                                      background: "rgba(99,102,241,0.06)",
                                      color: "var(--primary, #6366f1)",
                                      padding: "3px 6px",
                                      borderRadius: 5,
                                      fontSize: "0.68rem",
                                      fontWeight: 600,
                                      border: "1px solid rgba(99,102,241,0.12)",
                                    }}
                                  >
                                    <span>{desc}</span>
                                    <button
                                      type="button"
                                      onClick={() => {
                                        setAppliedConditions(prev => prev.filter((_, i) => i !== idx));
                                      }}
                                      style={{
                                        background: "none",
                                        border: "none",
                                        color: "var(--primary, #6366f1)",
                                        cursor: "pointer",
                                        padding: 0,
                                        display: "flex",
                                        alignItems: "center",
                                        fontWeight: 800,
                                      }}
                                    >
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
                  )}
                </div>
              )}

              <button
                onClick={handleCreateManualWidget}
                disabled={
                  !selectedTable || manualGenerating ||
                  (widgetType !== "kpi_card" && widgetType !== "data_table" && !selectedXCol) ||
                  (widgetType === "data_table" && tableAggMode && !tableAggCol)
                }
                style={{
                  width: "100%",
                  padding: "8px 12px",
                  borderRadius: 8,
                  border: "none",
                  background: (
                    !selectedTable || manualGenerating ||
                    (widgetType !== "kpi_card" && widgetType !== "data_table" && !selectedXCol) ||
                    (widgetType === "data_table" && tableAggMode && !tableAggCol)
                  ) ? "var(--muted-light, #e2e8f0)" : "var(--primary, #6366f1)",
                  color: (
                    !selectedTable || manualGenerating ||
                    (widgetType !== "kpi_card" && widgetType !== "data_table" && !selectedXCol) ||
                    (widgetType === "data_table" && tableAggMode && !tableAggCol)
                  ) ? "var(--muted, #94a3b8)" : "#ffffff",
                  fontWeight: 700,
                  fontSize: "0.76rem",
                  cursor: (
                    !selectedTable || manualGenerating ||
                    (widgetType !== "kpi_card" && widgetType !== "data_table" && !selectedXCol) ||
                    (widgetType === "data_table" && tableAggMode && !tableAggCol)
                  ) ? "not-allowed" : "pointer",
                  display: "flex",
                  alignItems: "center",
                  justifyContent: "center",
                  gap: 6,
                  transition: "all 0.2s ease",
                }}
              >
                <Plus size={13} /> Create Widget
              </button>
            </div>

            {/* Divider and section for existing widgets */}
            <div style={{ display: "flex", flexDirection: "column", gap: 6, borderTop: "1px solid rgba(0,0,0,0.06)", paddingTop: 14, marginTop: 4 }}>
              <p style={{ fontSize: "0.68rem", fontWeight: 700, color: "var(--muted)", textTransform: "uppercase", letterSpacing: "0.05em", margin: 0 }}>
                Your Custom Widgets
              </p>
              <span style={{ fontSize: "0.68rem", color: "var(--muted)" }}>
                Toggle widgets on/off and click the gear icon to customize queries, titles, formats, or icons.
              </span>
            </div>
            {kpisList.length === 0 && chartsList.length === 0 && tablesList.length === 0 && (
              <div style={{
                padding: "24px 12px",
                textAlign: "center",
                border: "1px dashed rgba(0,0,0,0.1)",
                borderRadius: 12,
                background: "#fff",
                display: "flex",
                flexDirection: "column",
                alignItems: "center",
                gap: 8,
                marginTop: 10,
              }}>
                <Settings size={20} style={{ color: "var(--muted)", opacity: 0.6 }} />
                <span style={{ fontSize: "0.78rem", fontWeight: 600, color: "var(--foreground)" }}>No Custom Widgets</span>
                <span style={{ fontSize: "0.7rem", color: "var(--muted)", lineHeight: 1.4 }}>
                  Use the tools above to create your first custom KPI, chart, or data table widget.
                </span>
              </div>
            )}

            {/* KPIs group */}
            {kpisList.length > 0 && (
              <div>
                <p style={{ fontSize: "0.65rem", fontWeight: 700, color: "var(--primary)", textTransform: "uppercase", letterSpacing: "0.03em", marginBottom: 8 }}>
                  KPI Cards
                </p>
                <div style={{ display: "flex", flexDirection: "column", gap: 6 }}>
                  {kpisList.map(kpi => {
                    const isChecked = localSelectedIds.has(kpi.id);
                    const isCustom = kpi.id.startsWith("custom_");
                    return (
                      <div key={kpi.id} style={{ display: "flex", flexDirection: "column" }}>
                        <div style={{ display: "flex", alignItems: "center", justifyContent: "space-between", padding: "6px 8px", borderRadius: 6, background: isChecked ? "rgba(99,102,241,0.04)" : "transparent" }}>
                          <label style={{ display: "flex", alignItems: "center", gap: 8, cursor: "pointer", flex: 1, minWidth: 0, userSelect: "none" }}>
                            <input
                              type="checkbox"
                              checked={isChecked}
                              onChange={() => toggleSelect(kpi.id)}
                              style={{ accentColor: "var(--primary)", width: 14, height: 14 }}
                            />
                            <span style={{ fontSize: "0.76rem", fontWeight: isChecked ? 600 : 400, color: "var(--foreground)", whiteSpace: "nowrap", overflow: "hidden", textOverflow: "ellipsis" }}>
                              {kpi.title} {isCustom && <span style={{ fontSize: "0.6rem", color: "var(--primary)", background: "rgba(99,102,241,0.1)", padding: "1px 4px", borderRadius: 4, marginLeft: 4 }}>custom</span>}
                            </span>
                          </label>
                          <button
                            onClick={() => setEditingId(editingId === kpi.id ? null : kpi.id)}
                            style={{
                              background: "none", border: "none", cursor: "pointer", padding: 4, borderRadius: 4,
                              color: editingId === kpi.id ? "var(--primary)" : "var(--muted)",
                              display: "flex", alignItems: "center", justifyContent: "center"
                            }}
                          >
                            <Settings size={13} />
                          </button>
                        </div>

                        {editingId === kpi.id && (
                          <div style={{
                            margin: "4px 0 8px 22px",
                            padding: 10,
                            background: "#fff",
                            border: "1px solid rgba(0,0,0,0.08)",
                            borderRadius: 8,
                            display: "flex",
                            flexDirection: "column",
                            gap: 8,
                            boxShadow: "0 2px 8px rgba(0,0,0,0.04)"
                          }}>
                            {/* Widget Type Selector for custom components */}
                            {isCustom && (
                              <div>
                                <label style={{ fontSize: "0.62rem", fontWeight: 700, color: "var(--muted)", textTransform: "uppercase" }}>Widget Type</label>
                                <select
                                  value={kpi.type}
                                  onChange={e => handleTypeChange(kpi.id, e.target.value as DashboardComponentType)}
                                  style={{
                                    width: "100%", padding: "4px 8px", fontSize: "0.75rem", borderRadius: 4,
                                    border: "1px solid rgba(0,0,0,0.12)", background: "#fff", marginTop: 2, outline: "none"
                                  }}
                                >
                                  <option value="kpi_card">KPI Card</option>
                                  <option value="line_chart">Line Chart</option>
                                  <option value="bar_chart">Bar Chart</option>
                                  <option value="donut_chart">Donut Chart</option>
                                  <option value="data_table">Data Table</option>
                                </select>
                              </div>
                            )}

                            <div>
                              <label style={{ fontSize: "0.62rem", fontWeight: 700, color: "var(--muted)", textTransform: "uppercase" }}>Rename Title</label>
                              <input
                                type="text"
                                value={kpi.title}
                                onChange={e => handleTitleChange(kpi.id, e.target.value)}
                                style={{
                                  width: "100%", padding: "4px 8px", fontSize: "0.75rem", borderRadius: 4,
                                  border: "1px solid rgba(0,0,0,0.12)", background: "#fff", marginTop: 2, outline: "none"
                                }}
                              />
                            </div>

                            {/* SQL Query Editor & Run Button */}
                            <div>
                              <label style={{ fontSize: "0.62rem", fontWeight: 700, color: "var(--muted)", textTransform: "uppercase" }}>SQL Query</label>
                              <textarea
                                value={kpi._sql || (kpi as unknown as Record<string, unknown>).sql as string || ""}
                                onChange={e => handleSqlChange(kpi.id, e.target.value)}
                                rows={4}
                                style={{
                                  width: "100%", padding: "6px 8px", fontSize: "0.7rem", fontFamily: "monospace", borderRadius: 4,
                                  border: "1px solid rgba(0,0,0,0.12)", background: "#fafafa", marginTop: 2, outline: "none",
                                  resize: "vertical"
                                }}
                              />
                              <button
                                onClick={() => runQueryPreview(kpi.id)}
                                disabled={runningQueries[kpi.id]}
                                style={{
                                  marginTop: 6, display: "flex", alignItems: "center", justifyContent: "center", gap: 4,
                                  width: "100%", padding: "5px", fontSize: "0.7rem", fontWeight: 600,
                                  borderRadius: 4, border: "1px solid rgba(99,102,241,0.3)",
                                  background: runningQueries[kpi.id] ? "#f3f4f6" : "rgba(99,102,241,0.06)",
                                  color: "var(--primary)", cursor: runningQueries[kpi.id] ? "not-allowed" : "pointer"
                                }}
                              >
                                <Play size={10} /> {runningQueries[kpi.id] ? "Running Query..." : "Run Query &amp; Preview"}
                              </button>
                              {kpi.error && (
                                <p style={{ margin: "4px 0 0 0", fontSize: "0.65rem", color: "#ef4444", wordBreak: "break-all" }}>
                                  {kpi.error}
                                </p>
                              )}
                            </div>

                            <div>
                              <label style={{ fontSize: "0.62rem", fontWeight: 700, color: "var(--muted)", textTransform: "uppercase" }}>Format</label>
                              <select
                                value={kpi.kpi_format || "number"}
                                onChange={e => handleFormatChange(kpi.id, e.target.value as "number" | "currency" | "percent" | "decimal")}
                                style={{
                                  width: "100%", padding: "4px 8px", fontSize: "0.75rem", borderRadius: 4,
                                  border: "1px solid rgba(0,0,0,0.12)", background: "#fff", marginTop: 2, outline: "none"
                                }}
                              >
                                <option value="number">Number</option>
                                <option value="currency">Currency ($)</option>
                                <option value="percent">Percent (%)</option>
                                <option value="decimal">Decimal (.00)</option>
                              </select>
                            </div>
                            <div>
                              <label style={{ fontSize: "0.62rem", fontWeight: 700, color: "var(--muted)", textTransform: "uppercase" }}>Icon Style</label>
                              <div style={{ display: "flex", gap: 4, marginTop: 4, flexWrap: "wrap" }}>
                                {[
                                  { label: "$", value: "dollar-sign" },
                                  { label: "%", value: "percent" },
                                  { label: "↗", value: "trending-up" },
                                  { label: "#", value: "users" },
                                  { label: "⚡", value: "activity" },
                                  { label: "🕒", value: "clock" },
                                  { label: "🛍️", value: "shopping-bag" },
                                  { label: "💼", value: "briefcase" },
                                  { label: "🎯", value: "target" },
                                ].map(iconOpt => {
                                  const isSelected = kpi.icon === iconOpt.value ||
                                    (!kpi.icon && iconOpt.value === "dollar-sign" && kpi.kpi_format === "currency") ||
                                    (!kpi.icon && iconOpt.value === "trending-up" && kpi.kpi_format === "percent") ||
                                    (!kpi.icon && iconOpt.value === "users" && kpi.kpi_format === "number");
                                  return (
                                    <button
                                      key={iconOpt.value}
                                      onClick={() => handleIconChange(kpi.id, iconOpt.value)}
                                      style={{
                                        padding: "3px 6px", fontSize: "0.68rem", borderRadius: 4,
                                        border: isSelected ? "1px solid var(--primary)" : "1px solid rgba(0,0,0,0.08)",
                                        background: isSelected ? "var(--primary-bg)" : "#fff",
                                        color: isSelected ? "var(--primary)" : "var(--foreground)",
                                        cursor: "pointer",
                                      }}
                                    >
                                      {iconOpt.label}
                                    </button>
                                  );
                                })}
                              </div>
                            </div>

                            {/* Trash Icon for Custom Widget */}
                            {isCustom && (
                              <button
                                onClick={() => handleDeleteWidget(kpi.id)}
                                style={{
                                  marginTop: 8, display: "flex", alignItems: "center", justifyContent: "center", gap: 4,
                                  width: "100%", padding: "5px", fontSize: "0.7rem", fontWeight: 600,
                                  borderRadius: 4, border: "none", background: "#fef2f2", color: "#ef4444", cursor: "pointer"
                                }}
                              >
                                <Trash2 size={11} /> Delete Custom Widget
                              </button>
                            )}
                          </div>
                        )}
                      </div>
                    );
                  })}
                </div>
              </div>
            )}

            {/* Charts Group */}
            {chartsList.length > 0 && (
              <div>
                <p style={{ fontSize: "0.65rem", fontWeight: 700, color: "var(--primary)", textTransform: "uppercase", letterSpacing: "0.03em", marginBottom: 8 }}>
                  Charts &amp; Visuals
                </p>
                <div style={{ display: "flex", flexDirection: "column", gap: 6 }}>
                  {chartsList.map(chart => {
                    const isChecked = localSelectedIds.has(chart.id);
                    const isCustom = chart.id.startsWith("custom_");
                    return (
                      <div key={chart.id} style={{ display: "flex", flexDirection: "column" }}>
                        <div style={{ display: "flex", alignItems: "center", justifyContent: "space-between", padding: "6px 8px", borderRadius: 6, background: isChecked ? "rgba(99,102,241,0.04)" : "transparent" }}>
                          <label style={{ display: "flex", alignItems: "center", gap: 8, cursor: "pointer", flex: 1, minWidth: 0, userSelect: "none" }}>
                            <input
                              type="checkbox"
                              checked={isChecked}
                              onChange={() => toggleSelect(chart.id)}
                              style={{ accentColor: "var(--primary)", width: 14, height: 14 }}
                            />
                            <span style={{ fontSize: "0.76rem", fontWeight: isChecked ? 600 : 400, color: "var(--foreground)", whiteSpace: "nowrap", overflow: "hidden", textOverflow: "ellipsis" }}>
                              {chart.title} {isCustom && <span style={{ fontSize: "0.6rem", color: "var(--primary)", background: "rgba(99,102,241,0.1)", padding: "1px 4px", borderRadius: 4, marginLeft: 4 }}>custom</span>}
                            </span>
                          </label>
                          <button
                            onClick={() => setEditingId(editingId === chart.id ? null : chart.id)}
                            style={{
                              background: "none", border: "none", cursor: "pointer", padding: 4, borderRadius: 4,
                              color: editingId === chart.id ? "var(--primary)" : "var(--muted)",
                              display: "flex", alignItems: "center", justifyContent: "center"
                            }}
                          >
                            <Settings size={13} />
                          </button>
                        </div>

                        {editingId === chart.id && (
                          <div style={{
                            margin: "4px 0 8px 22px",
                            padding: 10,
                            background: "#fff",
                            border: "1px solid rgba(0,0,0,0.08)",
                            borderRadius: 8,
                            display: "flex",
                            flexDirection: "column",
                            gap: 8,
                            boxShadow: "0 2px 8px rgba(0,0,0,0.04)"
                          }}>
                            {/* Widget Type Selector for custom components */}
                            {isCustom && (
                              <div>
                                <label style={{ fontSize: "0.62rem", fontWeight: 700, color: "var(--muted)", textTransform: "uppercase" }}>Widget Type</label>
                                <select
                                  value={chart.type}
                                  onChange={e => handleTypeChange(chart.id, e.target.value as DashboardComponentType)}
                                  style={{
                                    width: "100%", padding: "4px 8px", fontSize: "0.75rem", borderRadius: 4,
                                    border: "1px solid rgba(0,0,0,0.12)", background: "#fff", marginTop: 2, outline: "none"
                                  }}
                                >
                                  <option value="kpi_card">KPI Card</option>
                                  <option value="line_chart">Line Chart</option>
                                  <option value="bar_chart">Bar Chart</option>
                                  <option value="donut_chart">Donut Chart</option>
                                  <option value="data_table">Data Table</option>
                                </select>
                              </div>
                            )}

                            <div>
                              <label style={{ fontSize: "0.62rem", fontWeight: 700, color: "var(--muted)", textTransform: "uppercase" }}>Rename Title</label>
                              <input
                                type="text"
                                value={chart.title}
                                onChange={e => handleTitleChange(chart.id, e.target.value)}
                                style={{
                                  width: "100%", padding: "4px 8px", fontSize: "0.75rem", borderRadius: 4,
                                  border: "1px solid rgba(0,0,0,0.12)", background: "#fff", marginTop: 2, outline: "none"
                                }}
                              />
                            </div>

                            {/* SQL Query Editor & Run Button */}
                            <div>
                              <label style={{ fontSize: "0.62rem", fontWeight: 700, color: "var(--muted)", textTransform: "uppercase" }}>SQL Query</label>
                              <textarea
                                value={chart._sql || (chart as unknown as Record<string, unknown>).sql as string || ""}
                                onChange={e => handleSqlChange(chart.id, e.target.value)}
                                rows={4}
                                style={{
                                  width: "100%", padding: "6px 8px", fontSize: "0.7rem", fontFamily: "monospace", borderRadius: 4,
                                  border: "1px solid rgba(0,0,0,0.12)", background: "#fafafa", marginTop: 2, outline: "none",
                                  resize: "vertical"
                                }}
                              />
                              <button
                                onClick={() => runQueryPreview(chart.id)}
                                disabled={runningQueries[chart.id]}
                                style={{
                                  marginTop: 6, display: "flex", alignItems: "center", justifyContent: "center", gap: 4,
                                  width: "100%", padding: "5px", fontSize: "0.7rem", fontWeight: 600,
                                  borderRadius: 4, border: "1px solid rgba(99,102,241,0.3)",
                                  background: runningQueries[chart.id] ? "#f3f4f6" : "rgba(99,102,241,0.06)",
                                  color: "var(--primary)", cursor: runningQueries[chart.id] ? "not-allowed" : "pointer"
                                }}
                              >
                                <Play size={10} /> {runningQueries[chart.id] ? "Running Query..." : "Run Query &amp; Preview"}
                              </button>
                              {chart.error && (
                                <p style={{ margin: "4px 0 0 0", fontSize: "0.65rem", color: "#ef4444", wordBreak: "break-all" }}>
                                  {chart.error}
                                </p>
                              )}
                            </div>

                            <div>
                              <label style={{ fontSize: "0.62rem", fontWeight: 700, color: "var(--muted)", textTransform: "uppercase" }}>Size</label>
                              <div style={{ display: "flex", gap: 4, marginTop: 4 }}>
                                {(["small", "medium", "large"] as DashboardComponentSize[]).map(sz => (
                                  <button
                                    key={sz}
                                    onClick={() => handleSizeChange(chart.id, sz)}
                                    style={{
                                      flex: 1, padding: "4px", fontSize: "0.7rem", borderRadius: 4,
                                      border: chart.size === sz ? "1px solid var(--primary)" : "1px solid rgba(0,0,0,0.1)",
                                      background: chart.size === sz ? "var(--primary-bg)" : "#fff",
                                      color: chart.size === sz ? "var(--primary)" : "var(--foreground)",
                                      cursor: "pointer"
                                    }}
                                  >
                                    {sz}
                                  </button>
                                ))}
                              </div>
                            </div>

                            {/* Trash Icon for Custom Widget */}
                            {isCustom && (
                              <button
                                onClick={() => handleDeleteWidget(chart.id)}
                                style={{
                                  marginTop: 8, display: "flex", alignItems: "center", justifyContent: "center", gap: 4,
                                  width: "100%", padding: "5px", fontSize: "0.7rem", fontWeight: 600,
                                  borderRadius: 4, border: "none", background: "#fef2f2", color: "#ef4444", cursor: "pointer"
                                }}
                              >
                                <Trash2 size={11} /> Delete Custom Widget
                              </button>
                            )}
                          </div>
                        )}
                      </div>
                    );
                  })}
                </div>
              </div>
            )}

            {/* Tables Group */}
            {tablesList.length > 0 && (
              <div>
                <p style={{ fontSize: "0.65rem", fontWeight: 700, color: "var(--primary)", textTransform: "uppercase", letterSpacing: "0.03em", marginBottom: 8 }}>
                  Data Tables
                </p>
                <div style={{ display: "flex", flexDirection: "column", gap: 6 }}>
                  {tablesList.map(table => {
                    const isChecked = localSelectedIds.has(table.id);
                    const isCustom = table.id.startsWith("custom_");
                    return (
                      <div key={table.id} style={{ display: "flex", flexDirection: "column" }}>
                        <div style={{ display: "flex", alignItems: "center", justifyContent: "space-between", padding: "6px 8px", borderRadius: 6, background: isChecked ? "rgba(99,102,241,0.04)" : "transparent" }}>
                          <label style={{ display: "flex", alignItems: "center", gap: 8, cursor: "pointer", flex: 1, minWidth: 0, userSelect: "none" }}>
                            <input
                              type="checkbox"
                              checked={isChecked}
                              onChange={() => toggleSelect(table.id)}
                              style={{ accentColor: "var(--primary)", width: 14, height: 14 }}
                            />
                            <span style={{ fontSize: "0.76rem", fontWeight: isChecked ? 600 : 400, color: "var(--foreground)", whiteSpace: "nowrap", overflow: "hidden", textOverflow: "ellipsis" }}>
                              {table.title} {isCustom && <span style={{ fontSize: "0.6rem", color: "var(--primary)", background: "rgba(99,102,241,0.1)", padding: "1px 4px", borderRadius: 4, marginLeft: 4 }}>custom</span>}
                            </span>
                          </label>
                          <button
                            onClick={() => setEditingId(editingId === table.id ? null : table.id)}
                            style={{
                              background: "none", border: "none", cursor: "pointer", padding: 4, borderRadius: 4,
                              color: editingId === table.id ? "var(--primary)" : "var(--muted)",
                              display: "flex", alignItems: "center", justifyContent: "center"
                            }}
                          >
                            <Settings size={13} />
                          </button>
                        </div>

                        {editingId === table.id && (
                          <div style={{
                            margin: "4px 0 8px 22px",
                            padding: 10,
                            background: "#fff",
                            border: "1px solid rgba(0,0,0,0.08)",
                            borderRadius: 8,
                            display: "flex",
                            flexDirection: "column",
                            gap: 8,
                            boxShadow: "0 2px 8px rgba(0,0,0,0.04)"
                          }}>
                            {/* Widget Type Selector for custom components */}
                            {isCustom && (
                              <div>
                                <label style={{ fontSize: "0.62rem", fontWeight: 700, color: "var(--muted)", textTransform: "uppercase" }}>Widget Type</label>
                                <select
                                  value={table.type}
                                  onChange={e => handleTypeChange(table.id, e.target.value as DashboardComponentType)}
                                  style={{
                                    width: "100%", padding: "4px 8px", fontSize: "0.75rem", borderRadius: 4,
                                    border: "1px solid rgba(0,0,0,0.12)", background: "#fff", marginTop: 2, outline: "none"
                                  }}
                                >
                                  <option value="kpi_card">KPI Card</option>
                                  <option value="line_chart">Line Chart</option>
                                  <option value="bar_chart">Bar Chart</option>
                                  <option value="donut_chart">Donut Chart</option>
                                  <option value="data_table">Data Table</option>
                                </select>
                              </div>
                            )}

                            <div>
                              <label style={{ fontSize: "0.62rem", fontWeight: 700, color: "var(--muted)", textTransform: "uppercase" }}>Rename Title</label>
                              <input
                                type="text"
                                value={table.title}
                                onChange={e => handleTitleChange(table.id, e.target.value)}
                                style={{
                                  width: "100%", padding: "4px 8px", fontSize: "0.75rem", borderRadius: 4,
                                  border: "1px solid rgba(0,0,0,0.12)", background: "#fff", marginTop: 2, outline: "none"
                                }}
                              />
                            </div>

                            {/* SQL Query Editor & Run Button */}
                            <div>
                              <label style={{ fontSize: "0.62rem", fontWeight: 700, color: "var(--muted)", textTransform: "uppercase" }}>SQL Query</label>
                              <textarea
                                value={table._sql || (table as unknown as Record<string, unknown>).sql as string || ""}
                                onChange={e => handleSqlChange(table.id, e.target.value)}
                                rows={4}
                                style={{
                                  width: "100%", padding: "6px 8px", fontSize: "0.7rem", fontFamily: "monospace", borderRadius: 4,
                                  border: "1px solid rgba(0,0,0,0.12)", background: "#fafafa", marginTop: 2, outline: "none",
                                  resize: "vertical"
                                }}
                              />
                              <button
                                onClick={() => runQueryPreview(table.id)}
                                disabled={runningQueries[table.id]}
                                style={{
                                  marginTop: 6, display: "flex", alignItems: "center", justifyContent: "center", gap: 4,
                                  width: "100%", padding: "5px", fontSize: "0.7rem", fontWeight: 600,
                                  borderRadius: 4, border: "1px solid rgba(99,102,241,0.3)",
                                  background: runningQueries[table.id] ? "#f3f4f6" : "rgba(99,102,241,0.06)",
                                  color: "var(--primary)", cursor: runningQueries[table.id] ? "not-allowed" : "pointer"
                                }}
                              >
                                <Play size={10} /> {runningQueries[table.id] ? "Running Query..." : "Run Query &amp; Preview"}
                              </button>
                              {table.error && (
                                <p style={{ margin: "4px 0 0 0", fontSize: "0.65rem", color: "#ef4444", wordBreak: "break-all" }}>
                                  {table.error}
                                </p>
                              )}
                            </div>

                            <div>
                              <label style={{ fontSize: "0.62rem", fontWeight: 700, color: "var(--muted)", textTransform: "uppercase" }}>Size</label>
                              <div style={{ display: "flex", gap: 4, marginTop: 4 }}>
                                {(["small", "medium", "large"] as DashboardComponentSize[]).map(sz => (
                                  <button
                                    key={sz}
                                    onClick={() => handleSizeChange(table.id, sz)}
                                    style={{
                                      flex: 1, padding: "4px", fontSize: "0.7rem", borderRadius: 4,
                                      border: table.size === sz ? "1px solid var(--primary)" : "1px solid rgba(0,0,0,0.1)",
                                      background: table.size === sz ? "var(--primary-bg)" : "#fff",
                                      color: table.size === sz ? "var(--primary)" : "var(--foreground)",
                                      cursor: "pointer"
                                    }}
                                  >
                                    {sz}
                                  </button>
                                ))}
                              </div>
                            </div>

                            {/* Trash Icon for Custom Widget */}
                            {isCustom && (
                              <button
                                onClick={() => handleDeleteWidget(table.id)}
                                style={{
                                  marginTop: 8, display: "flex", alignItems: "center", justifyContent: "center", gap: 4,
                                  width: "100%", padding: "5px", fontSize: "0.7rem", fontWeight: 600,
                                  borderRadius: 4, border: "none", background: "#fef2f2", color: "#ef4444", cursor: "pointer"
                                }}
                              >
                                <Trash2 size={11} /> Delete Custom Widget
                              </button>
                            )}
                          </div>
                        )}
                      </div>
                    );
                  })}
                </div>
              </div>
            )}
          </div>

          {/* Right panel: preview of selected items */}
          <div style={{
            flex: 1,
            overflowY: "auto",
            padding: "24px",
            background: "#f1f5f9",
            display: "flex",
            flexDirection: "column",
            gap: 16,
          }}>
            <div style={{
              fontSize: "0.7rem", color: "var(--muted)", textTransform: "uppercase",
              letterSpacing: "0.06em", fontWeight: 700, borderBottom: "1px solid rgba(0,0,0,0.06)",
              paddingBottom: 8, marginBottom: 8, display: "flex", justifyContent: "space-between", alignItems: "center"
            }}>
              <span>Live Preview</span>
              <span style={{ fontSize: "0.65rem", textTransform: "none", color: "var(--primary)" }}>
                {selectedKpis.length + selectedChartsAndTables.length} widgets active
              </span>
            </div>

            <div style={{ display: "flex", flexDirection: "column", gap: 20 }}>
              {/* Selected KPI cards grid */}
              {selectedKpis.length > 0 && (
                <div style={{ display: "grid", gridTemplateColumns: `repeat(${Math.min(selectedKpis.length, 4)}, 1fr)`, gap: 12 }}>
                  {selectedKpis.map(comp => (
                    <KpiCard
                      key={comp.id}
                      title={comp.title}
                      value={comp.kpi_value}
                      format={comp.kpi_format}
                      error={comp.error}
                      icon={comp.icon}
                    />
                  ))}
                </div>
              )}

              {/* Selected charts and tables */}
              {selectedChartsAndTables.length > 0 && (
                <div style={{ display: "grid", gridTemplateColumns: "repeat(2, 1fr)", gap: 12, alignItems: "stretch" }}>
                  {selectedChartsAndTables.map(comp => {
                    const span = comp.size === "large" ? "span 2" : "span 1";
                    return (
                      <div key={comp.id} style={{ gridColumn: span, minHeight: 300, display: "flex", flexDirection: "column" }}>
                        {comp.type === "data_table" ? (
                          <DynamicDataTable
                            title={comp.title}
                            rows={comp.table_data}
                            columns={comp.table_columns}
                            error={comp.error}
                          />
                        ) : (
                          <DynamicChart
                            title={comp.title}
                            plotly_html={comp.plotly_html}
                            size={comp.size}
                            error={comp.error}
                          />
                        )}
                      </div>
                    );
                  })}
                </div>
              )}

              {selectedKpis.length === 0 && selectedChartsAndTables.length === 0 && (
                <div style={{
                  display: "flex", flexDirection: "column", alignItems: "center", justifyContent: "center",
                  padding: "80px 20px", color: "var(--muted)", textAlign: "center", gap: 12,
                  background: "#fff", border: "1px solid rgba(0,0,0,0.06)", borderRadius: 14,
                }}>
                  <Play size={28} style={{ color: "var(--primary)", opacity: 0.8 }} />
                  <p style={{ fontSize: "0.85rem", margin: 0, fontWeight: 700, color: "var(--foreground)" }}>Empty Custom Preview</p>
                  <p style={{ fontSize: "0.74rem", margin: 0, opacity: 0.8, maxWidth: 300, lineHeight: 1.4 }}>
                    Select custom widgets from the left list. Run their SQL queries to load and preview them here in real-time.
                  </p>
                </div>
              )}
            </div>
          </div>
        </div>

        )} {/* end customize tab body */}

        {/* Footer */}
        {activeTab === "customize" && (
        <div style={{
          padding: "12px 20px",
          borderTop: "1px solid rgba(0,0,0,0.06)",
          display: "flex", justifyContent: "flex-end", gap: 10,
          background: "rgba(0,0,0,0.01)",
          flexShrink: 0,
        }}>
          <button
            onClick={onClose}
            style={{
              padding: "6px 14px",
              fontSize: "0.78rem",
              borderRadius: 6,
              border: "1px solid rgba(0,0,0,0.1)",
              background: "transparent",
              color: "var(--foreground)",
              cursor: "pointer",
            }}
          >
            Cancel
          </button>
          <button
            onClick={handleSave}
            style={{
              padding: "6px 14px",
              fontSize: "0.78rem",
              borderRadius: 6,
              border: "none",
              background: "var(--primary, #6366f1)",
              color: "#fff",
              cursor: "pointer",
              fontWeight: 600,
            }}
          >
            Save Changes
          </button>
        </div>
        )} {/* end customize footer */}
      </div>
    </div>
  );
}
