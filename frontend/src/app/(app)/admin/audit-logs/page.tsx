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
import type { AuditLogEntry } from "@/lib/types";

export default function AuditLogsPage() {
  const [entityFilter, setEntityFilter] = useState<string>("");
  const [selectedLog, setSelectedLog] = useState<AuditLogEntry | null>(null);

  const logs = useApi(
    () =>
      api.adminAuditLogs({
        entity_type: entityFilter || undefined,
        limit: 50,
      }),
    [entityFilter],
  );

  if (logs.loading) return <LoadingState label="Loading audit logs..." />;
  if (logs.error) return <ErrorState message={logs.error} onRetry={logs.reload} />;

  return (
    <div className="space-y-6">
      <header className="flex flex-col sm:flex-row sm:items-center sm:justify-between gap-4">
        <div>
          <h1 className="text-xl font-semibold text-slate-900">Governance & Audit Trail</h1>
          <p className="text-xs text-slate-500 mt-0.5">
            Immutable audit record of all policy versions, scoring parameters, and user mutations.
          </p>
        </div>

        <div className="flex items-center gap-2">
          <label className="text-xs font-medium text-slate-600">Filter Entity:</label>
          <select
            value={entityFilter}
            onChange={(e) => setEntityFilter(e.target.value)}
            className="rounded-md border border-slate-300 bg-white px-3 py-1.5 text-xs shadow-sm"
          >
            <option value="">All Entities</option>
            <option value="rule_definition">Rule Definition</option>
            <option value="rule_config">Rule Config</option>
            <option value="model_portfolio">Model Portfolio</option>
            <option value="scoring_setting">Scoring Setting</option>
            <option value="assumption_set">Assumption Set</option>
            <option value="user">User</option>
          </select>
        </div>
      </header>

      <Card>
        <CardHeader
          title="Audit Records"
          subtitle={`${logs.data?.items.length || 0} events logged`}
        />
        <div className="overflow-x-auto">
          <table className="min-w-full divide-y divide-slate-200 text-xs">
            <thead className="bg-slate-50 text-slate-600 font-semibold">
              <tr>
                <th className="px-5 py-3 text-left">Timestamp</th>
                <th className="px-5 py-3 text-left">Action</th>
                <th className="px-5 py-3 text-left">Entity Type</th>
                <th className="px-5 py-3 text-left">Entity ID</th>
                <th className="px-5 py-3 text-left">Actor</th>
                <th className="px-5 py-3 text-right">Details</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-100 bg-white">
              {logs.data?.items.length ? (
                logs.data.items.map((log) => (
                  <tr key={log.id} className="hover:bg-slate-50">
                    <td className="px-5 py-3 text-slate-500 whitespace-nowrap">
                      {formatDate(log.created_at)}
                    </td>
                    <td className="px-5 py-3 font-semibold text-slate-900">
                      <Badge
                        tone={
                          log.action.includes("CREATE")
                            ? "positive"
                            : log.action.includes("UPDATE")
                            ? "high"
                            : "neutral"
                        }
                      >
                        {log.action}
                      </Badge>
                    </td>
                    <td className="px-5 py-3 font-mono text-slate-700">{log.entity_type}</td>
                    <td className="px-5 py-3 font-mono text-slate-400">
                      {log.entity_id ? log.entity_id.slice(0, 8) + "..." : "—"}
                    </td>
                    <td className="px-5 py-3 text-slate-600">
                      {log.actor_email || log.actor_user_id.slice(0, 8) + "..."}
                    </td>
                    <td className="px-5 py-3 text-right">
                      <Button
                        variant="secondary"
                        className="text-xs py-1 px-2.5"
                        onClick={() => setSelectedLog(log)}
                      >
                        View Diff
                      </Button>
                    </td>
                  </tr>
                ))
              ) : (
                <tr>
                  <td colSpan={6} className="px-5 py-8 text-center text-slate-400">
                    No audit records found matching criteria.
                  </td>
                </tr>
              )}
            </tbody>
          </table>
        </div>
      </Card>

      {/* JSON Diff Modal */}
      {selectedLog && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-slate-900/50 p-4">
          <div className="w-full max-w-3xl rounded-lg bg-white shadow-xl max-h-[90vh] flex flex-col">
            <div className="flex items-center justify-between border-b border-slate-200 px-6 py-4">
              <div>
                <h2 className="text-base font-semibold text-slate-900">
                  {selectedLog.action} on {selectedLog.entity_type}
                </h2>
                <p className="text-xs text-slate-500">ID: {selectedLog.entity_id}</p>
              </div>
              <button
                onClick={() => setSelectedLog(null)}
                className="text-slate-400 hover:text-slate-600 text-lg font-bold"
              >
                ✕
              </button>
            </div>

            <div className="p-6 space-y-4 overflow-y-auto flex-1">
              <div className="grid grid-cols-2 gap-4">
                <div>
                  <p className="text-xs font-bold text-slate-700 mb-1">Before State</p>
                  <pre className="rounded bg-slate-50 p-3 text-xs font-mono text-slate-700 overflow-x-auto border border-slate-200 max-h-80">
                    {selectedLog.before_json
                      ? JSON.stringify(selectedLog.before_json, null, 2)
                      : "null (Created)"}
                  </pre>
                </div>
                <div>
                  <p className="text-xs font-bold text-slate-700 mb-1">After State</p>
                  <pre className="rounded bg-slate-50 p-3 text-xs font-mono text-slate-700 overflow-x-auto border border-slate-200 max-h-80">
                    {selectedLog.after_json
                      ? JSON.stringify(selectedLog.after_json, null, 2)
                      : "null (Deleted)"}
                  </pre>
                </div>
              </div>
            </div>

            <div className="flex justify-end p-4 border-t border-slate-200">
              <Button variant="secondary" onClick={() => setSelectedLog(null)}>
                Close
              </Button>
            </div>
          </div>
        </div>
      )}
    </div>
  );
}
