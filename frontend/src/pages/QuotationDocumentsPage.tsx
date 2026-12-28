import { Download, Eye, FileUp, Loader2, Sparkles, Trash2 } from "lucide-react";
import { useEffect, useState, type DragEvent } from "react";
import { AlertBanner } from "../components/shared/AlertBanner";
import { DocumentStatusBadge } from "../components/shared/StatusBadge";
import { useExtractQuotation, useUploadQuotation } from "../hooks/useProcurement";
import { apiClient } from "../services/apiClient";
import { loadStagedDocuments, upsertStagedDocument } from "../services/sessionStorage";
import type {
  QuotationExtractionResult,
  QuotationValidationResponse,
  StoredDocumentRef,
} from "../types/api";

const ALLOWED_EXTENSIONS = [".pdf", ".xlsx"];
const MAX_CLIENT_BYTES = 10 * 1024 * 1024;

export function QuotationDocumentsPage() {
  const uploadMutation = useUploadQuotation();
  const extractMutation = useExtractQuotation();

  const [clientError, setClientError] = useState<string | null>(null);
  const [isDragging, setIsDragging] = useState(false);
  const [stagedList, setStagedList] = useState<StoredDocumentRef[]>(() =>
    loadStagedDocuments()
  );
  const [activeExtraction, setActiveExtraction] =
    useState<QuotationExtractionResult | null>(null);
  const [activeValidation, setActiveValidation] =
    useState<QuotationValidationResponse | null>(null);
  const [busyDocId, setBusyDocId] = useState<string | null>(null);

  useEffect(() => {
    let active = true;
    apiClient
      .listQuotationDocuments()
      .then((rows) => {
        if (!active || rows.length === 0) return;
        const mapped: StoredDocumentRef[] = rows.map((r) => ({
          document_id: r.document_id,
          original_filename: r.original_filename,
          file_format: r.file_format,
          status: r.status,
          uploaded_at: r.created_at,
        }));
        setStagedList(mapped);
      })
      .catch(() => {
        // Keep session list if backend list is unavailable
      });
    return () => {
      active = false;
    };
  }, []);

  const handleFile = (file: File | undefined) => {
    setClientError(null);
    if (!file) return;
    const lower = file.name.toLowerCase();
    if (!ALLOWED_EXTENSIONS.some((ext) => lower.endsWith(ext))) {
      setClientError("Unsupported file type. Only .pdf and .xlsx files are allowed.");
      return;
    }
    if (file.size === 0 || file.size > MAX_CLIENT_BYTES) {
      setClientError("File size must be between 1 byte and 10 MB.");
      return;
    }

    uploadMutation.mutate(file, {
      onSuccess: (up) => {
        const ref: StoredDocumentRef = {
          document_id: up.document_id,
          original_filename: file.name,
          file_format: up.file_format,
          status: up.status,
          uploaded_at: new Date().toISOString(),
        };
        upsertStagedDocument(ref);
        setStagedList(loadStagedDocuments());
        setActiveExtraction(null);
        setActiveValidation(null);
      },
    });
  };

  const handleDrop = (e: DragEvent<HTMLDivElement>) => {
    e.preventDefault();
    setIsDragging(false);
    handleFile(e.dataTransfer.files[0]);
  };

  const handleExtract = (doc: StoredDocumentRef) => {
    setClientError(null);
    extractMutation.mutate(doc.document_id, {
      onSuccess: async (extracted) => {
        setActiveExtraction(extracted);
        upsertStagedDocument({ ...doc, status: extracted.status });
        setStagedList(loadStagedDocuments());
        try {
          const val = await apiClient.getQuotationValidation(doc.document_id);
          setActiveValidation(val);
        } catch {
          setActiveValidation(null);
        }
      },
    });
  };

  const handleView = async (doc: StoredDocumentRef) => {
    setClientError(null);
    setBusyDocId(doc.document_id);
    try {
      const extracted = await apiClient.getQuotationDocument(doc.document_id);
      setActiveExtraction(extracted);
      try {
        const val = await apiClient.getQuotationValidation(doc.document_id);
        setActiveValidation(val);
      } catch {
        setActiveValidation(null);
      }
    } catch (err) {
      setClientError(err instanceof Error ? err.message : "Failed to load document details.");
    } finally {
      setBusyDocId(null);
    }
  };

  const handleDownload = async (doc: StoredDocumentRef) => {
    setClientError(null);
    setBusyDocId(doc.document_id);
    try {
      await apiClient.downloadQuotationDocument(doc.document_id, doc.original_filename);
    } catch (err) {
      setClientError(err instanceof Error ? err.message : "Failed to download document.");
    } finally {
      setBusyDocId(null);
    }
  };

  const handleDelete = async (doc: StoredDocumentRef) => {
    if (!window.confirm(`Delete "${doc.original_filename}" permanently from staging storage?`)) {
      return;
    }
    setClientError(null);
    setBusyDocId(doc.document_id);
    try {
      await apiClient.deleteQuotationDocument(doc.document_id);
      setStagedList((prev) => prev.filter((item) => item.document_id !== doc.document_id));
      if (activeExtraction?.document_id === doc.document_id) {
        setActiveExtraction(null);
        setActiveValidation(null);
      }
    } catch (err) {
      setClientError(err instanceof Error ? err.message : "Failed to delete document.");
    } finally {
      setBusyDocId(null);
    }
  };

  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-2xl font-bold tracking-tight text-slate-900">
          Quotation Document Management
        </h1>
        <p className="mt-1 text-sm text-slate-600">
          Upload supplier PDF or Excel (.xlsx) quotations into staging, extract
          structured fields, and review financial validation.
        </p>
      </div>

      <AlertBanner
        variant="info"
        title="Staging Lifecycle Only — Not Auto-Approved"
      >
        Extracted quotations remain in staging (
        <code>uploaded → needs_review / validated / failed</code>) and are never
        inserted into official procurement tables automatically.
      </AlertBanner>

      {/* Drag & Drop Upload Box */}
      <div
        onDragOver={(e) => {
          e.preventDefault();
          setIsDragging(true);
        }}
        onDragLeave={() => setIsDragging(false)}
        onDrop={handleDrop}
        className={`flex flex-col items-center justify-center rounded-xl border-2 border-dashed p-8 text-center transition-colors ${
          isDragging
            ? "border-slate-900 bg-slate-100"
            : "border-slate-300 bg-white"
        }`}
      >
        <FileUp className="h-8 w-8 text-slate-500" />
        <p className="mt-2 text-sm font-medium text-slate-800">
          Drag and drop a quotation (.pdf or .xlsx) here
        </p>
        <p className="mt-1 text-xs text-slate-500">Maximum size: 10 MB</p>
        <label className="mt-4 inline-flex cursor-pointer items-center gap-2 rounded-lg bg-slate-900 px-4 py-2 text-xs font-medium text-white hover:bg-slate-800">
          {uploadMutation.isPending ? (
            <>
              <Loader2 className="h-4 w-4 animate-spin" />
              Uploading...
            </>
          ) : (
            "Select File"
          )}
          <input
            type="file"
            accept=".pdf,.xlsx"
            className="sr-only"
            onChange={(e) => handleFile(e.target.files?.[0])}
          />
        </label>
      </div>

      {(clientError || uploadMutation.isError || extractMutation.isError) && (
        <AlertBanner variant="error" title="Document Processing Error">
          {clientError ||
            uploadMutation.error?.message ||
            extractMutation.error?.message}
        </AlertBanner>
      )}

      {/* Staged Documents List */}
      <section className="rounded-xl border border-slate-200 bg-white p-5 shadow-sm">
        <h2 className="text-sm font-semibold text-slate-900">
          Staged Quotation Documents
        </h2>
        {stagedList.length === 0 ? (
          <p className="mt-2 text-xs text-slate-500">
            No documents uploaded in this session yet.
          </p>
        ) : (
          <div className="mt-3 overflow-x-auto">
            <table className="min-w-full divide-y divide-slate-200 text-xs">
              <thead className="bg-slate-50 text-left text-slate-600">
                <tr>
                  <th className="px-3 py-2 font-semibold">Filename</th>
                  <th className="px-3 py-2 font-semibold">Document ID</th>
                  <th className="px-3 py-2 font-semibold">Format</th>
                  <th className="px-3 py-2 font-semibold">Status</th>
                  <th className="px-3 py-2 font-semibold">Action</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100">
                {stagedList.map((doc) => (
                  <tr key={doc.document_id}>
                    <td className="px-3 py-2 font-medium text-slate-900">
                      {doc.original_filename}
                    </td>
                    <td className="px-3 py-2 font-mono text-slate-600">
                      {doc.document_id}
                    </td>
                    <td className="px-3 py-2 uppercase">{doc.file_format}</td>
                    <td className="px-3 py-2">
                      <DocumentStatusBadge status={doc.status} />
                    </td>
                    <td className="px-3 py-2">
                      <div className="flex flex-wrap items-center gap-1.5">
                        <button
                          type="button"
                          onClick={() => handleExtract(doc)}
                          disabled={extractMutation.isPending || busyDocId === doc.document_id}
                          className="inline-flex items-center gap-1.5 rounded-md border border-slate-300 bg-white px-2.5 py-1 text-xs font-medium text-slate-800 hover:bg-slate-50"
                        >
                          <Sparkles className="h-3.5 w-3.5" />
                          {doc.status === "failed" ? "Retry Extract" : "Extract & Validate"}
                        </button>
                        <button
                          type="button"
                          onClick={() => void handleView(doc)}
                          disabled={busyDocId === doc.document_id}
                          className="inline-flex items-center gap-1 rounded-md border border-slate-200 bg-white px-2 py-1 text-xs font-medium text-slate-700 hover:bg-slate-50"
                          title="View extracted details"
                        >
                          <Eye className="h-3.5 w-3.5" />
                          View
                        </button>
                        <button
                          type="button"
                          onClick={() => void handleDownload(doc)}
                          disabled={busyDocId === doc.document_id}
                          className="inline-flex items-center gap-1 rounded-md border border-slate-200 bg-white px-2 py-1 text-xs font-medium text-slate-700 hover:bg-slate-50"
                          title="Download original file"
                        >
                          <Download className="h-3.5 w-3.5" />
                          Download
                        </button>
                        <button
                          type="button"
                          onClick={() => void handleDelete(doc)}
                          disabled={busyDocId === doc.document_id}
                          className="inline-flex items-center gap-1 rounded-md border border-red-200 bg-white px-2 py-1 text-xs font-medium text-red-700 hover:bg-red-50"
                          title="Delete document"
                        >
                          <Trash2 className="h-3.5 w-3.5" />
                          Delete
                        </button>
                      </div>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </section>

      {/* Extraction & Financial Validation Details */}
      {activeExtraction && (
        <section className="space-y-4 rounded-xl border border-slate-200 bg-white p-5 shadow-sm">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <h2 className="text-sm font-semibold text-slate-900">
              Extracted Quotation Details
            </h2>
            <DocumentStatusBadge status={activeExtraction.status} />
          </div>

          <div className="grid grid-cols-1 gap-4 text-xs md:grid-cols-2">
            <div className="rounded-lg border border-slate-200 bg-slate-50 p-3 space-y-1">
              <p className="font-semibold text-slate-800">Vendor Information</p>
              <p>Name: {activeExtraction.vendor.vendor_name ?? "Missing"}</p>
              <p>Tax ID: {activeExtraction.vendor.synthetic_tax_id ?? "Missing"}</p>
              <p>Email: {activeExtraction.vendor.contact_email ?? "Missing"}</p>
            </div>
            <div className="rounded-lg border border-slate-200 bg-slate-50 p-3 space-y-1">
              <p className="font-semibold text-slate-800">Quotation Header & Totals</p>
              <p>Quote #: {activeExtraction.header.quotation_number ?? "Missing"}</p>
              <p>
                Dates: {activeExtraction.header.quotation_date ?? "Missing"} →{" "}
                {activeExtraction.header.valid_until ?? "Missing"}
              </p>
              <p>
                Grand Total: {activeExtraction.charges.grand_total ?? "Missing"}{" "}
                {activeExtraction.header.currency ?? ""}
              </p>
            </div>
          </div>

          {activeValidation && activeValidation.issues.length > 0 && (
            <div className="space-y-2">
              <p className="text-xs font-semibold text-slate-800">
                Validation Issues ({activeValidation.error_count} errors,{" "}
                {activeValidation.warning_count} warnings)
              </p>
              {activeValidation.issues.map((issue, idx) => (
                <div
                  key={idx}
                  className={`rounded-md border p-2.5 text-xs ${
                    issue.severity === "error"
                      ? "border-red-200 bg-red-50 text-red-900"
                      : "border-amber-200 bg-amber-50 text-amber-900"
                  }`}
                >
                  <strong>[{issue.code}]</strong> {issue.message}
                  {issue.expected_value && (
                    <span className="ml-2">
                      (Expected: {issue.expected_value}, Actual:{" "}
                      {issue.actual_value})
                    </span>
                  )}
                </div>
              ))}
            </div>
          )}

          {activeExtraction.line_items.length > 0 && (
            <div className="overflow-x-auto">
              <table className="min-w-full divide-y divide-slate-200 text-xs">
                <thead className="bg-slate-50 text-left text-slate-600">
                  <tr>
                    <th className="px-3 py-2 font-semibold">#</th>
                    <th className="px-3 py-2 font-semibold">Material</th>
                    <th className="px-3 py-2 font-semibold">Spec</th>
                    <th className="px-3 py-2 font-semibold">Qty</th>
                    <th className="px-3 py-2 font-semibold">Unit Price</th>
                    <th className="px-3 py-2 font-semibold">Line Total</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-100">
                  {activeExtraction.line_items.map((li) => (
                    <tr key={li.line_number}>
                      <td className="px-3 py-2">{li.line_number}</td>
                      <td className="px-3 py-2 font-medium text-slate-900">
                        {li.material_name ?? "Missing"}
                      </td>
                      <td className="px-3 py-2">{li.specification ?? "Missing"}</td>
                      <td className="px-3 py-2 tabular-nums">
                        {li.quantity ?? "—"} {li.unit ?? ""}
                      </td>
                      <td className="px-3 py-2 tabular-nums">
                        {li.unit_price ?? "—"}
                      </td>
                      <td className="px-3 py-2 tabular-nums font-semibold">
                        {li.line_total ?? "—"}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </section>
      )}
    </div>
  );
}
