
import {
  ArrowLeft,
  Scale,
  ShieldAlert,
} from "lucide-react";

import {
  Link,
  Navigate,
  useLocation,
} from "react-router-dom";

import { useAuth } from "../context/AuthContext";

export default function ProtectedRoute({
  children,
  roles,
}) {
  const { user, loading } = useAuth();
  const location = useLocation();

  if (loading) {
    return (
      <div
        className="min-h-screen grid place-items-center bg-zinc-950 p-6"
        role="status"
        aria-live="polite"
      >
        <div className="text-center animate-page-in">
          <div className="relative mx-auto mb-8 grid h-20 w-20 place-items-center rounded-3xl bg-orange-500 text-black">
            <div className="absolute -inset-2 rounded-[30px] border-2 border-orange-500/20 border-t-orange-500 animate-spin" />
            <Scale className="h-10 w-10" />
          </div>

          <h1 className="text-2xl font-extrabold text-white">
            Legal<span className="text-orange-500">Mind</span>
          </h1>

          <p className="mt-3 text-sm text-zinc-400">
            Preparing your secure workspace...
          </p>
        </div>
      </div>
    );
  }

  if (!user) {
    return (
      <Navigate
        to="/login"
        replace
        state={{ from: location.pathname }}
      />
    );
  }

  if (
    roles &&
    !roles.includes(user.role)
  ) {
    return (
      <section className="mx-auto max-w-lg py-20 text-center animate-page-in">
        <div className="lm-card p-8 sm:p-12">
          <div className="mx-auto grid h-20 w-20 place-items-center rounded-3xl bg-orange-50 text-orange-600">
            <ShieldAlert className="h-10 w-10" />
          </div>

          <p className="lm-eyebrow mt-6">
            Restricted workspace
          </p>

          <h1 className="mt-3 text-2xl font-bold">
            Access restricted
          </h1>

          <p className="mt-3 text-sm leading-relaxed text-slate-500">
            Your account does not have permission
            to access this section.
          </p>

          <Link
            to="/"
            className="lm-btn-primary mt-7"
          >
            <ArrowLeft className="h-4 w-4" />
            Return to dashboard
          </Link>
        </div>
      </section>
    );
  }

  return <AccountWorkspace key={`${user.user_id}:${user.role}`}>{children}</AccountWorkspace>;
}

function AccountWorkspace({ children }) {
  return children;
}
