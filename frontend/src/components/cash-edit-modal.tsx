"use client";

import { useState } from "react";
import { Button } from "@/components/ui";
import { api } from "@/lib/api-client";
import { formatRupees } from "@/lib/format";

interface CashEditModalProps {
  portfolioId: string;
  currentCash: number;
  isOpen: boolean;
  onClose: () => void;
  onSuccess: (message?: string) => void;
}

export function CashEditModal({
  portfolioId,
  currentCash,
  isOpen,
  onClose,
  onSuccess,
}: CashEditModalProps) {
  const [cashValue, setCashValue] = useState<string>(String(currentCash || "0"));
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState<string | null>(null);

  if (!isOpen) return null;

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    const val = parseFloat(cashValue);
    if (isNaN(val) || val < 0) {
      setError("Please enter a valid cash amount (₹0 or greater).");
      return;
    }

    setSubmitting(true);
    setError(null);
    try {
      await api.updateCashBalance(portfolioId, val);
      onSuccess(`Updated liquid cash balance to ${formatRupees(val)}`);
      onClose();
    } catch (err: unknown) {
      setError(err instanceof Error ? err.message : "Failed to update cash balance.");
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-slate-900/60 p-4 backdrop-blur-xs">
      <div className="w-full max-w-md rounded-2xl bg-white shadow-2xl overflow-hidden border border-slate-100 animate-in fade-in zoom-in-95 duration-200">
        <div className="flex items-center justify-between border-b border-slate-200 bg-slate-50/80 px-6 py-4">
          <div>
            <h2 className="text-base font-bold text-slate-900">Update Liquid Cash Reserve</h2>
            <p className="text-xs text-slate-500">
              Adjust uninvested liquid cash balance for opportunities
            </p>
          </div>
          <button
            onClick={onClose}
            className="flex h-8 w-8 items-center justify-center rounded-lg text-slate-400 hover:bg-slate-200 hover:text-slate-700 transition-colors"
          >
            ✕
          </button>
        </div>

        <form onSubmit={handleSubmit} className="p-6 space-y-4">
          {error && (
            <div className="rounded-xl bg-red-50 p-3 text-xs text-red-700 ring-1 ring-red-200">
              {error}
            </div>
          )}

          <div>
            <label className="block text-xs font-semibold text-slate-700">
              Liquid Cash Balance (₹)
            </label>
            <div className="relative mt-1">
              <span className="absolute left-3 top-2 text-sm font-bold text-slate-400">₹</span>
              <input
                type="number"
                step="any"
                min="0"
                required
                value={cashValue}
                onChange={(e) => setCashValue(e.target.value)}
                className="w-full rounded-lg border border-slate-300 pl-8 pr-3 py-2 text-sm font-mono font-bold outline-none focus:border-slate-900 focus:ring-1 focus:ring-slate-900"
              />
            </div>
            <p className="mt-1.5 text-[11px] text-slate-500">
              Current Reserve: <span className="font-semibold">{formatRupees(currentCash)}</span>
            </p>
          </div>

          <div className="flex items-center justify-end gap-3 pt-2">
            <Button type="button" variant="ghost" onClick={onClose} disabled={submitting}>
              Cancel
            </Button>
            <Button type="submit" variant="primary" loading={submitting} disabled={submitting}>
              {submitting ? "Updating & Re-analysing..." : "Save Cash Balance"}
            </Button>
          </div>
        </form>
      </div>
    </div>
  );
}
