/**
 * Tests for the frontend's pure logic.
 *
 * Not component tests - there is no DOM harness here, and adding one under the
 * deadline would cost more than it protects. What IS covered is the logic that
 * can be silently wrong on screen: rupee grouping, the delta arithmetic behind
 * the demo's closing scene, and the phrasing guard that keeps analysis from
 * reading like advice.
 */

import { describe, expect, it } from "vitest";

import { toConversationPrompt } from "@/components/action-card";
import { diffBook, type BookSnapshot } from "@/components/book-impact";
import {
  formatDeltaPoints,
  formatProbability,
  formatRupees,
  formatRupeesCompact,
  humaniseRuleCode,
  probabilityBand,
} from "@/lib/format";
import type { TriageQueueItem } from "@/lib/types";

// ---------------------------------------------------------------------------
// Formatting
// ---------------------------------------------------------------------------

describe("formatRupees", () => {
  it("uses Indian lakh/crore grouping, not western thousands", () => {
    // 8,40,000 - western grouping (840,000) reads as a bug to an Indian advisor
    expect(formatRupees("840000")).toContain("8,40,000");
  });

  it("renders an em dash for missing values rather than NaN", () => {
    expect(formatRupees(null)).toBe("—");
    expect(formatRupees(undefined)).toBe("—");
    expect(formatRupees("")).toBe("—");
    expect(formatRupees("not-a-number")).toBe("—");
  });
});

describe("formatRupeesCompact", () => {
  it("uses crore and lakh units", () => {
    expect(formatRupeesCompact("48000000")).toBe("₹4.80Cr");
    expect(formatRupeesCompact("840000")).toBe("₹8.40L");
    expect(formatRupeesCompact("25000")).toBe("₹25.0K");
  });

  it("handles the mandated demo figures", () => {
    expect(formatRupeesCompact("240000")).toBe("₹2.40L"); // Scenario 1
    expect(formatRupeesCompact("220000")).toBe("₹2.20L"); // Scenario 2
    expect(formatRupeesCompact("660000")).toBe("₹6.60L"); // Scenario 3
    expect(formatRupeesCompact("320000")).toBe("₹3.20L"); // Scenario 4
  });
});

describe("formatProbability", () => {
  it("renders a fraction as a percentage", () => {
    expect(formatProbability("0.8761")).toBe("87.6%");
    expect(formatProbability("0.0429")).toBe("4.3%");
  });

  it("returns an em dash when there is no projection", () => {
    expect(formatProbability(null)).toBe("—");
  });
});

describe("formatDeltaPoints", () => {
  it("labels a probability change in POINTS, not percent", () => {
    // Calling a change in a probability a percentage invites reading it as
    // relative, which would misstate the number the product is built around.
    expect(formatDeltaPoints("0.0393")).toBe("+3.9 pts");
    expect(formatDeltaPoints("-0.0212")).toBe("-2.1 pts");
  });

  it("always signs a positive delta", () => {
    expect(formatDeltaPoints("0.07")).toMatch(/^\+/);
  });
});

describe("probabilityBand", () => {
  it("bands coarsely, because the model is not precise to the point", () => {
    expect(probabilityBand("0.10").label).toBe("At risk");
    expect(probabilityBand("0.35").label).toBe("Off track");
    expect(probabilityBand("0.60").label).toBe("Watch");
    expect(probabilityBand("0.90").label).toBe("On track");
  });

  it("distinguishes 'not assessed' from 'at risk'", () => {
    // A client with no projection must never read as though they are on track,
    // nor be scored as the worst case (PRD M6).
    expect(probabilityBand(null).label).toBe("Not assessed");
  });
});

describe("humaniseRuleCode", () => {
  it("turns rule codes into readable titles", () => {
    expect(humaniseRuleCode("SECTOR_CONCENTRATION")).toBe("Sector Concentration");
    expect(humaniseRuleCode("ASSET_ALLOCATION_MISMATCH")).toBe(
      "Asset Allocation Mismatch",
    );
  });
});

// ---------------------------------------------------------------------------
// Phrasing guard (Readme S17)
// ---------------------------------------------------------------------------

