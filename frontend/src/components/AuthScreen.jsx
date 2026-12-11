
import {
  useRef,
  useState,
} from "react";

import {
  ArrowRight,
  BrainCircuit,
  CheckCircle2,
  Eye,
  EyeOff,
  Fingerprint,
  Loader2,
  LockKeyhole,
  Mail,
  Scale,
  ShieldCheck,
  Sparkles,
  UserRound,
} from "lucide-react";

import {
  Link,
  useNavigate,
} from "react-router-dom";

import { useAuth } from "../context/AuthContext";

const FEATURES = [
  {
    icon: BrainCircuit,
    title: "Multi-agent intelligence",
    description: "Specialized AI agents for contract analysis.",
    color: "bg-orange-500/15 text-orange-400",
  },
  {
    icon: Fingerprint,
    title: "Evidence-grounded verification",
    description: "Findings checked against available evidence.",
    color: "bg-emerald-500/15 text-emerald-400",
  },
  {
    icon: ShieldCheck,
    title: "Human oversight",
    description: "Review controls for flagged legal findings.",
    color: "bg-violet-500/15 text-violet-400",
  },
];

function Brand() {
  return (
    <div className="flex items-center gap-3">
      <div className="grid h-12 w-12 shrink-0 place-items-center rounded-2xl bg-[#ff7300] text-black shadow-lg shadow-orange-500/20">
        <Scale className="h-6 w-6" />
      </div>

      <div>
        <div className="text-2xl font-black tracking-tight">
          Legal<span className="text-[#ff7300]">Mind</span>
        </div>

        <div className="mt-0.5 text-[9px] font-semibold uppercase tracking-[0.2em] opacity-60">
          Legal intelligence
        </div>
      </div>
    </div>
  );
}

function Showcase() {
  return (
    <section className="relative isolate hidden min-h-[calc(100vh-24px)] flex-col justify-between overflow-hidden rounded-[28px] bg-black p-10 text-white lg:flex xl:p-14">
      <div
        aria-hidden="true"
        className="pointer-events-none absolute inset-0 lm-grid-pattern"
      />

      <div
        aria-hidden="true"
        className="pointer-events-none absolute -right-28 -top-28 h-96 w-96 rounded-full bg-orange-500/20 blur-[100px] animate-float-slow"
      />

      <div
        aria-hidden="true"
        className="pointer-events-none absolute -bottom-24 -left-24 h-80 w-80 rounded-full bg-violet-600/10 blur-[100px]"
      />

      <div className="relative z-10">
        <Brand />
      </div>

      <div className="relative z-10 my-12 max-w-xl animate-page-in">
        <div className="mb-6 inline-flex items-center gap-2 rounded-full border border-orange-500/20 bg-orange-500/10 px-4 py-2 text-xs font-semibold text-orange-300">
          <Sparkles className="h-4 w-4" />
          Intelligence meets law
        </div>

        <h1 className="text-4xl font-black leading-[1.12] tracking-tight xl:text-6xl">
          Complex contracts.
          <span className="mt-2 block text-[#ff7300]">
            Clear decisions.
          </span>
        </h1>

        <p className="mt-6 max-w-md text-sm leading-7 text-zinc-400 xl:text-base">
          Understand contractual obligations,
          identify risks and review legal findings
          through one intelligent workspace.
        </p>

        <div className="lm-stagger mt-10 space-y-3">
          {FEATURES.map(
            ({
              icon: Icon,
              title,
              description,
              color,
            }) => (
              <div
                key={title}
                className="group flex items-center gap-4 rounded-2xl border border-white/10 bg-white/[0.04] p-4 backdrop-blur-sm transition-all duration-300 hover:translate-x-1 hover:border-orange-500/30 hover:bg-white/[0.07]"
              >
                <div
                  className={`grid h-11 w-11 shrink-0 place-items-center rounded-xl ${color}`}
                >
                  <Icon className="h-5 w-5" />
                </div>

                <div>
                  <h2 className="text-sm font-semibold text-white">
                    {title}
                  </h2>

                  <p className="mt-1 text-xs leading-relaxed text-zinc-400">
                    {description}
                  </p>
                </div>
              </div>
            )
          )}
        </div>
      </div>

      <footer className="relative z-10 flex items-center gap-2 text-xs text-zinc-400">
        <ShieldCheck className="h-4 w-4 text-orange-400" />
        AI-assisted analysis · Human oversight
      </footer>
    </section>
  );
}

