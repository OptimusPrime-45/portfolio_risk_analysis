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
import type { ScoringConfigResponse, SeverityBand } from "@/lib/types";

interface BandDraft {
  name: string;
  min_score: string;
  max_score: string;
  health_deduction: string;
  colour_token: string;
  sort_order: number;
}

export default function ScoringConfigurationPage() {
  const scoringData = useApi(() => api.adminScoring());

  const [weightBreach, setWeightBreach] = useState("0.40");
  const [weightAmount, setWeightAmount] = useState("0.40");
  const [weightRule, setWeightRule] = useState("0.20");
  const [capAmount, setCapAmount] = useState("1000000");
  const [bands, setBands] = useState<BandDraft[]>([]);

  const [saving, setSaving] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [successMsg, setSuccessMsg] = useState<string | null>(null);

  useEffect(() => {
    if (!scoringData.data) return;
    const settingObj = scoringData.data.settings || scoringData.data.setting;
    if (settingObj) {
      setWeightBreach(String(settingObj.weight_breach ?? "0.40"));
      setWeightAmount(String(settingObj.weight_amount ?? "0.40"));
      setWeightRule(String(settingObj.weight_rule ?? "0.20"));
      setCapAmount(String(settingObj.amount_normalisation_cap ?? 1000000));
    }
    if (scoringData.data.severity_bands) {
      setBands(
        scoringData.data.severity_bands.map((b) => ({
          name: b.name,
          min_score: String(b.min_score),
          max_score: String(b.max_score),
          health_deduction: String(b.health_deduction),
          colour_token: b.colour_token,
          sort_order: b.sort_order,
        })),
      );
    }
  }, [scoringData.data]);

  const totalWeights =
    (parseFloat(weightBreach) || 0) +
    (parseFloat(weightAmount) || 0) +
    (parseFloat(weightRule) || 0);

  const isWeightsValid = Math.abs(totalWeights - 1.0) < 0.001;

  const updateBand = (index: number, field: keyof BandDraft, value: string | number) => {
    setBands((prev) =>
      prev.map((item, i) => (i === index ? { ...item, [field]: value } : item)),
    );
  };

  const handleSave = async () => {
    setError(null);
    setSuccessMsg(null);

    if (!isWeightsValid) {
      setError(`Weights must sum to 1.00. Current sum is ${totalWeights.toFixed(2)}.`);
      return;
    }

    setSaving(true);
    try {
      await api.saveAdminScoring({
        weight_breach: parseFloat(weightBreach),
        weight_amount: parseFloat(weightAmount),
        weight_rule: parseFloat(weightRule),
        amount_normalisation_cap: parseFloat(capAmount),
        severity_bands: bands.map((b) => ({
          name: b.name,
          min_score: parseFloat(b.min_score),
          max_score: parseFloat(b.max_score),
          health_deduction: parseFloat(b.health_deduction),
          colour_token: b.colour_token,
          sort_order: b.sort_order,
        })),
      });
      setSuccessMsg("Scoring configuration and severity bands saved successfully.");
      scoringData.reload();
    } catch (err: unknown) {
      setError(err instanceof Error ? err.message : "Failed to update scoring configuration.");
    } finally {
      setSaving(false);
    }
  };

  if (scoringData.loading) return <LoadingState label="Loading scoring configuration..." />;
  if (scoringData.error) return <ErrorState message={scoringData.error} onRetry={scoringData.reload} />;

  return (
    <div className="space-y-6">
      <header>
        <h1 className="text-xl font-semibold text-slate-900">Scoring & Severity Band Engine</h1>
        <p className="text-xs text-slate-500 mt-0.5">
          Tune the composite insight priority formula, risk magnitude weights, and portfolio health deduction bands.
        </p>
      </header>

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

      <div className="grid gap-6 lg:grid-cols-12">
        {/* Composite Priority Weights */}
        <div className="lg:col-span-5 space-y-6">
          <Card>
            <CardHeader
              title="Priority Formula Weights"
              subtitle="Score = (W_breach × Breach) + (W_amount × Amount) + (W_rule × RulePriority)"
            />
            <div className="p-5 space-y-4">
              <div>
                <div className="flex justify-between text-xs font-medium text-slate-700">
                  <span>Breach Magnitude Weight</span>
                  <span className="font-mono">{weightBreach}</span>
                </div>
                <input
                  type="range"
                  min="0"
                  max="1"
                  step="0.05"
                  value={weightBreach}
                  onChange={(e) => setWeightBreach(e.target.value)}
                  className="w-full mt-1 accent-slate-900"
                />
              </div>

              <div>
                <div className="flex justify-between text-xs font-medium text-slate-700">
                  <span>Affected Amount Weight</span>
                  <span className="font-mono">{weightAmount}</span>
                </div>
                <input
                  type="range"
                  min="0"
                  max="1"
                  step="0.05"
                  value={weightAmount}
                  onChange={(e) => setWeightAmount(e.target.value)}
                  className="w-full mt-1 accent-slate-900"
                />
              </div>

              <div>
                <div className="flex justify-between text-xs font-medium text-slate-700">
                  <span>Rule Base Priority Weight</span>
                  <span className="font-mono">{weightRule}</span>
                </div>
                <input
                  type="range"
                  min="0"
                  max="1"
                  step="0.05"
                  value={weightRule}
                  onChange={(e) => setWeightRule(e.target.value)}
                  className="w-full mt-1 accent-slate-900"
                />
              </div>

              <div className="pt-2">
                <label className="block text-xs font-medium text-slate-700">
                  Amount Normalisation Cap (₹)
                </label>
                <input
                  type="number"
                  step="50000"
                  value={capAmount}
                  onChange={(e) => setCapAmount(e.target.value)}
                  className="mt-1 w-full rounded-md border border-slate-300 px-3 py-1.5 text-xs shadow-sm"
                />
              </div>

              <div className="flex items-center justify-between pt-2 border-t border-slate-100">
                <span className="text-xs text-slate-600 font-medium">Sum of Weights:</span>
                <span className={`text-sm font-bold ${isWeightsValid ? "text-emerald-700" : "text-red-600"}`}>
                  {totalWeights.toFixed(2)} {isWeightsValid ? "✓" : "✗ (Must sum to 1.00)"}
                </span>
              </div>
            </div>
          </Card>
        </div>

        {/* Severity Bands Editor */}
        <div className="lg:col-span-7 space-y-6">
          <Card>
            <CardHeader
              title="Severity Bands & Health Impact"
              subtitle="Map score ranges to severity tiers and portfolio health score deductions"
            />
            <div className="p-5 space-y-4">
              <div className="overflow-hidden rounded-lg border border-slate-200">
                <table className="min-w-full divide-y divide-slate-200 text-xs">
                  <thead className="bg-slate-50 text-slate-600 font-semibold">
                    <tr>
                      <th className="px-3 py-2 text-left">Band</th>
                      <th className="px-3 py-2 text-right">Min Score</th>
                      <th className="px-3 py-2 text-right">Max Score</th>
                      <th className="px-3 py-2 text-right">Deduction</th>
                      <th className="px-3 py-2 text-center">Token</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-slate-100 bg-white">
                    {bands.map((band, idx) => (
                      <tr key={band.name} className="hover:bg-slate-50">
                        <td className="px-3 py-2 font-semibold capitalize text-slate-900">
                          {band.name}
                        </td>
                        <td className="px-3 py-2 text-right">
                          <input
                            type="number"
                            step="1"
                            value={band.min_score}
                            onChange={(e) => updateBand(idx, "min_score", e.target.value)}
                            className="w-16 rounded border border-slate-300 px-2 py-1 text-right text-xs"
                          />
                        </td>
                        <td className="px-3 py-2 text-right">
                          <input
                            type="number"
                            step="1"
                            value={band.max_score}
                            onChange={(e) => updateBand(idx, "max_score", e.target.value)}
                            className="w-16 rounded border border-slate-300 px-2 py-1 text-right text-xs"
                          />
                        </td>
                        <td className="px-3 py-2 text-right">
                          <input
                            type="number"
                            step="1"
                            value={band.health_deduction}
                            onChange={(e) => updateBand(idx, "health_deduction", e.target.value)}
                            className="w-16 rounded border border-slate-300 px-2 py-1 text-right text-xs font-semibold text-red-600"
                          />
                        </td>
                        <td className="px-3 py-2 text-center">
                          <Badge
                            tone={
                              band.colour_token === "red"
                                ? "critical"
                                : band.colour_token === "orange"
                                ? "high"
                                : band.colour_token === "amber"
                                ? "medium"
                                : "neutral"
                            }
                          >
                            {band.colour_token}
                          </Badge>
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>

              <div className="flex justify-end pt-2">
                <Button
                  variant="primary"
                  onClick={handleSave}
                  loading={saving}
                  disabled={!isWeightsValid || saving}
                >
                  Save Scoring Configuration
                </Button>
              </div>
            </div>
          </Card>
        </div>
      </div>
    </div>
  );
}
