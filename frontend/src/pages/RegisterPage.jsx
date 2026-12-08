import { useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import { Eye, EyeOff, Loader2, Scale, Sparkles } from "lucide-react";
import { useAuth } from "../context/AuthContext";

export default function RegisterPage() {
  const { register } = useAuth();
  const navigate = useNavigate();
  const [fullName, setFullName] = useState("");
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
      await register({ full_name: fullName, email, password });
      navigate("/");
    } catch (err) {
      setError(err.message);
    } finally {
      setSubmitting(false);
    }
  }

  return (
    <div className="min-h-screen grid lg:grid-cols-2 bg-[#F5F7FC] relative overflow-hidden">
      <div className="hidden lg:flex flex-col justify-between p-12 bg-gradient-to-br from-[#101B35] via-[#2B3A7A] to-[#6558F5] text-white relative overflow-hidden">
        <div className="absolute -top-20 -right-20 w-72 h-72 rounded-full bg-[#27C5E8]/20 blur-3xl animate-float-slow" />
        <div className="absolute -bottom-24 -left-16 w-80 h-80 rounded-full bg-[#18B89A]/20 blur-3xl animate-float-slow" />

        <div className="relative z-10 flex items-center gap-3">
          <div className="w-10 h-10 rounded-xl bg-white/15 backdrop-blur flex items-center justify-center">
            <Scale className="w-5 h-5 text-[#27C5E8]" />
          </div>
          <div className="font-display font-bold text-lg">LegalMind</div>
        </div>

        <div className="relative z-10 max-w-md space-y-4">
          <div className="inline-flex items-center gap-1.5 px-3 py-1 rounded-full bg-white/10 text-xs font-medium text-[#27C5E8]">
            <Sparkles className="w-3.5 h-3.5" /> Get Started
          </div>
          <h1 className="font-display text-4xl font-extrabold leading-tight">
            Transform complex legal documents into clear, actionable intelligence.
          </h1>
          <p className="text-sm text-indigo-100">
            Analyze contracts, verify compliance, and collaborate with human reviewers in one secure workspace.
          </p>
        </div>

        <div className="relative z-10 text-xs text-indigo-200">
          JWT secured • Role-based access control
        </div>
      </div>

      <div className="flex items-center justify-center p-6 sm:p-10">
        <div className="w-full max-w-md lm-card p-8 space-y-6 animate-page-in">
          <div className="space-y-1">
            <h2 className="font-display text-2xl font-bold text-[#172033]">Create your account</h2>
            <p className="text-xs text-[#667085]">Start analyzing contracts with LegalMind.</p>
          </div>

          {error && (
            <div role="alert" className="rounded-xl bg-rose-50 border border-rose-200 px-3.5 py-2.5 text-xs text-rose-700 font-medium">
              {error}
            </div>
          )}

          <form onSubmit={handleSubmit} className="space-y-4">
            <div>
              <label htmlFor="reg-name" className="block text-xs font-semibold text-[#172033] mb-1.5">
                Full Name
              </label>
              <input
                id="reg-name"
                type="text"
                required
                value={fullName}
                onChange={(e) => setFullName(e.target.value)}
                placeholder="Siva R"
                className="w-full rounded-xl border border-slate-200 bg-slate-50/50 px-3.5 py-2.5 text-sm focus:bg-white focus:outline-none focus:ring-2 focus:ring-[#365CF5]/30 focus:border-[#365CF5]"
              />
            </div>
            <div>
              <label htmlFor="reg-email" className="block text-xs font-semibold text-[#172033] mb-1.5">
                Email address
              </label>
              <input
                id="reg-email"
                type="email"
                required
                value={email}
                onChange={(e) => setEmail(e.target.value)}
                placeholder="you@company.com"
                className="w-full rounded-xl border border-slate-200 bg-slate-50/50 px-3.5 py-2.5 text-sm focus:bg-white focus:outline-none focus:ring-2 focus:ring-[#365CF5]/30 focus:border-[#365CF5]"
              />
            </div>
            <div>
              <label htmlFor="reg-pw" className="block text-xs font-semibold text-[#172033] mb-1.5">
                Password (8+ characters)
              </label>
              <div className="relative">
                <input
                  id="reg-pw"
                  type={showPw ? "text" : "password"}
                  required
                  minLength={8}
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
              {submitting ? "Creating account..." : "Create account"}
            </button>
          </form>

          <p className="text-xs text-[#667085] text-center">
            Already have an account?{" "}
            <Link to="/login" className="text-[#365CF5] font-semibold hover:underline">
              Sign in
            </Link>
          </p>
        </div>
      </div>
    </div>
  );
}