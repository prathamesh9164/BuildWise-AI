import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router-dom";
import { describe, expect, it, vi } from "vitest";
import { AuthProvider } from "../context/AuthContext";
import { AppRoutes } from "../routes/AppRoutes";
import { apiClient, ApiClientError } from "../services/apiClient";
import type { AuthUser, ProcurementWorkflowResponse } from "../types/api";

const TEST_USER: AuthUser = {
  id: 1,
  email: "manager@buildwise-synthetic.local",
  full_name: "Test Manager",
  role: "procurement_manager",
  department: "Procurement",
  is_active: true,
  last_login_at: null,
  permissions: [
    "policies:read",
    "procurement:analyze",
    "procurement:read_all",
    "procurement:read_own",
    "procurement:create_request",
    "quotations:upload_own",
    "quotations:read_all",
    "quotations:read_own",
    "dashboard:read",
    "tools:read",
  ],
};

function renderApp(initialRoute = "/", user: AuthUser | null = TEST_USER) {
  const queryClient = new QueryClient({
    defaultOptions: {
      queries: { retry: false },
      mutations: { retry: false },
    },
  });
  return render(
    <QueryClientProvider client={queryClient}>
      <AuthProvider initialUser={user} skipInitialRefresh>
        <MemoryRouter initialEntries={[initialRoute]}>
          <AppRoutes />
        </MemoryRouter>
      </AuthProvider>
    </QueryClientProvider>
  );
}

function makeWorkflowResponse(
  status: ProcurementWorkflowResponse["workflow_status"],
  overrides: Partial<ProcurementWorkflowResponse> = {}
): ProcurementWorkflowResponse {
  return {
    thread_id: "thread-test-123",
    workflow_status: status,
    parsed_requirements: {
      mode: "existing_pr",
      procurement_request_id: 1,
      project_context: "PRJ-001 - Pune Metro",
      items: [
        {
          material_name: "OPC 53 Grade Cement",
          quantity: 500,
          unit: "bag",
          specifications: { grade: "OPC-53", weight_kg: 50 },
        },
      ],
      budget_amount: "300000.00",
      currency: "INR",
      delivery_deadline: "2026-06-25",
      missing_or_ambiguous_fields: [],
      is_sufficient_to_proceed: true,
    },
    vendor_comparison: {
      comparison: {
        procurement_request_id: 1,
        request_number: "PR-2026-00001",
        estimated_budget: "300000.00",
        currency: "INR",
        total_quotations_compared: 2,
        eligible_count: status === "NO_SUITABLE_VENDOR" ? 0 : 1,
        ineligible_count: 1,
        manual_review_count: 0,
        no_suitable_vendor: status === "NO_SUITABLE_VENDOR",
        quotations: [
          {
            quotation_id: 10,
            quotation_number: "QT-010",
            vendor_id: 1,
            vendor_name: "Sahyadri Supplies",
            eligibility_status: status === "NO_SUITABLE_VENDOR" ? "ineligible" : "eligible",
            reasons: status === "NO_SUITABLE_VENDOR" ? ["Spec mismatch"] : [],
            total_landed_cost: "246900.00",
            currency: "INR",
            requested_items_count: 1,
            quoted_items_count: 1,
            quantity_shortfall_items: [],
            specification_status: status === "NO_SUITABLE_VENDOR" ? "MISMATCH" : "MATCH",
            delivery_lead_days: 5,
            quotation_date: "2026-06-01",
            valid_until: "2026-06-30",
            is_expired: false,
            within_budget: true,
            payment_terms: "Net 30",
            missing_information: [],
          },
        ],
      },
      eligible_vendor_ids: status === "NO_SUITABLE_VENDOR" ? [] : [1],
      disqualified_vendor_ids: [2],
      manual_review_vendor_ids: [],
    },
    cost_breakdown: [],
    policy_evidence: {
      deterministic_checks: {
        procurement_request_id: 1,
        quotation_id: 10,
        overall_result: "PASS",
        evaluation_mode: "deterministic_rule_check",
        evaluations: [
          {
            policy_reference: "POL-001 v2",
            policy_title: "Vendor Selection",
            applicable_rule: "3 quotes required",
            result: "PASS",
            evidence: "Found 3 quotations",
            requires_approval_or_review: null,
          },
        ],
      },
      rag_evidence: {
        query: "cement procurement",
        mode: "current",
        has_relevant_evidence: true,
        results: [
          {
            policy_code: "POL-001",
            policy_title: "Vendor Selection and Competitive Bidding Policy",
            version: 2,
            section_heading: "2. Competitive Quotation Rule",
            chunk_index: 1,
            chunk_text: "At least three independent quotations required.",
            relevance_score: 0.812,
            effective_from: "2026-01-01",
            effective_to: null,
            is_active: true,
            source_reference: "POL-001_vendor_selection.md",
            qdrant_point_id: "pt-1",
          },
        ],
        assembled_context: "",
        message: "Retrieved 1 verified policy chunk.",
      },
      has_sufficient_policy_evidence: true,
      requires_human_review: false,
      warnings: [],
    },
    vendor_scores: [
      {
        evaluation: {
          vendor_id: 1,
          vendor_code: "VND-0001",
          vendor_name: "Sahyadri Supplies",
          is_eligible: status !== "NO_SUITABLE_VENDOR",
          disqualification_reasons: [],
          final_weighted_score: "91.50",
          components: [],
          missing_historical_data: [],
        },
      },
    ],
    eligibility_results: {},
    recommendation: {
      outcome: status,
      recommended_vendor_id: status === "NO_SUITABLE_VENDOR" ? null : 1,
      recommended_vendor_name: status === "NO_SUITABLE_VENDOR" ? null : "Sahyadri Supplies",
      recommended_quotation_id: status === "NO_SUITABLE_VENDOR" ? null : 10,
      recommended_total_cost: status === "NO_SUITABLE_VENDOR" ? null : "246900.00",
      currency: "INR",
      ranked_eligible_vendors: [],
      disqualified_vendors: [],
      rationale: "Decision rationale text.",
      requires_human_approval: true,
      auto_po_created: false,
    },
    explanation: "Workflow explanation summary.",
    warnings: [],
    agent_execution_summary: [
      {
        agent_name: "supervisor",
        status: "completed",
        duration_ms: 1.2,
        tool_calls: [],
        summary: "Routed workflow.",
        error: null,
      },
      {
        agent_name: "decision_agent",
        status: "completed",
        duration_ms: 2.5,
        tool_calls: [],
        summary: "Produced decision.",
        error: null,
      },
    ],
    ...overrides,
  };
}