function AuthField({
  id,
  label,
  icon: Icon,
  children,
}) {
  return (
    <div>
      <label
        htmlFor={id}
        className="lm-label"
      >
        {label}
      </label>

      <div className="relative">
        <Icon
          aria-hidden="true"
          className="pointer-events-none absolute left-4 top-1/2 h-[18px] w-[18px] -translate-y-1/2 text-slate-400"
        />

        {children}
      </div>
    </div>
  );
}

export default function AuthScreen({
  mode = "login",
}) {
  const isRegister = mode === "register";

  const {
    login,
    register,
  } = useAuth();

  const navigate = useNavigate();

  const [fullName, setFullName] = useState("");
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [showPassword, setShowPassword] = useState(false);
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState("");

  const submittingRef = useRef(false);

  async function handleSubmit(event) {
    event.preventDefault();

    if (submittingRef.current) {
      return;
    }

    setError("");

    if (isRegister && !fullName.trim()) {
      setError("Please enter your full name.");
      return;
    }

    if (
      isRegister &&
      new TextEncoder().encode(password).length > 72
    ) {
      setError(
        "Your password must not exceed 72 UTF-8 bytes."
      );

      return;
    }

    submittingRef.current = true;
    setSubmitting(true);

    try {
      const credentials = {
        email: email.trim(),
        password,
      };

      if (isRegister) {
        await register({
          ...credentials,
          full_name: fullName.trim(),
        });
      } else {
        await login(credentials);
      }

      navigate("/", {
        replace: true,
      });

    } catch (err) {
      setError(
        typeof err?.message === "string"
          ? err.message
          : "Unable to complete authentication. Please try again."
      );
    } finally {
      submittingRef.current = false;
      setSubmitting(false);
    }
  }

  const passwordRequirements = [
    {
      label: "At least 8 characters",
      met: password.length >= 8,
    },
    {
      label: "Within the supported password length",
      met:
        password.length > 0 &&
        new TextEncoder().encode(password).length <= 72,
    },
  ];

  return (
    <main className="min-h-screen bg-[#f8fafc] p-3 lg:grid lg:grid-cols-[1.05fr_1fr] lg:gap-4">
      <Showcase />

      <section className="relative flex min-h-[calc(100vh-24px)] items-center justify-center px-3 py-10 sm:px-8">
        <div className="w-full max-w-[460px] animate-page-in">
          <div className="mb-9 text-zinc-950 lg:hidden">
            <Brand />
          </div>

          <div className="lm-card p-6 sm:p-9">
            <div className="mb-8">
              <div className="mb-5 grid h-12 w-12 place-items-center rounded-2xl bg-orange-50 text-orange-600">
                {isRegister ? (
                  <UserRound className="h-6 w-6" />
                ) : (
                  <LockKeyhole className="h-6 w-6" />
                )}
              </div>

              <p className="lm-eyebrow">
                Your legal workspace
              </p>

              <h1 className="mt-3 text-3xl font-black text-zinc-950 sm:text-4xl">
                {isRegister
                  ? "Create your account."
                  : "Welcome back."}
              </h1>

              <p className="mt-3 text-sm leading-relaxed text-slate-500">
                {isRegister
                  ? "Start reviewing contracts with LegalMind."
                  : "Sign in to continue to your workspace."}
              </p>
            </div>

            {error && (
              <div
                role="alert"
                className="mb-5 rounded-xl border border-red-200 bg-red-50 p-4 text-sm leading-relaxed text-red-700"
              >
                {error}
              </div>
            )}

            <form
              onSubmit={handleSubmit}
              className="space-y-5"
              aria-busy={submitting}
            >
              {isRegister && (
                <AuthField
                  id="auth-name"
                  label="Full name"
                  icon={UserRound}
                >
                  <input
                    id="auth-name"
                    name="full_name"
                    type="text"
                    autoComplete="name"
                    required
                    maxLength={200}
                    value={fullName}
                    disabled={submitting}
                    onChange={(event) =>
                      setFullName(event.target.value)
                    }
                    placeholder="Your full name"
                    className="lm-input pl-12"
                  />
                </AuthField>
              )}

              <AuthField
                id="auth-email"
                label="Email address"
                icon={Mail}
              >
                <input
                  id="auth-email"
                  name="email"
                  type="email"
                  autoComplete="email"
                  required
                  value={email}
                  disabled={submitting}
                  onChange={(event) =>
                    setEmail(event.target.value)
                  }
                  placeholder="you@company.com"
                  className="lm-input pl-12"
                />
              </AuthField>

              <AuthField
                id="auth-password"
                label="Password"
                icon={LockKeyhole}
              >
                <input
                  id="auth-password"
                  name="password"
                  type={
                    showPassword
                      ? "text"
                      : "password"
                  }
                  autoComplete={
                    isRegister
                      ? "new-password"
                      : "current-password"
                  }
                  required
                  minLength={
                    isRegister ? 8 : undefined
                  }
                  value={password}
                  disabled={submitting}
                  onChange={(event) =>
                    setPassword(event.target.value)
                  }
                  placeholder="Enter your password"
                  className="lm-input pl-12 pr-12"
                />

                <button
                  type="button"
                  aria-label={
                    showPassword
                      ? "Hide password"
                      : "Show password"
                  }
                  aria-pressed={showPassword}
                  onClick={() =>
                    setShowPassword(
                      (value) => !value
                    )
                  }
                  className="absolute right-3 top-1/2 grid h-8 w-8 -translate-y-1/2 place-items-center rounded-lg text-slate-400 transition-colors hover:bg-orange-50 hover:text-orange-600"
                >
                  {showPassword ? (
                    <EyeOff className="h-4 w-4" />
                  ) : (
                    <Eye className="h-4 w-4" />
                  )}
                </button>
              </AuthField>

              {isRegister && (
                <div className="space-y-2 rounded-xl bg-slate-50 p-3">
                  {passwordRequirements.map(
                    ({ label, met }) => (
                      <div
                        key={label}
                        className={`flex items-center gap-2 text-xs ${
                          met
                            ? "text-emerald-700"
                            : "text-slate-500"
                        }`}
                      >
                        <CheckCircle2
                          className={`h-4 w-4 ${
                            met
                              ? "text-emerald-500"
                              : "text-slate-300"
                          }`}
                        />

                        {label}
                      </div>
                    )
                  )}
                </div>
              )}

              <button
                type="submit"
                disabled={submitting}
                className="lm-btn-primary group min-h-12 w-full"
              >
                {submitting ? (
                  <>
                    <Loader2 className="h-5 w-5 animate-spin" />

                    {isRegister
                      ? "Creating account..."
                      : "Signing in..."}
                  </>
                ) : (
                  <>
                    {isRegister
                      ? "Create account"
                      : "Sign in"}

                    <ArrowRight className="h-4 w-4 transition-transform group-hover:translate-x-1" />
                  </>
                )}
              </button>
            </form>

            <div className="mt-7 border-t border-slate-100 pt-6 text-center text-sm text-slate-500">
              {isRegister
                ? "Already have an account?"
                : "New to LegalMind?"}

              {" "}

              <Link
                to={
                  isRegister
                    ? "/login"
                    : "/register"
                }
                className="font-bold text-orange-700 hover:underline"
              >
                {isRegister
                  ? "Sign in"
                  : "Create an account"}
              </Link>
            </div>
          </div>

          <div className="mt-6 flex items-center justify-center gap-2 text-center text-xs text-slate-500">
            <ShieldCheck className="h-4 w-4 text-emerald-600" />
            Account authentication and role-based access
          </div>

          <p className="mt-5 text-center text-[11px] leading-relaxed text-slate-400">
            LegalMind provides AI-assisted legal analysis,
            not a substitute for qualified legal advice.
          </p>
        </div>
      </section>
    </main>
  );
}
