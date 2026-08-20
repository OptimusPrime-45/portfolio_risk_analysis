/** Shared primitives for the API mirrors. */

export type UUID = string;

/** ISO-8601 date string, e.g. "2026-08-20". */
export type ISODate = string;

/** ISO-8601 datetime string, e.g. "2026-08-20T10:14:22Z". */
export type ISODateTime = string;

/**
 * Money and percentages stay Decimal end-to-end on the backend. Pydantic v2
 * serialises Decimal to a JSON *string* by default, but hand-written responses
 * and the simulator sometimes emit numbers — accept both and let
 * `lib/format.ts` normalise.
 */
export type Numeric = number | string;
export type Money = Numeric;
export type Pct = Numeric;

export interface Paginated<T> {
  items: T[];
  total: number;
  page: number;
  page_size: number;
  has_more?: boolean;
}

/** FastAPI's default error envelope. */
export interface ApiErrorBody {
  detail?: string | { msg?: string; loc?: (string | number)[]; type?: string }[];
  message?: string;
  code?: string;
  [key: string]: unknown;
}

export interface Timestamped {
  created_at?: ISODateTime;
  updated_at?: ISODateTime;
}
