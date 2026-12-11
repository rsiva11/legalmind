
import {
  Component,
  lazy,
  Suspense,
} from "react";

import {
  Navigate,
  Route,
  Routes,
} from "react-router-dom";

import {
  AlertTriangle,
  RefreshCw,
} from "lucide-react";

import Layout from "./components/Layout";

import {
  AuthProvider,
  useAuth,
} from "./context/AuthContext";

import ProtectedRoute from "./routes/ProtectedRoute";

const LoginPage = lazy(
  () => import("./pages/LoginPage")
);

const RegisterPage = lazy(
  () => import("./pages/RegisterPage")
);

const DashboardPage = lazy(
  () => import("./pages/DashboardPage")
);

const DocumentsPage = lazy(
  () => import("./pages/DocumentsPage")
);

const UploadPage = lazy(
  () => import("./pages/UploadPage")
);

const ChatPage = lazy(
  () => import("./pages/ChatPage")
);

const AuditPage = lazy(
  () => import("./pages/AuditPage")
);

const HumanReviewPage = lazy(
  () => import("./pages/HumanReviewPage")
);

const ObservabilityPage = lazy(
  () => import("./pages/ObservabilityPage")
);

const UsersPage = lazy(
  () => import("./pages/UsersPage")
);

const SecurityGovernancePage = lazy(
  () => import("./pages/SecurityGovernancePage")
);

const CostAnalysisPage = lazy(
  () => import("./pages/CostAnalysisPage")
);

class ApplicationErrorBoundary extends Component {
  constructor(props) {
    super(props);

    this.state = {
      hasError: false,
    };
  }

  static getDerivedStateFromError() {
    return {
      hasError: true,
    };
  }

  render() {
    if (this.state.hasError) {
      return (
        <main className="min-h-screen grid place-items-center bg-slate-50 p-6">
          <div className="lm-card max-w-md p-10 text-center">
            <AlertTriangle className="mx-auto h-12 w-12 text-orange-500" />

            <h1 className="mt-5 text-2xl font-bold">
              Something went wrong
            </h1>

            <p className="mt-3 text-sm text-slate-500">
              LegalMind could not load this workspace.
              Refresh the application to try again.
            </p>

            <button
              type="button"
              onClick={() => window.location.reload()}
              className="lm-btn-primary mt-6"
            >
              <RefreshCw className="h-4 w-4" />
              Reload workspace
            </button>
          </div>
        </main>
      );
    }

    return this.props.children;
  }
}

function PageLoader() {
  return (
    <div
      className="mx-auto max-w-7xl space-y-6 p-6"
      role="status"
      aria-label="Loading page"
    >
      <div className="lm-skeleton h-9 w-56" />

      <div className="lm-skeleton h-4 w-72 max-w-full" />

      <div className="grid gap-5 sm:grid-cols-2 xl:grid-cols-4">
        {Array.from(
          { length: 4 },
          (_, index) => (
            <div
              key={index}
              className="lm-skeleton h-32"
            />
          )
        )}
      </div>

      <div className="lm-skeleton h-80" />
    </div>
  );
}

function GuestRoute({ children }) {
  const { user, loading } = useAuth();

  if (loading) {
    return <PageLoader />;
  }

  if (user) {
    return <Navigate to="/" replace />;
  }

  return children;
}

function AdminRoute({ children }) {
  return (
    <ProtectedRoute roles={["admin"]}>
      {children}
    </ProtectedRoute>
  );
}

export default function App() {
  return (
    <ApplicationErrorBoundary>
      <AuthProvider>
        <Suspense fallback={<PageLoader />}>
          <Routes>
            <Route
              path="/login"
              element={
                <GuestRoute>
                  <LoginPage />
                </GuestRoute>
              }
            />

            <Route
              path="/register"
              element={
                <GuestRoute>
                  <RegisterPage />
                </GuestRoute>
              }
            />

            <Route
              path="/"
              element={
                <ProtectedRoute
                  roles={["admin", "user"]}
                >
                  <Layout />
                </ProtectedRoute>
              }
            >
              <Route
                index
                element={<DashboardPage />}
              />

              <Route
                path="upload"
                element={<UploadPage />}
              />

              <Route
                path="documents"
                element={<DocumentsPage />}
              />

              <Route
                path="chat"
                element={<ChatPage />}
              />

              <Route
                path="review"
                element={
                  <AdminRoute>
                    <HumanReviewPage />
                  </AdminRoute>
                }
              />

              <Route
                path="governance"
                element={
                  <AdminRoute>
                    <SecurityGovernancePage />
                  </AdminRoute>
                }
              />

              <Route
                path="observability"
                element={
                  <AdminRoute>
                    <ObservabilityPage />
                  </AdminRoute>
                }
              />

              <Route
                path="costs"
                element={
                  <AdminRoute>
                    <CostAnalysisPage />
                  </AdminRoute>
                }
              />

              <Route
                path="audit"
                element={
                  <AdminRoute>
                    <AuditPage />
                  </AdminRoute>
                }
              />

              <Route
                path="users"
                element={
                  <AdminRoute>
                    <UsersPage />
                  </AdminRoute>
                }
              />
            </Route>

            <Route
              path="*"
              element={<Navigate to="/" replace />}
            />
          </Routes>
        </Suspense>
      </AuthProvider>
    </ApplicationErrorBoundary>
  );
}
