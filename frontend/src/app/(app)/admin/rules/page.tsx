"use client";

import { useState } from "react";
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
import { formatDate } from "@/lib/format";
import { useApi } from "@/lib/use-api";
import type {
  AdminRuleConfig,
  AdminRuleCreate,
  AdminRuleDefinition,
  PreviewImpactResponse,
} from "@/lib/types";

export default function RulesManagementPage() {
  const rules = useApi(() => api.adminRules());
  const [selectedRule, setSelectedRule] = useState<AdminRuleDefinition | null>(null);
  const [configs, setConfigs] = useState<AdminRuleConfig[]>([]);
  const [loadingConfigs, setLoadingConfigs] = useState(false);

  // Custom rule creation state
  const [isCreateOpen, setIsCreateOpen] = useState(false);
  const [createForm, setCreateForm] = useState<AdminRuleCreate>({
    code: "",
    name: "",
    description: "",
    insight_type: "risk",
    dimension: "sector",
    default_params_json: { max_sector_pct: 30 },
    param_schema_json: { max_sector_pct: { type: "number", min: 5, max: 100 } },
    explanation_template: "{dimension_value} makes up {observed:.1f}% against {threshold:.1f}% limit.",
    action_template: "Discuss trimming ~{affected_amount} of {dimension_value}.",
    default_priority_weight: 7,
  });
  const [createSubmitting, setCreateSubmitting] = useState(false);
  const [createError, setCreateError] = useState<string | null>(null);

  // Scoped config update state
  const [configScope, setConfigScope] = useState<"global" | "risk_category">("risk_category");
  const [configScopeKey, setConfigScopeKey] = useState("moderate");
  const [configParamsStr, setConfigParamsStr] = useState('{"max_sector_pct": 30}');
  const [configPriority, setConfigPriority] = useState("7");
  const [configSaving, setConfigSaving] = useState(false);
  const [configError, setConfigError] = useState<string | null>(null);

  // Preview Impact state
  const [previewParamStr, setPreviewParamStr] = useState('{"max_sector_pct": 25}');
  const [previewing, setPreviewing] = useState(false);
  const [previewResult, setPreviewResult] = useState<PreviewImpactResponse | null>(null);
  const [previewError, setPreviewError] = useState<string | null>(null);

  const handleSelectRule = async (rule: AdminRuleDefinition) => {
    setSelectedRule(rule);
    setLoadingConfigs(true);
    setPreviewResult(null);
    try {
      const data = await api.adminRuleConfigs(rule.code);
      setConfigs(data);
      if (rule.default_params_json) {
        setConfigParamsStr(JSON.stringify(rule.default_params_json, null, 2));
        setPreviewParamStr(JSON.stringify(rule.default_params_json, null, 2));
      }
    } catch {
      setConfigs([]);
    } finally {
      setLoadingConfigs(false);
    }
  };

  const handleCreateRule = async (e: React.FormEvent) => {
    e.preventDefault();
    setCreateSubmitting(true);
    setCreateError(null);
    try {
      await api.createAdminRule(createForm);
      setIsCreateOpen(false);
      rules.reload();
    } catch (err: unknown) {
      setCreateError(err instanceof Error ? err.message : "Failed to create rule.");
    } finally {
      setCreateSubmitting(false);
    }
  };

  const handleSaveConfig = async () => {
    if (!selectedRule) return;
    setConfigSaving(true);
    setConfigError(null);
    try {
      const parsedParams = JSON.parse(configParamsStr);
      await api.saveAdminRuleConfig(selectedRule.code, {
        scope_type: configScope,
        scope_ref_key: configScope === "global" ? null : configScopeKey,
        params_json: parsedParams,
        priority_weight: parseInt(configPriority, 10) || selectedRule.default_priority_weight,
        is_enabled: true,
      });
      // reload configs
      const updated = await api.adminRuleConfigs(selectedRule.code);
      setConfigs(updated);
    } catch (err: unknown) {
      setConfigError(err instanceof Error ? err.message : "Failed to update configuration.");
    } finally {
      setConfigSaving(false);
    }
  };

  const handleRunPreview = async () => {
    if (!selectedRule) return;
    setPreviewing(true);
    setPreviewError(null);
    try {
      const parsed = JSON.parse(previewParamStr);
      const res = await api.previewRuleImpact(selectedRule.code, {
        params_json: parsed,
        scope_type: configScope,
        scope_ref_key: configScope === "global" ? null : configScopeKey,
      });
      setPreviewResult(res);
    } catch (err: unknown) {
      setPreviewError(err instanceof Error ? err.message : "Preview calculation failed.");
    } finally {
      setPreviewing(false);
    }
  };

  if (rules.loading) return <LoadingState label="Loading rules catalogue..." />;
  if (rules.error) return <ErrorState message={rules.error} onRetry={rules.reload} />;

  return (
    <div className="space-y-6">
      <header className="flex items-center justify-between">
        <div>
          <h1 className="text-xl font-semibold text-slate-900">Rule Governance & Catalogue</h1>
          <p className="text-xs text-slate-500 mt-0.5">
            Configure risk thresholds, version scoped policies, and simulate live portfolio impact.
          </p>
        </div>
        <Button variant="primary" onClick={() => setIsCreateOpen(true)}>
          Create Custom Rule
        </Button>
      </header>

      <div className="grid gap-6 lg:grid-cols-12">
        {/* Rules Table */}
        <div className="lg:col-span-6 space-y-4">
          <Card>
            <CardHeader
              title="Rule Catalogue"
              subtitle={`${(Array.isArray(rules.data) ? rules.data.length : 0)} registered rules`}
            />
            <div className="divide-y divide-slate-100">
              {(Array.isArray(rules.data) ? rules.data : []).map((rule) => {
                const isSelected = selectedRule?.id === rule.id;
                return (
                  <div
                    key={rule.id}
                    onClick={() => handleSelectRule(rule)}
                    className={`p-4 cursor-pointer transition-colors ${
                      isSelected ? "bg-indigo-50/60 border-l-4 border-indigo-600" : "hover:bg-slate-50"
                    }`}
                  >
                    <div className="flex items-center justify-between">
                      <div className="flex items-center gap-2">
                        <span className="font-semibold text-sm text-slate-900">{rule.name}</span>
                        {rule.is_system ? (
                          <Badge tone="neutral">System</Badge>
                        ) : (
                          <Badge tone="positive">Custom</Badge>
                        )}
                      </div>
                      <Badge tone={rule.insight_type === "risk" ? "critical" : "positive"}>
                        {rule.insight_type.toUpperCase()}
                      </Badge>
                    </div>
                    <p className="text-xs text-slate-500 mt-1">{rule.description || "No description provided."}</p>
                    <div className="flex items-center gap-4 mt-2 text-xs text-slate-400 font-mono">
                      <span>Code: {rule.code}</span>
                      <span>Dim: {rule.dimension}</span>
                      <span>Weight: {rule.default_priority_weight}/10</span>
                    </div>
                  </div>
                );
              })}
            </div>
          </Card>
        </div>

        {/* Configuration & Preview Impact Drawer */}
        <div className="lg:col-span-6 space-y-6">
          {selectedRule ? (
            <>
              {/* Scoped Configuration Editor */}
              <Card>
                <CardHeader
                  title={`Configure: ${selectedRule.name}`}
                  subtitle={`Code: ${selectedRule.code}`}
                />
                <div className="p-5 space-y-4">
                  {configError && (
                    <div className="rounded bg-red-50 p-2.5 text-xs text-red-700">{configError}</div>
                  )}

                  <div className="grid grid-cols-2 gap-4">
                    <div>
                      <label className="block text-xs font-medium text-slate-700">Scope Type</label>
                      <select
                        className="mt-1 block w-full rounded-md border border-slate-300 bg-white px-3 py-1.5 text-xs shadow-sm"
                        value={configScope}
                        onChange={(e) => setConfigScope(e.target.value as "global" | "risk_category")}
                      >
                        <option value="risk_category">Risk Category</option>
                        <option value="global">Global</option>
                      </select>
                    </div>
                    {configScope === "risk_category" && (
                      <div>
                        <label className="block text-xs font-medium text-slate-700">Risk Category</label>
                        <select
                          className="mt-1 block w-full rounded-md border border-slate-300 bg-white px-3 py-1.5 text-xs shadow-sm"
                          value={configScopeKey}
                          onChange={(e) => setConfigScopeKey(e.target.value)}
                        >
                          <option value="conservative">Conservative</option>
                          <option value="moderate">Moderate</option>
                          <option value="aggressive">Aggressive</option>
                        </select>
                      </div>
                    )}
                  </div>

                  <div>
                    <label className="block text-xs font-medium text-slate-700">
                      Parameters (JSON)
                    </label>
                    <textarea
                      rows={3}
                      value={configParamsStr}
                      onChange={(e) => setConfigParamsStr(e.target.value)}
                      className="mt-1 block w-full font-mono rounded-md border border-slate-300 px-3 py-2 text-xs shadow-sm focus:border-indigo-500"
                    />
                  </div>

                  <div className="flex items-center justify-between pt-2">
                    <span className="text-xs text-slate-500">
                      Active Version: {configs.find((c) => c.superseded_by_id === null)?.version || 1}
                    </span>
                    <Button
                      variant="primary"
                      onClick={handleSaveConfig}
                      loading={configSaving}
                      disabled={configSaving}
                    >
                      Save as New Version
                    </Button>
                  </div>
                </div>
              </Card>

              {/* Simulation / Preview Impact Card */}
              <Card>
                <CardHeader
                  title="Impact Simulation Playground"
                  subtitle="Simulate policy parameter adjustments against live client portfolios"
                />
                <div className="p-5 space-y-4">
                  {previewError && (
                    <div className="rounded bg-red-50 p-2.5 text-xs text-red-700">{previewError}</div>
                  )}
                  <div>
                    <label className="block text-xs font-medium text-slate-700">
                      Test Parameters (JSON)
                    </label>
                    <textarea
                      rows={2}
                      value={previewParamStr}
                      onChange={(e) => setPreviewParamStr(e.target.value)}
                      className="mt-1 block w-full font-mono rounded-md border border-slate-300 px-3 py-1.5 text-xs shadow-sm"
                    />
                  </div>
                  <Button
                    variant="secondary"
                    className="w-full"
                    onClick={handleRunPreview}
                    loading={previewing}
                    disabled={previewing}
                  >
                    Run Impact Simulation
                  </Button>

                  {previewResult && (
                    <div className="rounded-lg bg-slate-50 p-4 border border-slate-200 space-y-3">
                      <div className="grid grid-cols-3 gap-2 text-center">
                        <div className="bg-white p-2 rounded border border-slate-100">
                          <p className="text-xs text-slate-500">Affected Portfolios</p>
                          <p className="text-base font-bold text-slate-900">
                            {previewResult.affected_portfolios_count} / {previewResult.total_portfolios_evaluated}
                          </p>
                        </div>
                        <div className="bg-white p-2 rounded border border-slate-100">
                          <p className="text-xs text-red-600">New Insights</p>
                          <p className="text-base font-bold text-red-700">{previewResult.new_insights_count}</p>
                        </div>
                        <div className="bg-white p-2 rounded border border-slate-100">
                          <p className="text-xs text-emerald-600">Resolved</p>
                          <p className="text-base font-bold text-emerald-700">{previewResult.resolved_insights_count}</p>
                        </div>
                      </div>

                      {previewResult.sample_affected_investors.length > 0 && (
                        <div className="mt-2">
                          <p className="text-xs font-semibold text-slate-700 mb-1">Affected Clients Sample:</p>
                          <div className="space-y-1 text-xs">
                            {previewResult.sample_affected_investors.map((inv) => (
                              <div key={inv.investor_id} className="flex justify-between bg-white px-2.5 py-1.5 rounded border border-slate-100">
                                <span className="font-medium text-slate-800">{inv.full_name} ({inv.client_code})</span>
                                <span className="text-slate-500">Score: {inv.current_health_score} → {inv.projected_health_score}</span>
                              </div>
                            ))}
                          </div>
                        </div>
                      )}
                    </div>
                  )}
                </div>
              </Card>
            </>
          ) : (
            <Card>
              <div className="p-12 text-center text-slate-400 text-sm">
                Select a rule from the catalogue to configure thresholds, view version history, or test impact simulations.
              </div>
            </Card>
          )}
        </div>
      </div>

      {/* Create Custom Rule Modal */}
      {isCreateOpen && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-slate-900/50 p-4">
          <div className="w-full max-w-xl rounded-lg bg-white shadow-xl">
            <div className="flex items-center justify-between border-b border-slate-200 px-6 py-4">
              <h2 className="text-base font-semibold text-slate-900">Create Custom Rule Definition</h2>
              <button onClick={() => setIsCreateOpen(false)} className="text-slate-400 hover:text-slate-600">✕</button>
            </div>
            <form onSubmit={handleCreateRule} className="p-6 space-y-4">
              {createError && (
                <div className="rounded bg-red-50 p-2.5 text-xs text-red-700">{createError}</div>
              )}
              <div className="grid grid-cols-2 gap-4">
                <div>
                  <label className="block text-xs font-medium text-slate-700">Rule Code *</label>
                  <input
                    required
                    type="text"
                    placeholder="e.g. ESG_RISK_BREACH"
                    value={createForm.code}
                    onChange={(e) => setCreateForm({ ...createForm, code: e.target.value.toUpperCase() })}
                    className="mt-1 block w-full rounded border border-slate-300 px-3 py-1.5 text-xs shadow-sm"
                  />
                </div>
                <div>
                  <label className="block text-xs font-medium text-slate-700">Rule Name *</label>
                  <input
                    required
                    type="text"
                    placeholder="e.g. ESG Risk Breach"
                    value={createForm.name}
                    onChange={(e) => setCreateForm({ ...createForm, name: e.target.value })}
                    className="mt-1 block w-full rounded border border-slate-300 px-3 py-1.5 text-xs shadow-sm"
                  />
                </div>
              </div>

              <div>
                <label className="block text-xs font-medium text-slate-700">Description</label>
                <textarea
                  rows={2}
                  value={createForm.description || ""}
                  onChange={(e) => setCreateForm({ ...createForm, description: e.target.value })}
                  className="mt-1 block w-full rounded border border-slate-300 px-3 py-1.5 text-xs shadow-sm"
                />
              </div>

              <div className="grid grid-cols-2 gap-4">
                <div>
                  <label className="block text-xs font-medium text-slate-700">Insight Type</label>
                  <select
                    value={createForm.insight_type}
                    onChange={(e) => setCreateForm({ ...createForm, insight_type: e.target.value as "risk" | "opportunity" })}
                    className="mt-1 block w-full rounded border border-slate-300 bg-white px-3 py-1.5 text-xs shadow-sm"
                  >
                    <option value="risk">Risk</option>
                    <option value="opportunity">Opportunity</option>
                  </select>
                </div>
                <div>
                  <label className="block text-xs font-medium text-slate-700">Dimension</label>
                  <select
                    value={createForm.dimension}
                    onChange={(e) => setCreateForm({ ...createForm, dimension: e.target.value })}
                    className="mt-1 block w-full rounded border border-slate-300 bg-white px-3 py-1.5 text-xs shadow-sm"
                  >
                    <option value="sector">Sector</option>
                    <option value="instrument">Instrument</option>
                    <option value="asset_class">Asset Class</option>
                    <option value="cash">Cash</option>
                  </select>
                </div>
              </div>

              <div>
                <label className="block text-xs font-medium text-slate-700">Explanation Template</label>
                <input
                  required
                  type="text"
                  value={createForm.explanation_template}
                  onChange={(e) => setCreateForm({ ...createForm, explanation_template: e.target.value })}
                  className="mt-1 block w-full rounded border border-slate-300 px-3 py-1.5 text-xs shadow-sm"
                />
              </div>

              <div>
                <label className="block text-xs font-medium text-slate-700">Action Template</label>
                <input
                  required
                  type="text"
                  value={createForm.action_template}
                  onChange={(e) => setCreateForm({ ...createForm, action_template: e.target.value })}
                  className="mt-1 block w-full rounded border border-slate-300 px-3 py-1.5 text-xs shadow-sm"
                />
              </div>

              <div className="flex justify-end gap-3 pt-4 border-t border-slate-100">
                <Button variant="ghost" onClick={() => setIsCreateOpen(false)}>Cancel</Button>
                <Button variant="primary" type="submit" loading={createSubmitting}>Create Rule</Button>
              </div>
            </form>
          </div>
        </div>
      )}
    </div>
  );
}
