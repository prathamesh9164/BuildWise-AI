import { zodResolver } from "@hookform/resolvers/zod";
import { Loader2, Play } from "lucide-react";
import { useState } from "react";
import { useForm } from "react-hook-form";
import { z } from "zod";
import { DecisionDetailsPanel } from "../components/procurement/DecisionDetailsPanel";
import { AlertBanner } from "../components/shared/AlertBanner";
import { useAnalyzeProcurement } from "../hooks/useProcurement";
import { saveAnalysisRecord } from "../services/sessionStorage";
import type { ProcurementWorkflowResponse } from "../types/api";

const analysisSchema = z.object({
  natural_language_request: z
    .string()
    .trim()
    .min(5, "Please enter at least 5 characters describing the procurement requirement."),
  procurement_request_id: z
    .string()
    .trim()
    .optional()
    .refine(
      (val) => !val || (/^\d+$/.test(val) && Number(val) > 0),
      "Procurement Request ID must be a positive integer."
    ),
  project_context: z.string().trim().optional(),
  quotation_document_ids: z.string().trim().optional(),
});

type AnalysisFormValues = z.infer<typeof analysisSchema>;

export function ProcurementAnalysisPage() {
  const mutation = useAnalyzeProcurement();
  const [result, setResult] = useState<ProcurementWorkflowResponse | null>(null);

  const {
    register,
    handleSubmit,
    formState: { errors },
  } = useForm<AnalysisFormValues>({
    resolver: zodResolver(analysisSchema),
    defaultValues: {
      natural_language_request: "",
      procurement_request_id: "",
      project_context: "",
      quotation_document_ids: "",
    },
  });

  const onSubmit = (values: AnalysisFormValues) => {
    const docIds = values.quotation_document_ids
      ? values.quotation_document_ids
          .split(",")
          .map((s) => s.trim())
          .filter(Boolean)
      : [];

    const payload = {
      natural_language_request: values.natural_language_request,
      procurement_request_id: values.procurement_request_id
        ? Number(values.procurement_request_id)
        : null,
      project_context: values.project_context || null,
      quotation_document_ids: docIds,
    };

    mutation.mutate(payload, {
      onSuccess: (data) => {
        setResult(data);
        saveAnalysisRecord({
          id: data.thread_id,
          createdAt: new Date().toISOString(),
          request: payload,
          response: data,
        });
      },
    });
  };

  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-2xl font-bold tracking-tight text-slate-900">
          New Procurement Analysis
        </h1>
        <p className="mt-1 text-sm text-slate-600">
          Run the LangGraph multi-agent workflow over natural-language requirements
          and database procurement records.
        </p>
      </div>

      <form
        onSubmit={handleSubmit(onSubmit)}
        className="space-y-4 rounded-xl border border-slate-200 bg-white p-5 shadow-sm"
      >
        <div>
          <label
            htmlFor="natural_language_request"
            className="block text-sm font-medium text-slate-800"
          >
            Procurement Requirement (Natural Language) *
          </label>
          <textarea
            id="natural_language_request"
            rows={3}
            placeholder="e.g., Procure 500 bags of OPC 53-grade cement for the Pune construction project. Each bag must weigh 50 kg. Budget is ₹3,00,000, delivery within 10 days."
            className="mt-1.5 w-full rounded-lg border border-slate-300 px-3 py-2 text-sm focus:border-slate-900 focus:outline-none"
            {...register("natural_language_request")}
          />
          {errors.natural_language_request && (
            <p className="mt-1 text-xs text-red-600">
              {errors.natural_language_request.message}
            </p>
          )}
        </div>

        <div className="grid grid-cols-1 gap-4 sm:grid-cols-3">
          <div>
            <label
              htmlFor="procurement_request_id"
              className="block text-xs font-medium text-slate-700"
            >
              Procurement Request ID (Optional)
            </label>
            <input
              id="procurement_request_id"
              type="text"
              placeholder="e.g., 1"
              className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-2 text-sm focus:border-slate-900 focus:outline-none"
              {...register("procurement_request_id")}
            />
            {errors.procurement_request_id && (
              <p className="mt-1 text-xs text-red-600">
                {errors.procurement_request_id.message}
              </p>
            )}
          </div>

          <div>
            <label
              htmlFor="project_context"
              className="block text-xs font-medium text-slate-700"
            >
              Project Context (Optional)
            </label>
            <input
              id="project_context"
              type="text"
              placeholder="e.g., Pune Metro Depot"
              className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-2 text-sm focus:border-slate-900 focus:outline-none"
              {...register("project_context")}
            />
          </div>

          <div>
            <label
              htmlFor="quotation_document_ids"
              className="block text-xs font-medium text-slate-700"
            >
              Staged Document IDs (Comma-separated)
            </label>
            <input
              id="quotation_document_ids"
              type="text"
              placeholder="UUID1, UUID2"
              className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-2 text-sm focus:border-slate-900 focus:outline-none"
              {...register("quotation_document_ids")}
            />
          </div>
        </div>

        <div className="flex items-center justify-end gap-3 pt-2">
          <button
            type="submit"
            disabled={mutation.isPending}
            className="inline-flex items-center gap-2 rounded-lg bg-slate-900 px-4 py-2.5 text-sm font-medium text-white hover:bg-slate-800 disabled:opacity-60"
          >
            {mutation.isPending ? (
              <>
                <Loader2 className="h-4 w-4 animate-spin" />
                Analyzing Workflow...
              </>
            ) : (
              <>
                <Play className="h-4 w-4" />
                Submit & Analyze
              </>
            )}
          </button>
        </div>
      </form>

      {mutation.isError && (
        <AlertBanner variant="error" title="Analysis Failed">
          {mutation.error.message}
        </AlertBanner>
      )}

      {result && <DecisionDetailsPanel result={result} />}
    </div>
  );
}