describe("toConversationPrompt", () => {
  it("leaves an existing conversation prompt alone", () => {
    const text = "Discuss trimming ₹2.4L of financial exposure.";
    expect(toConversationPrompt(text)).toBe(text);
  });

  it("converts a directive into a prompt", () => {
    // "Sell X" reaching the screen would turn rule-based analysis into
    // something that reads like regulated advice.
    expect(toConversationPrompt("Sell 5% of Reliance.")).toBe(
      "Discuss: sell 5% of Reliance.",
    );
  });

  it("recognises Review and Consider as prompts too", () => {
    expect(toConversationPrompt("Review the cash position.")).toBe(
      "Review the cash position.",
    );
    expect(toConversationPrompt("Consider rebalancing.")).toBe(
      "Consider rebalancing.",
    );
  });
});

// ---------------------------------------------------------------------------
// The demo's closing scene
// ---------------------------------------------------------------------------

function client(
  id: string,
  probability: string | null,
  name = `Client ${id}`,
): TriageQueueItem {
  return {
    investor_id: id,
    client_code: id.toUpperCase(),
    full_name: name,
    risk_category: "moderate",
    portfolio_value: "2000000",
    triage_score: "40.00",
    probability,
    goal_risk: null,
    recoverable: null,
    value_at_stake: null,
    goal_type: "retirement",
    target_amount: "30000000",
    horizon_years: 20,
    assumption_set_id: null,
    assumption_set_version: 1,
    analysis_run_id: "run-1",
    analysed_at: null,
    best_action: null,
    open_insight_count: 0,
    is_ranked: probability !== null,
    unranked_reason: null,
  };
}

function snapshot(items: TriageQueueItem[]): BookSnapshot {
  return { takenAt: "2026-08-21T09:00:00Z", items };
}

describe("diffBook", () => {
  it("computes the per-client change in percentage points", () => {
    const deltas = diffBook(
      snapshot([client("a", "0.60")]),
      snapshot([client("a", "0.45")]),
    );
    expect(deltas).toHaveLength(1);
    expect(deltas[0].deltaPoints).toBeCloseTo(-15, 5);
  });

  it("orders the largest deterioration first — that is what the demo shows", () => {
    const deltas = diffBook(
      snapshot([client("a", "0.60"), client("b", "0.80"), client("c", "0.50")]),
      snapshot([client("a", "0.55"), client("b", "0.50"), client("c", "0.49")]),
    );
    expect(deltas.map((d) => d.investorId)).toEqual(["b", "a", "c"]);
  });

  it("flags clients that crossed from on-track into at-risk", () => {
    const deltas = diffBook(
      snapshot([client("a", "0.62"), client("b", "0.40")]),
      snapshot([client("a", "0.38"), client("b", "0.30")]),
    );
    const crossed = deltas.filter((d) => d.crossedIntoRisk).map((d) => d.investorId);
    // 'b' worsened but was already below 50% - it did not CROSS
    expect(crossed).toEqual(["a"]);
  });

  it("records the band transition, not just the number", () => {
    const deltas = diffBook(
      snapshot([client("a", "0.90")]),
      snapshot([client("a", "0.10")]),
    );
    expect(deltas[0].bandBefore).toBe("On track");
    expect(deltas[0].bandAfter).toBe("At risk");
  });

  it("treats an unassessed client as unchanged rather than as a plunge to zero", () => {
    const deltas = diffBook(
      snapshot([client("a", null)]),
      snapshot([client("a", null)]),
    );
    expect(deltas[0].deltaPoints).toBe(0);
    expect(deltas[0].crossedIntoRisk).toBe(false);
  });

  it("handles a client appearing only after the re-run", () => {
    const deltas = diffBook(snapshot([]), snapshot([client("new", "0.50")]));
    expect(deltas).toHaveLength(1);
    expect(deltas[0].before).toBeNull();
    expect(deltas[0].deltaPoints).toBe(0);
  });

  it("returns nothing for an empty book", () => {
    expect(diffBook(snapshot([]), snapshot([]))).toEqual([]);
  });
});
