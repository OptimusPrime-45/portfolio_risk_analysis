"use client";

import { useEffect, useState, useMemo } from "react";
import { Button, Card, Badge } from "@/components/ui";
import { api } from "@/lib/api-client";
import { formatRupees, formatRupeesCompact, formatPercent } from "@/lib/format";
import type { HoldingItemSummary, InstrumentItem } from "@/lib/types";

interface HoldingEditModalProps {
  portfolioId: string;
  holding: HoldingItemSummary | null;
  isOpen: boolean;
  onClose: () => void;
  onSuccess: (message?: string) => void;
}

export function HoldingEditModal({
  portfolioId,
  holding,
  isOpen,
  onClose,
  onSuccess,
}: HoldingEditModalProps) {
  const isEditing = Boolean(holding);

  // Form states
  const [instrumentSearch, setInstrumentSearch] = useState("");
  const [searchResults, setSearchResults] = useState<InstrumentItem[]>([]);
  const [searching, setSearching] = useState(false);
  const [selectedInstrument, setSelectedInstrument] = useState<InstrumentItem | null>(null);

  const [instrumentName, setInstrumentName] = useState("");
  const [schemeCode, setSchemeCode] = useState("");
  const [assetClass, setAssetClass] = useState("equity");
  const [sector, setSector] = useState("");
  const [units, setUnits] = useState<string>("100");
  const [avgCostPrice, setAvgCostPrice] = useState<string>("100");
  const [currentPrice, setCurrentPrice] = useState<string>("120");
  const [folioNumber, setFolioNumber] = useState<string>("");

  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState<string | null>(null);

  // Initialise fields when modal opens or holding changes
  useEffect(() => {
    if (!isOpen) return;

    setError(null);
    if (holding) {
      setInstrumentName(holding.instrument_name || "");
      setSchemeCode(holding.instrument_code || "");
      setAssetClass(holding.asset_class?.toLowerCase() || "equity");
      setSector(holding.sector || "");
      setUnits(String(holding.units || "0"));
      setAvgCostPrice(String(holding.avg_cost_price || "0"));
      setCurrentPrice(String(holding.current_price || "0"));
      setFolioNumber("");
      setSelectedInstrument(null);
    } else {
      setInstrumentSearch("");
      setSearchResults([]);
      setSelectedInstrument(null);
      setInstrumentName("");
      setSchemeCode("");
      setAssetClass("equity");
      setSector("");
      setUnits("100");
      setAvgCostPrice("100");
      setCurrentPrice("110");
      setFolioNumber("");
    }
  }, [isOpen, holding]);

  // Search instruments when query changes
  useEffect(() => {
    if (isEditing || !instrumentSearch.trim() || instrumentSearch.trim().length < 2) {
      setSearchResults([]);
      return;
    }

    let active = true;
    const timer = setTimeout(async () => {
      setSearching(true);
      try {
        const resp = await api.instruments({ search: instrumentSearch.trim(), limit: 8 });
        if (active) {
          setSearchResults(resp.items);
        }
      } catch (err) {
        console.error("Instrument search error", err);
      } finally {
        if (active) setSearching(false);
      }
    }, 250);

    return () => {
      active = false;
      clearTimeout(timer);
    };
  }, [instrumentSearch, isEditing]);

  const handleSelectInstrument = (inst: InstrumentItem) => {
    setSelectedInstrument(inst);
    setInstrumentName(inst.name);
    setSchemeCode(inst.scheme_code || inst.symbol || inst.isin || "");
    setAssetClass((inst.asset_class || "equity").toLowerCase());
    setSector(inst.sector || "");
    setInstrumentSearch("");
    setSearchResults([]);
  };

  // Real-time calculated preview numbers
  const calculated = useMemo(() => {
    const u = parseFloat(units) || 0;
    const cost = parseFloat(avgCostPrice) || 0;
    const price = parseFloat(currentPrice) || 0;
    const invested = u * cost;
    const current = u * price;
    const gain = current - invested;
    const retPct = invested > 0 ? (gain / invested) * 100 : 0;
    return { invested, current, gain, retPct };
  }, [units, avgCostPrice, currentPrice]);

  if (!isOpen) return null;

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    setError(null);

    const u = parseFloat(units);
    const cost = parseFloat(avgCostPrice);
    const price = parseFloat(currentPrice);

    if (isNaN(u) || u <= 0) {
      setError("Please enter a valid number of units greater than 0.");
      return;
    }
    if (isNaN(cost) || cost < 0) {
      setError("Please enter a valid average purchase price.");
      return;
    }
    if (isNaN(price) || price < 0) {
      setError("Please enter a valid current market price.");
      return;
    }
    if (!instrumentName.trim()) {
      setError("Please select or enter an instrument name.");
      return;
    }

    setSubmitting(true);
    try {
      if (isEditing && holding) {
        await api.updateSingleHolding(portfolioId, holding.id, {
          units: u,
          avg_cost_price: cost,
          current_price: price,
          asset_class_override: assetClass.toLowerCase(),
          sector_override: sector.trim() || undefined,
          folio_number: folioNumber.trim() || undefined,
        });
        onSuccess(`Updated holding: ${instrumentName}`);
      } else {
        await api.addHolding(portfolioId, {
          instrument_id: selectedInstrument?.id,
          name: instrumentName.trim(),
          scheme_code: schemeCode.trim() || undefined,
          asset_class: assetClass.toLowerCase(),
          sector: sector.trim() || undefined,
          units: u,
          avg_cost_price: cost,
          current_price: price,
          folio_number: folioNumber.trim() || undefined,
        });
        onSuccess(`Added new holding: ${instrumentName}`);
      }
      onClose();
    } catch (err: unknown) {
      setError(err instanceof Error ? err.message : "Failed to save holding changes.");
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-slate-900/60 p-4 backdrop-blur-xs">
      <div className="w-full max-w-lg rounded-2xl bg-white shadow-2xl overflow-hidden border border-slate-100 animate-in fade-in zoom-in-95 duration-200">
        {/* Header */}
        <div className="flex items-center justify-between border-b border-slate-200 bg-slate-50/80 px-6 py-4">
          <div>
            <h2 className="text-base font-bold text-slate-900">
              {isEditing ? "Edit Portfolio Holding" : "Add New Portfolio Holding"}
            </h2>
            <p className="text-xs text-slate-500">
              Updates automatically recalculate risk findings, goal probability &amp; triage score
            </p>
          </div>
          <button
            onClick={onClose}
            className="flex h-8 w-8 items-center justify-center rounded-lg text-slate-400 hover:bg-slate-200 hover:text-slate-700 transition-colors"
          >
            ✕
          </button>
        </div>

        {/* Form Body */}
        <form onSubmit={handleSubmit} className="p-6 space-y-4 max-h-[80vh] overflow-y-auto">
          {error && (
            <div className="rounded-xl bg-red-50 p-3 text-xs text-red-700 ring-1 ring-red-200">
              {error}
            </div>
          )}

          {/* Instrument Selection (when adding) */}
          {!isEditing && (
            <div className="space-y-2">
              <label className="block text-xs font-semibold text-slate-700">
                Search Instrument / Scheme (or Type Below)
              </label>
              <div className="relative">
                <input
                  type="text"
                  placeholder="Search by scheme name, code (e.g. HDFC, Nifty, Infosys)…"
                  value={instrumentSearch}
                  onChange={(e) => setInstrumentSearch(e.target.value)}
                  className="w-full rounded-lg border border-slate-300 px-3 py-2 text-xs outline-none focus:border-slate-900 focus:ring-1 focus:ring-slate-900"
                />
                {searching && (
                  <span className="absolute right-3 top-2.5 text-[10px] font-medium text-slate-400">
                    Searching…
                  </span>
                )}
              </div>

              {searchResults.length > 0 && (
                <div className="rounded-lg border border-slate-200 bg-white shadow-lg overflow-hidden max-h-48 overflow-y-auto divide-y divide-slate-100">
                  {searchResults.map((item) => (
                    <button
                      key={item.id}
                      type="button"
                      onClick={() => handleSelectInstrument(item)}
                      className="w-full px-3 py-2 text-left text-xs hover:bg-slate-50 flex items-center justify-between transition-colors"
                    >
                      <div>
                        <p className="font-semibold text-slate-900">{item.name}</p>
                        <p className="text-[10px] text-slate-500 font-mono">
                          {item.scheme_code || item.symbol || item.isin || "No code"} · {item.sector || item.asset_class}
                        </p>
                      </div>
                      <span className="rounded bg-slate-100 px-2 py-0.5 text-[10px] font-medium uppercase text-slate-700">
                        {item.asset_class}
                      </span>
                    </button>
                  ))}
                </div>
              )}
            </div>
          )}

          {/* Instrument Details */}
          <div className="grid grid-cols-2 gap-3">
            <div className="col-span-2">
              <label className="block text-xs font-semibold text-slate-700">
                Instrument Name <span className="text-red-500">*</span>
              </label>
              <input
                type="text"
                required
                value={instrumentName}
                onChange={(e) => setInstrumentName(e.target.value)}
                placeholder="e.g. ICICI Prudential Bluechip Fund"
                className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-2 text-xs outline-none focus:border-slate-900"
              />
            </div>

            <div>
              <label className="block text-xs font-semibold text-slate-700">Asset Class</label>
              <select
                value={assetClass}
                onChange={(e) => setAssetClass(e.target.value)}
                className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-2 text-xs capitalize outline-none focus:border-slate-900"
              >
                <option value="equity">Equity</option>
                <option value="debt">Debt</option>
                <option value="cash">Cash / Liquid</option>
                <option value="hybrid">Hybrid</option>
                <option value="commodity">Commodity / Gold</option>
                <option value="alternate">Alternate</option>
              </select>
            </div>

            <div>
              <label className="block text-xs font-semibold text-slate-700">Sector / Category</label>
              <input
                type="text"
                value={sector}
                onChange={(e) => setSector(e.target.value)}
                placeholder="e.g. Financials, IT, Healthcare"
                className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-2 text-xs outline-none focus:border-slate-900"
              />
            </div>
          </div>

          {/* Numbers: Units, Avg Cost, Current Price */}
          <div className="rounded-xl bg-slate-50 p-4 border border-slate-200/80 space-y-3">
            <div className="grid grid-cols-3 gap-3">
              <div>
                <label className="block text-[11px] font-semibold text-slate-700 uppercase tracking-wider">
                  Units / Qty <span className="text-red-500">*</span>
                </label>
                <input
                  type="number"
                  step="any"
                  min="0.0001"
                  required
                  value={units}
                  onChange={(e) => setUnits(e.target.value)}
                  className="mt-1 w-full rounded-lg border border-slate-300 bg-white px-3 py-2 text-xs font-mono font-medium outline-none focus:border-slate-900"
                />
              </div>

              <div>
                <label className="block text-[11px] font-semibold text-slate-700 uppercase tracking-wider">
                  Avg Cost (₹) <span className="text-red-500">*</span>
                </label>
                <input
                  type="number"
                  step="any"
                  min="0"
                  required
                  value={avgCostPrice}
                  onChange={(e) => setAvgCostPrice(e.target.value)}
                  className="mt-1 w-full rounded-lg border border-slate-300 bg-white px-3 py-2 text-xs font-mono font-medium outline-none focus:border-slate-900"
                />
              </div>

              <div>
                <label className="block text-[11px] font-semibold text-slate-700 uppercase tracking-wider">
                  Market NAV (₹) <span className="text-red-500">*</span>
                </label>
                <input
                  type="number"
                  step="any"
                  min="0"
                  required
                  value={currentPrice}
                  onChange={(e) => setCurrentPrice(e.target.value)}
                  className="mt-1 w-full rounded-lg border border-slate-300 bg-white px-3 py-2 text-xs font-mono font-bold outline-none focus:border-slate-900"
                />
              </div>
            </div>

            {/* Live Calculation Preview Card */}
            <div className="mt-3 pt-3 border-t border-slate-200 grid grid-cols-3 gap-2 text-center text-xs">
              <div className="rounded bg-white p-2 border border-slate-100">
                <p className="text-[10px] font-medium text-slate-500 uppercase">Invested Value</p>
                <p className="mt-0.5 font-bold text-slate-900 font-mono">
                  {formatRupeesCompact(calculated.invested)}
                </p>
              </div>
              <div className="rounded bg-white p-2 border border-slate-100">
                <p className="text-[10px] font-medium text-slate-500 uppercase">Current Value</p>
                <p className="mt-0.5 font-bold text-indigo-900 font-mono">
                  {formatRupeesCompact(calculated.current)}
                </p>
              </div>
              <div className="rounded bg-white p-2 border border-slate-100">
                <p className="text-[10px] font-medium text-slate-500 uppercase">Unrealised P&amp;L</p>
                <p
                  className={`mt-0.5 font-bold font-mono ${
                    calculated.gain >= 0 ? "text-emerald-700" : "text-red-700"
                  }`}
                >
                  {calculated.gain >= 0 ? "+" : ""}
                  {formatRupeesCompact(calculated.gain)} ({calculated.retPct.toFixed(1)}%)
                </p>
              </div>
            </div>
          </div>

          {/* Footer Buttons */}
          <div className="flex items-center justify-end gap-3 pt-2">
            <Button type="button" variant="ghost" onClick={onClose} disabled={submitting}>
              Cancel
            </Button>
            <Button type="submit" variant="primary" loading={submitting} disabled={submitting}>
              {submitting ? "Saving & Re-analysing..." : isEditing ? "Save & Update Portfolio" : "Add Holding"}
            </Button>
          </div>
        </form>
      </div>
    </div>
  );
}
