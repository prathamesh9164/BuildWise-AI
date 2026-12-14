import { Activity, Database, FileSpreadsheet, SearchCheck, Server } from "lucide-react";
import { Link } from "react-router-dom";
import { AlertBanner } from "../components/shared/AlertBanner";
import { useSystemHealth } from "../hooks/useProcurement";
import { loadAnalysisHistory, loadStagedDocuments } from "../services/sessionStorage";

export function DashboardPage() {
  const { dbHealth, llmHealth, policyHealth, dashboardSummary } = useSystemHealth();
  const analyses = loadAnalysisHistory();
  const stagedDocs = loadStagedDocuments();
  const summary = dashboardSummary.data;

  const backendUnavailable =
    dbHealth.isError && llmHealth.isError && policyHealth.isError;

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-4">
        <div>
          <h1 className="text-2xl font-bold tracking-tight text-slate-900">
            Procurement Intelligence Dashboard
          </h1>
          <p className="mt-1 text-sm text-slate-600">
            Live infrastructure status and session activity for BuildWise AI
          </p>
        </div>
        <Link
          to="/analyze"
          className="inline-flex items-center gap-2 rounded-lg bg-slate-900 px-4 py-2.5 text-sm font-medium text-white hover:bg-slate-800"
        >
          <SearchCheck className="h-4 w-4" />
          New Procurement Analysis
        </Link>
      </div>

      {backendUnavailable && (
        <AlertBanner variant="error" title="Backend Service Unreachable">
          Unable to connect to the FastAPI backend. Ensure PostgreSQL, Qdrant, and
          Uvicorn are running.
        </AlertBanner>
      )}

      {/* Live Infrastructure Cards */}
      <section className="grid grid-cols-1 gap-4 md:grid-cols-3">
        <div className="rounded-xl border border-slate-200 bg-white p-5 shadow-sm">
          <div className="flex items-center justify-between">
            <span className="text-xs font-semibold uppercase tracking-wider text-slate-500">
              PostgreSQL Database
            </span>
            <Database className="h-4 w-4 text-slate-400" />
          </div>
          <p className="mt-2 text-lg font-bold text-slate-900">
            {dbHealth.isLoading
              ? "Checking..."
              : dbHealth.data?.database === "connected"
                ? "Connected"
                : "Unavailable"}
          </p>
          <p className="mt-1 text-xs text-slate-500">
            Authoritative 22-table procurement store
          </p>
        </div>

        <div className="rounded-xl border border-slate-200 bg-white p-5 shadow-sm">
          <div className="flex items-center justify-between">
            <span className="text-xs font-semibold uppercase tracking-wider text-slate-500">
              Qdrant Policy Vector Store
            </span>
            <Server className="h-4 w-4 text-slate-400" />
          </div>
          <p className="mt-2 text-lg font-bold text-slate-900">
            {policyHealth.isLoading
              ? "Checking..."
              : policyHealth.data?.qdrant_connected
                ? `Connected (${policyHealth.data.points_count ?? 0} chunks)`
                : "Unavailable"}
          </p>
          <p className="mt-1 text-xs text-slate-500">
            Collection: {policyHealth.data?.collection_name ?? "procurement_policies"}
          </p>
        </div>

        <div className="rounded-xl border border-slate-200 bg-white p-5 shadow-sm">
          <div className="flex items-center justify-between">
            <span className="text-xs font-semibold uppercase tracking-wider text-slate-500">
              LLM Provider
            </span>
            <Activity className="h-4 w-4 text-slate-400" />
          </div>
          <p className="mt-2 text-lg font-bold text-slate-900">
            {llmHealth.isLoading
              ? "Checking..."
              : llmHealth.data
                ? `${llmHealth.data.provider.toUpperCase()} (${llmHealth.data.model})`
                : "Unavailable"}
          </p>
          <p className="mt-1 text-xs text-slate-500">
            {llmHealth.data?.api_key_configured
              ? "API key configured"
              : "Deterministic fallback mode (no API key set)"}
          </p>
        </div>
      </section>

      {/* Session & Backend Metrics */}
      <section className="rounded-xl border border-slate-200 bg-white p-5 shadow-sm">
        <h2 className="text-sm font-semibold text-slate-900">
          Procurement Metrics Overview
        </h2>
        <p className="mt-1 text-xs text-slate-500">
          Metrics without a dedicated backend aggregate endpoint are marked as
          unavailable rather than fabricated.
        </p>

        <div className="mt-4 grid grid-cols-1 gap-4 sm:grid-cols-2 lg:grid-cols-3">
          <div className="rounded-lg border border-slate-200 bg-slate-50 p-4">
            <p className="text-xs text-slate-500">Total Procurement Requests</p>
            <p className="mt-1 text-2xl font-bold text-slate-900">
              {dashboardSummary.isLoading
                ? "..."
                : summary?.total_procurement_requests ?? "Unavailable"}
            </p>
          </div>
          <div className="rounded-lg border border-slate-200 bg-slate-50 p-4">
            <p className="text-xs text-slate-500">Total Quotations</p>
            <p className="mt-1 text-2xl font-bold text-slate-900">
              {dashboardSummary.isLoading
                ? "..."
                : summary?.total_quotations ?? "Unavailable"}
            </p>
          </div>
          <div className="rounded-lg border border-slate-200 bg-slate-50 p-4">
            <p className="text-xs text-slate-500">Vendors Evaluated (Snapshots)</p>
            <p className="mt-1 text-2xl font-bold text-slate-900">
              {dashboardSummary.isLoading
                ? "..."
                : summary?.vendor_evaluations_count ?? "Unavailable"}
            </p>
          </div>
          <div className="rounded-lg border border-slate-200 bg-slate-50 p-4">
            <p className="text-xs text-slate-500">Pending Manual Reviews</p>
            <p className="mt-1 text-2xl font-bold text-slate-900">
              {dashboardSummary.isLoading
                ? "..."
                : summary?.pending_manual_reviews ?? "Unavailable"}
            </p>
          </div>
          <div className="rounded-lg border border-slate-200 bg-slate-50 p-4">
            <p className="text-xs text-slate-500">Session Analyses / Staged Docs</p>
            <p className="mt-1 text-2xl font-bold text-slate-900">
              {analyses.length} / {stagedDocs.length}
            </p>
          </div>
          <div className="rounded-lg border border-slate-200 bg-slate-50 p-4">
            <p className="text-xs text-slate-500">Indexed Policy Chunks (Qdrant)</p>
            <p className="mt-1 text-2xl font-bold text-slate-900">
              {policyHealth.data?.points_count ?? "Unavailable"}
            </p>
          </div>
        </div>
      </section>

      {/* Quick Actions */}
      <section className="grid grid-cols-1 gap-4 md:grid-cols-2">
        <Link
          to="/quotations"
          className="flex items-center gap-4 rounded-xl border border-slate-200 bg-white p-5 shadow-sm hover:border-slate-300"
        >
          <FileSpreadsheet className="h-8 w-8 text-slate-700" />
          <div>
            <p className="text-sm font-semibold text-slate-900">
              Upload & Extract Quotation Documents
            </p>
            <p className="text-xs text-slate-500">
              Stage PDF or Excel (.xlsx) supplier quotes for financial validation
            </p>
          </div>
        </Link>
        <Link
          to="/policies"
          className="flex items-center gap-4 rounded-xl border border-slate-200 bg-white p-5 shadow-sm hover:border-slate-300"
        >
          <SearchCheck className="h-8 w-8 text-slate-700" />
          <div>
            <p className="text-sm font-semibold text-slate-900">
              Search Procurement Policies
            </p>
            <p className="text-xs text-slate-500">
              Query current or historical company policies via Qdrant RAG
            </p>
          </div>
        </Link>
      </section>
    </div>
  );
}
