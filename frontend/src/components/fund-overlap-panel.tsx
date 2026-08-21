"use client";

import { useState } from "react";
import { api } from "@/lib/api-client";
import { useApi } from "@/lib/use-api";
import { Card, CardHeader, LoadingState, ErrorState, Button } from "@/components/ui";

interface FundOverlapPanelProps {
  portfolioId: string;
}

export function FundOverlapPanel({ portfolioId }: FundOverlapPanelProps) {
  const [isOpen, setIsOpen] = useState(false);
  const overlap = useApi(() => (isOpen ? api.fundOverlap(portfolioId) : Promise.resolve(null)), [isOpen, portfolioId]);

  if (!isOpen) {
    return (
      <Button variant="secondary" onClick={() => setIsOpen(true)}>
        Analyze Fund Overlap
      </Button>
    );
  }

  return (
    <Card className="border-indigo-200 shadow-md">
      <CardHeader title="Fund Overlap Matrix" subtitle="Identifies hidden equity concentration across mutual funds" />
      <div className="p-5">
        {overlap.loading ? (
          <LoadingState label="Analyzing mutual funds..." />
        ) : overlap.error ? (
          <ErrorState message={overlap.error} onRetry={overlap.reload} />
        ) : !overlap.data || overlap.data.pairs.length === 0 ? (
          <div className="text-sm text-slate-500">No overlapping mutual funds detected.</div>
        ) : (
          <div className="space-y-4">
            <table className="w-full text-sm text-left border-collapse">
              <thead>
                <tr className="border-b border-slate-200">
                  <th className="py-2 font-medium text-slate-600">Fund A</th>
                  <th className="py-2 font-medium text-slate-600">Fund B</th>
                  <th className="py-2 font-medium text-slate-600 text-right">Shared Holdings</th>
                  <th className="py-2 font-medium text-slate-600 text-right">Overlap %</th>
                </tr>
              </thead>
              <tbody>
                {overlap.data.pairs.map((pair, idx) => (
                  <tr key={idx} className="border-b border-slate-100 last:border-0">
                    <td className="py-3 pr-4 font-medium text-slate-900">{pair.fund_a_name}</td>
                    <td className="py-3 pr-4 font-medium text-slate-900">{pair.fund_b_name}</td>
                    <td className="py-3 text-right text-slate-600">{pair.shared_holdings_count}</td>
                    <td className="py-3 text-right text-orange-600 font-semibold">{pair.overlap_pct}%</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
        <div className="mt-6">
          <Button variant="secondary" onClick={() => setIsOpen(false)}>
            Close
          </Button>
        </div>
      </div>
    </Card>
  );
}
