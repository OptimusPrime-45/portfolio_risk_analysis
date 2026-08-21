/**
 * Formatting helpers.
 *
 * Money and probabilities arrive from FastAPI as STRINGS (Pydantic serialises
 * Decimal that way). They are parsed only here, at the point of display, so a
 * float never round-trips back to the API.
 */

/**
 * Indian rupee formatting with lakh/crore grouping.
 *
 * "Rs.8,40,000" - not "Rs.840,000". Western grouping on an Indian advisor's
 * screen reads as a bug, and the brief's expected figures are all quoted in
 * lakhs and crores.
 */
export function formatRupees(value: string | number | null | undefined): string {
  if (value === null || value === undefined || value === "") return "—";
  const amount = typeof value === "string" ? Number(value) : value;
  if (!Number.isFinite(amount)) return "—";

  return new Intl.NumberFormat("en-IN", {
    style: "currency",
    currency: "INR",
    maximumFractionDigits: 0,
  }).format(amount);
}

/** Compact rupees for dense rows: Rs.8.4L, Rs.4.8Cr. */
export function formatRupeesCompact(value: string | number | null | undefined): string {
  if (value === null || value === undefined || value === "") return "—";
  const amount = typeof value === "string" ? Number(value) : value;
  if (!Number.isFinite(amount)) return "—";

  const abs = Math.abs(amount);
  if (abs >= 1_00_00_000) return `₹${(amount / 1_00_00_000).toFixed(2)}Cr`;
  if (abs >= 1_00_000) return `₹${(amount / 1_00_000).toFixed(2)}L`;
  if (abs >= 1_000) return `₹${(amount / 1_000).toFixed(1)}K`;
  return `₹${Math.round(amount)}`;
}

/** A probability fraction ("0.8761") as a percentage ("87.6%"). */
export function formatProbability(
  value: string | number | null | undefined,
  digits = 1,
): string {
  if (value === null || value === undefined || value === "") return "—";
  const fraction = typeof value === "string" ? Number(value) : value;
  if (!Number.isFinite(fraction)) return "—";
  return `${(fraction * 100).toFixed(digits)}%`;
}

/**
 * A probability CHANGE in percentage points, always signed.
 *
 * "+3.9 pts", never "+3.9%" - a change in a probability is measured in points,
 * and calling it a percentage invites the reader to think it is relative.
 */
export function formatDeltaPoints(
  value: string | number | null | undefined,
  digits = 1,
): string {
  if (value === null || value === undefined || value === "") return "—";
  const fraction = typeof value === "string" ? Number(value) : value;
  if (!Number.isFinite(fraction)) return "—";
  const points = fraction * 100;
  const sign = points > 0 ? "+" : "";
  return `${sign}${points.toFixed(digits)} pts`;
}

export function formatPercent(
  value: string | number | null | undefined,
  digits = 1,
): string {
  if (value === null || value === undefined || value === "") return "—";
  const pct = typeof value === "string" ? Number(value) : value;
  if (!Number.isFinite(pct)) return "—";
  return `${pct.toFixed(digits)}%`;
}

export function formatDate(value: string | null | undefined): string {
  if (!value) return "—";
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return "—";
  return new Intl.DateTimeFormat("en-IN", {
    day: "numeric",
    month: "short",
    year: "numeric",
  }).format(date);
}

/**
 * A plain-language band for a goal probability.
 *
 * Deliberately coarse. The model is not precise enough to justify a reader
 * distinguishing 61% from 64%, and a band communicates that honestly.
 */
export function probabilityBand(
  value: string | number | null | undefined,
): { label: string; tone: "critical" | "high" | "medium" | "low" } {
  if (value === null || value === undefined || value === "") {
    return { label: "Not assessed", tone: "low" };
  }
  const fraction = typeof value === "string" ? Number(value) : value;
  if (!Number.isFinite(fraction)) return { label: "Not assessed", tone: "low" };

  if (fraction < 0.25) return { label: "At risk", tone: "critical" };
  if (fraction < 0.5) return { label: "Off track", tone: "high" };
  if (fraction < 0.75) return { label: "Watch", tone: "medium" };
  return { label: "On track", tone: "low" };
}

/** Turn SECTOR_CONCENTRATION into "Sector Concentration". */
export function humaniseRuleCode(code: string): string {
  return code
    .toLowerCase()
    .split("_")
    .map((word) => word.charAt(0).toUpperCase() + word.slice(1))
    .join(" ");
}
