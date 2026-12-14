import { useMutation, useQuery } from "@tanstack/react-query";
import { apiClient } from "../services/apiClient";
import type { PolicySearchRequest, ProcurementAnalyzeRequest } from "../types/api";

export function useSystemHealth() {
  const dbHealth = useQuery({
    queryKey: ["health", "db"],
    queryFn: apiClient.getHealth,
    retry: false,
  });
  const llmHealth = useQuery({
    queryKey: ["health", "llm"],
    queryFn: apiClient.getLLMHealth,
    retry: false,
  });
  const policyHealth = useQuery({
    queryKey: ["health", "policies"],
    queryFn: apiClient.getPolicyHealth,
    retry: false,
  });
  const dashboardSummary = useQuery({
    queryKey: ["dashboard", "summary"],
    queryFn: apiClient.getDashboardSummary,
    retry: false,
  });
  return { dbHealth, llmHealth, policyHealth, dashboardSummary };
}

export function useAnalyzeProcurement() {
  return useMutation({
    mutationFn: (payload: ProcurementAnalyzeRequest) =>
      apiClient.analyzeProcurement(payload),
  });
}

export function useUploadQuotation() {
  return useMutation({
    mutationFn: (file: File) => apiClient.uploadQuotationDocument(file),
  });
}

export function useExtractQuotation() {
  return useMutation({
    mutationFn: (documentId: string) =>
      apiClient.extractQuotationDocument(documentId),
  });
}

export function useSearchPolicies() {
  return useMutation({
    mutationFn: (payload: PolicySearchRequest) => apiClient.searchPolicies(payload),
  });
}

export function useCompareVendorQuotes() {
  return useMutation({
    mutationFn: ({
      procurementRequestId,
      quotationIds,
    }: {
      procurementRequestId: number;
      quotationIds?: number[];
    }) => apiClient.compareVendorQuotes(procurementRequestId, quotationIds),
  });
}
