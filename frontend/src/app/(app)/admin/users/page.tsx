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
import type { AdminUserCreate, AdminUserListItem } from "@/lib/types";

export default function UserManagementPage() {
  const users = useApi(() => api.adminUsers());
  const allInvestors = useApi(() => api.investors());

  const [isAddOpen, setIsAddOpen] = useState(false);
  const [form, setForm] = useState<AdminUserCreate>({
    email: "",
    password: "",
    full_name: "",
    employee_code: "",
    branch: "Mumbai",
    segment_focus: "affluent",
    assigned_investor_ids: [],
  });
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const handleToggleInvestor = (investorId: string) => {
    setForm((prev) => {
      const current = prev.assigned_investor_ids || [];
      const exists = current.includes(investorId);
      return {
        ...prev,
        assigned_investor_ids: exists
          ? current.filter((id) => id !== investorId)
          : [...current, investorId],
      };
    });
  };

  const handleCreate = async (e: React.FormEvent) => {
    e.preventDefault();
    setSubmitting(true);
    setError(null);
    try {
      await api.createAdminUser(form);
      setIsAddOpen(false);
      setForm({
        email: "",
        password: "",
        full_name: "",
        employee_code: "",
        branch: "Mumbai",
        segment_focus: "affluent",
        assigned_investor_ids: [],
      });
      users.reload();
      allInvestors.reload();
    } catch (err: unknown) {
      setError(err instanceof Error ? err.message : "Failed to create advisor user.");
    } finally {
      setSubmitting(false);
    }
  };

  if (users.loading) return <LoadingState label="Loading advisor users..." />;
  if (users.error) return <ErrorState message={users.error} onRetry={users.reload} />;

  return (
    <div className="space-y-6">
      <header className="flex items-center justify-between">
        <div>
          <h1 className="text-xl font-semibold text-slate-900">Advisors & User Directory</h1>
          <p className="text-xs text-slate-500 mt-0.5">
            Manage wealth advisors, branch profiles, and client investor book assignments.
          </p>
        </div>
        <Button variant="primary" onClick={() => setIsAddOpen(true)}>
          Add Advisor User
        </Button>
      </header>

      <Card>
        <CardHeader
          title="Advisor Directory"
          subtitle={`${users.data?.length || 0} registered advisors`}
        />
        <div className="overflow-x-auto">
          <table className="min-w-full divide-y divide-slate-200 text-xs">
            <thead className="bg-slate-50 text-slate-600 font-semibold">
              <tr>
                <th className="px-5 py-3 text-left">Advisor</th>
                <th className="px-5 py-3 text-left">Emp Code</th>
                <th className="px-5 py-3 text-left">Branch</th>
                <th className="px-5 py-3 text-left">Segment Focus</th>
                <th className="px-5 py-3 text-left">Assigned Clients</th>
                <th className="px-5 py-3 text-right">Created</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-100 bg-white">
              {users.data?.map((u) => {
                const empCode = u.advisor_profile?.employee_code || u.employee_code || "—";
                const branch = u.advisor_profile?.branch || u.branch || "—";
                const segment = u.advisor_profile?.segment_focus || u.segment_focus || "—";
                const investorList = u.investors || u.assigned_investors || [];
                return (
                  <tr key={u.id} className="hover:bg-slate-50">
                    <td className="px-5 py-3.5">
                      <p className="font-semibold text-slate-900">{u.full_name}</p>
                      <p className="text-slate-500">{u.email}</p>
                    </td>
                    <td className="px-5 py-3.5 font-mono text-slate-600">
                      {empCode}
                    </td>
                    <td className="px-5 py-3.5 text-slate-700">{branch}</td>
                    <td className="px-5 py-3.5 capitalize text-slate-700">
                      {segment}
                    </td>
                    <td className="px-5 py-3.5">
                      <div className="flex flex-wrap gap-1">
                        {investorList.length > 0 ? (
                          investorList.map((inv) => (
                            <Badge key={inv.id} tone="neutral">
                              {inv.full_name}
                            </Badge>
                          ))
                        ) : (
                          <span className="text-slate-400">0 clients</span>
                        )}
                      </div>
                    </td>
                    <td className="px-5 py-3.5 text-right text-slate-500">
                      {u.created_at ? formatDate(u.created_at) : "Active"}
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
      </Card>

      {/* Add Advisor Modal */}
      {isAddOpen && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-slate-900/50 p-4">
          <div className="w-full max-w-xl rounded-lg bg-white shadow-xl">
            <div className="flex items-center justify-between border-b border-slate-200 px-6 py-4">
              <h2 className="text-base font-semibold text-slate-900">Create Advisor User</h2>
              <button onClick={() => setIsAddOpen(false)} className="text-slate-400 hover:text-slate-600">✕</button>
            </div>
            <form onSubmit={handleCreate} className="p-6 space-y-4">
              {error && (
                <div className="rounded bg-red-50 p-2.5 text-xs text-red-700">{error}</div>
              )}

              <div className="grid grid-cols-2 gap-4">
                <div>
                  <label className="block text-xs font-medium text-slate-700">Full Name *</label>
                  <input
                    required
                    type="text"
                    placeholder="e.g. Vikram Seth"
                    value={form.full_name}
                    onChange={(e) => setForm({ ...form, full_name: e.target.value })}
                    className="mt-1 block w-full rounded border border-slate-300 px-3 py-1.5 text-xs shadow-sm"
                  />
                </div>
                <div>
                  <label className="block text-xs font-medium text-slate-700">Email *</label>
                  <input
                    required
                    type="email"
                    placeholder="advisor@example.com"
                    value={form.email}
                    onChange={(e) => setForm({ ...form, email: e.target.value })}
                    className="mt-1 block w-full rounded border border-slate-300 px-3 py-1.5 text-xs shadow-sm"
                  />
                </div>
              </div>

              <div>
                <label className="block text-xs font-medium text-slate-700">Initial Password *</label>
                <input
                  required
                  type="password"
                  placeholder="••••••••"
                  value={form.password}
                  onChange={(e) => setForm({ ...form, password: e.target.value })}
                  className="mt-1 block w-full rounded border border-slate-300 px-3 py-1.5 text-xs shadow-sm"
                />
              </div>

              <div className="grid grid-cols-3 gap-3">
                <div>
                  <label className="block text-xs font-medium text-slate-700">Employee Code</label>
                  <input
                    type="text"
                    placeholder="ADV-009"
                    value={form.employee_code || ""}
                    onChange={(e) => setForm({ ...form, employee_code: e.target.value })}
                    className="mt-1 block w-full rounded border border-slate-300 px-3 py-1.5 text-xs shadow-sm"
                  />
                </div>
                <div>
                  <label className="block text-xs font-medium text-slate-700">Branch</label>
                  <input
                    type="text"
                    value={form.branch || ""}
                    onChange={(e) => setForm({ ...form, branch: e.target.value })}
                    className="mt-1 block w-full rounded border border-slate-300 px-3 py-1.5 text-xs shadow-sm"
                  />
                </div>
                <div>
                  <label className="block text-xs font-medium text-slate-700">Segment Focus</label>
                  <select
                    value={form.segment_focus || "affluent"}
                    onChange={(e) => setForm({ ...form, segment_focus: e.target.value })}
                    className="mt-1 block w-full rounded border border-slate-300 bg-white px-2 py-1.5 text-xs shadow-sm"
                  >
                    <option value="retail">Retail</option>
                    <option value="affluent">Affluent</option>
                    <option value="hni">HNI</option>
                  </select>
                </div>
              </div>

              {/* Investor Assignment */}
              <div>
                <label className="block text-xs font-medium text-slate-700 mb-1">
                  Assign Clients ({form.assigned_investor_ids?.length || 0} selected)
                </label>
                <div className="max-h-36 overflow-y-auto rounded-md border border-slate-200 p-2 space-y-1 bg-slate-50 text-xs">
                  {allInvestors.data?.map((inv) => {
                    const isChecked = form.assigned_investor_ids?.includes(inv.id);
                    return (
                      <label
                        key={inv.id}
                        className="flex items-center gap-2 px-2 py-1 rounded hover:bg-white cursor-pointer"
                      >
                        <input
                          type="checkbox"
                          checked={isChecked}
                          onChange={() => handleToggleInvestor(inv.id)}
                          className="rounded border-slate-300 text-slate-900"
                        />
                        <span className="font-medium text-slate-800">{inv.full_name}</span>
                        <span className="text-slate-400">({inv.client_code})</span>
                      </label>
                    );
                  })}
                </div>
              </div>

              <div className="flex justify-end gap-3 pt-4 border-t border-slate-100">
                <Button variant="ghost" onClick={() => setIsAddOpen(false)}>Cancel</Button>
                <Button variant="primary" type="submit" loading={submitting}>Create Advisor</Button>
              </div>
            </form>
          </div>
        </div>
      )}
    </div>
  );
}
