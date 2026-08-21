"use client";

import { useState, useEffect, useMemo } from "react";
import { api } from "@/lib/api-client";
import { Card, CardHeader, LoadingState, ErrorState, Button } from "@/components/ui";
import { formatRupeesCompact } from "@/lib/format";
import type { PortfolioHolding } from "@/lib/types";

interface WhatIfSimulatorProps {
  portfolioId: string;
  currentHealthScore: number;
}

export function WhatIfSimulator({ portfolioId, currentHealthScore }: WhatIfSimulatorProps) {
  const [isOpen, setIsOpen] = useState(false);
  const [holdings, setHoldings] = useState<PortfolioHolding[]>([]);
  const [holdingsLoading, setHoldingsLoading] = useState(false);
  const [holdingsError, setHoldingsError] = useState<string | null>(null);

  // Mutations: holding_id -> delta_value (rupee change from current)
  const [mutations, setMutations] = useState<Record<string, number>>({});

  const [simLoading, setSimLoading] = useState(false);
  const [simError, setSimError] = useState<string | null>(null);
  const [result, setResult] = useState<{
    health_before: number;
    health_after: number;
    health_delta: number;
    prob_before: number | null;
    prob_after: number | null;
  } | null>(null);

  // Fetch holdings when opened
  useEffect(() => {
    if (!isOpen || holdings.length > 0) return;
    setHoldingsLoading(true);
    api
      .getPortfolioHoldings(portfolioId)
      .then((h) => {
        setHoldings(h);
        setHoldingsError(null);
      })
      .catch((err) => setHoldingsError(err.message ?? "Failed to load holdings"))
      .finally(() => setHoldingsLoading(false));
  }, [isOpen, portfolioId]);

  // Computed portfolio totals
  const totalCurrentValue = useMemo(
    () => holdings.reduce((sum, h) => sum + parseFloat(h.current_value), 0),
    [holdings]
  );

  const totalDelta = useMemo(
    () => Object.values(mutations).reduce((sum, v) => sum + v, 0),
    [mutations]
  );

  const totalAfterValue = totalCurrentValue + totalDelta;

  const handleDeltaChange = (holdingId: string, value: string) => {
    const num = parseFloat(value);
    if (isNaN(num) || num === 0) {
      const next = { ...mutations };
      delete next[holdingId];
      setMutations(next);
    } else {
      setMutations({ ...mutations, [holdingId]: num });
    }
  };

  const handleSimulate = async () => {
    if (Object.keys(mutations).length === 0) return;
    setSimLoading(true);
    setSimError(null);
    setResult(null);
    try {
      const payload = {
        portfolio_id: portfolioId,
        mutations: Object.entries(mutations).map(([holding_id, delta_value]) => ({
          holding_id,
          delta_value,
        })),
      };
      const res = await api.runSimulation(payload);
      setResult({
        health_before: Number(res.health_score_before),
        health_after: Number(res.health_score_after),
        health_delta: Number(res.health_delta),
        prob_before: res.probability_before ?? null,
        prob_after: res.probability_after ?? null,
      });
    } catch (err: any) {
      setSimError(err.message ?? "Simulation failed");
      console.error(err);
    } finally {
      setSimLoading(false);
    }
  };

  const handleReset = () => {
    setMutations({});
    setResult(null);
    setSimError(null);
  };

  const mutationCount = Object.keys(mutations).length;

  if (!isOpen) {
    return (
      <Button variant="secondary" onClick={() => setIsOpen(true)}>
        Open What-If Simulator
      </Button>
    );
  }

  return (
    <Card className="border-indigo-200 shadow-md">
      <CardHeader title="What-If Simulator" subtitle="Model trades and see the live impact on Health Score & Goal Probability" />
      <div className="p-5 space-y-4">

        {/* ---- Results Panel (shown after simulation) ---- */}
        {result && (
          <div className="rounded-lg bg-slate-50 border border-slate-200 p-4 space-y-3">
            <h4 className="text-xs font-semibold text-slate-500 uppercase tracking-wider">Simulation Results</h4>
            
            {/* Health Score Row */}
            <div className="grid grid-cols-3 gap-4">
              <div>
                <span className="block text-[10px] text-slate-400 uppercase tracking-wide">Health Score (Before)</span>
                <span className="text-xl font-bold text-slate-700">{result.health_before}</span>
              </div>
              <div>
                <span className="block text-[10px] text-slate-400 uppercase tracking-wide">Health Score (After)</span>
                <span className="text-xl font-bold text-indigo-600">{result.health_after}</span>
              </div>
              <div>
                <span className="block text-[10px] text-slate-400 uppercase tracking-wide">Score Change</span>
                <span className={`text-xl font-bold ${result.health_delta > 0 ? "text-green-600" : result.health_delta < 0 ? "text-red-600" : "text-slate-500"}`}>
                  {result.health_delta > 0 ? "+" : ""}{result.health_delta.toFixed(2)}
                </span>
              </div>
            </div>

            {/* Goal Probability Row */}
            {result.prob_before !== null && result.prob_after !== null && (
              <div className="grid grid-cols-3 gap-4 pt-2 border-t border-slate-200">
                <div>
                  <span className="block text-[10px] text-slate-400 uppercase tracking-wide">Goal Prob. (Before)</span>
                  <span className="text-xl font-bold text-slate-700">{(result.prob_before * 100).toFixed(1)}%</span>
                </div>
                <div>
                  <span className="block text-[10px] text-slate-400 uppercase tracking-wide">Goal Prob. (After)</span>
                  <span className="text-xl font-bold text-indigo-600">{(result.prob_after * 100).toFixed(1)}%</span>
                </div>
                <div>
                  <span className="block text-[10px] text-slate-400 uppercase tracking-wide">Prob. Change</span>
                  {(() => {
                    const d = result.prob_after - result.prob_before;
                    return (
                      <span className={`text-xl font-bold ${d > 0 ? "text-green-600" : d < 0 ? "text-red-600" : "text-slate-500"}`}>
                        {d > 0 ? "+" : ""}{(d * 100).toFixed(1)}%
                      </span>
                    );
                  })()}
                </div>
              </div>
            )}

            {/* Portfolio Value Change */}
            <div className="grid grid-cols-3 gap-4 pt-2 border-t border-slate-200">
              <div>
                <span className="block text-[10px] text-slate-400 uppercase tracking-wide">Portfolio (Before)</span>
                <span className="text-sm font-semibold text-slate-700">{formatRupeesCompact(totalCurrentValue)}</span>
              </div>
              <div>
                <span className="block text-[10px] text-slate-400 uppercase tracking-wide">Portfolio (After)</span>
                <span className="text-sm font-semibold text-indigo-600">{formatRupeesCompact(totalAfterValue)}</span>
              </div>
              <div>
                <span className="block text-[10px] text-slate-400 uppercase tracking-wide">Net Change</span>
                <span className={`text-sm font-semibold ${totalDelta > 0 ? "text-green-600" : totalDelta < 0 ? "text-red-600" : "text-slate-500"}`}>
                  {totalDelta > 0 ? "+" : ""}{formatRupeesCompact(totalDelta)}
                </span>
              </div>
            </div>
          </div>
        )}

        {simError && (
          <div className="rounded border border-red-200 bg-red-50 p-3 text-sm text-red-700">{simError}</div>
        )}

        {/* ---- Holdings Table ---- */}
        {holdingsLoading && <LoadingState label="Loading holdings…" />}
        {holdingsError && <ErrorState message={holdingsError} />}

        {!holdingsLoading && holdings.length > 0 && (
          <div className="space-y-1">
            <p className="text-xs text-slate-500 mb-2">
              Enter a ₹ amount for each holding (positive = buy more, negative = sell).
              {mutationCount > 0 && (
                <span className="ml-2 font-semibold text-indigo-600">
                  {mutationCount} trade{mutationCount > 1 ? "s" : ""} staged
                  {totalDelta !== 0 && ` · Net ${totalDelta > 0 ? "+" : ""}${formatRupeesCompact(totalDelta)}`}
                </span>
              )}
            </p>
            <div className="max-h-72 overflow-y-auto border border-slate-100 rounded-lg">
              <table className="w-full text-sm">
                <thead className="sticky top-0 bg-slate-50 z-10">
                  <tr className="text-left text-[10px] text-slate-500 uppercase tracking-wider border-b border-slate-200">
                    <th className="py-2 px-3">Holding</th>
                    <th className="py-2 px-2 text-right">Current Value</th>
                    <th className="py-2 px-2 text-right">Wt%</th>
                    <th className="py-2 px-2 text-right" style={{ width: 140 }}>Δ Value (₹)</th>
                    <th className="py-2 px-2 text-right">New Value</th>
                    <th className="py-2 px-2 text-right">New Wt%</th>
                  </tr>
                </thead>
                <tbody>
                  {holdings.map((h) => {
                    const currentVal = parseFloat(h.current_value);
                    const delta = mutations[h.id] ?? 0;
                    const newVal = currentVal + delta;
                    const currentWt = parseFloat(h.weight_pct);
                    const newWt = totalAfterValue > 0 ? (newVal / totalAfterValue) * 100 : 0;
                    const wtChange = newWt - currentWt;
                    const hasMutation = h.id in mutations;

                    return (
                      <tr
                        key={h.id}
                        className={`border-b border-slate-50 ${hasMutation ? "bg-indigo-50/40" : "hover:bg-slate-50/60"}`}
                      >
                        <td className="py-2 px-3">
                          <div className="font-medium text-slate-800 truncate max-w-[180px]" title={h.name}>
                            {h.name}
                          </div>
                          <div className="text-[10px] text-slate-400">{h.asset_class}{h.sector ? ` · ${h.sector}` : ""}</div>
                        </td>
                        <td className="py-2 px-2 text-right text-slate-700 tabular-nums whitespace-nowrap">
                          {formatRupeesCompact(h.current_value)}
                        </td>
                        <td className="py-2 px-2 text-right text-slate-500 tabular-nums">
                          {currentWt.toFixed(1)}%
                        </td>
                        <td className="py-2 px-2 text-right">
                          <input
                            type="number"
                            step="10000"
                            placeholder="e.g. 50000 or -30000"
                            value={mutations[h.id] ?? ""}
                            onChange={(e) => handleDeltaChange(h.id, e.target.value)}
                            className={`w-full text-right rounded border px-2 py-1 text-sm outline-none tabular-nums ${
                              hasMutation
                                ? "border-indigo-300 bg-white ring-1 ring-indigo-200"
                                : "border-slate-200 focus:border-indigo-400 focus:ring-1 focus:ring-indigo-400"
                            }`}
                          />
                        </td>
                        <td className={`py-2 px-2 text-right tabular-nums whitespace-nowrap ${hasMutation ? "font-semibold text-indigo-700" : "text-slate-400"}`}>
                          {hasMutation ? formatRupeesCompact(newVal) : "—"}
                        </td>
                        <td className="py-2 px-2 text-right tabular-nums whitespace-nowrap">
                          {hasMutation ? (
                            <span className="text-slate-700">
                              {newWt.toFixed(1)}%
                              <span className={`ml-1 text-[10px] ${wtChange > 0 ? "text-green-600" : wtChange < 0 ? "text-red-500" : "text-slate-400"}`}>
                                ({wtChange > 0 ? "+" : ""}{wtChange.toFixed(1)})
                              </span>
                            </span>
                          ) : (
                            <span className="text-slate-400">—</span>
                          )}
                        </td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </div>
          </div>
        )}

        {!holdingsLoading && holdings.length === 0 && !holdingsError && (
          <p className="text-sm text-slate-400 italic">No holdings found for this portfolio.</p>
        )}

        {/* ---- Actions ---- */}
        <div className="flex items-center gap-3 pt-2">
          <Button
            variant="primary"
            onClick={handleSimulate}
            disabled={simLoading || mutationCount === 0}
          >
            {simLoading ? "Running Monte Carlo…" : `Simulate ${mutationCount} trade${mutationCount !== 1 ? "s" : ""}`}
          </Button>
          {mutationCount > 0 && (
            <Button variant="secondary" onClick={handleReset}>
              Reset
            </Button>
          )}
          <Button variant="secondary" onClick={() => { setIsOpen(false); handleReset(); }}>
            Close
          </Button>
        </div>
      </div>
    </Card>
  );
}
