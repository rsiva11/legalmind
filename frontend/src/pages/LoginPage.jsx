import { useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import { Eye, EyeOff, Loader2, Scale, ShieldCheck, Sparkles } from "lucide-react";
import { useAuth } from "../context/AuthContext";

export default function LoginPage() {
  const { login } = useAuth();
  const navigate = useNavigate();
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [showPw, setShowPw] = useState(false);
  const [error, setError] = useState("");
  const [submitting, setSubmitting] = useState(false);

  async function handleSubmit(e) {
    e.preventDefault();
    setError("");
    setSubmitting(true);
    try {
      await login({ email, password });
      navigate("/");
    } catch (err) {
      setError(err.message);
    } finally {
      setSubmitting(false);
    }
  }

  return (
    <div className="min-h-screen grid lg:grid-cols-2 bg-[#F5F7FC] relative overflow-hidden">
      <div className="hidden lg:flex flex-col justify-between p-12 bg-gradient-to-br from-[#101B35] via-[#1B2D5B] to-[#365CF5] text-white relative overflow-hidden">
        <div className="absolute -top-20 -right-20 w-72 h-72 rounded-full bg-[#27C5E8]/20 blur-3xl animate-float-slow" />
        <div className="absolute -bottom-24 -left-16 w-80 h-80 rounded-full bg-[#9B6BFA]/25 blur-3xl animate-float-slow" />

        <div className="relative z-10 flex items-center gap-3">
          <div className="w-10 h-10 rounded-xl bg-white/15 backdrop-blur flex items-center justify-center">
            <Scale className="w-5 h-5 text-[#27C5E8]" />
          </div>
          <div>
            <div className="font-display font-bold text-lg tracking-tight">LegalMind</div>
            <div className="text-xs text-indigo-200">Contract Intelligence Platform</div>
          </div>
        </div>

        <div className="relative z-10 max-w-md space-y-5">
          <div className="inline-flex items-center gap-1.5 px-3 py-1 rounded-full bg-white/10 text-xs font-medium text-[#27C5E8]">
            <Sparkles className="w-3.5 h-3.5" />
            Multi-Agent AI Legal Intelligence
          </div>
          <h1 className="font-display text-4xl font-extrabold leading-tight">
            Welcome to LegalMind
          </h1>
          <p className="text-sm text-indigo-100 leading-relaxed">
            Your intelligent legal assistant. Understand contracts, uncover risks, and make confident legal decisions with AI.
          </p>
          <p className="text-xs text-indigo-200/90">
            Transform complex legal documents into clear, actionable intelligence.
          </p>
        </div>

        <div className="relative z-10 flex items-center gap-2 text-xs text-indigo-200">
          <ShieldCheck className="w-4 h-4 text-[#18B89A]" />
          Evidence-grounded analysis • Human-in-the-loop governance
        </div>
      </div>

      <div className="flex items-center justify-center p-6 sm:p-10">
        <div className="w-full max-w-md lm-card p-8 space-y-6 animate-page-in">
          <div className="space-y-1">
            <div className="lg:hidden flex items-center gap-2 text-[#365CF5] font-display font-bold text-lg mb-2">
              <Scale className="w-5 h-5" /> LegalMind
            </div>
            <h2 className="font-display text-2xl font-bold text-[#172033]">Sign in to your workspace</h2>
            <p className="text-xs text-[#667085]">Enter your credentials to access your contracts and reviews.</p>
          </div>

          {error && (
            <div role="alert" className="rounded-xl bg-rose-50 border border-rose-200 px-3.5 py-2.5 text-xs text-rose-700 font-medium">
              {error}
            </div>
          )}

          <form onSubmit={handleSubmit} className="space-y-4">
            <div>
              <label htmlFor="login-email" className="block text-xs font-semibold text-[#172033] mb-1.5">
                Email address
              </label>
              <input
                id="login-email"
                type="email"
                required
                value={email}
                onChange={(e) => setEmail(e.target.value)}
                placeholder="you@company.com"
                className="w-full rounded-xl border border-slate-200 bg-slate-50/50 px-3.5 py-2.5 text-sm focus:bg-white focus:outline-none focus:ring-2 focus:ring-[#365CF5]/30 focus:border-[#365CF5]"
              />
            </div>

            <div>
              <label htmlFor="login-password" className="block text-xs font-semibold text-[#172033] mb-1.5">
                Password
              </label>
              <div className="relative">
                <input
                  id="login-password"
                  type={showPw ? "text" : "password"}
                  required
                  value={password}
                  onChange={(e) => setPassword(e.target.value)}
                  className="w-full rounded-xl border border-slate-200 bg-slate-50/50 px-3.5 py-2.5 pr-10 text-sm focus:bg-white focus:outline-none focus:ring-2 focus:ring-[#365CF5]/30 focus:border-[#365CF5]"
                />
                <button
                  type="button"
                  onClick={() => setShowPw((v) => !v)}
                  aria-label={showPw ? "Hide password" : "Show password"}
                  className="absolute right-3 top-1/2 -translate-y-1/2 text-slate-400 hover:text-slate-600"
                >
                  {showPw ? <EyeOff className="w-4 h-4" /> : <Eye className="w-4 h-4" />}
                </button>
              </div>
            </div>

            <button type="submit" disabled={submitting} className="w-full lm-btn-primary py-3 text-sm">
              {submitting ? <Loader2 className="w-4 h-4 animate-spin" /> : null}
              {submitting ? "Signing in..." : "Sign in"}
            </button>
          </form>

          <p className="text-xs text-[#667085] text-center">
            New to LegalMind?{" "}
            <Link to="/register" className="text-[#365CF5] font-semibold hover:underline">
              Create an account
            </Link>
          </p>
        </div>
      </div>
    </div>
  );
}