describe("BuildWise AI Frontend", () => {
  it("renders dashboard and navigates across sidebar routes", async () => {
    vi.spyOn(apiClient, "getHealth").mockResolvedValue({
      status: "ok",
      database: "connected",
    });
    vi.spyOn(apiClient, "getLLMHealth").mockResolvedValue({
      status: "ok",
      provider: "groq",
      model: "llama-3.3-70b-versatile",
      model_supported: true,
      api_key_configured: false,
    });
    vi.spyOn(apiClient, "getPolicyHealth").mockResolvedValue({
      status: "ok",
      qdrant_connected: true,
      collection_exists: true,
      collection_name: "procurement_policies",
      points_count: 21,
    });
    vi.spyOn(apiClient, "getDashboardSummary").mockResolvedValue({
      total_procurement_requests: 100,
      total_quotations: 300,
      total_vendors: 30,
      vendor_evaluations_count: 30,
      pending_manual_reviews: 0,
      total_procurement_decisions: 0,
      active_policies: 10,
    });

    const user = userEvent.setup();
    renderApp("/");

    expect(
      await screen.findByText("Procurement Intelligence Dashboard")
    ).toBeInTheDocument();
    expect(await screen.findByText("Connected (21 chunks)")).toBeInTheDocument();

    await user.click(screen.getByRole("link", { name: /Policy Search/i }));
    expect(
      await screen.findByText("Procurement Policy Search")
    ).toBeInTheDocument();
  });

  it("validates procurement form and displays COMPLETED, approval-pending, and policy evidence", async () => {
    const spy = vi
      .spyOn(apiClient, "analyzeProcurement")
      .mockResolvedValue(makeWorkflowResponse("COMPLETED"));

    const user = userEvent.setup();
    renderApp("/analyze");

    // Empty submit triggers validation error
    await user.click(screen.getByRole("button", { name: /Submit & Analyze/i }));
    expect(
      await screen.findByText(/at least 5 characters/i)
    ).toBeInTheDocument();

    await user.type(
      screen.getByLabelText(/Procurement Requirement/i),
      "Procure 500 bags of OPC 53 cement"
    );
    await user.click(screen.getByRole("button", { name: /Submit & Analyze/i }));

    await waitFor(() => expect(spy).toHaveBeenCalledTimes(1));
    expect(await screen.findByText("COMPLETED")).toBeInTheDocument();
    expect(
      screen.getByText(/Human Approval Pending/i)
    ).toBeInTheDocument();
    expect(screen.getAllByText(/POL-001 v2/i).length).toBeGreaterThanOrEqual(2);
    expect(screen.getByText(/Agent Execution Workflow/i)).toBeInTheDocument();
  });

  it.each([
    ["NEEDS_CLARIFICATION", "Missing material quantities"],
    ["NEEDS_MANUAL_REVIEW", "Incomplete quotation requires review"],
    ["NO_SUITABLE_VENDOR", "All vendors disqualified"],
    ["FAILED", "Workflow hit max iterations"],
  ] as const)(
    "renders %s workflow status distinctly",
    async (status, explanation) => {
      vi.spyOn(apiClient, "analyzeProcurement").mockResolvedValue(
        makeWorkflowResponse(status, { explanation })
      );

      const user = userEvent.setup();
      renderApp("/analyze");

      await user.type(
        screen.getByLabelText(/Procurement Requirement/i),
        "Analyze procurement request"
      );
      await user.click(screen.getByRole("button", { name: /Submit & Analyze/i }));

      expect(await screen.findByText(status)).toBeInTheDocument();
      expect(screen.getByText(explanation)).toBeInTheDocument();
    }
  );

  it("displays API error when procurement analysis fails", async () => {
    vi.spyOn(apiClient, "analyzeProcurement").mockRejectedValue(
      new ApiClientError("Backend unavailable", 503, true)
    );

    const user = userEvent.setup();
    renderApp("/analyze");

    await user.type(
      screen.getByLabelText(/Procurement Requirement/i),
      "Analyze procurement request"
    );
    await user.click(screen.getByRole("button", { name: /Submit & Analyze/i }));

    expect(await screen.findByText("Backend unavailable")).toBeInTheDocument();
  });

  it("handles quotation document upload, extraction, and validation", async () => {
    vi.spyOn(apiClient, "uploadQuotationDocument").mockResolvedValue({
      document_id: "doc-uuid-1",
      status: "uploaded",
      stored_filename: "doc-uuid-1.pdf",
      file_format: "pdf",
      file_size_bytes: 1024,
      message: "Uploaded",
    });
    vi.spyOn(apiClient, "extractQuotationDocument").mockResolvedValue({
      document_id: "doc-uuid-1",
      stored_filename: "doc-uuid-1.pdf",
      file_format: "pdf",
      status: "needs_review",
      is_scanned_pdf: false,
      ocr_used: false,
      vendor: {
        vendor_name: "Apex Synthetic Ltd",
        address: "Pune",
        contact_name: null,
        contact_email: null,
        contact_phone: null,
        synthetic_tax_id: "27SYNTH00001Z1",
      },
      header: {
        quotation_number: "QT-101",
        quotation_date: "2026-06-01",
        valid_until: "2026-06-30",
        currency: "INR",
        payment_terms: "Net 30",
        delivery_terms: null,
        tax_mode: "exclusive",
        raw_quotation_date: "2026-06-01",
        raw_valid_until: "2026-06-30",
      },
      line_items: [
        {
          line_number: 1,
          material_name: "OPC 53 Cement",
          brand: "SahyadriCem",
          description: "50kg bag",
          specification: "OPC-53",
          quantity: "100",
          unit: "bag",
          unit_price: "410.00",
          discount_pct: "0",
          discount_amount: null,
          gst_rate: "18",
          line_total: "41000.00",
        },
      ],
      charges: {
        freight: "1000.00",
        packaging: null,
        other_charges: null,
        tax_summary: "7380.00",
        subtotal: "41000.00",
        grand_total: "49380.00",
      },
      missing_fields: [],
      ambiguous_fields: [],
      validation_issues: [],
      evidence: [],
      created_at: "2026-06-15T10:00:00Z",
    });
    vi.spyOn(apiClient, "getQuotationValidation").mockResolvedValue({
      document_id: "doc-uuid-1",
      status: "needs_review",
      is_valid: false,
      error_count: 1,
      warning_count: 0,
      issues: [
        {
          severity: "error",
          code: "GRAND_TOTAL_MISMATCH",
          field: "charges.grand_total",
          message: "Grand total mismatch",
          expected_value: "49380.00",
          actual_value: "50000.00",
        },
      ],
      missing_fields: [],
      ambiguous_fields: [],
    });

    const user = userEvent.setup();
    renderApp("/quotations");

    const file = new File(["%PDF-1.4\ncontent"], "quote.pdf", {
      type: "application/pdf",
    });
    const input = document.querySelector('input[type="file"]') as HTMLInputElement;
    await user.upload(input, file);

    expect(await screen.findByText("doc-uuid-1")).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: /Extract & Validate/i }));

    expect(await screen.findByText(/Apex Synthetic Ltd/i)).toBeInTheDocument();
    expect(await screen.findByText(/GRAND_TOTAL_MISMATCH/i)).toBeInTheDocument();
  });

  it("renders vendor comparison and policy search pages", async () => {
    vi.spyOn(apiClient, "compareVendorQuotes").mockResolvedValue({
      procurement_request_id: 1,
      request_number: "PR-1",
      estimated_budget: "100000.00",
      currency: "INR",
      total_quotations_compared: 1,
      eligible_count: 0,
      ineligible_count: 1,
      manual_review_count: 0,
      no_suitable_vendor: true,
      quotations: [
        {
          quotation_id: 5,
          quotation_number: "QT-5",
          vendor_id: 2,
          vendor_name: "Ineligible Vendor",
          eligibility_status: "ineligible",
          reasons: ["Expired quotation"],
          total_landed_cost: "50000.00",
          currency: "INR",
          requested_items_count: 1,
          quoted_items_count: 1,
          quantity_shortfall_items: [],
          specification_status: "MATCH",
          delivery_lead_days: 5,
          quotation_date: "2026-05-01",
          valid_until: "2026-05-15",
          is_expired: true,
          within_budget: true,
          payment_terms: "Net 30",
          missing_information: [],
        },
      ],
    });

    const user = userEvent.setup();
    renderApp("/vendors");

    await user.type(screen.getByLabelText(/Procurement Request ID/i), "1");
    await user.click(screen.getByRole("button", { name: /Compare Quotations/i }));

    expect(
      await screen.findByText(/NO_SUITABLE_VENDOR — No Eligible Quotation Found/i)
    ).toBeInTheDocument();
    expect(screen.getByText("Ineligible Vendor")).toBeInTheDocument();
  });

  it("redirects unauthenticated users to login and signs in cleanly", async () => {
    vi.spyOn(apiClient, "login").mockResolvedValue({
      access_token: "tok-123",
      token_type: "bearer",
      expires_in: 900,
      csrf_token: "csrf-123",
      user: TEST_USER,
    });
    vi.spyOn(apiClient, "getHealth").mockResolvedValue({ status: "ok", database: "connected" });
    vi.spyOn(apiClient, "getLLMHealth").mockResolvedValue({
      status: "ok",
      provider: "groq",
      model: "llama-3.3-70b-versatile",
      model_supported: true,
      api_key_configured: false,
    });
    vi.spyOn(apiClient, "getPolicyHealth").mockResolvedValue({
      status: "ok",
      qdrant_connected: true,
      collection_exists: true,
      collection_name: "procurement_policies",
      points_count: 21,
    });
    vi.spyOn(apiClient, "getDashboardSummary").mockResolvedValue({
      total_procurement_requests: 100,
      total_quotations: 300,
      total_vendors: 30,
      vendor_evaluations_count: 30,
      pending_manual_reviews: 0,
      total_procurement_decisions: 0,
      active_policies: 10,
    });

    const user = userEvent.setup();
    renderApp("/", null);

    expect(await screen.findByText(/Sign in to Procurement Intelligence/i)).toBeInTheDocument();
    await user.type(screen.getByLabelText(/Email Address/i), "manager@buildwise-synthetic.local");
    await user.type(screen.getByLabelText(/Password/i), "StrongPass123!");
    await user.click(screen.getByRole("button", { name: /Sign In/i }));

    expect(await screen.findByText("Procurement Intelligence Dashboard")).toBeInTheDocument();
  });

  it("validates public registration inputs, handles API errors, and returns to Sign In on success", async () => {
    const loginSpy = vi.spyOn(apiClient, "login");
    const registerSpy = vi
      .spyOn(apiClient, "register")
      .mockRejectedValueOnce(new ApiClientError("An account with this email already exists.", 409))
      .mockResolvedValueOnce({
        id: 42,
        email: "new.requester@example.com",
        full_name: "New Requester",
        role: "requester",
        department: null,
        is_active: true,
        last_login_at: null,
        permissions: ["procurement:read_own"],
      });

    const user = userEvent.setup();
    renderApp("/login", null);

    expect(await screen.findByText(/Sign in to Procurement Intelligence/i)).toBeInTheDocument();

    // Switch to Create account
    await user.click(screen.getByRole("tab", { name: /Create account/i }));
    expect(screen.getByText(/Create a requester account/i)).toBeInTheDocument();

    // Validation failures (short name, invalid email, password < 12 chars)
    await user.type(screen.getByLabelText(/Full Name/i), "A");
    await user.type(screen.getByLabelText(/Email Address/i), "invalid-email");
    await user.type(screen.getByLabelText(/^Password$/i), "short");
    await user.click(screen.getByRole("button", { name: /Create Account/i }));

    expect(await screen.findByText(/Full name must be at least 2 characters/i)).toBeInTheDocument();
    expect(screen.getByText(/Enter a valid email address/i)).toBeInTheDocument();
    expect(screen.getByText(/Password must be at least 12 characters/i)).toBeInTheDocument();
    expect(registerSpy).not.toHaveBeenCalled();

    // API error (409)
    await user.clear(screen.getByLabelText(/Full Name/i));
    await user.type(screen.getByLabelText(/Full Name/i), "New Requester");
    await user.clear(screen.getByLabelText(/Email Address/i));
    await user.type(screen.getByLabelText(/Email Address/i), "new.requester@example.com");
    await user.clear(screen.getByLabelText(/^Password$/i));
    await user.type(screen.getByLabelText(/^Password$/i), "StrongRegPass123!");
    await user.click(screen.getByRole("button", { name: /Create Account/i }));

    expect(await screen.findByText(/An account with this email already exists/i)).toBeInTheDocument();
    expect(registerSpy).toHaveBeenCalledTimes(1);
    expect(registerSpy).toHaveBeenCalledWith({
      email: "new.requester@example.com",
      full_name: "New Requester",
      password: "StrongRegPass123!",
    });

    // Successful registration -> shows success message & returns to Sign In without auto-login
    await user.click(screen.getByRole("button", { name: /Create Account/i }));
    expect(
      await screen.findByText(/Account created successfully\. Please sign in with your credentials\./i)
    ).toBeInTheDocument();
    expect(screen.getByText(/Sign in to Procurement Intelligence/i)).toBeInTheDocument();
    expect(loginSpy).not.toHaveBeenCalled();
  });
});
