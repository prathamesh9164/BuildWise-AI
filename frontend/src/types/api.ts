export type WorkflowStatus =
  | "COMPLETED"
  | "NEEDS_CLARIFICATION"
  | "NEEDS_MANUAL_REVIEW"
  | "NO_SUITABLE_VENDOR"
  | "FAILED";

export type DocumentStagingStatus =
  | "uploaded"
  | "draft"
  | "needs_review"
  | "validated"
  | "failed";

export interface HealthResponse {
  status: "ok" | "degraded";
  database: "connected" | "unreachable";
}

export interface LLMHealthResponse {
  status: "ok" | "misconfigured";
  provider: string;
  model: string;
  model_supported: boolean;
  api_key_configured: boolean;
  detail?: string | null;
}

export interface PolicyHealthResponse {
  status: "ok" | "degraded";
  qdrant_connected: boolean;
  collection_exists: boolean;
  collection_name: string;
  points_count: number | null;
}

export interface DashboardSummaryResponse {
  total_procurement_requests: number;
  total_quotations: number;
  total_vendors: number;
  vendor_evaluations_count: number;
  pending_manual_reviews: number;
  total_procurement_decisions: number;
  active_policies: number;
}

export interface RequestedMaterialItem {
  material_name: string;
  quantity: string | number | null;
  unit: string | null;
  specifications: Record<string, unknown>;
}

export interface ProcurementRequirement {
  mode: "existing_pr" | "exploratory_nl";
  procurement_request_id: number | null;
  project_context: string | null;
  items: RequestedMaterialItem[];
  budget_amount: string | number | null;
  currency: string;
  delivery_deadline: string | null;
  missing_or_ambiguous_fields: string[];
  is_sufficient_to_proceed: boolean;
}

export interface CostLineItemBreakdown {
  line_number: number;
  material_name: string | null;
  quantity: string;
  unit_price: string;
  gross_amount: string;
  discount_amount: string;
  taxable_amount: string;
  gst_rate: string;
  gst_amount: string;
  line_total: string;
}

export interface CostCalculationOutput {
  currency: string;
  tax_mode: "exclusive" | "inclusive";
  line_items: CostLineItemBreakdown[];
  subtotal_pretax: string;
  total_discount: string;
  total_gst: string;
  freight: string;
  packaging: string;
  additional_charges: string;
  grand_total: string;
}

export interface QuotationComparisonEntry {
  quotation_id: number;
  quotation_number: string;
  vendor_id: number;
  vendor_name: string;
  eligibility_status: "eligible" | "ineligible" | "requires_manual_review";
  reasons: string[];
  total_landed_cost: string;
  currency: string;
  requested_items_count: number;
  quoted_items_count: number;
  quantity_shortfall_items: string[];
  specification_status: "MATCH" | "MISMATCH" | "PARTIAL_MATCH" | "UNKNOWN";
  delivery_lead_days: number | null;
  quotation_date: string;
  valid_until: string;
  is_expired: boolean;
  within_budget: boolean | null;
  payment_terms: string | null;
  missing_information: string[];
}

export interface CompareVendorQuotesOutput {
  procurement_request_id: number;
  request_number: string;
  estimated_budget: string | null;
  currency: string;
  total_quotations_compared: number;
  eligible_count: number;
  ineligible_count: number;
  manual_review_count: number;
  no_suitable_vendor: boolean;
  quotations: QuotationComparisonEntry[];
}

export interface VendorComparison {
  comparison: CompareVendorQuotesOutput | null;
  eligible_vendor_ids: number[];
  disqualified_vendor_ids: number[];
  manual_review_vendor_ids: number[];
}

export interface ScoreComponent {
  criterion: string;
  weight: string;
  raw_score: string;
  weighted_contribution: string;
  data_used: string;
  is_missing_data: boolean;
}

export interface EvaluateVendorOutput {
  vendor_id: number;
  vendor_code: string;
  vendor_name: string;
  is_eligible: boolean;
  disqualification_reasons: string[];
  final_weighted_score: string;
  components: ScoreComponent[];
  missing_historical_data: string[];
}

export interface VendorEvaluation {
  evaluation: EvaluateVendorOutput;
}

export interface PolicyRuleEvaluation {
  policy_reference: string;
  policy_title: string;
  applicable_rule: string;
  result: "PASS" | "FAIL" | "REVIEW_REQUIRED";
  evidence: string;
  requires_approval_or_review: string | null;
}

export interface CheckProcurementPolicyOutput {
  procurement_request_id: number;
  quotation_id: number | null;
  overall_result: "PASS" | "FAIL" | "REVIEW_REQUIRED";
  evaluation_mode: string;
  evaluations: PolicyRuleEvaluation[];
}

export interface RetrievedPolicyChunk {
  policy_code: string;
  policy_title: string;
  version: number;
  section_heading: string | null;
  chunk_index: number;
  chunk_text: string;
  relevance_score: number;
  effective_from: string;
  effective_to: string | null;
  is_active: boolean;
  source_reference: string;
  qdrant_point_id: string;
}

export interface PolicySearchRequest {
  query: string;
  procurement_context?: string | null;
  top_k?: number;
  mode?: "current" | "historical";
  min_score?: number | null;
}

export interface PolicySearchResponse {
  query: string;
  mode: "current" | "historical";
  has_relevant_evidence: boolean;
  results: RetrievedPolicyChunk[];
  assembled_context: string;
  message: string;
}

export interface PolicyEvidence {
  deterministic_checks: CheckProcurementPolicyOutput | null;
  rag_evidence: PolicySearchResponse | null;
  has_sufficient_policy_evidence: boolean;
  requires_human_review: boolean;
  warnings: string[];
}

