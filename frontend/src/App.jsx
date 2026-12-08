import { Navigate, Route, Routes } from "react-router-dom";
import Layout from "./components/Layout";
import { AuthProvider } from "./context/AuthContext";
import LoginPage from "./pages/LoginPage";
import RegisterPage from "./pages/RegisterPage";
import ProtectedRoute from "./routes/ProtectedRoute";

import DashboardPage from "./pages/DashboardPage";
import DocumentsPage from "./pages/DocumentsPage";
import UploadPage from "./pages/UploadPage";

import ChatPage from "./pages/ChatPage";

import AuditPage from "./pages/AuditPage";
import HumanReviewPage from "./pages/HumanReviewPage";
import ObservabilityPage from "./pages/ObservabilityPage";
import UsersPage from "./pages/UsersPage";
import SecurityGovernancePage from "./pages/SecurityGovernancePage";
import CostAnalysisPage from "./pages/CostAnalysisPage";


function Placeholder({ title }) {
  return (
    <div className="bg-white rounded-xl border border-slate-200 p-6">
      <h2 className="text-lg font-semibold text-slate-900">{title}</h2>
      <p className="text-sm text-slate-500 mt-1">Coming in the next step.</p>
    </div>
  );
}

export default function App() {
  return (
    <AuthProvider>
      <Routes>
        <Route path="/login" element={<LoginPage />} />
        <Route path="/register" element={<RegisterPage />} />

        <Route
          path="/"
          element={
            <ProtectedRoute>
              <Layout />
            </ProtectedRoute>
          }
        >
          <Route index element={<DashboardPage />} />
          <Route path="upload" element={<UploadPage />} />
          <Route path="documents" element={<DocumentsPage />} />
          <Route path="chat" element={<ChatPage />} />
          <Route
            path="review"
            element={
              <ProtectedRoute roles={["reviewer", "senior"]}>
                <HumanReviewPage />
              </ProtectedRoute>
            }
          />
          <Route
            path="audit"
            element={
              <ProtectedRoute roles={["reviewer", "senior"]}>
                <AuditPage />
              </ProtectedRoute>
            }
          />
          <Route
            path="observability"
            element={
              <ProtectedRoute roles={["reviewer", "senior"]}>
                <ObservabilityPage />
              </ProtectedRoute>
            }
          />
          <Route
            path="users"
            element={
              <ProtectedRoute roles={["senior"]}>
                <UsersPage />
              </ProtectedRoute>
            }
          />
          <Route
            path="governance"
            element={
              <ProtectedRoute roles={["reviewer", "senior"]}>
                <SecurityGovernancePage />
              </ProtectedRoute>
            }
          />
          <Route
            path="costs"
            element={
              <ProtectedRoute roles={["reviewer", "senior"]}>
                <CostAnalysisPage />
              </ProtectedRoute>
            }
          />

        </Route>

        <Route path="*" element={<Navigate to="/" replace />} />
      </Routes>
    </AuthProvider>
  );
}