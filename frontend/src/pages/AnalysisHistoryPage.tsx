import { useState } from "react";
import { DecisionDetailsPanel } from "../components/procurement/DecisionDetailsPanel";
import { WorkflowStatusBadge } from "../components/shared/StatusBadge";
import { loadAnalysisHistory } from "../services/sessionStorage";
import type { StoredAnalysisRecord } from "../types/api";

export function AnalysisHistoryPage() {
  const [records] = useState<StoredAnalysisRecord[]>(() => loadAnalysisHistory());
  const [selected, setSelected] = useState<StoredAnalysisRecord | null>(
    () => records[0] ?? null
  );

  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-2xl font-bold tracking-tight text-slate-900">
          Analysis History
        </h1>
        <p className="mt-1 text-sm text-slate-600">
          Review procurement analyses executed in this browser session.
        </p>
      </div>

      {records.length === 0 ? (
        <div className="rounded-xl border border-slate-200 bg-white p-8 text-center text-sm text-slate-500">
          No analyses recorded in this session yet. Run a New Procurement Analysis to
          see results here.
        </div>
      ) : (
        <div className="space-y-6">
          <div className="overflow-x-auto rounded-xl border border-slate-200 bg-white shadow-sm">
            <table className="min-w-full divide-y divide-slate-200 text-xs">
              <thead className="bg-slate-50 text-left text-slate-600">
                <tr>
                  <th className="px-3 py-2.5 font-semibold">Timestamp</th>
                  <th className="px-3 py-2.5 font-semibold">Request</th>
                  <th className="px-3 py-2.5 font-semibold">Status</th>
                  <th className="px-3 py-2.5 font-semibold">Recommended Vendor</th>
                  <th className="px-3 py-2.5 font-semibold">Action</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100">
                {records.map((rec) => (
                  <tr key={rec.id}>
                    <td className="px-3 py-2.5 text-slate-600">
                      {new Date(rec.createdAt).toLocaleString()}
                    </td>
                    <td className="px-3 py-2.5 max-w-md truncate font-medium text-slate-900">
                      {rec.request.natural_language_request}
                    </td>
                    <td className="px-3 py-2.5">
                      <WorkflowStatusBadge status={rec.response.workflow_status} />
                    </td>
                    <td className="px-3 py-2.5 text-slate-700">
                      {rec.response.recommendation?.recommended_vendor_name ?? "—"}
                    </td>
                    <td className="px-3 py-2.5">
                      <button
                        type="button"
                        onClick={() => setSelected(rec)}
                        className="rounded-md border border-slate-300 px-2.5 py-1 text-xs font-medium text-slate-800 hover:bg-slate-50"
                      >
                        Inspect
                      </button>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>

          {selected && <DecisionDetailsPanel result={selected.response} />}
        </div>
      )}
    </div>
  );
}
