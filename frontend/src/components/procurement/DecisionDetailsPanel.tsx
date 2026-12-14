import {
  Bar,
  BarChart,
  CartesianGrid,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import type { ProcurementWorkflowResponse } from "../../types/api";
import { AlertBanner } from "../shared/AlertBanner";
import { WorkflowStatusBadge } from "../shared/StatusBadge";
import { VendorComparisonTable } from "../vendors/VendorComparisonTable";
import { AgentExecutionTimeline } from "./AgentExecutionTimeline";

export function DecisionDetailsPanel({
  result,
}: {
  result: ProcurementWorkflowResponse;
}) {
  const vendorChartData = result.vendor_scores.map((vs) => ({
    name: vs.evaluation.vendor_code,
    score: Number(vs.evaluation.final_weighted_score),
    eligible: vs.evaluation.is_eligible,
  }));

  return (
    <div className="space-y-6">
      {/* Workflow Header & Non-Approval Safeguard */}
      <div className="rounded-xl border border-slate-200 bg-white p-5 shadow-sm">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div>
            <p className="text-xs font-mono text-slate-500">
              Thread ID: {result.thread_id}
            </p>
            <h2 className="mt-1 text-lg font-semibold text-slate-900">
              Procurement Analysis Result
            </h2>
          </div>
          <WorkflowStatusBadge status={result.workflow_status} />
        </div>
        <p className="mt-3 text-sm text-slate-700">{result.explanation}</p>
      </div>

      {result.recommendation?.requires_human_approval && (
        <AlertBanner
          variant="warning"
          title="Human Approval Pending — Advisory Recommendation Only"
        >
          BuildWise AI never auto-approves vendors or creates purchase orders (
          <code>auto_po_created: {String(result.recommendation.auto_po_created)}</code>
          ). Authorized procurement sign-off is required before issuing a PO.
        </AlertBanner>
      )}

      {result.warnings.length > 0 && (
        <AlertBanner variant="info" title="Workflow Warnings">
          <ul className="list-disc pl-4 space-y-0.5">
            {result.warnings.map((w, idx) => (
              <li key={idx}>{w}</li>
            ))}
          </ul>
        </AlertBanner>
      )}

      {/* A. Requirement Summary */}
      {result.parsed_requirements && (
        <section className="rounded-xl border border-slate-200 bg-white p-5 shadow-sm">
          <h3 className="text-sm font-semibold text-slate-900">
            A. Requirement Summary
          </h3>
          <div className="mt-3 grid grid-cols-1 gap-3 text-xs sm:grid-cols-4">
            <div>
              <span className="text-slate-500">Mode:</span>{" "}
              <span className="font-medium text-slate-900">
                {result.parsed_requirements.mode}
              </span>
            </div>
            <div>
              <span className="text-slate-500">Budget:</span>{" "}
              <span className="font-medium text-slate-900">
                {result.parsed_requirements.budget_amount ?? "Not specified"}{" "}
                {result.parsed_requirements.currency}
              </span>
            </div>
            <div>
              <span className="text-slate-500">Deadline:</span>{" "}
              <span className="font-medium text-slate-900">
                {result.parsed_requirements.delivery_deadline ?? "Not specified"}
              </span>
            </div>
            <div>
              <span className="text-slate-500">Project:</span>{" "}
              <span className="font-medium text-slate-900">
                {result.parsed_requirements.project_context ?? "Not specified"}
              </span>
            </div>
          </div>

          {result.parsed_requirements.missing_or_ambiguous_fields.length > 0 && (
            <p className="mt-3 text-xs text-amber-800">
              Missing/ambiguous fields:{" "}
              {result.parsed_requirements.missing_or_ambiguous_fields.join(", ")}
            </p>
          )}

          {result.parsed_requirements.items.length > 0 && (
            <div className="mt-3 overflow-x-auto">
              <table className="min-w-full divide-y divide-slate-200 text-xs">
                <thead className="bg-slate-50 text-left text-slate-600">
                  <tr>
                    <th className="px-3 py-2 font-semibold">Material</th>
                    <th className="px-3 py-2 font-semibold">Quantity</th>
                    <th className="px-3 py-2 font-semibold">Unit</th>
                    <th className="px-3 py-2 font-semibold">Specifications</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-100">
                  {result.parsed_requirements.items.map((item, idx) => (
                    <tr key={idx}>
                      <td className="px-3 py-2 font-medium text-slate-900">
                        {item.material_name}
                      </td>
                      <td className="px-3 py-2 tabular-nums">
                        {item.quantity ?? "Missing"}
                      </td>
                      <td className="px-3 py-2">{item.unit ?? "Missing"}</td>
                      <td className="px-3 py-2 font-mono text-slate-600">
                        {Object.keys(item.specifications).length > 0
                          ? JSON.stringify(item.specifications)
                          : "None"}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </section>
      )}

      {/* B. Cost Breakdown */}
      {result.cost_breakdown.length > 0 && (
        <section className="rounded-xl border border-slate-200 bg-white p-5 shadow-sm">
          <h3 className="text-sm font-semibold text-slate-900">
            B. Deterministic Cost Breakdowns
          </h3>
          <div className="mt-3 grid grid-cols-1 gap-3 md:grid-cols-2">
            {result.cost_breakdown.map((cb, idx) => (
              <div
                key={idx}
                className="rounded-lg border border-slate-200 bg-slate-50 p-3 text-xs"
              >
                <div className="flex justify-between font-semibold text-slate-900">
                  <span>Quotation Cost #{idx + 1}</span>
                  <span>
                    {cb.grand_total} {cb.currency}
                  </span>
                </div>
                <div className="mt-2 grid grid-cols-2 gap-1 text-slate-600">
                  <span>Subtotal (pre-tax): {cb.subtotal_pretax}</span>
                  <span>Discounts: {cb.total_discount}</span>
                  <span>GST / Tax: {cb.total_gst}</span>
                  <span>Freight: {cb.freight}</span>
                  <span>Packaging: {cb.packaging}</span>
                  <span>Other charges: {cb.additional_charges}</span>
                </div>
              </div>
            ))}
          </div>
        </section>
      )}

      {/* Vendor Comparison Table */}
      {result.vendor_comparison?.comparison && (
        <section className="space-y-3">
          <h3 className="text-sm font-semibold text-slate-900">
            Quotation Comparison & Eligibility
          </h3>
          <VendorComparisonTable comparison={result.vendor_comparison.comparison} />
        </section>
      )}

      {/* C. Vendor Evaluation & Chart */}
      {result.vendor_scores.length > 0 && (
        <section className="rounded-xl border border-slate-200 bg-white p-5 shadow-sm">
          <h3 className="text-sm font-semibold text-slate-900">
            C. Vendor Evaluation (Weighted Scores & Hard Eligibility)
          </h3>

          <div className="mt-4 h-56 w-full">
            <ResponsiveContainer width="100%" height="100%">
              <BarChart data={vendorChartData}>
                <CartesianGrid strokeDasharray="3 3" stroke="#e2e8f0" />
                <XAxis dataKey="name" tick={{ fontSize: 12 }} />
                <YAxis domain={[0, 100]} tick={{ fontSize: 12 }} />
                <Tooltip />
                <Bar dataKey="score" fill="#0f172a" radius={[4, 4, 0, 0]} />
              </BarChart>
            </ResponsiveContainer>
          </div>

          <div className="mt-4 grid grid-cols-1 gap-3 md:grid-cols-2">
            {result.vendor_scores.map(({ evaluation: ev }) => (
              <div
                key={ev.vendor_id}
                className="rounded-lg border border-slate-200 p-3 text-xs"
              >
                <div className="flex items-center justify-between">
                  <span className="font-semibold text-slate-900">
                    {ev.vendor_name} ({ev.vendor_code})
                  </span>
                  <span className="font-bold text-slate-900">
                    {ev.final_weighted_score}/100
                  </span>
                </div>
                <p className="mt-1 text-slate-600">
                  Hard Eligibility:{" "}
                  <strong className={ev.is_eligible ? "text-emerald-700" : "text-rose-700"}>
                    {ev.is_eligible ? "ELIGIBLE" : "DISQUALIFIED"}
                  </strong>
                </p>
                {ev.disqualification_reasons.length > 0 && (
                  <p className="mt-1 text-rose-700">
                    Disqualification: {ev.disqualification_reasons.join("; ")}
                  </p>
                )}
                {ev.missing_historical_data.length > 0 && (
                  <p className="mt-1 text-amber-700">
                    Missing history: {ev.missing_historical_data.join(", ")}
                  </p>
                )}
              </div>
            ))}
          </div>
        </section>
      )}

      {/* D. Policy Compliance (Deterministic vs. Semantic RAG) */}
      {result.policy_evidence && (
        <section className="rounded-xl border border-slate-200 bg-white p-5 shadow-sm space-y-4">
          <h3 className="text-sm font-semibold text-slate-900">
            D. Policy Compliance & Evidence
          </h3>

          {result.policy_evidence.deterministic_checks && (
            <div>
              <p className="text-xs font-semibold text-slate-700">
                Deterministic Policy Rule Checks (Overall:{" "}
                {result.policy_evidence.deterministic_checks.overall_result})
              </p>
              <div className="mt-2 space-y-2">
                {result.policy_evidence.deterministic_checks.evaluations.map(
                  (rule, idx) => (
                    <div
                      key={idx}
                      className="rounded-md border border-slate-200 bg-slate-50 p-2.5 text-xs"
                    >
                      <div className="flex justify-between font-medium text-slate-900">
                        <span>
                          {rule.policy_reference} — {rule.policy_title}
                        </span>
                        <span>{rule.result}</span>
                      </div>
                      <p className="mt-1 text-slate-600">{rule.evidence}</p>
                      {rule.requires_approval_or_review && (
                        <p className="mt-1 font-medium text-amber-800">
                          Review: {rule.requires_approval_or_review}
                        </p>
                      )}
                    </div>
                  )
                )}
              </div>
            </div>
          )}

          {result.policy_evidence.rag_evidence && (
            <div>
              <p className="text-xs font-semibold text-slate-700">
                Semantic Policy RAG Evidence (Informational — does not auto-verify compliance)
              </p>
              {result.policy_evidence.rag_evidence.results.length === 0 ? (
                <p className="mt-1 text-xs text-amber-700">
                  {result.policy_evidence.rag_evidence.message}
                </p>
              ) : (
                <div className="mt-2 space-y-2">
                  {result.policy_evidence.rag_evidence.results.map((chunk) => (
                    <div
                      key={chunk.qdrant_point_id}
                      className="rounded-md border border-slate-200 p-2.5 text-xs"
                    >
                      <div className="flex justify-between font-medium text-slate-900">
                        <span>
                          {chunk.policy_code} v{chunk.version} —{" "}
                          {chunk.section_heading}
                        </span>
                        <span className="text-slate-500">
                          Score: {chunk.relevance_score.toFixed(3)}
                        </span>
                      </div>
                      <p className="mt-1 whitespace-pre-line text-slate-600">
                        {chunk.chunk_text}
                      </p>
                    </div>
                  ))}
                </div>
              )}
            </div>
          )}
        </section>
      )}

      {/* E. Final Recommendation */}
      {result.recommendation && (
        <section className="rounded-xl border border-slate-200 bg-white p-5 shadow-sm">
          <h3 className="text-sm font-semibold text-slate-900">
            E. Final Recommendation
          </h3>
          <p className="mt-2 text-sm text-slate-800">
            {result.recommendation.rationale}
          </p>
          {result.recommendation.recommended_vendor_name && (
            <div className="mt-3 rounded-lg border border-slate-200 bg-slate-50 p-3 text-xs">
              <p>
                <strong>Recommended Vendor:</strong>{" "}
                {result.recommendation.recommended_vendor_name}
              </p>
              <p>
                <strong>Landed Cost:</strong>{" "}
                {result.recommendation.recommended_total_cost}{" "}
                {result.recommendation.currency}
              </p>
            </div>
          )}
        </section>
      )}

      {/* Agent Execution Visualization */}
      <AgentExecutionTimeline summary={result.agent_execution_summary} />
    </div>
  );
}
