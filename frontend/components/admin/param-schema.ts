/**
 * `param_schema_json` → form fields.
 *
 * The whole point of the admin console is that adding a rule to the backend
 * catalogue must not require a UI change: the threshold form is rendered from
 * whatever `param_schema_json` the rule definition carries. This module is the
 * only place that knows how to read that JSON.
 *
 * The seeded shape (`backend/app/engine/defaults.py`) is a **map** of
 * `key -> {type, label, min, max, step, help}`. The `types/admin.ts` mirror
 * describes a `{fields: [...]}` array instead, so both are accepted, and a rule
 * with no schema at all falls back to inferring fields from its default params
 * — a new rule is still editable before anyone writes its schema.
 */
import type { Dict } from "./contracts";

export type ParamFieldType =
  | "number"
  | "percent"
  | "currency"
  | "integer"
  | "boolean"
  | "string"
  | "band";

/** How a `band` param stores its value. */
export type BandKind =
  /** `{min, max}` — e.g. `profile_equity_band`. */
  | "range"
  /** `{equity: {min, target, max}, ...}` — e.g. `model_allocation`. */
  | "matrix";

export interface ParamField {
  key: string;
  label: string;
  type: ParamFieldType;
  min?: number;
  max?: number;
  step?: number;
  help?: string;
  unit?: string | null;
  required?: boolean;
  /** Only meaningful when `type === "band"`. */
  bandKind: BandKind;
}

type Raw = Record<string, unknown>;

function asRecord(value: unknown): Raw | null {
  return typeof value === "object" && value !== null && !Array.isArray(value)
    ? (value as Raw)
    : null;
}

function asNumber(value: unknown): number | undefined {
  if (typeof value === "number" && Number.isFinite(value)) return value;
  if (typeof value === "string" && value.trim() !== "") {
    const parsed = Number(value);
    if (Number.isFinite(parsed)) return parsed;
  }
  return undefined;
}

function titleise(key: string): string {
  return key
    .replace(/_/g, " ")
    .replace(/\bpct\b/g, "%")
    .replace(/\bpp\b/g, "pp")
    .replace(/^\w/, (c) => c.toUpperCase());
}

const KNOWN_TYPES: ReadonlySet<string> = new Set([
  "number",
  "percent",
  "currency",
  "integer",
  "boolean",
  "string",
  "band",
]);

/** Best-effort type when a rule ships no schema for one of its params. */
function inferType(key: string, value: unknown): ParamFieldType {
  if (asRecord(value)) return "band";
  if (typeof value === "boolean") return "boolean";
  if (typeof value === "string") return "string";
  if (/_pct$|_percent$|_share$/.test(key)) return "percent";
  if (/_amount$|_cap$|_value$|_rupees$/.test(key)) return "currency";
  if (/^min_|^max_|_count$|_holdings$|_days$/.test(key)) return "integer";
  return "number";
}

/** `{min, max}` vs `{equity: {...}}`. Decided from the value, not the schema. */
function inferBandKind(value: unknown): BandKind {
  const record = asRecord(value);
  if (!record) return "range";
  const nested = Object.values(record).some((entry) => asRecord(entry) !== null);
  return nested ? "matrix" : "range";
}

function fieldFrom(key: string, descriptor: unknown, value: unknown): ParamField {
  const raw = asRecord(descriptor) ?? {};
  const declared = typeof raw.type === "string" ? raw.type : "";
  const type = (KNOWN_TYPES.has(declared) ? declared : inferType(key, value)) as ParamFieldType;
  const help = typeof raw.help === "string" ? raw.help : undefined;
  const description = typeof raw.description === "string" ? raw.description : undefined;

  return {
    key,
    label: typeof raw.label === "string" && raw.label ? raw.label : titleise(key),
    type,
    min: asNumber(raw.min),
    max: asNumber(raw.max),
    step: asNumber(raw.step),
    help: help ?? description,
    unit: typeof raw.unit === "string" ? raw.unit : null,
    required: raw.required === true,
    bandKind: type === "band" ? inferBandKind(value) : "range",
  };
}

