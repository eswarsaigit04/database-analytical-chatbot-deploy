export interface ColMeta {
  name: string;
  type?: string;
  description?: string;
  is_pk?: boolean;
  is_categorical?: boolean;
  unique_values?: string[];
  distinct_count?: number;
  null_count?: number;
  nullable?: boolean;
  foreign_key_table?: string | null;
  foreign_key_column?: string | null;
  min_value?: string | number;
  max_value?: string | number;
  first_date?: string;
  last_date?: string;
  is_identifier?: boolean;
  semantic_type?: string;
}

// ── Type classifiers ─────────────────────────────────────────────────────────

const _NUM  = ["int","float","decimal","numeric","double","real","bigint","smallint","tinyint","money","number"];
const _DATE = ["date","time","stamp"];
const _TEXT = ["text","varchar","char","string","enum","varying","clob","nvarchar"];

export const isNumericCol  = (c: ColMeta): boolean => _NUM.some(k  => (c.type || "").toLowerCase().includes(k));
export const isDateCol     = (c: ColMeta): boolean => _DATE.some(k => (c.type || "").toLowerCase().includes(k));
export const isTextCol     = (c: ColMeta): boolean => _TEXT.some(k => (c.type || "").toLowerCase().includes(k));
export const isBooleanCol  = (c: ColMeta): boolean => ["bool","boolean","bit"].some(k => (c.type || "").toLowerCase().includes(k));

// ── Semantic classifiers ─────────────────────────────────────────────────────

const _ID_SUFFIXES = ["_id","_fk","_pk","_key","_uuid"];
const _ID_EXACT    = ["id","uuid","guid","rowid"];
// Column types that are definitively identity/surrogate-key types
const _ID_TYPES    = ["uuid","serial","bigserial","smallserial","uniqueidentifier"];

export const isIdCol = (c: ColMeta): boolean => {
  if (c.is_pk) return true;
  if (c.foreign_key_table) return true;
  const t = (c.type || "").toLowerCase().trim();
  if (_ID_TYPES.some(k => t === k || t.startsWith(k + " ") || t.startsWith(k + "("))) return true;
  const n = c.name.toLowerCase();
  if (_ID_EXACT.includes(n)) return true;
  if (_ID_SUFFIXES.some(s => n.endsWith(s))) return true;
  return false;
};

const _AUDIT_NAMES = [
  "created_at","updated_at","deleted_at","created_by","updated_by",
  "modified_at","modified_by","is_deleted","deleted",
];

export const isAuditCol = (c: ColMeta): boolean =>
  _AUDIT_NAMES.includes(c.name.toLowerCase());

const _SENSITIVE_KW = ["password","passwd","token","secret","hash","session","salt","credential","ssn","cvv"];

export const isSensitiveCol = (c: ColMeta): boolean =>
  _SENSITIVE_KW.some(k => c.name.toLowerCase().includes(k));

// ── Shared exclusions ────────────────────────────────────────────────────────

export const excludeIdAudit = (cols: ColMeta[]): ColMeta[] =>
  cols.filter(c => !isIdCol(c) && !isAuditCol(c));

// ── Schema normalisation helpers ─────────────────────────────────────────────

export function normaliseColumns(raw: unknown): ColMeta[] {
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
        unique_values: Array.isArray(c?.unique_values) ? (c.unique_values as unknown[]).map(String) : undefined,
        distinct_count: typeof c?.distinct_count === "number" ? c.distinct_count : undefined,
        null_count: typeof c?.null_count === "number" ? c.null_count : undefined,
        nullable: typeof c?.nullable === "boolean" ? c.nullable : undefined,
        foreign_key_table: typeof c?.foreign_key_table === "string" ? c.foreign_key_table : null,
        foreign_key_column: typeof c?.foreign_key_column === "string" ? c.foreign_key_column : null,
        min_value: (typeof c?.min_value === "string" || typeof c?.min_value === "number") ? c.min_value : undefined,
        max_value: (typeof c?.max_value === "string" || typeof c?.max_value === "number") ? c.max_value : undefined,
        first_date: typeof c?.first_date === "string" ? c.first_date : undefined,
        last_date: typeof c?.last_date === "string" ? c.last_date : undefined,
        is_identifier: typeof c?.is_identifier === "boolean" ? c.is_identifier : undefined,
        semantic_type: typeof c?.semantic_type === "string" ? c.semantic_type : undefined,
      };
    });
  }
  if (typeof raw === "object") {
    return Object.entries(raw as Record<string, Record<string, unknown> | null | undefined>).map(([colName, meta]) => ({
      name: typeof meta?.name === "string" ? meta.name : colName,
      type: typeof meta?.type === "string" ? meta.type : undefined,
      description: typeof meta?.description === "string" ? meta.description : undefined,
      is_pk: typeof meta?.is_pk === "boolean" ? meta.is_pk : undefined,
      is_categorical: typeof meta?.is_categorical === "boolean" ? meta.is_categorical : undefined,
      unique_values: Array.isArray(meta?.unique_values) ? (meta.unique_values as unknown[]).map(String) : undefined,
      distinct_count: typeof meta?.distinct_count === "number" ? meta.distinct_count : undefined,
      null_count: typeof meta?.null_count === "number" ? meta.null_count : undefined,
      nullable: typeof meta?.nullable === "boolean" ? meta.nullable : undefined,
      foreign_key_table: typeof meta?.foreign_key_table === "string" ? meta.foreign_key_table : null,
      foreign_key_column: typeof meta?.foreign_key_column === "string" ? meta.foreign_key_column : null,
      min_value: (typeof meta?.min_value === "string" || typeof meta?.min_value === "number") ? meta.min_value : undefined,
      max_value: (typeof meta?.max_value === "string" || typeof meta?.max_value === "number") ? meta.max_value : undefined,
      first_date: typeof meta?.first_date === "string" ? meta.first_date : undefined,
      last_date: typeof meta?.last_date === "string" ? meta.last_date : undefined,
      is_identifier: typeof meta?.is_identifier === "boolean" ? meta.is_identifier : undefined,
      semantic_type: typeof meta?.semantic_type === "string" ? meta.semantic_type : undefined,
    }));
  }
  return [];
}

export function isValidColumnName(name: string): boolean {
  if (!name || name.trim() === "" || name === "*") return false;
  if (/^\d+$/.test(name.trim())) return false;
  return true;
}

// ── L1 Global pre-filter — runs once, before any chart/KPI/table-specific logic ─

const _UNSUPPORTED_TYPES = ["bytea","blob","binary","varbinary","image","bit varying"];

export function applyL1GlobalFilter(cols: ColMeta[], totalRows: number): ColMeta[] {
  return cols.filter(c => {
    // Rule 3: column not 100% null (requires total_rows from schema)
    if (totalRows > 0 && c.null_count !== undefined && c.null_count >= totalRows) return false;

    // Rule 4: type must be resolvable — block binary blobs and unsupported types
    const t = (c.type || "").toLowerCase();
    if (_UNSUPPORTED_TYPES.some(u => t === u || t.startsWith(u + " "))) return false;

    // Rule 6: sensitive columns excluded from every surface (passwords, tokens, etc.)
    if (isSensitiveCol(c)) return false;

    return true;
  });
}
