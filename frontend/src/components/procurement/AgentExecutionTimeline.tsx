import { CheckCircle2, Clock, XCircle } from "lucide-react";
import type { AgentExecutionStatus } from "../../types/api";

const STAGE_ORDER = [
  "supervisor",
  "requirement_agent",
  "quotation_agent",
  "compliance_agent",
  "vendor_evaluation_agent",
  "decision_agent",
];

const STAGE_LABELS: Record<string, string> = {
  supervisor: "Supervisor",
  requirement_agent: "Requirement Agent",
  quotation_agent: "Quotation Agent",
  compliance_agent: "Compliance Agent",
  vendor_evaluation_agent: "Vendor Evaluation Agent",
  decision_agent: "Decision Agent",
};

export function AgentExecutionTimeline({
  summary,
}: {
  summary: AgentExecutionStatus[];
}) {
  if (!summary.length) {
    return null;
  }

  return (
    <section className="rounded-xl border border-slate-200 bg-white p-5 shadow-sm">
      <div className="mb-4 flex items-center justify-between">
        <div>
          <h3 className="text-sm font-semibold text-slate-900">
            Agent Execution Workflow
          </h3>
          <p className="text-xs text-slate-500">
            Recorded execution trace returned by the LangGraph backend
          </p>
        </div>
        <span className="text-xs font-medium text-slate-500">
          {summary.length} step(s) executed
        </span>
      </div>

      {/* Stage Pipeline Overview */}
      <div className="mb-4 flex flex-wrap items-center gap-2">
        {STAGE_ORDER.map((stage, idx) => {
          const runs = summary.filter((s) => s.agent_name === stage);
          const last = runs[runs.length - 1];
          const chipStyle = !last
            ? "border-slate-200 bg-slate-50 text-slate-400"
            : last.status === "failed"
              ? "border-red-200 bg-red-50 text-red-800"
              : "border-emerald-200 bg-emerald-50 text-emerald-800";

          return (
            <div key={stage} className="flex items-center gap-2">
              <span
                className={`inline-flex items-center gap-1.5 rounded-md border px-2.5 py-1 text-xs font-medium ${chipStyle}`}
              >
                {last?.status === "failed" ? (
                  <XCircle className="h-3.5 w-3.5" />
                ) : last ? (
                  <CheckCircle2 className="h-3.5 w-3.5" />
                ) : (
                  <Clock className="h-3.5 w-3.5" />
                )}
                {STAGE_LABELS[stage]}
              </span>
              {idx < STAGE_ORDER.length - 1 && (
                <span className="text-slate-300" aria-hidden="true">
                  →
                </span>
              )}
            </div>
          );
        })}
      </div>

      {/* Detailed Step Table */}
      <div className="overflow-x-auto">
        <table className="min-w-full divide-y divide-slate-200 text-xs">
          <thead className="bg-slate-50 text-left text-slate-600">
            <tr>
              <th className="px-3 py-2 font-semibold">Agent</th>
              <th className="px-3 py-2 font-semibold">Status</th>
              <th className="px-3 py-2 font-semibold">Duration</th>
              <th className="px-3 py-2 font-semibold">Tools Called</th>
              <th className="px-3 py-2 font-semibold">Summary</th>
            </tr>
          </thead>
          <tbody className="divide-y divide-slate-100">
            {summary.map((step, index) => (
              <tr key={`${step.agent_name}-${index}`}>
                <td className="px-3 py-2 font-medium text-slate-900">
                  {STAGE_LABELS[step.agent_name] ?? step.agent_name}
                </td>
                <td className="px-3 py-2 uppercase">{step.status}</td>
                <td className="px-3 py-2 tabular-nums text-slate-600">
                  {step.duration_ms.toFixed(1)} ms
                </td>
                <td className="px-3 py-2 text-slate-600">
                  {step.tool_calls.length ? step.tool_calls.join(", ") : "—"}
                </td>
                <td className="px-3 py-2 text-slate-700">
                  {step.error ? (
                    <span className="font-medium text-red-700">{step.error}</span>
                  ) : (
                    step.summary
                  )}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </section>
  );
}
