import type { DocumentStagingStatus, WorkflowStatus } from "../../types/api";

const WORKFLOW_STYLES: Record<WorkflowStatus, string> = {
  COMPLETED: "bg-emerald-50 text-emerald-800 border-emerald-200",
  NEEDS_CLARIFICATION: "bg-amber-50 text-amber-800 border-amber-200",
  NEEDS_MANUAL_REVIEW: "bg-orange-50 text-orange-800 border-orange-200",
  NO_SUITABLE_VENDOR: "bg-rose-50 text-rose-800 border-rose-200",
  FAILED: "bg-red-100 text-red-900 border-red-300",
};

const DOC_STYLES: Record<DocumentStagingStatus, string> = {
  uploaded: "bg-slate-100 text-slate-700 border-slate-300",
  draft: "bg-slate-100 text-slate-700 border-slate-300",
  needs_review: "bg-amber-50 text-amber-800 border-amber-200",
  validated: "bg-emerald-50 text-emerald-800 border-emerald-200",
  failed: "bg-red-100 text-red-900 border-red-300",
};

export function WorkflowStatusBadge({ status }: { status: WorkflowStatus }) {
  return (
    <span
      className={`inline-flex items-center rounded-md border px-2.5 py-0.5 text-xs font-semibold tracking-wide ${WORKFLOW_STYLES[status]}`}
    >
      {status}
    </span>
  );
}

export function DocumentStatusBadge({ status }: { status: DocumentStagingStatus }) {
  return (
    <span
      className={`inline-flex items-center rounded-md border px-2.5 py-0.5 text-xs font-semibold uppercase tracking-wide ${DOC_STYLES[status]}`}
    >
      {status.replace("_", " ")}
    </span>
  );
}

export function EligibilityBadge({
  status,
}: {
  status: "eligible" | "ineligible" | "requires_manual_review";
}) {
  const cls =
    status === "eligible"
      ? "bg-emerald-50 text-emerald-800 border-emerald-200"
      : status === "requires_manual_review"
        ? "bg-amber-50 text-amber-800 border-amber-200"
        : "bg-rose-50 text-rose-800 border-rose-200";
  return (
    <span
      className={`inline-flex items-center rounded-md border px-2 py-0.5 text-xs font-medium ${cls}`}
    >
      {status.replace(/_/g, " ")}
    </span>
  );
}
