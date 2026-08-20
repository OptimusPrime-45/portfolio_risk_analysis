import { CHART_COLORS, chartColor } from "@/lib/severity";
import { ASSET_CLASS, type AssetClass } from "@/types/enums";

/**
 * Colour follows the **entity**, never its rank.
 *
 * Filtering or re-sorting the allocation donut must not repaint the surviving
 * slices, so asset classes get a fixed slot in the `chart-1..8` ramp rather
 * than an index off the sorted array. The order below is also the legend order
 * and was chosen so that no two adjacent swatches collide under deuteranopia
 * or protanopia (the amber and orange steps are deliberately separated).
 *
 * `Unclassified` is intentionally the neutral grey step: per architecture.md
 * 4.1 it is a data-quality bucket, not a real exposure, and it must not read as
 * one more competing category.
 */

/** Legend / stacking order for asset classes. */
export const ASSET_CLASS_ORDER: readonly AssetClass[] = [
  ASSET_CLASS.EQUITY,
  ASSET_CLASS.DEBT,
  ASSET_CLASS.HYBRID,
  ASSET_CLASS.COMMODITY,
  ASSET_CLASS.CASH,
  ASSET_CLASS.ALTERNATE,
  ASSET_CLASS.UNCLASSIFIED,
];

/** Fixed slot per asset class, indexed into `CHART_COLORS`. */
const ASSET_CLASS_SLOT: Record<string, number> = {
  [ASSET_CLASS.EQUITY]: 0, // chart-1 blue
  [ASSET_CLASS.DEBT]: 1, // chart-2 green
  [ASSET_CLASS.HYBRID]: 3, // chart-4 violet
  [ASSET_CLASS.COMMODITY]: 5, // chart-6 amber
  [ASSET_CLASS.CASH]: 4, // chart-5 cyan
  [ASSET_CLASS.ALTERNATE]: 2, // chart-3 orange
  [ASSET_CLASS.UNCLASSIFIED]: 7, // chart-8 neutral grey
};

export function assetClassColor(assetClass: string): string {
  const slot = ASSET_CLASS_SLOT[assetClass.toLowerCase()];
  return slot === undefined ? CHART_COLORS[7] : CHART_COLORS[slot];
}

export function assetClassRank(assetClass: string): number {
  const index = ASSET_CLASS_ORDER.indexOf(assetClass.toLowerCase() as AssetClass);
  return index === -1 ? ASSET_CLASS_ORDER.length : index;
}

/**
 * Stable colour for a free-text dimension (sector, AMC). Hashing the *name*
 * keeps a sector the same colour between clients and between runs, which
 * index-by-position would not.
 */
export function stableColor(key: string): string {
  let hash = 0;
  for (let i = 0; i < key.length; i += 1) {
    hash = (hash * 31 + key.charCodeAt(i)) >>> 0;
  }
  return chartColor(hash % CHART_COLORS.length);
}
