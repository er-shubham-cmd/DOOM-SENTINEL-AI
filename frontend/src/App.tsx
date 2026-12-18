import React from "react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { BrowserRouter, Navigate, Route, Routes } from "react-router-dom";
import { ProtectedRoute } from "@/components/ProtectedRoute";
import { AuthProvider } from "@/hooks/useAuth";
import { DashboardLayout } from "@/layouts/DashboardLayout";
import { AnalyzerPage } from "@/pages/AnalyzerPage";
import { AuthPage } from "@/pages/AuthPage";
import { BugDetectionPage } from "@/pages/BugDetectionPage";
import { CodeFixerPage } from "@/pages/CodeFixerPage";
import { ComparisonPage } from "@/pages/ComparisonPage";
import { HistoryPage } from "@/pages/HistoryPage";
import { LandingPage } from "@/pages/LandingPage";
import { OverviewPage } from "@/pages/OverviewPage";
import { PerformancePage } from "@/pages/PerformancePage";
import { ReportsPage } from "@/pages/ReportsPage";
import { SecurityScannerPage } from "@/pages/SecurityScannerPage";
import { SettingsPage } from "@/pages/SettingsPage";
import { TestGeneratorPage } from "@/pages/TestGeneratorPage";
import { PatchReviewPage } from "@/pages/PatchReviewPage";
import { VerificationReportPage } from "@/pages/VerificationReportPage";
import { AgentHistoryPage } from "@/pages/AgentHistoryPage";

const queryClient = new QueryClient({
  defaultOptions: {
    queries: {
      retry: 1,
      refetchOnWindowFocus: false,
    },
  },
});

export default function App() {
  return (
    <QueryClientProvider client={queryClient}>
      <AuthProvider>
        <BrowserRouter>
          <Routes>
            <Route path="/" element={<LandingPage />} />
            <Route path="/auth" element={<AuthPage />} />
            <Route
              path="/dashboard"
              element={
                <ProtectedRoute>
                  <DashboardLayout />
                </ProtectedRoute>
              }
            >
              <Route index element={<OverviewPage />} />
              <Route path="analyzer" element={<AnalyzerPage />} />
              <Route path="bugs" element={<BugDetectionPage />} />
              <Route path="security" element={<SecurityScannerPage />} />
              <Route path="performance" element={<PerformancePage />} />
              <Route path="fixer" element={<CodeFixerPage />} />
              <Route path="tests" element={<TestGeneratorPage />} />
              <Route path="compare" element={<ComparisonPage />} />
              <Route path="history" element={<HistoryPage />} />
              <Route path="reports" element={<ReportsPage />} />
              <Route path="settings" element={<SettingsPage />} />
              <Route path="patch-review" element={<PatchReviewPage />} />
              <Route path="patch-review/:analysisId" element={<PatchReviewPage />} />
              <Route path="verification-report" element={<VerificationReportPage />} />
              <Route path="agent-history" element={<AgentHistoryPage />} />
            </Route>
            <Route path="*" element={<Navigate to="/" replace />} />
          </Routes>
        </BrowserRouter>
      </AuthProvider>
    </QueryClientProvider>
  );
}