export interface RankedVendorEntry {
  vendor_id: number;
  vendor_name: string;
  quotation_id: number;
  quotation_number: string;
  total_landed_cost: string;
  weighted_score: string;
  eligibility_status: string;
  reasons: string[];
}

export interface ProcurementDecision {
  outcome: WorkflowStatus;
  recommended_vendor_id: number | null;
  recommended_vendor_name: string | null;
  recommended_quotation_id: number | null;
  recommended_total_cost: string | null;
  currency: string;
  ranked_eligible_vendors: RankedVendorEntry[];
  disqualified_vendors: RankedVendorEntry[];
  rationale: string;
  requires_human_approval: boolean;
  auto_po_created: boolean;
}

export interface AgentExecutionStatus {
  agent_name: string;
  status: "completed" | "skipped" | "failed" | "retried";
  duration_ms: number;
  tool_calls: string[];
  summary: string;
  error: string | null;
}

export interface ProcurementAnalyzeRequest {
  natural_language_request: string;
  procurement_request_id?: number | null;
  quotation_document_ids?: string[];
  project_context?: string | null;
  thread_id?: string | null;
  as_of_date?: string | null;
}

export interface ProcurementWorkflowResponse {
  thread_id: string;
  workflow_status: WorkflowStatus;
  parsed_requirements: ProcurementRequirement | null;
  vendor_comparison: VendorComparison | null;
  cost_breakdown: CostCalculationOutput[];
  policy_evidence: PolicyEvidence | null;
  vendor_scores: VendorEvaluation[];
  eligibility_results: {
    eligible_vendor_ids?: number[];
    disqualified_vendor_ids?: number[];
    manual_review_vendor_ids?: number[];
  };
  recommendation: ProcurementDecision | null;
  explanation: string;
  warnings: string[];
  agent_execution_summary: AgentExecutionStatus[];
}

export interface QuotationUploadResponse {
  document_id: string;
  status: DocumentStagingStatus;
  stored_filename: string;
  file_format: "pdf" | "xlsx";
  file_size_bytes: number;
  message: string;
}

export interface ExtractedVendorInfo {
  vendor_name: string | null;
  address: string | null;
  contact_name: string | null;
  contact_email: string | null;
  contact_phone: string | null;
  synthetic_tax_id: string | null;
}

export interface ExtractedQuotationHeader {
  quotation_number: string | null;
  quotation_date: string | null;
  valid_until: string | null;
  currency: string | null;
  payment_terms: string | null;
  delivery_terms: string | null;
  tax_mode: "exclusive" | "inclusive" | "unknown";
  raw_quotation_date: string | null;
  raw_valid_until: string | null;
}

export interface ExtractedQuotationLineItem {
  line_number: number;
  material_name: string | null;
  brand: string | null;
  description: string | null;
  specification: string | null;
  quantity: string | null;
  unit: string | null;
  unit_price: string | null;
  discount_pct: string | null;
  discount_amount: string | null;
  gst_rate: string | null;
  line_total: string | null;
}

export interface ExtractedAdditionalCharges {
  freight: string | null;
  packaging: string | null;
  other_charges: string | null;
  tax_summary: string | null;
  subtotal: string | null;
  grand_total: string | null;
}

export interface ValidationIssue {
  severity: "error" | "warning";
  code: string;
  field: string;
  message: string;
  expected_value: string | null;
  actual_value: string | null;
}

export interface ExtractionEvidence {
  field: string;
  source_location: string;
  raw_value: string;
  confidence: number;
}

export interface QuotationExtractionResult {
  document_id: string;
  stored_filename: string;
  file_format: "pdf" | "xlsx";
  status: DocumentStagingStatus;
  is_scanned_pdf: boolean;
  ocr_used: boolean;
  vendor: ExtractedVendorInfo;
  header: ExtractedQuotationHeader;
  line_items: ExtractedQuotationLineItem[];
  charges: ExtractedAdditionalCharges;
  missing_fields: string[];
  ambiguous_fields: string[];
  validation_issues: ValidationIssue[];
  evidence: ExtractionEvidence[];
  created_at: string;
}

export interface QuotationValidationResponse {
  document_id: string;
  status: DocumentStagingStatus;
  is_valid: boolean;
  error_count: number;
  warning_count: number;
  issues: ValidationIssue[];
  missing_fields: string[];
  ambiguous_fields: string[];
}

export interface StoredAnalysisRecord {
  id: string;
  createdAt: string;
  request: ProcurementAnalyzeRequest;
  response: ProcurementWorkflowResponse;
}

export interface StoredDocumentRef {
  document_id: string;
  original_filename: string;
  file_format: "pdf" | "xlsx";
  status: DocumentStagingStatus;
  uploaded_at: string;
}

export interface AuthUser {
  id: number;
  email: string;
  full_name: string;
  role: string;
  department: string | null;
  is_active: boolean;
  last_login_at: string | null;
  permissions: string[];
}

export interface LoginRequest {
  email: string;
  password: string;
}

export interface RegisterRequest {
  email: string;
  full_name: string;
  password: string;
}

export interface TokenResponse {
  access_token: string;
  token_type: string;
  expires_in: number;
  csrf_token: string;
  user: AuthUser;
}

export interface ProcurementHistoryItem {
  id: number;
  procurement_request_id: number;
  thread_id: string | null;
  created_by_id: number;
  approved_by_id: number | null;
  decision_status: string;
  workflow_status: string | null;
  recommended_vendor_id: number | null;
  recommended_quotation_id: number | null;
  recommended_total_amount: string | null;
  currency: string;
  rationale: string | null;
  decided_at: string | null;
  created_at: string;
  workflow_payload: ProcurementWorkflowResponse | null;
}

export interface ProcurementHistoryListResponse {
  total: number;
  limit: number;
  offset: number;
  items: ProcurementHistoryItem[];
}
