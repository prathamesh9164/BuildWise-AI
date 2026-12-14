import { Loader2, Search } from "lucide-react";
import { useState, type FormEvent } from "react";
import { AlertBanner } from "../components/shared/AlertBanner";
import { useSearchPolicies } from "../hooks/useProcurement";

export function PolicySearchPage() {
  const [query, setQuery] = useState("");
  const [mode, setMode] = useState<"current" | "historical">("current");
  const [topK, setTopK] = useState(5);
  const [formError, setFormError] = useState<string | null>(null);
  const mutation = useSearchPolicies();

  const handleSubmit = (e: FormEvent) => {
    e.preventDefault();
    setFormError(null);
    if (query.trim().length < 2) {
      setFormError("Please enter a policy search query (at least 2 characters).");
      return;
    }
    mutation.mutate({ query: query.trim(), mode, top_k: topK });
  };

  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-2xl font-bold tracking-tight text-slate-900">
          Procurement Policy Search
        </h1>
        <p className="mt-1 text-sm text-slate-600">
          Semantic Qdrant retrieval verified against authoritative PostgreSQL policy
          status and effective dates.
        </p>
      </div>

      <AlertBanner
        variant="info"
        title="Evidence Retrieval Only — Not Automated Compliance Approval"
      >
        Retrieved policy chunks provide source evidence for review and do not
        replace deterministic rule checks or human sign-off.
      </AlertBanner>

      <form
        onSubmit={handleSubmit}
        className="flex flex-wrap items-end gap-4 rounded-xl border border-slate-200 bg-white p-5 shadow-sm"
      >
        <div className="flex-1 min-w-[260px]">
          <label
            htmlFor="policy_query"
            className="block text-xs font-medium text-slate-700"
          >
            Natural-Language Policy Query *
          </label>
          <input
            id="policy_query"
            type="text"
            placeholder="e.g., How many independent quotations are required above 1 lakh INR?"
            value={query}
            onChange={(e) => setQuery(e.target.value)}
            className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-2 text-sm focus:border-slate-900 focus:outline-none"
          />
        </div>

        <div className="w-40">
          <label
            htmlFor="policy_mode"
            className="block text-xs font-medium text-slate-700"
          >
            Policy Mode
          </label>
          <select
            id="policy_mode"
            value={mode}
            onChange={(e) => setMode(e.target.value as "current" | "historical")}
            className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-2 text-sm focus:border-slate-900 focus:outline-none"
          >
            <option value="current">Current Active</option>
            <option value="historical">Historical / All</option>
          </select>
        </div>

        <div className="w-24">
          <label
            htmlFor="policy_top_k"
            className="block text-xs font-medium text-slate-700"
          >
            Top K
          </label>
          <input
            id="policy_top_k"
            type="number"
            min={1}
            max={20}
            value={topK}
            onChange={(e) => setTopK(Number(e.target.value) || 5)}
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
              Searching...
            </>
          ) : (
            <>
              <Search className="h-4 w-4" />
              Search Policies
            </>
          )}
        </button>
      </form>

      {(formError || mutation.isError) && (
        <AlertBanner variant="error" title="Policy Search Error">
          {formError || mutation.error?.message}
        </AlertBanner>
      )}

      {mutation.data && (
        <section className="space-y-4">
          {!mutation.data.has_relevant_evidence ? (
            <AlertBanner variant="warning" title="No Relevant Policy Evidence Found">
              {mutation.data.message}
            </AlertBanner>
          ) : (
            <div className="space-y-3">
              <p className="text-xs font-medium text-slate-600">
                {mutation.data.message} (Mode: {mutation.data.mode})
              </p>
              {mutation.data.results.map((chunk) => (
                <div
                  key={chunk.qdrant_point_id}
                  className="rounded-xl border border-slate-200 bg-white p-4 shadow-sm"
                >
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <div>
                      <span className="font-mono text-xs font-semibold text-slate-900">
                        {chunk.policy_code} v{chunk.version}
                      </span>
                      <h3 className="text-sm font-semibold text-slate-900">
                        {chunk.policy_title}
                      </h3>
                    </div>
                    <div className="flex items-center gap-2 text-xs">
                      <span
                        className={`rounded-md border px-2 py-0.5 font-medium ${
                          chunk.is_active
                            ? "border-emerald-200 bg-emerald-50 text-emerald-800"
                            : "border-slate-200 bg-slate-100 text-slate-700"
                        }`}
                      >
                        {chunk.is_active ? "ACTIVE" : "HISTORICAL"}
                      </span>
                      <span className="font-mono text-slate-500">
                        Score: {chunk.relevance_score.toFixed(3)}
                      </span>
                    </div>
                  </div>
                  <p className="mt-1 text-xs text-slate-500">
                    Section: {chunk.section_heading ?? "N/A"} | Effective:{" "}
                    {chunk.effective_from} to {chunk.effective_to ?? "present"} |
                    Source: {chunk.source_reference}
                  </p>
                  <p className="mt-2 whitespace-pre-line text-sm text-slate-700">
                    {chunk.chunk_text}
                  </p>
                </div>
              ))}
            </div>
          )}
        </section>
      )}
    </div>
  );
}
