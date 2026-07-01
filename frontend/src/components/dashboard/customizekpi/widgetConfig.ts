import type { DashboardComponentType } from "@/lib/types";
import {
  ColMeta,
  isNumericCol, isDateCol, isTextCol, isBooleanCol,
  isIdCol, isAuditCol, excludeIdAudit,
} from "./colHelpers";
// Note: isSensitiveCol is no longer needed here — L1 applyL1GlobalFilter removes
// sensitive columns before any chart/KPI/table-specific filter runs.

export type DropdownRole =
  | "val_col"           // KPI card value column (numeric, what to aggregate)
  | "x_col"             // X axis / label column selector
  | "y_col"             // Y axis / value column selector
  | "agg_func"          // aggregation function selector (SUM / AVG / COUNT …)
  | "icon"              // icon picker (kpi_card only)
  | "bin_size"          // bin/interval size input (histogram only)
  | "donut_operation"   // full operation + optional measure column (donut only)
  | "y_cols_multi";     // multiple Y columns (multi_line_chart only)

export interface WidgetConfig {
  dropdowns:     DropdownRole[];
  xCols?:        (cols: ColMeta[]) => ColMeta[];
  // Returns colName → warning message for eligible columns that have caveats (soft warns)
  xColWarnings?: (cols: ColMeta[]) => Record<string, string>;
  yCols?:        (cols: ColMeta[]) => ColMeta[];
  valueCols?:    (cols: ColMeta[]) => ColMeta[];
  tableCols?:    (cols: ColMeta[]) => ColMeta[];
}

// ── Shared slice-chart column filters (donut + pie) ────────────────────────────
const _sliceXCols = (cols: ColMeta[]): ColMeta[] =>
  cols.filter(c => {
    if (isDateCol(c)) return false;
    const isContinuousFloat = ["float","decimal","double","real","money","numeric"]
      .some(k => (c.type || "").toLowerCase().includes(k));
    if (isContinuousFloat) return false;
    if (isIdCol(c)) return false;
    if (isAuditCol(c)) return false;
    const dc = c.distinct_count ?? c.unique_values?.length;
    if (dc !== undefined) {
      if (dc < 2 || dc > 20) return false;
    } else {
      if (!c.is_categorical) return false;
      if (!c.unique_values || c.unique_values.length < 2 || c.unique_values.length > 20) return false;
    }
    if (isBooleanCol(c) && c.unique_values !== undefined && c.unique_values.length < 2) return false;
    return true;
  });

const _sliceXColWarnings = (cols: ColMeta[]): Record<string, string> => {
  const warnings: Record<string, string> = {};
  cols.forEach(c => {
    const dc = c.distinct_count ?? c.unique_values?.length;
    if (dc === undefined) return;
    if (dc >= 8 && dc <= 10) {
      warnings[c.name] = `${dc} categories — chart may feel crowded; consider a bar chart.`;
    } else if (dc >= 11 && dc <= 20) {
      warnings[c.name] = `${dc} categories — top 10 shown, rest grouped as "Other".`;
    }
  });
  return warnings;
};

