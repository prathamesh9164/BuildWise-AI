import { useQuery, useMutation, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { DecisionDetailsPanel } from "../components/procurement/DecisionDetailsPanel";
import { AlertBanner } from "../components/shared/AlertBanner";
import { useAuth } from "../context/AuthContext";
import { apiClient } from "../services/apiClient";
import type { ProcurementHistoryItem } from "../types/api";

export function AnalysisHistoryPage() {
  const { hasPermission } = useAuth();
  const queryClient = useQueryClient();
  const [offset, setOffset] = useState(0);
  const [sort, setSort] = useState<"desc" | "asc">("desc");
  const [selected, setSelected] = useState<ProcurementHistoryItem | null>(null);
  const [reviewNotes, setReviewNotes] = useState("");
  const limit = 10;

  const historyQuery = useQuery({
    queryKey: ["procurement", "history", limit, offset, sort],
    queryFn: () => apiClient.getProcurementHistory(limit, offset, sort),
  });

  const reviewMutation = useMutation({
    mutationFn: ({
      decisionId,
      status,
      notes,
    }: {
      decisionId: number;
      status: "approved" | "rejected";
      notes: string;
    }) => apiClient.reviewProcurementDecision(decisionId, status, notes),
    onSuccess: (updated) => {
      setSelected(updated);
      setReviewNotes("");
      void queryClient.invalidateQueries({ queryKey: ["procurement", "history"] });
    },
  });

  const items = historyQuery.data?.items ?? [];
  const total = historyQuery.data?.total ?? 0;

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="text-2xl font-bold tracking-tight text-slate-900">
            Persistent Analysis History
          </h1>
          <p className="mt-1 text-sm text-slate-600">
            Authoritative procurement decisions stored in PostgreSQL (scoped by RBAC
            & ownership).
          </p>
        </div>
        <select
          aria-label="Sort order"
          value={sort}
          onChange={(e) => setSort(e.target.value as "asc" | "desc")}
          className="rounded-lg border border-slate-300 bg-white px-3 py-1.5 text-xs font-medium text-slate-700"
        >
          <option value="desc">Newest First</option>
          <option value="asc">Oldest First</option>
        </select>
      </div>

      {historyQuery.isError && (
        <AlertBanner variant="error" title="Failed to Load History">
          {historyQuery.error instanceof Error
            ? historyQuery.error.message
            : "Error loading procurement history."}
        </AlertBanner>
      )}

      {historyQuery.isLoading ? (
        <div className="rounded-xl border border-slate-200 bg-white p-8 text-center text-sm text-slate-500">
          Loading persistent analysis history...
        </div>
      ) : items.length === 0 ? (
        <div className="rounded-xl border border-slate-200 bg-white p-8 text-center text-sm text-slate-500">
          No persisted procurement decisions found for your account.
        </div>
      ) : (
        <div className="space-y-6">
          <div className="overflow-x-auto rounded-xl border border-slate-200 bg-white shadow-sm">
            <table className="min-w-full divide-y divide-slate-200 text-xs">
              <thead className="bg-slate-50 text-left text-slate-600">
                <tr>
                  <th className="px-3 py-2.5 font-semibold">Decision ID</th>
                  <th className="px-3 py-2.5 font-semibold">PR ID</th>
                  <th className="px-3 py-2.5 font-semibold">Workflow Status</th>
                  <th className="px-3 py-2.5 font-semibold">Decision Status</th>
                  <th className="px-3 py-2.5 font-semibold">Created</th>
                  <th className="px-3 py-2.5 font-semibold">Action</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100">
                {items.map((rec) => (
                  <tr key={rec.id}>
                    <td className="px-3 py-2.5 font-mono text-slate-900">#{rec.id}</td>
                    <td className="px-3 py-2.5 text-slate-700">
                      PR #{rec.procurement_request_id}
                    </td>
                    <td className="px-3 py-2.5 font-medium text-slate-800">
                      {rec.workflow_status ?? "—"}
                    </td>
                    <td className="px-3 py-2.5 uppercase font-semibold text-slate-700">
                      {rec.decision_status}
                    </td>
                    <td className="px-3 py-2.5 text-slate-600">
                      {new Date(rec.created_at).toLocaleString()}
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

          <div className="flex items-center justify-between text-xs text-slate-600">
            <span>
              Showing {offset + 1}–{Math.min(offset + limit, total)} of {total}
            </span>
            <div className="flex gap-2">
              <button
                type="button"
                disabled={offset === 0}
                onClick={() => setOffset(Math.max(0, offset - limit))}
                className="rounded border border-slate-300 px-3 py-1 disabled:opacity-50"
              >
                Previous
              </button>
              <button
                type="button"
                disabled={offset + limit >= total}
                onClick={() => setOffset(offset + limit)}
                className="rounded border border-slate-300 px-3 py-1 disabled:opacity-50"
              >
                Next
              </button>
            </div>
          </div>

          {selected && (
            <div className="space-y-4">
              {hasPermission("decisions:review") &&
                selected.decision_status !== "approved" &&
                selected.decision_status !== "rejected" && (
                  <div className="rounded-xl border border-slate-200 bg-white p-4 shadow-sm space-y-3">
                    <h3 className="text-sm font-semibold text-slate-900">
                      Approver Decision Review (Decision #{selected.id})
                    </h3>
                    <input
                      type="text"
                      placeholder="Enter review notes (min 3 chars)..."
                      value={reviewNotes}
                      onChange={(e) => setReviewNotes(e.target.value)}
                      className="w-full rounded-lg border border-slate-300 px-3 py-2 text-xs"
                    />
                    <div className="flex gap-2">
                      <button
                        type="button"
                        disabled={reviewNotes.trim().length < 3 || reviewMutation.isPending}
                        onClick={() =>
                          reviewMutation.mutate({
                            decisionId: selected.id,
                            status: "approved",
                            notes: reviewNotes.trim(),
                          })
                        }
                        className="rounded-lg bg-emerald-700 px-3 py-1.5 text-xs font-medium text-white hover:bg-emerald-800 disabled:opacity-50"
                      >
                        Approve Recommendation
                      </button>
                      <button
                        type="button"
                        disabled={reviewNotes.trim().length < 3 || reviewMutation.isPending}
                        onClick={() =>
                          reviewMutation.mutate({
                            decisionId: selected.id,
                            status: "rejected",
                            notes: reviewNotes.trim(),
                          })
                        }
                        className="rounded-lg bg-rose-700 px-3 py-1.5 text-xs font-medium text-white hover:bg-rose-800 disabled:opacity-50"
                      >
                        Reject Recommendation
                      </button>
                    </div>
                  </div>
                )}

              {selected.workflow_payload && (
                <DecisionDetailsPanel result={selected.workflow_payload} />
              )}
            </div>
          )}
        </div>
      )}
    </div>
  );
}
