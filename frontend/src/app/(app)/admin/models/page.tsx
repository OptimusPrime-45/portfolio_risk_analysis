"use client";

import { useEffect, useState } from "react";
import {
  Badge,
  Button,
  Card,
  CardHeader,
  EmptyState,
  ErrorState,
  LoadingState,
} from "@/components/ui";
import { api } from "@/lib/api-client";
import { useApi } from "@/lib/use-api";
import type { ModelPortfolio } from "@/lib/types";

interface AllocationDraft {
  asset_class: string;
  min_pct: string;
  target_pct: string;
  max_pct: string;
}

export default function ModelPortfoliosPage() {
  const models = useApi(() => api.adminModelPortfolios());
  const [selectedRisk, setSelectedRisk] = useState<string>("moderate");
  const [allocations, setAllocations] = useState<AllocationDraft[]>([]);
  const [description, setDescription] = useState("");
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [successMsg, setSuccessMsg] = useState<string | null>(null);

  const currentModel: ModelPortfolio | undefined = models.data?.find(
    (m) => m.risk_category === selectedRisk,
  );

  useEffect(() => {
    if (!currentModel) return;
    setDescription(currentModel.description || "");
    setAllocations(
      currentModel.allocations.map((a) => ({
        asset_class: a.asset_class,
        min_pct: String(a.min_pct),
        target_pct: String(a.target_pct),
        max_pct: String(a.max_pct),
      })),
    );
    setError(null);
    setSuccessMsg(null);
  }, [currentModel, selectedRisk]);

  const updateAllocation = (
    assetClass: string,
    field: keyof AllocationDraft,
    val: string,
  ) => {
    setAllocations((prev) =>
      prev.map((item) =>
        item.asset_class === assetClass ? { ...item, [field]: val } : item,
      ),
    );
  };

  const totalTargetPct = allocations.reduce((sum, item) => {
    const val = parseFloat(item.target_pct) || 0;
    return sum + val;
  }, 0);

  const isValidSum = Math.abs(totalTargetPct - 100) < 0.001;

  const handleSave = async () => {
    if (!currentModel) return;
    setError(null);
    setSuccessMsg(null);

    if (!isValidSum) {
      setError(`Target percentages must sum to 100%. Current sum is ${totalTargetPct.toFixed(1)}%.`);
      return;
    }

    // Check min <= target <= max
    for (const alloc of allocations) {
      const min = parseFloat(alloc.min_pct) || 0;
      const target = parseFloat(alloc.target_pct) || 0;
      const max = parseFloat(alloc.max_pct) || 0;
      if (min > target || target > max) {
        setError(`Invalid bounds for ${alloc.asset_class}: Min (${min}%) ≤ Target (${target}%) ≤ Max (${max}%) must hold.`);
        return;
      }
    }

    setSaving(true);
    try {
      await api.saveModelPortfolio({
        risk_category: selectedRisk,
        description,
        allocations: allocations.map((a) => ({
          asset_class: a.asset_class,
          min_pct: parseFloat(a.min_pct),
          target_pct: parseFloat(a.target_pct),
          max_pct: parseFloat(a.max_pct),
        })),
      });
      setSuccessMsg(`Model portfolio successfully updated to version ${(currentModel.version || 1) + 1}.`);
      models.reload();
    } catch (err: unknown) {
      setError(err instanceof Error ? err.message : "Failed to update model portfolio.");
    } finally {
      setSaving(false);
    }
  };

  if (models.loading) return <LoadingState label="Loading model portfolios..." />;
  if (models.error) return <ErrorState message={models.error} onRetry={models.reload} />;

  return (
    <div className="space-y-6">
      <header>
        <h1 className="text-xl font-semibold text-slate-900">Model Portfolio Allocations</h1>
        <p className="text-xs text-slate-500 mt-0.5">
          Configure strategic asset allocation bands (Equity, Debt, Cash, Alternate) for each investor risk profile.
        </p>
      </header>

      {/* Profile Selector Tabs */}
      <div className="flex gap-2 border-b border-slate-200 pb-2">
        {["conservative", "moderate", "aggressive"].map((risk) => {
          const m = models.data?.find((item) => item.risk_category === risk);
          const isSelected = selectedRisk === risk;
          return (
            <button
              key={risk}
              onClick={() => setSelectedRisk(risk)}
              className={`flex items-center gap-2 rounded-md px-4 py-2 text-sm font-medium transition-colors ${
                isSelected
                  ? "bg-slate-900 text-white"
                  : "bg-slate-100 text-slate-700 hover:bg-slate-200"
              }`}
            >
              <span className="capitalize">{risk}</span>
              {m && <Badge tone={isSelected ? "neutral" : "low"}>v{m.version}</Badge>}
            </button>
          );
        })}
      </div>

      {currentModel && (
        <div className="grid gap-6 lg:grid-cols-3">
          <Card className="lg:col-span-2">
            <CardHeader
              title={`${currentModel.name} (Version ${currentModel.version})`}
              subtitle={`Risk Category: ${currentModel.risk_category.toUpperCase()}`}
            />
            <div className="p-6 space-y-6">
              {error && (
                <div className="rounded bg-red-50 p-3 text-xs text-red-700 ring-1 ring-red-200">
                  {error}
                </div>
              )}
              {successMsg && (
                <div className="rounded bg-emerald-50 p-3 text-xs text-emerald-700 ring-1 ring-emerald-200">
                  {successMsg}
                </div>
              )}

              <div>
                <label className="block text-xs font-medium text-slate-700 mb-1">Description</label>
                <input
                  type="text"
                  value={description}
                  onChange={(e) => setDescription(e.target.value)}
                  className="w-full rounded-md border border-slate-300 px-3 py-1.5 text-xs shadow-sm"
                />
              </div>

              {/* Allocation Bands Table */}
              <div className="overflow-hidden rounded-lg border border-slate-200">
                <table className="min-w-full divide-y divide-slate-200 text-xs">
                  <thead className="bg-slate-50 text-slate-600 font-semibold">
                    <tr>
                      <th className="px-4 py-2.5 text-left">Asset Class</th>
                      <th className="px-4 py-2.5 text-right">Min %</th>
                      <th className="px-4 py-2.5 text-right">Target %</th>
                      <th className="px-4 py-2.5 text-right">Max %</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-slate-100 bg-white">
                    {allocations.map((alloc) => (
                      <tr key={alloc.asset_class} className="hover:bg-slate-50">
                        <td className="px-4 py-2 font-medium capitalize text-slate-900">
                          {alloc.asset_class}
                        </td>
                        <td className="px-4 py-2 text-right">
                          <input
                            type="number"
                            step="0.1"
                            min="0"
                            max="100"
                            value={alloc.min_pct}
                            onChange={(e) => updateAllocation(alloc.asset_class, "min_pct", e.target.value)}
                            className="w-20 rounded border border-slate-300 px-2 py-1 text-right text-xs"
                          />
                        </td>
                        <td className="px-4 py-2 text-right">
                          <input
                            type="number"
                            step="0.1"
                            min="0"
                            max="100"
                            value={alloc.target_pct}
                            onChange={(e) => updateAllocation(alloc.asset_class, "target_pct", e.target.value)}
                            className="w-20 rounded border border-slate-300 px-2 py-1 text-right text-xs font-semibold text-indigo-700 bg-indigo-50/30"
                          />
                        </td>
                        <td className="px-4 py-2 text-right">
                          <input
                            type="number"
                            step="0.1"
                            min="0"
                            max="100"
                            value={alloc.max_pct}
                            onChange={(e) => updateAllocation(alloc.asset_class, "max_pct", e.target.value)}
                            className="w-20 rounded border border-slate-300 px-2 py-1 text-right text-xs"
                          />
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>

              {/* Total Summary */}
              <div className="flex items-center justify-between rounded-lg bg-slate-50 p-4 border border-slate-200">
                <div>
                  <p className="text-xs font-medium text-slate-700">Total Target Allocation:</p>
                  <p className={`text-base font-bold ${isValidSum ? "text-emerald-700" : "text-red-600"}`}>
                    {totalTargetPct.toFixed(1)}% {isValidSum ? "✓ (Valid)" : "✗ (Must equal 100%)"}
                  </p>
                </div>
                <Button
                  variant="primary"
                  onClick={handleSave}
                  loading={saving}
                  disabled={!isValidSum || saving}
                >
                  Save as Version {currentModel.version + 1}
                </Button>
              </div>
            </div>
          </Card>

          {/* Allocation Visualization */}
          <Card>
            <CardHeader title="Allocation Distribution" subtitle="Visual Breakdown" />
            <div className="p-5 space-y-4">
              {allocations.map((alloc) => {
                const target = parseFloat(alloc.target_pct) || 0;
                const min = parseFloat(alloc.min_pct) || 0;
                const max = parseFloat(alloc.max_pct) || 0;
                return (
                  <div key={alloc.asset_class} className="space-y-1">
                    <div className="flex justify-between text-xs font-medium">
                      <span className="capitalize text-slate-800">{alloc.asset_class}</span>
                      <span className="text-slate-500">{min}% - {target}% - {max}%</span>
                    </div>
                    <div className="h-2 w-full overflow-hidden rounded-full bg-slate-100">
                      <div
                        className="h-full bg-slate-800 rounded-full transition-all duration-300"
                        style={{ width: `${Math.min(target, 100)}%` }}
                      />
                    </div>
                  </div>
                );
              })}
            </div>
          </Card>
        </div>
      )}
    </div>
  );
}
