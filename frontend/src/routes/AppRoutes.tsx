import { Route, Routes } from "react-router-dom";
import { AppLayout } from "../components/layout/AppLayout";
import { AnalysisHistoryPage } from "../pages/AnalysisHistoryPage";
import { DashboardPage } from "../pages/DashboardPage";
import { PolicySearchPage } from "../pages/PolicySearchPage";
import { ProcurementAnalysisPage } from "../pages/ProcurementAnalysisPage";
import { QuotationDocumentsPage } from "../pages/QuotationDocumentsPage";
import { VendorComparisonPage } from "../pages/VendorComparisonPage";

export function AppRoutes() {
  return (
    <AppLayout>
      <Routes>
        <Route path="/" element={<DashboardPage />} />
        <Route path="/analyze" element={<ProcurementAnalysisPage />} />
        <Route path="/quotations" element={<QuotationDocumentsPage />} />
        <Route path="/vendors" element={<VendorComparisonPage />} />
        <Route path="/policies" element={<PolicySearchPage />} />
        <Route path="/history" element={<AnalysisHistoryPage />} />
      </Routes>
    </AppLayout>
  );
}