/**
 * Every editable param for a rule, in a stable order.
 *
 * `resolvedValues` is the merged config for the currently selected scope; it is
 * only used to disambiguate band shapes and to invent fields for params that
 * exist in the data but not in the schema (so nothing is silently uneditable).
 */
export function paramFieldsFrom(
  paramSchemaJson: Dict | undefined,
  resolvedValues: Dict = {},
): ParamField[] {
  const schema = asRecord(paramSchemaJson) ?? {};
  const fields: ParamField[] = [];
  const seen = new Set<string>();

  // Shape B — `{fields: [{key, ...}]}`.
  if (Array.isArray(schema.fields)) {
    for (const entry of schema.fields) {
      const raw = asRecord(entry);
      const key = raw && typeof raw.key === "string" ? raw.key : "";
      if (!key || seen.has(key)) continue;
      seen.add(key);
      fields.push(fieldFrom(key, raw, resolvedValues[key]));
    }
  }

  // Shape A — `{max_sector_pct: {type: "percent", ...}}`.
  for (const [key, descriptor] of Object.entries(schema)) {
    if (key === "fields" || seen.has(key)) continue;
    if (!asRecord(descriptor)) continue;
    seen.add(key);
    fields.push(fieldFrom(key, descriptor, resolvedValues[key]));
  }

  // Anything present in the resolved config but absent from the schema.
  for (const [key, value] of Object.entries(resolvedValues)) {
    if (seen.has(key)) continue;
    seen.add(key);
    fields.push(fieldFrom(key, null, value));
  }

  return fields;
}

// ---------------------------------------------------------------------------
// Values
// ---------------------------------------------------------------------------
export interface RangeBand {
  min: number;
  max: number;
}

export interface MatrixBandRow {
  min: number;
  target: number;
  max: number;
}

export function readRangeBand(value: unknown): RangeBand {
  const record = asRecord(value) ?? {};
  return { min: asNumber(record.min) ?? 0, max: asNumber(record.max) ?? 0 };
}

export function readMatrixBand(value: unknown): Record<string, MatrixBandRow> {
  const record = asRecord(value) ?? {};
  const out: Record<string, MatrixBandRow> = {};
  for (const [key, entry] of Object.entries(record)) {
    const row = asRecord(entry) ?? {};
    out[key] = {
      min: asNumber(row.min) ?? 0,
      target: asNumber(row.target) ?? 0,
      max: asNumber(row.max) ?? 0,
    };
  }
  return out;
}

/** Render a param value as a short, unit-aware string for tables and diffs. */
export function describeParamValue(field: ParamField | undefined, value: unknown): string {
  if (value === null || value === undefined || value === "") return "—";
  const type = field?.type ?? inferType(field?.key ?? "", value);

  if (type === "band") {
    const record = asRecord(value);
    if (!record) return String(value);
    if (inferBandKind(value) === "range") {
      const band = readRangeBand(value);
      return `${band.min}–${band.max}%`;
    }
    const rows = readMatrixBand(value);
    const keys = Object.keys(rows);
    return keys.length ? `${keys.length} asset classes` : "—";
  }
  if (type === "boolean") return value === true ? "Yes" : "No";
  if (type === "string") return String(value);

  const n = asNumber(value);
  if (n === undefined) return String(value);
  if (type === "percent") return `${n}%`;
  if (type === "currency") return `₹${n.toLocaleString("en-IN")}`;
  return String(n);
}

/** Deep-ish equality good enough for JSON param values. */
export function paramValuesEqual(a: unknown, b: unknown): boolean {
  if (a === b) return true;
  if (typeof a === "number" || typeof b === "number") {
    const left = asNumber(a);
    const right = asNumber(b);
    if (left !== undefined && right !== undefined) return left === right;
  }
  const ra = asRecord(a);
  const rb = asRecord(b);
  if (ra && rb) {
    const keys = new Set([...Object.keys(ra), ...Object.keys(rb)]);
    for (const key of keys) {
      if (!paramValuesEqual(ra[key], rb[key])) return false;
    }
    return true;
  }
  if (Array.isArray(a) && Array.isArray(b)) {
    return a.length === b.length && a.every((item, i) => paramValuesEqual(item, b[i]));
  }
  return false;
}

export { asNumber as parseNumeric };
