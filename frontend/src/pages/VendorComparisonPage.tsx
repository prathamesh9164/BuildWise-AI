import { Loader2, Scale } from "lucide-react";
import { useState, type FormEvent } from "react";
import { AlertBanner } from "../components/shared/AlertBanner";
import { VendorComparisonTable } from "../components/vendors/VendorComparisonTable";
import { useCompareVendorQuotes } from "../hooks/useProcurement";

export function VendorComparisonPage() {
  const [prIdInput, setPrIdInput] = useState("");
  const [quoteIdsInput, setQuoteIdsInput] = useState("");
  const [formError, setFormError] = useState<string | null>(null);
  const mutation = useCompareVendorQuotes();

  const handleSubmit = (e: FormEvent) => {
    e.preventDefault();
    setFormError(null);
    const trimmed = prIdInput.trim();
    if (!/^\d+$/.test(trimmed) || Number(trimmed) <= 0) {
      setFormError("Procurement Request ID must be a positive integer.");
      return;
    }

    const qIds = quoteIdsInput.trim()
      ? quoteIdsInput
          .split(",")
          .map((v) => Number(v.trim()))
          .filter((n) => Number.isInteger(n) && n > 0)
      : undefined;

    mutation.mutate({
      procurementRequestId: Number(trimmed),
      quotationIds: qIds,
    });
  };

  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-2xl font-bold tracking-tight text-slate-900">
          Vendor Quotation Comparison
        </h1>
        <p className="mt-1 text-sm text-slate-600">
          Compare vendor quotes for an existing procurement request with hard
          eligibility safeguards.
        </p>
      </div>

      <form
        onSubmit={handleSubmit}
        className="flex flex-wrap items-end gap-4 rounded-xl border border-slate-200 bg-white p-5 shadow-sm"
      >
        <div className="w-full sm:w-56">
          <label
            htmlFor="compare_pr_id"
            className="block text-xs font-medium text-slate-700"
          >
            Procurement Request ID *
          </label>
          <input
            id="compare_pr_id"
            type="text"
            placeholder="e.g., 1"
            value={prIdInput}
            onChange={(e) => setPrIdInput(e.target.value)}
            className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-2 text-sm focus:border-slate-900 focus:outline-none"
          />
        </div>

        <div className="flex-1 min-w-[220px]">
          <label
            htmlFor="compare_quote_ids"
            className="block text-xs font-medium text-slate-700"
          >
            Quotation IDs (Optional, comma-separated)
          </label>
          <input
            id="compare_quote_ids"
            type="text"
            placeholder="e.g., 1, 2, 3"
            value={quoteIdsInput}
            onChange={(e) => setQuoteIdsInput(e.target.value)}
            className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-2 text-sm focus:border-slate-900 focus:outline-none"
          />
        </div>

        <button
          type="submit"
          disabled={mutation.isPending}
          className="inline-flex items-center gap-2 rounded-lg bg-slate-900 px-4 py-2.5 text-sm font-medium text-white hover:bg-slate-800 disabled:opacity-60"
        >
          {mutation.isPending ? (
            <>
              <Loader2 className="h-4 w-4 animate-spin" />
              Comparing...
            </>
          ) : (
            <>
              <Scale className="h-4 w-4" />
              Compare Quotations
            </>
          )}
        </button>
      </form>

      {(formError || mutation.isError) && (
        <AlertBanner variant="error" title="Comparison Error">
          {formError || mutation.error?.message}
        </AlertBanner>
      )}

      {mutation.data && <VendorComparisonTable comparison={mutation.data} />}
    </div>
  );
}