export const WIDGET_CONFIG: Partial<Record<DashboardComponentType, WidgetConfig>> = {

  // ── KPI Card ───────────────────────────────────────────────────────────────
  kpi_card: {
    dropdowns: ["agg_func", "val_col", "icon"],
    valueCols: (cols) => excludeIdAudit(cols).filter(isNumericCol),
  },

  // ── Bar Chart ──────────────────────────────────────────────────────────────
  bar_chart: {
    dropdowns: ["x_col", "y_col", "agg_func"],
    xCols: (cols) =>
      cols.filter(c => {
        if (isIdCol(c) || isAuditCol(c)) return false;
        // dates and booleans are always valid grouping axes
        if (isDateCol(c) || isBooleanCol(c)) return true;
        // continuous floats don't produce meaningful group labels
        const isContinuousFloat = ["float","decimal","double","real","money","numeric"]
          .some(k => (c.type || "").toLowerCase().includes(k));
        if (isContinuousFloat) return false;
        // cardinality-first: when distinct_count is known, use it
        const dc = c.distinct_count ?? c.unique_values?.length;
        if (dc !== undefined) return dc >= 2 && dc <= 30;
        // no cardinality data — fall back to is_categorical
        return c.is_categorical === true;
      }),
    xColWarnings: (cols) => {
      const warnings: Record<string, string> = {};
      cols.forEach(c => {
        const dc = c.distinct_count ?? c.unique_values?.length;
        if (dc === undefined) return;
        if (dc >= 21) {
          warnings[c.name] = `${dc} categories — chart will be very crowded; a horizontal bar chart or data table is recommended.`;
        } else if (dc >= 15) {
          warnings[c.name] = `${dc} categories — vertical bars may be hard to read; consider a horizontal bar chart.`;
        }
      });
      return warnings;
    },
    yCols: (cols) => excludeIdAudit(cols).filter(isNumericCol),
  },

  // ── Line Chart ─────────────────────────────────────────────────────────────
  //
  // Rule 10 — High-cardinality categorical X: soft warn when is_categorical && distinct_count > 50
  // Rule 14 — Flat Y: handled post-selection in ConfigureColumns (not a pre-filter)
  line_chart: {
    dropdowns: ["x_col", "y_col", "agg_func"],
    xCols: (cols) =>
      cols.filter(c => {
        if (isIdCol(c) || isAuditCol(c)) return false;
        // dates, numerics, booleans are valid X axes for a line chart
        if (isDateCol(c) || isNumericCol(c) || isBooleanCol(c)) {
          const dc = c.distinct_count ?? c.unique_values?.length;
          return dc === undefined || dc >= 2;
        }
        // text-like columns: cardinality-first, fall back to is_categorical
        const dc = c.distinct_count ?? c.unique_values?.length;
        if (dc !== undefined) return dc >= 2;
        return c.is_categorical === true;
      }),
    xColWarnings: (cols) => {
      const warnings: Record<string, string> = {};
      cols.forEach(c => {
        const dc = c.distinct_count ?? c.unique_values?.length;
        if (c.is_categorical && dc !== undefined && dc > 50) {
          warnings[c.name] = `${dc} categories — too many labels for a line chart X-axis; consider filtering or aggregating first.`;
        }
      });
      return warnings;
    },
    yCols: (cols) => excludeIdAudit(cols).filter(isNumericCol),
  },

  // ── Multi Line Chart ───────────────────────────────────────────────────────
  multi_line_chart: {
    dropdowns: ["x_col", "y_cols_multi"],
    xCols: (cols) =>
      cols.filter(c => {
        if (isIdCol(c) || isAuditCol(c)) return false;
        // dates, numerics, booleans are valid X axes for a line chart
        if (isDateCol(c) || isNumericCol(c) || isBooleanCol(c)) {
          const dc = c.distinct_count ?? c.unique_values?.length;
          return dc === undefined || dc >= 2;
        }
        // text-like columns: cardinality-first, fall back to is_categorical
        const dc = c.distinct_count ?? c.unique_values?.length;
        if (dc !== undefined) return dc >= 2;
        return c.is_categorical === true;
      }),
    xColWarnings: (cols) => {
      const warnings: Record<string, string> = {};
      cols.forEach(c => {
        const dc = c.distinct_count ?? c.unique_values?.length;
        if (c.is_categorical && dc !== undefined && dc > 50) {
          warnings[c.name] = `${dc} categories — too many labels for a line chart X-axis; consider filtering or aggregating first.`;
        }
      });
      return warnings;
    },
    yCols: (cols) => excludeIdAudit(cols).filter(isNumericCol),
  },

  // ── Donut Chart ────────────────────────────────────────────────────────────
  //
  // ── Shared slice-chart helpers (donut + pie use identical rules) ─────────────
  //   Rule 2  — Cardinality-first: any column type eligible if distinct_count in [2..20].
  //             is_categorical NOT required — integer flags/status codes are valid slices.
  //             Continuous floats always blocked.
  //   Rule 3  — Max cardinality: soft warn 8–10, soft warn+top-N note 11–20, hard block >20.
  //   Rule 4  — Min cardinality: hard block distinct_count < 2.
  //   Rule 6  — Identifier heuristic (isIdCol + isAuditCol): hard block.
  //   Rule 8  — Raw date/datetime: hard block.
  //   Rule 9  — Continuous numeric: hard block via float/decimal type check.
  //   Rule 10 — Boolean with only one observed value: hard block.
  // ──────────────────────────────────────────────────────────────────────────

  donut_chart: {
    dropdowns: ["x_col", "y_col", "agg_func"],
    xCols:        _sliceXCols,
    xColWarnings: _sliceXColWarnings,
    yCols:        (cols) => excludeIdAudit(cols).filter(isNumericCol),
  },

  // ── Scatter Chart ──────────────────────────────────────────────────────────
  //
  // Rule — Flat axis: hard block when min === max (constant column, no spread).
  // Rule — Binary axis: soft warn when dc <= 2 (creates vertical clusters, not correlation).
  // ──────────────────────────────────────────────────────────────────────────
  scatter_chart: {
    dropdowns: ["x_col", "y_col"],
    xCols: (cols) => excludeIdAudit(cols).filter(c => {
      if (!isNumericCol(c)) return false;
      const dc = c.distinct_count ?? c.unique_values?.length;
      if (dc !== undefined && dc < 2) return false;
      if (c.min_value !== undefined && c.max_value !== undefined &&
          String(c.min_value) === String(c.max_value)) return false;
      return true;
    }),
    xColWarnings: (cols) => {
      const warnings: Record<string, string> = {};
      cols.forEach(c => {
        const dc = c.distinct_count ?? c.unique_values?.length;
        if (dc !== undefined && dc <= 2) {
          warnings[c.name] = `Only ${dc} distinct value${dc === 1 ? "" : "s"} — a near-constant axis creates vertical clusters, not a meaningful correlation.`;
        }
      });
      return warnings;
    },
    yCols: (cols) => excludeIdAudit(cols).filter(c => {
      if (!isNumericCol(c)) return false;
      const dc = c.distinct_count ?? c.unique_values?.length;
      if (dc !== undefined && dc < 2) return false;
      if (c.min_value !== undefined && c.max_value !== undefined &&
          String(c.min_value) === String(c.max_value)) return false;
      return true;
    }),
  },

  // ── Histogram ─────────────────────────────────────────────────────────────
  //
  // x_col  — numeric column to bin (required).
  // y_col  — optional numeric column to aggregate per bin (defaults to COUNT(*)).
  // agg_func — SUM / AVG / MIN / MAX (shown only when y_col is selected).
  // Rule — Flat x column: hard block when min === max (nothing to bin).
  // Rule — Very low cardinality: soft warn when dc <= 5 (bar chart is clearer).
  // ──────────────────────────────────────────────────────────────────────────
  histogram: {
    dropdowns: ["x_col", "bin_size"],
    xCols: (cols) =>
      cols.filter(c => {
        if (!isNumericCol(c)) return false;
        if (isIdCol(c)) return false;
        if (isAuditCol(c)) return false;
        const dc = c.distinct_count ?? c.unique_values?.length;
        if (dc !== undefined && dc < 2) return false;
        if (
          c.min_value !== undefined && c.max_value !== undefined &&
          String(c.min_value) === String(c.max_value)
        ) return false;
        return true;
      }),
    xColWarnings: (cols) => {
      const warnings: Record<string, string> = {};
      cols.forEach(c => {
        const dc = c.distinct_count ?? c.unique_values?.length;
        if (dc !== undefined && dc <= 5) {
          warnings[c.name] = `Only ${dc} distinct values — a bar chart may represent this more clearly than a histogram.`;
        }
      });
      return warnings;
    },
    // Optional Y column: any numeric non-ID/audit column (excluding the x_col)
    yCols: (cols) => excludeIdAudit(cols).filter(isNumericCol),
  },

  pie_chart: {
    dropdowns: ["x_col", "y_col", "agg_func"],
    xCols:        _sliceXCols,
    xColWarnings: _sliceXColWarnings,
    yCols:        (cols) => excludeIdAudit(cols).filter(isNumericCol),
  },

  // ── Data Table ─────────────────────────────────────────────────────────────
  // Sensitive columns already removed by L1 applyL1GlobalFilter — passthrough here.
  data_table: {
    dropdowns: [],
    tableCols: (cols) => cols,
  },

};
