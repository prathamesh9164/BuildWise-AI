import type {
  AuthUser,
  CompareVendorQuotesOutput,
  DashboardSummaryResponse,
  HealthResponse,
  LLMHealthResponse,
  LoginRequest,
  PolicyHealthResponse,
  PolicySearchRequest,
  PolicySearchResponse,
  ProcurementAnalyzeRequest,
  ProcurementHistoryItem,
  ProcurementHistoryListResponse,
  ProcurementWorkflowResponse,
  QuotationExtractionResult,
  QuotationUploadResponse,
  QuotationValidationResponse,
  RegisterRequest,
  TokenResponse,
} from "../types/api";

const API_BASE_URL = (
  import.meta.env.VITE_API_BASE_URL || "http://localhost:8000"
).replace(/\/+$/, "");

const DEFAULT_TIMEOUT_MS = 45_000;

let inMemoryAccessToken: string | null = null;
let inMemoryCsrfToken: string | null = null;
let onSessionExpiredCallback: (() => void) | null = null;

export function setAuthTokens(accessToken: string | null, csrfToken: string | null) {
  inMemoryAccessToken = accessToken;
  inMemoryCsrfToken = csrfToken;
}

export function setSessionExpiredHandler(cb: (() => void) | null) {
  onSessionExpiredCallback = cb;
}

export function getCsrfCookie(): string | null {
  if (typeof document === "undefined") return null;
  const match = document.cookie
    .split("; ")
    .find((row) => row.startsWith("buildwise_csrf_token="));
  return match ? decodeURIComponent(match.split("=")[1]) : inMemoryCsrfToken;
}

export class ApiClientError extends Error {
  public readonly status: number;
  public readonly isNetworkError: boolean;

  constructor(message: string, status = 0, isNetworkError = false) {
    super(message);
    this.name = "ApiClientError";
    this.status = status;
    this.isNetworkError = isNetworkError;
  }
}

async function requestJson<T>(
  path: string,
  options: RequestInit = {},
  timeoutMs = DEFAULT_TIMEOUT_MS,
  allowRefresh = true
): Promise<T> {
  const controller = new AbortController();
  const timer = setTimeout(() => controller.abort(), timeoutMs);

  const headers = new Headers(options.headers || {});
  if (inMemoryAccessToken && !headers.has("Authorization")) {
    headers.set("Authorization", `Bearer ${inMemoryAccessToken}`);
  }

  try {
    const response = await fetch(`${API_BASE_URL}${path}`, {
      ...options,
      headers,
      credentials: "include",
      signal: controller.signal,
    });

    if (
      response.status === 401 &&
      allowRefresh &&
      !path.startsWith("/api/v1/auth/login") &&
      !path.startsWith("/api/v1/auth/refresh")
    ) {
      try {
        const refreshed = await apiClient.refreshSession();
        setAuthTokens(refreshed.access_token, refreshed.csrf_token);
        return await requestJson<T>(path, options, timeoutMs, false);
      } catch {
        setAuthTokens(null, null);
        onSessionExpiredCallback?.();
      }
    }

    if (!response.ok) {
      let detail = `Request failed (${response.status})`;
      try {
        const errBody = (await response.json()) as { detail?: string; message?: string };
        if (typeof errBody.detail === "string") {
          detail = errBody.detail;
        } else if (typeof errBody.message === "string") {
          detail = errBody.message;
        }
      } catch {
        // Ignore JSON parse failure
      }
      throw new ApiClientError(detail, response.status, false);
    }

    return (await response.json()) as T;
  } catch (err) {
    if (err instanceof ApiClientError) {
      throw err;
    }
    if (err instanceof DOMException && err.name === "AbortError") {
      throw new ApiClientError(
        "Request timed out. The backend may be busy or unreachable.",
        408,
        true
      );
    }
    throw new ApiClientError(
      "Unable to reach the BuildWise AI backend service. Verify it is running.",
      0,
      true
    );
  } finally {
    clearTimeout(timer);
  }
}

