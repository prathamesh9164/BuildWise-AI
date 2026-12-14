import type { CompareVendorQuotesOutput } from "../../types/api";
import { AlertBanner } from "../shared/AlertBanner";
import { EligibilityBadge } from "../shared/StatusBadge";

export function VendorComparisonTable({
  comparison,
}: {
  comparison: CompareVendorQuotesOutput;
}) {
  return (
    <div className="space-y-4">
      {comparison.no_suitable_vendor && (
        <AlertBanner
          variant="error"
          title="NO_SUITABLE_VENDOR — No Eligible Quotation Found"
        >
          All evaluated quotations failed mandatory eligibility checks (specifications,
          validity, or budget). A lower quoted price never overrides a mandatory
          disqualification.
        </AlertBanner>
      )}

      <div className="grid grid-cols-2 gap-3 sm:grid-cols-4">
        <div className="rounded-lg border border-slate-200 bg-white p-3">
          <p className="text-xs text-slate-500">Compared</p>
          <p className="text-lg font-semibold text-slate-900">
            {comparison.total_quotations_compared}
          </p>
        </div>
        <div className="rounded-lg border border-emerald-200 bg-emerald-50/40 p-3">
          <p className="text-xs text-emerald-700">Eligible</p>
          <p className="text-lg font-semibold text-emerald-900">
            {comparison.eligible_count}
          </p>
        </div>
        <div className="rounded-lg border border-amber-200 bg-amber-50/40 p-3">
          <p className="text-xs text-amber-700">Manual Review</p>
          <p className="text-lg font-semibold text-amber-900">
            {comparison.manual_review_count}
          </p>
        </div>
        <div className="rounded-lg border border-rose-200 bg-rose-50/40 p-3">
          <p className="text-xs text-rose-700">Ineligible / Disqualified</p>
          <p className="text-lg font-semibold text-rose-900">
            {comparison.ineligible_count}
          </p>
        </div>
      </div>

      <div className="overflow-x-auto rounded-xl border border-slate-200 bg-white shadow-sm">
        <table className="min-w-full divide-y divide-slate-200 text-xs">
          <thead className="bg-slate-50 text-left text-slate-600">
            <tr>
              <th className="px-3 py-2.5 font-semibold">Vendor</th>
              <th className="px-3 py-2.5 font-semibold">Quote #</th>
              <th className="px-3 py-2.5 font-semibold">Landed Cost</th>
              <th className="px-3 py-2.5 font-semibold">Qty Coverage</th>
              <th className="px-3 py-2.5 font-semibold">Specs</th>
              <th className="px-3 py-2.5 font-semibold">Lead Time</th>
              <th className="px-3 py-2.5 font-semibold">Validity</th>
              <th className="px-3 py-2.5 font-semibold">Budget</th>
              <th className="px-3 py-2.5 font-semibold">Eligibility</th>
              <th className="px-3 py-2.5 font-semibold">Flags / Reasons</th>
            </tr>
          </thead>
          <tbody className="divide-y divide-slate-100">
            {comparison.quotations.map((q) => (
              <tr key={q.quotation_id} className="align-top">
                <td className="px-3 py-2.5 font-medium text-slate-900">
                  {q.vendor_name}
                </td>
                <td className="px-3 py-2.5 font-mono text-slate-600">
                  {q.quotation_number}
                </td>
                <td className="px-3 py-2.5 tabular-nums font-semibold text-slate-900">
                  {q.total_landed_cost} {q.currency}
                </td>
                <td className="px-3 py-2.5 text-slate-700">
                  {q.quoted_items_count}/{q.requested_items_count} items
                  {q.quantity_shortfall_items.length > 0 && (
                    <span className="block text-rose-700">
                      Shortfall: {q.quantity_shortfall_items.join(", ")}
                    </span>
                  )}
                </td>
                <td className="px-3 py-2.5 font-medium text-slate-700">
                  {q.specification_status}
                </td>
                <td className="px-3 py-2.5 text-slate-600">
                  {q.delivery_lead_days !== null ? `${q.delivery_lead_days} days` : "Missing"}
                </td>
                <td className="px-3 py-2.5">
                  {q.is_expired ? (
                    <span className="font-medium text-rose-700">
                      Expired ({q.valid_until})
                    </span>
                  ) : (
                    <span className="text-slate-700">Valid until {q.valid_until}</span>
                  )}
                </td>
                <td className="px-3 py-2.5">
                  {q.within_budget === null
                    ? "N/A"
                    : q.within_budget
                      ? "Within budget"
                      : "Exceeds budget"}
                </td>
                <td className="px-3 py-2.5">
                  <EligibilityBadge status={q.eligibility_status} />
                </td>
                <td className="px-3 py-2.5 text-slate-600">
                  {q.reasons.length > 0 ? (
                    <ul className="list-disc pl-4 space-y-0.5">
                      {q.reasons.map((r, i) => (
                        <li key={i}>{r}</li>
                      ))}
                    </ul>
                  ) : (
                    "—"
                  )}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </div>
  );
}
