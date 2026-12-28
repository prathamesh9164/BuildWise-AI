import { Navigate, Route, Routes } from "react-router-dom";
import { AppLayout } from "../components/layout/AppLayout";
import { useAuth } from "../context/AuthContext";
import { AnalysisHistoryPage } from "../pages/AnalysisHistoryPage";
import { DashboardPage } from "../pages/DashboardPage";
import { LoginPage } from "../pages/LoginPage";
import { PolicySearchPage } from "../pages/PolicySearchPage";
import { ProcurementAnalysisPage } from "../pages/ProcurementAnalysisPage";
import { QuotationDocumentsPage } from "../pages/QuotationDocumentsPage";
import { VendorComparisonPage } from "../pages/VendorComparisonPage";

function ProtectedLayout() {
  const { isAuthenticated, isLoading } = useAuth();
  if (isLoading) {
    return (
      <div className="flex min-h-screen items-center justify-center bg-slate-50 text-sm text-slate-600">
        Verifying session...
      </div>
    );
  }
  if (!isAuthenticated) {
    return <Navigate to="/login" replace />;
  }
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

export function AppRoutes() {
  return (
    <Routes>
      <Route path="/login" element={<LoginPage />} />
      <Route path="/*" element={<ProtectedLayout />} />
    </Routes>
  );
}
