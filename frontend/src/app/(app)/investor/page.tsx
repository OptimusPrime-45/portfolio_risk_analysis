"use client";

import { useState, useMemo } from "react";
import {
  Badge,
  Button,
  Card,
  CardHeader,
  EmptyState,
  ErrorState,
  LoadingState,
} from "@/components/ui";
import { HoldingEditModal } from "@/components/holding-edit-modal";
import { CashEditModal } from "@/components/cash-edit-modal";
import { CasUploadModal } from "@/components/cas-upload-modal";
import { api } from "@/lib/api-client";
import {
  formatDate,
  formatPercent,
  formatRupees,
  formatRupeesCompact,
} from "@/lib/format";
import { useApi } from "@/lib/use-api";
import { cn } from "@/lib/cn";
import type { HoldingItemSummary } from "@/lib/types";

export default function InvestorDashboardPage() {
  const { data, loading, error, reload } = useApi(
    () => api.investorDashboard(),
    [],
  );

  const [assetClassFilter, setAssetClassFilter] = useState<string>("all");
  const [searchQuery, setSearchQuery] = useState<string>("");

  // Modals state
  const [editingHolding, setEditingHolding] = useState<HoldingItemSummary | null>(null);
  const [isHoldingModalOpen, setIsHoldingModalOpen] = useState(false);
  const [isCashModalOpen, setIsCashModalOpen] = useState(false);
  const [isCasModalOpen, setIsCasModalOpen] = useState(false);
  const [deletingHolding, setDeletingHolding] = useState<HoldingItemSummary | null>(null);
  const [isDeleting, setIsDeleting] = useState(false);

  // Notifications and actions
  const [statusNotification, setStatusNotification] = useState<string | null>(null);
  const [isReanalysing, setIsReanalysing] = useState(false);

  const handleSuccess = (msg?: string) => {
    reload();
    setStatusNotification(
      msg || "Portfolio updated & re-evaluated! Your advisor's prioritization queue has been updated with your new goal probability and risk metrics.",
    );
    setTimeout(() => {
      setStatusNotification(null);
    }, 8000);
  };

  const handleDeleteConfirm = async () => {
    if (!data?.portfolio || !deletingHolding) return;
    setIsDeleting(true);
    try {
      await api.deleteHolding(data.portfolio.portfolio_id, deletingHolding.id);
      handleSuccess(`Removed holding: ${deletingHolding.instrument_name}`);
      setDeletingHolding(null);
    } catch (err: unknown) {
      alert(err instanceof Error ? err.message : "Failed to delete holding.");
    } finally {
      setIsDeleting(false);
    }
  };

  const handleReanalyse = async () => {
    if (!data?.portfolio) return;
    setIsReanalysing(true);
    try {
      await api.analysePortfolio(data.portfolio.portfolio_id);
      handleSuccess("Portfolio re-analysis completed! All risk findings, health scores, and goal probabilities updated.");
    } catch (err: unknown) {
      alert(err instanceof Error ? err.message : "Failed to re-analyse portfolio.");
    } finally {
      setIsReanalysing(false);
    }
  };

  const filteredHoldings = useMemo(() => {
    if (!data?.holdings) return [];
    return data.holdings.filter((holding: HoldingItemSummary) => {
      const matchesClass =
        assetClassFilter === "all" ||
        holding.asset_class.toLowerCase() === assetClassFilter.toLowerCase();
      const q = searchQuery.toLowerCase().trim();
      const matchesSearch =
        !q ||
        holding.instrument_name.toLowerCase().includes(q) ||
        (holding.instrument_code && holding.instrument_code.toLowerCase().includes(q)) ||
        (holding.sector && holding.sector.toLowerCase().includes(q));
      return matchesClass && matchesSearch;
    });
  }, [data?.holdings, assetClassFilter, searchQuery]);

  if (loading) return <LoadingState label="Loading your investment portfolio…" />;
  if (error) return <ErrorState message={error} onRetry={reload} />;
  if (!data) {
    return (
      <EmptyState
        title="No Investment Profile Found"
        description="We could not find an investment account linked to your profile."
      />
    );
  }

  const { investor, advisor, portfolio, asset_allocation, sector_exposure, goals, insights } = data;
  const primaryGoal = goals && goals.length > 0 ? goals[0] : null;

  const returnNumber = portfolio ? Number(portfolio.total_unrealised_gain) : 0;
  const isPositiveReturn = returnNumber >= 0;
  const healthScoreNum = portfolio?.health_score ? Number(portfolio.health_score) : null;
  const cashNum = portfolio?.cash_balance ? Number(portfolio.cash_balance) : 0;

  return (
    <div className="space-y-6 pb-12">
      {/* ========================================================================= */}
      {/* SUCCESS / REAL-TIME NOTIFICATION BANNER */}
      {/* ========================================================================= */}
      {statusNotification && (
        <div className="flex items-center justify-between rounded-xl bg-gradient-to-r from-emerald-600 to-teal-700 p-4 text-white shadow-lg animate-in slide-in-from-top duration-300">
          <div className="flex items-center gap-3">
            <div className="flex h-8 w-8 items-center justify-center rounded-full bg-white/20 text-lg">
              ✨
            </div>
            <div>
              <p className="text-xs font-semibold uppercase tracking-wider text-emerald-200">
                Live Engine Synchronization
              </p>
              <p className="text-sm font-medium">{statusNotification}</p>
            </div>
          </div>
          <button
            onClick={() => setStatusNotification(null)}
            className="rounded-lg p-1.5 text-white/80 hover:bg-white/10 hover:text-white"
          >
            ✕
          </button>
        </div>
      )}

      {/* ========================================================================= */}
      {/* 1. HERO HEADER: Greeting, Identity, KYC, Advisor Contact */}
      {/* ========================================================================= */}
      <div className="relative overflow-hidden rounded-2xl bg-gradient-to-r from-slate-900 via-slate-800 to-indigo-950 p-6 sm:p-8 text-white shadow-xl">
        <div className="relative z-10 flex flex-col gap-6 lg:flex-row lg:items-center lg:justify-between">
          <div className="space-y-2">
            <div className="flex flex-wrap items-center gap-2">
              <span className="rounded-md bg-emerald-500/20 px-2.5 py-1 text-xs font-semibold text-emerald-300 ring-1 ring-emerald-500/30">
                KYC {investor.kyc_status?.toUpperCase() || "VERIFIED"}
              </span>
              <span className="rounded-md bg-indigo-500/20 px-2.5 py-1 text-xs font-medium text-indigo-200 ring-1 ring-indigo-500/30">
                {investor.risk_category?.toUpperCase()} RISK PROFILE
              </span>
              <span className="rounded-md bg-white/10 px-2.5 py-1 text-xs font-mono text-slate-300">
                ID: {investor.client_code}
              </span>
              <span className="rounded-md bg-emerald-400/20 px-2 py-0.5 text-[11px] font-semibold text-emerald-300">
                ● Portfolio Editable
              </span>
            </div>
            <h1 className="text-2xl sm:text-3xl font-bold tracking-tight text-white">
              {investor.full_name}
            </h1>
            <p className="text-sm text-slate-300 max-w-xl">
              {investor.investment_objective ? (
                <span className="capitalize">{investor.investment_objective} Strategy</span>
              ) : (
                "Wealth Building Portfolio"
              )}
              {investor.model_portfolio_name ? ` · Aligned to ${investor.model_portfolio_name}` : ""}
              {investor.investment_horizon_years ? ` · ${investor.investment_horizon_years} Yr Horizon` : ""}
            </p>
          </div>

          {/* Quick Actions & Advisor Contact */}
          <div className="flex flex-col sm:flex-row items-stretch sm:items-center gap-3">
            {portfolio ? (
              <div className="flex flex-wrap items-center gap-2">
                <Button
                  variant="primary"
                  onClick={() => {
                    setEditingHolding(null);
                    setIsHoldingModalOpen(true);
                  }}
                  className="bg-indigo-600 hover:bg-indigo-500 shadow-md flex items-center gap-1.5 text-xs font-semibold"
                >
                  <span>+</span> Add Holding
                </Button>
                <Button
                  variant="secondary"
                  onClick={() => setIsCashModalOpen(true)}
                  className="bg-white/10 border-white/20 text-white hover:bg-white/20 text-xs font-medium"
                >
                  ₹ Update Cash
                </Button>
                <Button
                  variant="secondary"
                  onClick={() => setIsCasModalOpen(true)}
                  className="bg-white/10 border-white/20 text-white hover:bg-white/20 text-xs font-medium"
                >
                  📄 Upload CAS
                </Button>
                <Button
                  variant="secondary"
                  onClick={handleReanalyse}
                  loading={isReanalysing}
                  disabled={isReanalysing}
                  className="bg-white/10 border-white/20 text-white hover:bg-white/20 text-xs font-medium"
                  title="Force re-evaluate deterministic risk engine & Monte Carlo goal simulation"
                >
                  🔄 Re-analyse
                </Button>
              </div>
            ) : null}

            {/* Advisor Card */}
            {advisor ? (
              <div className="flex items-center gap-3 rounded-xl bg-white/10 p-3 backdrop-blur-md border border-white/10">
                <div className="flex h-9 w-9 shrink-0 items-center justify-center rounded-full bg-indigo-500 text-sm font-bold text-white shadow-inner">
                  {advisor.full_name.charAt(0)}
                </div>
                <div className="text-left">
                  <p className="text-[10px] font-medium text-indigo-200 uppercase tracking-wider">
                    Assigned Advisor
                  </p>
                  <p className="text-xs font-semibold text-white">{advisor.full_name}</p>
                </div>
              </div>
            ) : null}
          </div>
        </div>

        {/* Decorative glow */}
        <div className="absolute -right-16 -top-16 h-64 w-64 rounded-full bg-indigo-500/20 blur-3xl" />
        <div className="absolute -left-16 -bottom-16 h-64 w-64 rounded-full bg-emerald-500/10 blur-3xl" />
      </div>

      {/* ========================================================================= */}
      {/* 2. TOP METRIC STATS ROW */}
      {/* ========================================================================= */}
      <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
        {/* Total Net Worth */}
        <Card className="p-5 border-slate-200/80 shadow-xs hover:border-slate-300 transition-colors">
          <div className="flex items-center justify-between">
            <p className="text-xs font-medium uppercase tracking-wider text-slate-500">
              Portfolio Net Worth
            </p>
            <span className="rounded bg-slate-100 px-1.5 py-0.5 text-[10px] font-medium text-slate-600">
              Live
            </span>
          </div>
          <div className="mt-2 flex items-baseline justify-between">
            <h2 className="text-2xl sm:text-3xl font-bold tracking-tight text-slate-900">
              {formatRupees(portfolio?.total_current_value)}
            </h2>
          </div>
          <div className="mt-2 flex items-center gap-2">
            <span
              className={cn(
                "inline-flex items-center gap-0.5 rounded-full px-2 py-0.5 text-xs font-semibold",
                isPositiveReturn
                  ? "bg-emerald-50 text-emerald-700 ring-1 ring-emerald-600/20"
                  : "bg-red-50 text-red-700 ring-1 ring-red-600/20",
              )}
            >
              {isPositiveReturn ? "▲ +" : "▼ "}
              {formatRupeesCompact(portfolio?.total_unrealised_gain)} (
              {formatPercent(portfolio?.absolute_return_pct)})
            </span>
            <span className="text-[11px] text-slate-400">Total Return</span>
          </div>
        </Card>

        {/* Invested Capital */}
        <Card className="p-5 border-slate-200/80 shadow-xs hover:border-slate-300 transition-colors">
          <p className="text-xs font-medium uppercase tracking-wider text-slate-500">
            Invested Capital
          </p>
          <div className="mt-2 flex items-baseline justify-between">
            <h2 className="text-2xl sm:text-3xl font-bold tracking-tight text-slate-900">
              {formatRupees(portfolio?.total_invested_value)}
            </h2>
          </div>
          <div className="mt-2 text-xs text-slate-500">
            Across <span className="font-semibold text-slate-700">{portfolio?.holdings_count ?? 0}</span> holding instruments
          </div>
        </Card>

        {/* Liquid Cash */}
        <Card className="p-5 border-slate-200/80 shadow-xs hover:border-slate-300 transition-colors">
          <div className="flex items-center justify-between">
            <p className="text-xs font-medium uppercase tracking-wider text-slate-500">
              Liquid Cash Reserve
            </p>
            <button
              onClick={() => setIsCashModalOpen(true)}
              className="text-[11px] font-semibold text-indigo-600 hover:text-indigo-800 hover:underline"
            >
              Edit ₹
            </button>
          </div>
          <div className="mt-2 flex items-baseline justify-between">
            <h2 className="text-2xl sm:text-3xl font-bold tracking-tight text-slate-900">
              {formatRupees(portfolio?.cash_balance)}
            </h2>
          </div>
          <div className="mt-2 text-xs text-slate-500">
            Ready for opportunities &amp; rebalancing
          </div>
        </Card>

        {/* Portfolio Health Score */}
        <Card className="p-5 border-slate-200/80 shadow-xs hover:border-slate-300 transition-colors">
          <div className="flex items-center justify-between">
            <p className="text-xs font-medium uppercase tracking-wider text-slate-500">
              Health Alignment Score
            </p>
            {healthScoreNum !== null ? (
              <span
                className={cn(
                  "rounded-full px-2 py-0.5 text-[11px] font-semibold",
                  healthScoreNum >= 80
                    ? "bg-emerald-100 text-emerald-800"
                    : healthScoreNum >= 60
                    ? "bg-amber-100 text-amber-800"
                    : "bg-red-100 text-red-800",
                )}
              >
                {healthScoreNum >= 80 ? "Optimal" : healthScoreNum >= 60 ? "Moderate" : "Needs Review"}
              </span>
            ) : null}
          </div>
          <div className="mt-2 flex items-baseline gap-2">
            <h2 className="text-2xl sm:text-3xl font-bold tracking-tight text-slate-900">
              {healthScoreNum !== null ? `${healthScoreNum.toFixed(0)}` : "—"}
            </h2>
            <span className="text-sm font-medium text-slate-400">/ 100</span>
          </div>
          <div className="mt-2 text-xs text-slate-500">
            {portfolio?.last_analysed_at
              ? `Evaluated on ${formatDate(portfolio.last_analysed_at)}`
              : "Deterministic rule-based engine"}
          </div>
        </Card>
      </div>

      {/* ========================================================================= */}
      {/* 3. GOALS & PROJECTIONS + ASSET ALLOCATION GRID */}
      {/* ========================================================================= */}
      <div className="grid gap-6 lg:grid-cols-12">
        {/* Goal Tracking Card (7 Cols) */}
        <Card className="lg:col-span-7 flex flex-col justify-between">
          <div>
            <CardHeader
              title={
                <div className="flex items-center gap-2">
                  <span>Financial Goal Tracking</span>
                  {primaryGoal ? (
                    <Badge tone={primaryGoal.on_track_status === "on_track" ? "positive" : "high"}>
                      {primaryGoal.on_track_status === "on_track" ? "On Track" : "Action Needed"}
                    </Badge>
                  ) : null}
                </div>
              }
              subtitle="Monte Carlo simulation estimates over your horizon"
            />

            <div className="p-6 space-y-6">
              {primaryGoal ? (
                <>
                  <div className="flex flex-col sm:flex-row sm:items-baseline justify-between gap-2 border-b border-slate-100 pb-4">
                    <div>
                      <p className="text-xs uppercase font-medium tracking-wider text-slate-400">
                        Primary Target
                      </p>
                      <h3 className="text-lg font-bold text-slate-900">
                        {primaryGoal.name || "Long-term Wealth Goal"}
                      </h3>
                      <p className="text-xs text-slate-500">
                        Target Date: {formatDate(primaryGoal.target_date)} ({primaryGoal.horizon_years} yrs remaining)
                      </p>
                    </div>
                    <div className="sm:text-right">
                      <p className="text-xs uppercase font-medium tracking-wider text-slate-400">
                        Target Corpus
                      </p>
                      <p className="text-xl font-bold text-slate-900">
                        {formatRupees(primaryGoal.target_amount)}
                      </p>
                      <p className="text-xs text-slate-500">
                        SIP: {formatRupees(primaryGoal.annual_contribution)} / yr
                      </p>
                    </div>
                  </div>

                  {/* Probability Gauge Bar */}
                  <div>
                    <div className="flex justify-between items-baseline mb-2">
                      <span className="text-sm font-medium text-slate-700">
                        Goal Achievement Probability
                      </span>
                      <span className="text-lg font-bold text-slate-900">
                        {primaryGoal.probability ? `${Number(primaryGoal.probability).toFixed(1)}%` : "—"}
                      </span>
                    </div>

                    <div className="h-3 w-full rounded-full bg-slate-100 overflow-hidden relative">
                      <div
                        className={cn(
                          "h-full rounded-full transition-all duration-500",
                          primaryGoal.on_track_status === "on_track"
                            ? "bg-emerald-500"
                            : primaryGoal.on_track_status === "moderate_risk"
                            ? "bg-amber-500"
                            : "bg-red-500",
                        )}
                        style={{ width: `${Math.min(100, Math.max(0, Number(primaryGoal.probability || 0)))}%` }}
                      />
                    </div>
                    <div className="mt-1.5 flex justify-between text-[11px] text-slate-400">
                      <span>0% Low Chance</span>
                      <span>Target Band (70%+)</span>
                      <span>100% Guaranteed</span>
                    </div>
                  </div>

                  {/* Wealth Forecast Range Outcomes */}
                  <div className="grid grid-cols-3 gap-3 rounded-xl bg-slate-50 p-4 text-center">
                    <div className="border-r border-slate-200 pr-2">
                      <p className="text-[11px] font-medium text-slate-500">Conservative (P5)</p>
                      <p className="mt-1 text-sm font-semibold text-slate-800">
                        {formatRupeesCompact(primaryGoal.p5_wealth)}
                      </p>
                      <p className="text-[10px] text-slate-400">95% certainty floor</p>
                    </div>
                    <div className="border-r border-slate-200 px-2">
                      <p className="text-[11px] font-semibold text-indigo-700">Expected Median</p>
                      <p className="mt-1 text-sm font-bold text-indigo-950">
                        {formatRupeesCompact(primaryGoal.median_wealth)}
                      </p>
                      <p className="text-[10px] text-indigo-600/70">50th percentile</p>
                    </div>
                    <div className="pl-2">
                      <p className="text-[11px] font-medium text-slate-500">Optimistic (P95)</p>
                      <p className="mt-1 text-sm font-semibold text-slate-800">
                        {formatRupeesCompact(primaryGoal.p95_wealth)}
                      </p>
                      <p className="text-[10px] text-slate-400">Strong market tailwinds</p>
                    </div>
                  </div>
                </>
              ) : (
                <EmptyState
                  title="No financial goal configured"
                  description="Reach out to your wealth advisor to set your target financial corpus."
                />
              )}
            </div>
          </div>
        </Card>

        {/* Asset Allocation Card (5 Cols) */}
        <Card className="lg:col-span-5 flex flex-col justify-between">
          <div>
            <CardHeader
              title="Asset Allocation"
              subtitle="Current weights vs target model portfolio"
            />
            <div className="p-6 space-y-4">
              {asset_allocation.map((item) => {
                const currentWeight = Number(item.weight_pct);
                const targetWeight = item.target_weight_pct ? Number(item.target_weight_pct) : null;
                const isOver = item.status === "overweight";
                const isUnder = item.status === "underweight";

                return (
                  <div key={item.asset_class} className="space-y-1.5">
                    <div className="flex items-center justify-between text-sm">
                      <div className="flex items-center gap-2">
                        <span className="font-semibold text-slate-900">{item.asset_class}</span>
                        {isOver ? (
                          <span className="rounded-full bg-purple-50 px-2 py-0.2 text-[10px] font-medium text-purple-700 ring-1 ring-purple-600/20">
                            Overweight
                          </span>
                        ) : isUnder ? (
                          <span className="rounded-full bg-amber-50 px-2 py-0.2 text-[10px] font-medium text-amber-700 ring-1 ring-amber-600/20">
                            Underweight
                          </span>
                        ) : (
                          <span className="rounded-full bg-emerald-50 px-2 py-0.2 text-[10px] font-medium text-emerald-700 ring-1 ring-emerald-600/20">
                            In Band
                          </span>
                        )}
                      </div>
                      <div className="text-right">
                        <span className="font-bold text-slate-900">{currentWeight.toFixed(1)}%</span>
                        {targetWeight !== null ? (
                          <span className="text-xs text-slate-400 ml-1.5">
                            (Target {targetWeight.toFixed(0)}%)
                          </span>
                        ) : null}
                      </div>
                    </div>

                    {/* Allocation Progress Bar */}
                    <div className="relative h-2.5 w-full rounded-full bg-slate-100 overflow-hidden">
                      <div
                        className={cn(
                          "h-full rounded-full",
                          item.asset_class.toLowerCase() === "equity" && "bg-blue-600",
                          item.asset_class.toLowerCase() === "debt" && "bg-emerald-600",
                          item.asset_class.toLowerCase() === "cash" && "bg-amber-500",
                          !["equity", "debt", "cash"].includes(item.asset_class.toLowerCase()) && "bg-indigo-600",
                        )}
                        style={{ width: `${Math.min(100, Math.max(0, currentWeight))}%` }}
                      />
                    </div>
                    <div className="flex justify-between text-[11px] text-slate-500">
                      <span>{formatRupees(item.current_value)}</span>
                      {item.min_weight_pct && item.max_weight_pct ? (
                        <span>Model Range: {item.min_weight_pct}% - {item.max_weight_pct}%</span>
                      ) : null}
                    </div>
                  </div>
                );
              })}
            </div>
          </div>
        </Card>
      </div>

      {/* ========================================================================= */}
      {/* 4. SECTOR EXPOSURE & ACTIONABLE INSIGHTS ROW */}
      {/* ========================================================================= */}
      <div className="grid gap-6 lg:grid-cols-12">
        {/* Sector Exposure (5 Cols) */}
        <Card className="lg:col-span-5">
          <CardHeader
            title="Sector Exposure"
            subtitle="Equity & sector concentration distribution"
          />
          <div className="p-6 space-y-3.5">
            {sector_exposure.length > 0 ? (
              sector_exposure.slice(0, 6).map((sec) => (
                <div key={sec.sector} className="space-y-1">
                  <div className="flex justify-between text-xs font-medium">
                    <span className="text-slate-800">{sec.sector}</span>
                    <span className="font-bold text-slate-900">
                      {formatRupeesCompact(sec.current_value)} ({Number(sec.weight_pct).toFixed(1)}%)
                    </span>
                  </div>
                  <div className="h-2 w-full rounded-full bg-slate-100 overflow-hidden">
                    <div
                      className="h-full rounded-full bg-slate-800"
                      style={{ width: `${Math.min(100, Number(sec.weight_pct))}%` }}
                    />
                  </div>
                </div>
              ))
            ) : (
              <p className="text-xs text-slate-500 py-4 text-center">
                Sector metrics will appear once detailed equity holdings are added.
              </p>
            )}
          </div>
        </Card>

        {/* Actionable Insights & Recommendations (7 Cols) */}
        <Card className="lg:col-span-7">
          <CardHeader
            title={
              <div className="flex items-center gap-2">
                <span>Advisor Action Recommendations</span>
                {insights.length > 0 ? (
                  <span className="rounded-full bg-amber-100 px-2 py-0.5 text-xs font-semibold text-amber-800">
                    {insights.length} Findings
                  </span>
                ) : null}
              </div>
            }
            subtitle="Deterministic portfolio findings affecting advisor prioritization"
          />

          <div className="p-6 space-y-4">
            {insights.length > 0 ? (
              insights.map((insight) => (
                <div
                  key={insight.id}
                  className="rounded-xl border border-slate-200 bg-slate-50/50 p-4 transition-all hover:border-slate-300"
                >
                  <div className="flex items-start justify-between gap-2">
                    <div>
                      <div className="flex items-center gap-2">
                        <Badge
                          tone={
                            insight.severity === "high" || insight.severity === "critical"
                              ? "high"
                              : "medium"
                          }
                        >
                          {insight.severity.toUpperCase()}
                        </Badge>
                        <h4 className="text-sm font-bold text-slate-900">{insight.title}</h4>
                      </div>
                      <p className="mt-1.5 text-xs text-slate-600 leading-relaxed">
                        {insight.description}
                      </p>
                    </div>
                    {Number(insight.amount_at_stake) > 0 ? (
                      <div className="shrink-0 text-right">
                        <span className="text-[10px] uppercase tracking-wider text-slate-400 font-medium block">
                          At Stake
                        </span>
                        <span className="text-xs font-bold text-slate-900">
                          {formatRupeesCompact(insight.amount_at_stake)}
                        </span>
                      </div>
                    ) : null}
                  </div>

                  {insight.recommendation ? (
                    <div className="mt-3 rounded-lg bg-white p-3 border border-slate-200/80">
                      <p className="text-xs font-semibold text-slate-800">Recommended Action:</p>
                      <p className="mt-0.5 text-xs text-slate-600">{insight.recommendation}</p>

                      {insight.candidate_actions && insight.candidate_actions.length > 0 ? (
                        <div className="mt-2 pt-2 border-t border-slate-100 flex flex-wrap items-center gap-2">
                          {insight.candidate_actions.map((act, idx) => (
                            <span
                              key={idx}
                              className="inline-flex items-center gap-1 rounded-md bg-emerald-50 px-2 py-1 text-[11px] font-semibold text-emerald-700 border border-emerald-200/60"
                            >
                              ✨ +{Number(act.delta_probability).toFixed(1)}% Goal Probability Boost
                            </span>
                          ))}
                        </div>
                      ) : null}
                    </div>
                  ) : null}
                </div>
              ))
            ) : (
              <div className="py-8 text-center">
                <p className="text-sm font-semibold text-emerald-700">Portfolio Well-Balanced!</p>
                <p className="mt-1 text-xs text-slate-500">
                  No critical asset mismatches or concentration breaches were identified.
                </p>
              </div>
            )}
          </div>
        </Card>
      </div>

      {/* ========================================================================= */}
      {/* 5. INTERACTIVE COMPREHENSIVE HOLDINGS TABLE WITH INLINE EDIT ACTIONS */}
      {/* ========================================================================= */}
      <Card>
        <CardHeader
          title={
            <div className="flex flex-col sm:flex-row sm:items-center sm:justify-between gap-4">
              <div>
                <div className="flex items-center gap-2">
                  <h2 className="text-base font-bold text-slate-900">All Portfolio Holdings</h2>
                  <span className="rounded-full bg-indigo-50 px-2 py-0.5 text-xs font-semibold text-indigo-700 border border-indigo-200">
                    {filteredHoldings.length} Assets
                  </span>
                </div>
                <p className="mt-0.5 text-xs text-slate-500">
                  Modify units, purchase prices, or add new schemes to observe live triage queue shifts
                </p>
              </div>
            </div>
          }
          action={
            <div className="flex flex-wrap items-center gap-3">
              {/* Search Bar */}
              <input
                type="text"
                placeholder="Search holdings, sectors…"
                value={searchQuery}
                onChange={(e) => setSearchQuery(e.target.value)}
                className="rounded-lg border border-slate-300 px-3 py-1.5 text-xs outline-none focus:border-slate-900 focus:ring-1 focus:ring-slate-900 w-40 sm:w-48"
              />

              {/* Asset Class Filter Pills */}
              <div className="flex rounded-lg bg-slate-100 p-0.5">
                {["all", "equity", "debt", "cash"].map((cls) => (
                  <button
                    key={cls}
                    type="button"
                    onClick={() => setAssetClassFilter(cls)}
                    className={cn(
                      "rounded-md px-2.5 py-1 text-xs font-medium capitalize transition-colors",
                      assetClassFilter === cls
                        ? "bg-white text-slate-900 shadow-xs font-semibold"
                        : "text-slate-600 hover:text-slate-900",
                    )}
                  >
                    {cls}
                  </button>
                ))}
              </div>

              {/* Primary Action Button */}
              {portfolio ? (
                <Button
                  variant="primary"
                  onClick={() => {
                    setEditingHolding(null);
                    setIsHoldingModalOpen(true);
                  }}
                  className="text-xs font-semibold"
                >
                  + Add Holding
                </Button>
              ) : null}
            </div>
          }
        />

        <div className="overflow-x-auto">
          <table className="w-full text-left text-xs">
            <thead className="border-b border-slate-200 bg-slate-50/75 text-[11px] uppercase tracking-wider text-slate-500 font-semibold">
              <tr>
                <th className="px-5 py-3.5">Instrument / Scheme</th>
                <th className="px-4 py-3.5">Class &amp; Sector</th>
                <th className="px-4 py-3.5 text-right">Units</th>
                <th className="px-4 py-3.5 text-right">Avg Cost</th>
                <th className="px-4 py-3.5 text-right">Market Price</th>
                <th className="px-4 py-3.5 text-right">Invested Value</th>
                <th className="px-4 py-3.5 text-right">Current Value</th>
                <th className="px-4 py-3.5 text-right">Return (P&amp;L)</th>
                <th className="px-4 py-3.5 text-right">Weight</th>
                <th className="px-4 py-3.5 text-center">Actions</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-100">
              {filteredHoldings.length > 0 ? (
                filteredHoldings.map((h) => {
                  const gainNum = Number(h.unrealised_gain);
                  const isGain = gainNum >= 0;

                  return (
                    <tr key={h.id} className="hover:bg-slate-50/80 transition-colors">
                      <td className="px-5 py-3.5 font-medium text-slate-900">
                        <div>
                          <p className="font-semibold text-slate-900">{h.instrument_name}</p>
                          {h.instrument_code ? (
                            <p className="text-[11px] font-mono text-slate-400">{h.instrument_code}</p>
                          ) : null}
                        </div>
                      </td>
                      <td className="px-4 py-3.5">
                        <div className="flex flex-col gap-1">
                          <span className="inline-flex w-fit rounded-md bg-slate-100 px-2 py-0.5 text-[10px] font-medium capitalize text-slate-700">
                            {h.asset_class}
                          </span>
                          {h.sector ? (
                            <span className="text-[11px] text-slate-500 truncate max-w-[120px]">
                              {h.sector}
                            </span>
                          ) : null}
                        </div>
                      </td>
                      <td className="px-4 py-3.5 text-right font-mono text-slate-700">
                        {Number(h.units).toLocaleString("en-IN", { maximumFractionDigits: 2 })}
                      </td>
                      <td className="px-4 py-3.5 text-right font-mono text-slate-600">
                        ₹{Number(h.avg_cost_price).toLocaleString("en-IN", { maximumFractionDigits: 2 })}
                      </td>
                      <td className="px-4 py-3.5 text-right font-mono text-slate-900 font-medium">
                        ₹{Number(h.current_price).toLocaleString("en-IN", { maximumFractionDigits: 2 })}
                      </td>
                      <td className="px-4 py-3.5 text-right font-mono text-slate-600">
                        {formatRupees(h.invested_value)}
                      </td>
                      <td className="px-4 py-3.5 text-right font-mono font-bold text-slate-900">
                        {formatRupees(h.current_value)}
                      </td>
                      <td className="px-4 py-3.5 text-right font-mono">
                        <span
                          className={cn(
                            "font-semibold",
                            isGain ? "text-emerald-700" : "text-red-700",
                          )}
                        >
                          {isGain ? "+" : ""}
                          {formatRupeesCompact(h.unrealised_gain)}
                        </span>
                        <span
                          className={cn(
                            "block text-[10px]",
                            isGain ? "text-emerald-600" : "text-red-600",
                          )}
                        >
                          ({formatPercent(h.return_pct)})
                        </span>
                      </td>
                      <td className="px-4 py-3.5 text-right font-mono font-semibold text-slate-700">
                        {Number(h.weight_pct).toFixed(2)}%
                      </td>
                      <td className="px-4 py-3.5 text-center whitespace-nowrap">
                        <div className="flex items-center justify-center gap-1.5">
                          <button
                            type="button"
                            onClick={() => {
                              setEditingHolding(h);
                              setIsHoldingModalOpen(true);
                            }}
                            className="rounded-md border border-slate-200 bg-white px-2.5 py-1 text-xs font-semibold text-slate-700 hover:bg-slate-100 hover:text-slate-900 transition-colors shadow-xs"
                            title="Edit units, purchase price, or NAV"
                          >
                            ✏️ Edit
                          </button>
                          <button
                            type="button"
                            onClick={() => setDeletingHolding(h)}
                            className="rounded-md border border-red-200 bg-red-50/60 px-2 py-1 text-xs font-semibold text-red-700 hover:bg-red-100 transition-colors shadow-xs"
                            title="Remove this holding from portfolio"
                          >
                            🗑️
                          </button>
                        </div>
                      </td>
                    </tr>
                  );
                })
              ) : (
                <tr>
                  <td colSpan={10} className="px-5 py-8 text-center text-slate-500">
                    No holdings match your search criteria.
                  </td>
                </tr>
              )}
            </tbody>
          </table>
        </div>
      </Card>

      {/* ========================================================================= */}
      {/* 6. STATUTORY DISCLAIMER */}
      {/* ========================================================================= */}
      <div className="rounded-xl border border-slate-200 bg-white p-4 text-xs text-slate-500 space-y-1">
        <p className="font-semibold text-slate-700">Fiduciary &amp; Investment Disclosure</p>
        <p>
          This dashboard provides point-in-time valuation and rule-based portfolio risk analysis for discussion
          with your registered financial advisor. Calculations, simulations, and goal probabilities are estimates
          under stated capital market assumptions and do not constitute guaranteed returns or definitive forecasts.
          Mutual fund and equity investments are subject to market risks. Please read all scheme-related documents carefully.
        </p>
      </div>

      {/* ========================================================================= */}
      {/* 7. MODALS: ADD/EDIT HOLDING, CASH EDIT, CAS UPLOAD, DELETE CONFIRM */}
      {/* ========================================================================= */}
      {portfolio && (
        <>
          <HoldingEditModal
            portfolioId={portfolio.portfolio_id}
            holding={editingHolding}
            isOpen={isHoldingModalOpen}
            onClose={() => {
              setIsHoldingModalOpen(false);
              setEditingHolding(null);
            }}
            onSuccess={handleSuccess}
          />

          <CashEditModal
            portfolioId={portfolio.portfolio_id}
            currentCash={cashNum}
            isOpen={isCashModalOpen}
            onClose={() => setIsCashModalOpen(false)}
            onSuccess={handleSuccess}
          />

          <CasUploadModal
            investorId={investor.id}
            investorName={investor.full_name}
            isOpen={isCasModalOpen}
            onClose={() => setIsCasModalOpen(false)}
            onSuccess={() => handleSuccess("CAS portfolio ingested and re-evaluated successfully!")}
          />

          {/* Delete Confirmation Modal */}
          {deletingHolding && (
            <div className="fixed inset-0 z-50 flex items-center justify-center bg-slate-900/60 p-4 backdrop-blur-xs">
              <div className="w-full max-w-md rounded-2xl bg-white p-6 shadow-2xl border border-slate-100 animate-in fade-in zoom-in-95 duration-200 space-y-4">
                <div className="flex items-center gap-3">
                  <div className="flex h-10 w-10 shrink-0 items-center justify-center rounded-full bg-red-100 text-red-600 text-lg">
                    ⚠️
                  </div>
                  <div>
                    <h3 className="text-base font-bold text-slate-900">Delete Holding?</h3>
                    <p className="text-xs text-slate-500">
                      Are you sure you want to remove this instrument from your portfolio?
                    </p>
                  </div>
                </div>

                <div className="rounded-xl bg-slate-50 p-3 border border-slate-200/80 text-xs space-y-1">
                  <p className="font-semibold text-slate-900">{deletingHolding.instrument_name}</p>
                  <p className="text-slate-600">
                    Units: <span className="font-mono">{deletingHolding.units}</span> · Value:{" "}
                    <span className="font-bold text-slate-900 font-mono">
                      {formatRupees(deletingHolding.current_value)}
                    </span>
                  </p>
                </div>

                <p className="text-[11px] text-slate-500">
                  Deleting will create a new portfolio snapshot and trigger an automatic re-evaluation of your risk score and goal probability.
                </p>

                <div className="flex items-center justify-end gap-3 pt-2">
                  <Button
                    variant="ghost"
                    onClick={() => setDeletingHolding(null)}
                    disabled={isDeleting}
                  >
                    Cancel
                  </Button>
                  <Button
                    variant="primary"
                    onClick={handleDeleteConfirm}
                    loading={isDeleting}
                    disabled={isDeleting}
                    className="bg-red-600 hover:bg-red-700 text-white"
                  >
                    {isDeleting ? "Deleting..." : "Delete Holding"}
                  </Button>
                </div>
              </div>
            </div>
          )}
        </>
      )}
    </div>
  );
}