export const apiClient = {
  login: (payload: LoginRequest) =>
    requestJson<TokenResponse>(
      "/api/v1/auth/login",
      {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(payload),
      },
      DEFAULT_TIMEOUT_MS,
      false
    ),

  register: (payload: RegisterRequest) =>
    requestJson<AuthUser>(
      "/api/v1/auth/register",
      {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          email: payload.email,
          full_name: payload.full_name,
          password: payload.password,
        }),
      },
      DEFAULT_TIMEOUT_MS,
      false
    ),

  refreshSession: async () => {
    let csrf = getCsrfCookie() || "";
    if (!csrf) {
      try {
        const csrfResp = await requestJson<{ csrf_token: string }>(
          "/api/v1/auth/csrf",
          { method: "GET" },
          DEFAULT_TIMEOUT_MS,
          false
        );
        csrf = csrfResp.csrf_token || "";
        if (csrf) {
          inMemoryCsrfToken = csrf;
        }
      } catch {
        // Proceed; /refresh will fail closed if CSRF validation fails
      }
    }
    return requestJson<TokenResponse>(
      "/api/v1/auth/refresh",
      {
        method: "POST",
        headers: csrf ? { "X-CSRF-Token": csrf } : {},
      },
      DEFAULT_TIMEOUT_MS,
      false
    );
  },

  logout: () => {
    const csrf = getCsrfCookie() || "";
    return requestJson<{ message: string }>(
      "/api/v1/auth/logout",
      {
        method: "POST",
        headers: csrf ? { "X-CSRF-Token": csrf } : {},
      },
      DEFAULT_TIMEOUT_MS,
      false
    );
  },

  getMe: () => requestJson<AuthUser>("/api/v1/auth/me"),

  getHealth: () => requestJson<HealthResponse>("/health"),

  getLLMHealth: () =>
    requestJson<LLMHealthResponse>("/api/v1/procurement/llm-health"),

  getPolicyHealth: () =>
    requestJson<PolicyHealthResponse>("/api/v1/policies/health"),

  getDashboardSummary: () =>
    requestJson<DashboardSummaryResponse>("/api/v1/dashboard/summary"),

  analyzeProcurement: (payload: ProcurementAnalyzeRequest) =>
    requestJson<ProcurementWorkflowResponse>("/api/v1/procurement/analyze", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    }),

  getProcurementHistory: (limit = 20, offset = 0, sort: "asc" | "desc" = "desc") =>
    requestJson<ProcurementHistoryListResponse>(
      `/api/v1/procurement/history?limit=${limit}&offset=${offset}&sort=${sort}`
    ),

  getProcurementHistoryDetail: (decisionId: number) =>
    requestJson<ProcurementHistoryItem>(
      `/api/v1/procurement/history/${decisionId}`
    ),

  reviewProcurementDecision: (
    decisionId: number,
    decisionStatus: "approved" | "rejected",
    reviewNotes: string
  ) =>
    requestJson<ProcurementHistoryItem>(
      `/api/v1/procurement/decisions/${decisionId}/review`,
      {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          decision_status: decisionStatus,
          review_notes: reviewNotes,
        }),
      }
    ),

  uploadQuotationDocument: (file: File) => {
    const formData = new FormData();
    formData.append("file", file);
    return requestJson<QuotationUploadResponse>(
      "/api/v1/quotation-documents/upload",
      {
        method: "POST",
        body: formData,
      }
    );
  },

  extractQuotationDocument: (documentId: string) =>
    requestJson<QuotationExtractionResult>(
      `/api/v1/quotation-documents/${encodeURIComponent(documentId)}/extract`,
      { method: "POST" }
    ),

  getQuotationDocument: (documentId: string) =>
    requestJson<QuotationExtractionResult>(
      `/api/v1/quotation-documents/${encodeURIComponent(documentId)}`
    ),

  getQuotationValidation: (documentId: string) =>
    requestJson<QuotationValidationResponse>(
      `/api/v1/quotation-documents/${encodeURIComponent(documentId)}/validation`
    ),

  listQuotationDocuments: () =>
    requestJson<
      Array<{
        document_id: string;
        original_filename: string;
        file_format: "pdf" | "xlsx";
        status: "uploaded" | "draft" | "needs_review" | "validated" | "failed";
        created_at: string;
      }>
    >("/api/v1/quotation-documents"),

  downloadQuotationDocument: async (documentId: string, filename: string) => {
    const headers = new Headers();
    if (inMemoryAccessToken) {
      headers.set("Authorization", `Bearer ${inMemoryAccessToken}`);
    }
    const resp = await fetch(
      `${API_BASE_URL}/api/v1/quotation-documents/${encodeURIComponent(documentId)}/download`,
      { method: "GET", headers, credentials: "include" }
    );
    if (!resp.ok) {
      throw new ApiClientError(`Download failed (${resp.status})`, resp.status, false);
    }
    const blob = await resp.blob();
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = filename;
    document.body.appendChild(a);
    a.click();
    a.remove();
    URL.revokeObjectURL(url);
  },

  deleteQuotationDocument: (documentId: string) =>
    requestJson<{ document_id: string; deleted: boolean; message: string }>(
      `/api/v1/quotation-documents/${encodeURIComponent(documentId)}`,
      { method: "DELETE" }
    ),

  searchPolicies: (payload: PolicySearchRequest) =>
    requestJson<PolicySearchResponse>("/api/v1/policies/search", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    }),

  compareVendorQuotes: (procurementRequestId: number, quotationIds?: number[]) =>
    requestJson<CompareVendorQuotesOutput>("/api/v1/tools/compare-quotes", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        procurement_request_id: procurementRequestId,
        quotation_ids: quotationIds ?? null,
        enforce_budget: true,
      }),
    }),
};
