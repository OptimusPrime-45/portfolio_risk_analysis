"use client";

import { useState } from "react";
import Link from "next/link";

import { Button, Card, EmptyState, ErrorState, LoadingState } from "@/components/ui";
import { CasUploadModal } from "@/components/cas-upload-modal";
import { api } from "@/lib/api-client";
import { useApi } from "@/lib/use-api";
import type { Investor } from "@/lib/types";

/** Client list with fast navigation and CAS Upload. */
export default function ClientsPage() {
  const { data, loading, error, reload } = useApi(() => api.investors());
  const [selectedInvestor, setSelectedInvestor] = useState<Investor | null>(null);

  if (loading) return <LoadingState label="Loading clients…" />;
  if (error) return <ErrorState message={error} onRetry={reload} />;
  if (!data?.length) {
    return (
      <EmptyState
        title="No clients yet"
        description="Run the seed script to populate the demo book."
      />
    );
  }

  return (
    <div className="space-y-4">
      <div className="flex items-center justify-between">
        <h1 className="text-xl font-semibold text-slate-900">Clients</h1>
        <p className="text-xs text-slate-500">{data.length} assigned clients</p>
      </div>

      <Card>
        <ul className="divide-y divide-slate-100">
          {data.map((investor) => (
            <li
              key={investor.id}
              className="flex items-center justify-between px-5 py-3 hover:bg-slate-50 transition-colors"
            >
              <Link
                href={`/clients/${investor.id}`}
                className="flex-1 min-w-0 flex items-center justify-between pr-4"
              >
                <div>
                  <p className="text-sm font-medium text-slate-900">{investor.full_name}</p>
                  <p className="text-xs text-slate-500">
                    {investor.client_code} · {investor.segment.toUpperCase()}
                  </p>
                </div>
                <span className="text-xs capitalize text-slate-500 font-medium">
                  {investor.risk_category}
                </span>
              </Link>
              <div className="flex items-center gap-2">
                <Button
                  variant="ghost"
                  className="text-xs py-1 px-2.5"
                  onClick={() => setSelectedInvestor(investor)}
                >
                  Upload CAS
                </Button>
                <Link href={`/clients/${investor.id}`}>
                  <Button variant="secondary" className="text-xs py-1 px-2.5">
                    View
                  </Button>
                </Link>
              </div>
            </li>
          ))}
        </ul>
      </Card>

      {selectedInvestor && (
        <CasUploadModal
          investorId={selectedInvestor.id}
          investorName={selectedInvestor.full_name}
          isOpen={true}
          onClose={() => setSelectedInvestor(null)}
          onSuccess={reload}
        />
      )}
    </div>
  );
}
