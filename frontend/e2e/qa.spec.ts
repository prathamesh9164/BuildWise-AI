import { expect, test } from "@playwright/test";
import path from "node:path";
import { fileURLToPath } from "node:url";

const __dirname = path.dirname(fileURLToPath(import.meta.url));
const SCREENSHOT_DIR = path.resolve(__dirname, "../../docs/demo/screenshots");
const SAMPLE_PDF = path.resolve(
  __dirname,
  "../../data/sample_quotations/sample_1_standard.pdf"
);

test.describe("BuildWise AI Live Full-Stack Browser QA", () => {
  test("validates all 6 pages, desktop & mobile viewports, zero console/network errors, and captures screenshots", async ({
    page,
  }) => {
    const consoleErrors: string[] = [];
    const failedRequests: string[] = [];

    page.on("console", (msg) => {
      if (msg.type() === "error") {
        consoleErrors.push(msg.text());
      }
    });
    page.on("requestfailed", (req) => {
      failedRequests.push(`${req.method()} ${req.url()} -> ${req.failure()?.errorText}`);
    });
    page.on("response", (res) => {
      if (res.status() >= 500) {
        failedRequests.push(`${res.status()} ${res.url()}`);
      }
    });

    // 1. Dashboard (Desktop 1280x800)
    await page.setViewportSize({ width: 1280, height: 800 });
    await page.goto("/");
    await expect(
      page.getByRole("heading", { name: "Procurement Intelligence Dashboard" })
    ).toBeVisible();
    await expect(page.getByText("Connected (21 chunks)")).toBeVisible({
      timeout: 15_000,
    });
    await expect(page.getByText("100", { exact: true })).toBeVisible();
    await expect(page.getByText("300", { exact: true })).toBeVisible();
    await page.screenshot({
      path: path.join(SCREENSHOT_DIR, "01_dashboard.png"),
      fullPage: true,
    });

    const nav = page.getByRole("navigation", { name: "Primary Navigation" });

    // 2. New Procurement Analysis (PR ID = 1 against real PostgreSQL + Qdrant + LangGraph)
    await nav.getByRole("link", { name: /New Procurement Analysis/i }).click();
    await page
      .getByLabel(/Procurement Requirement/i)
      .fill("Evaluate vendor quotations for PR 1 construction materials");
    await page.getByLabel(/Procurement Request ID/i).fill("1");
    await page.getByRole("button", { name: /Submit & Analyze/i }).click();

    await expect(page.getByText("Procurement Analysis Result")).toBeVisible({
      timeout: 30_000,
    });
    await expect(page.getByText("Agent Execution Workflow")).toBeVisible();
    await page.screenshot({
      path: path.join(SCREENSHOT_DIR, "02_procurement_analysis_result.png"),
      fullPage: true,
    });

    // 3. Quotation Documents (upload & extract real sample_1_standard.pdf)
    await nav.getByRole("link", { name: /Quotation Documents/i }).click();
    const fileInput = page.locator('input[type="file"]');
    await fileInput.setInputFiles(SAMPLE_PDF);
    await expect(page.getByText("sample_1_standard.pdf")).toBeVisible({
      timeout: 10_000,
    });
    await page.getByRole("button", { name: /Extract & Validate/i }).first().click();
    await expect(page.getByText("Extracted Quotation Details")).toBeVisible({
      timeout: 15_000,
    });
    await page.screenshot({
      path: path.join(SCREENSHOT_DIR, "03_quotation_extraction.png"),
      fullPage: true,
    });

    // 4. Vendor Comparison (PR ID = 1)
    await nav.getByRole("link", { name: /Vendor Comparison/i }).click();
    await page.getByLabel(/Procurement Request ID/i).fill("1");
    await page.getByRole("button", { name: /Compare Quotations/i }).click();
    await expect(page.getByText(/Eligible/i).first()).toBeVisible({
      timeout: 15_000,
    });
    await page.screenshot({
      path: path.join(SCREENSHOT_DIR, "04_vendor_comparison.png"),
      fullPage: true,
    });

    // 5. Policy Search (real Qdrant + PostgreSQL verification)
    await nav.getByRole("link", { name: /Policy Search/i }).click();
    await page
      .getByLabel(/Natural-Language Policy Query/i)
      .fill("How many independent quotations are required above 1 lakh INR?");
    await page.getByRole("button", { name: /Search Policies/i }).click();
    await expect(page.getByText(/POL-001/i).first()).toBeVisible({
      timeout: 15_000,
    });
    await page.screenshot({
      path: path.join(SCREENSHOT_DIR, "05_policy_search.png"),
      fullPage: true,
    });

    // 6. Analysis History
    await nav.getByRole("link", { name: /Analysis History/i }).click();
    await expect(
      page.getByText(/Evaluate vendor quotations for PR 1/i).first()
    ).toBeVisible();
    await page.screenshot({
      path: path.join(SCREENSHOT_DIR, "06_analysis_history.png"),
      fullPage: true,
    });

    // 7. Mobile Viewport QA (390x844)
    await page.setViewportSize({ width: 390, height: 844 });
    await page.goto("/");
    await expect(
      page.getByRole("button", { name: /Toggle navigation menu/i })
    ).toBeVisible();
    await page.getByRole("button", { name: /Toggle navigation menu/i }).click();
    await expect(
      page.getByRole("link", { name: /New Procurement Analysis/i }).first()
    ).toBeVisible();
    await page.screenshot({
      path: path.join(SCREENSHOT_DIR, "07_mobile_dashboard.png"),
      fullPage: true,
    });

    expect(consoleErrors).toEqual([]);
    expect(failedRequests).toEqual([]);
  });
});
