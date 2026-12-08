import { useEffect, useState } from "react";
import { NavLink, Outlet, useLocation } from "react-router-dom";
import {
  Activity,
  Check,
  ChevronLeft,
  ChevronRight,
  Copy,
  DollarSign,
  FileText,
  History,
  LayoutDashboard,
  Lock,
  LogOut,
  Menu,
  MessageSquare,
  Scale,
  ShieldCheck,
  Upload,
  Users,
  X,
} from "lucide-react";
import { getLastTraceId } from "../api/client";
import { useAuth } from "../context/AuthContext";

const PAGE_TITLES = {
  "/": "Dashboard",
  "/upload": "Upload Contract",
  "/documents": "Documents & Analysis",
  "/chat": "Legal Assistant Chat",
  "/review": "Human Review",
  "/governance": "Security & Governance",
  "/costs": "Cost Analysis",
  "/observability": "Observability & Traces",
  "/audit": "Audit History",
  "/users": "User Management",
};

function NavItem({ to, icon: Icon, label, collapsed, onNavigate }) {
  return (
    <NavLink
      to={to}
      end={to === "/"}
      onClick={onNavigate}
      title={collapsed ? label : undefined}
      className={({ isActive }) =>
        `flex items-center gap-3 px-3 py-2.5 rounded-xl text-xs font-semibold transition-all duration-150 ${
          isActive
            ? "bg-gradient-to-r from-[#365CF5] to-[#6558F5] text-white shadow-sm shadow-indigo-500/25"
            : "text-[#667085] hover:bg-[#F4F1FF]/70 hover:text-[#172033]"
        } ${collapsed ? "justify-center" : ""}`
      }
    >
      <Icon className="w-4 h-4 shrink-0" />
      {!collapsed && <span className="truncate">{label}</span>}
    </NavLink>
  );
}

export default function Layout() {
  const { user, isReviewer, isSenior, logout } = useAuth();
  const location = useLocation();
  const [collapsed, setCollapsed] = useState(false);
  const [mobileOpen, setMobileOpen] = useState(false);
  const [traceId, setTraceId] = useState(getLastTraceId);
  const [copied, setCopied] = useState(false);

  useEffect(() => {
    const onTrace = (e) => setTraceId(e.detail || getLastTraceId());
    window.addEventListener("legalmind:trace", onTrace);
    return () => window.removeEventListener("legalmind:trace", onTrace);
  }, []);

  function copyTrace() {
    if (!traceId) return;
    navigator.clipboard.writeText(traceId);
    setCopied(true);
    setTimeout(() => setCopied(false), 1400);
  }

  const pageTitle = PAGE_TITLES[location.pathname] || "Workspace";

  return (
    <div className="min-h-screen flex bg-[#F5F7FC]">
      {mobileOpen && (
        <div
          className="fixed inset-0 bg-slate-900/40 z-30 lg:hidden"
          onClick={() => setMobileOpen(false)}
        />
      )}

      <aside
        className={`fixed lg:sticky top-0 left-0 z-40 h-screen bg-white border-r border-slate-200/80 flex flex-col transition-all duration-200 ${
          collapsed ? "w-[74px]" : "w-64"
        } ${mobileOpen ? "translate-x-0" : "-translate-x-full lg:translate-x-0"}`}
      >
        <div className="h-16 px-4 border-b border-slate-100 flex items-center justify-between">
          <div className="flex items-center gap-2.5 min-w-0">
            <div className="w-9 h-9 rounded-xl bg-gradient-to-br from-[#101B35] to-[#365CF5] flex items-center justify-center shrink-0 shadow-sm">
              <Scale className="w-4 h-4 text-[#27C5E8]" />
            </div>
            {!collapsed && (
              <div className="min-w-0">
                <div className="font-display font-extrabold text-sm text-[#101B35] truncate">LegalMind</div>
                <div className="text-[10px] text-[#98A2B3] truncate">AI Legal Intelligence</div>
              </div>
            )}
          </div>
          <button
            type="button"
            onClick={() => setCollapsed((c) => !c)}
            aria-label="Toggle sidebar"
            className="hidden lg:grid place-items-center w-7 h-7 rounded-lg text-slate-400 hover:bg-slate-100 hover:text-slate-700"
          >
            {collapsed ? <ChevronRight className="w-4 h-4" /> : <ChevronLeft className="w-4 h-4" />}
          </button>
          <button
            type="button"
            onClick={() => setMobileOpen(false)}
            aria-label="Close navigation"
            className="lg:hidden p-1 text-slate-500"
          >
            <X className="w-5 h-5" />
          </button>
        </div>

        <nav className="flex-1 p-3 space-y-1 overflow-y-auto">
          {!collapsed && (
            <div className="px-3 py-1 text-[10px] font-bold uppercase tracking-wider text-[#98A2B3]">
              Workspace
            </div>
          )}
          <NavItem to="/" icon={LayoutDashboard} label="Dashboard" collapsed={collapsed} onNavigate={() => setMobileOpen(false)} />
          <NavItem to="/upload" icon={Upload} label="Upload Contract" collapsed={collapsed} onNavigate={() => setMobileOpen(false)} />
          <NavItem to="/documents" icon={FileText} label="Documents & Analysis" collapsed={collapsed} onNavigate={() => setMobileOpen(false)} />
          <NavItem to="/chat" icon={MessageSquare} label="Legal Chat" collapsed={collapsed} onNavigate={() => setMobileOpen(false)} />

          {isReviewer && (
            <>
              {!collapsed && (
                <div className="pt-4 pb-1 px-3 text-[10px] font-bold uppercase tracking-wider text-[#98A2B3]">
                  Governance &amp; Ops
                </div>
              )}
              <NavItem to="/review" icon={ShieldCheck} label="Human Review" collapsed={collapsed} onNavigate={() => setMobileOpen(false)} />
              <NavItem to="/governance" icon={Lock} label="Security & Governance" collapsed={collapsed} onNavigate={() => setMobileOpen(false)} />
              <NavItem to="/costs" icon={DollarSign} label="Cost Analysis" collapsed={collapsed} onNavigate={() => setMobileOpen(false)} />
              <NavItem to="/observability" icon={Activity} label="Observability" collapsed={collapsed} onNavigate={() => setMobileOpen(false)} />
              <NavItem to="/audit" icon={History} label="Audit History" collapsed={collapsed} onNavigate={() => setMobileOpen(false)} />
            </>
          )}

          {isSenior && (
            <NavItem to="/users" icon={Users} label="Users" collapsed={collapsed} onNavigate={() => setMobileOpen(false)} />
          )}
        </nav>

        <div className="p-3 border-t border-slate-100 space-y-2.5 bg-[#F5F7FC]/60">
          {!collapsed && (
            <div className="px-1">
              <div className="text-xs font-semibold text-[#172033] truncate">{user?.full_name}</div>
              <div className="text-[11px] text-[#667085] truncate">{user?.email}</div>
              <span className="inline-block mt-1 px-2 py-0.5 rounded-full text-[10px] font-bold uppercase bg-[#F4F1FF] text-[#6558F5]">
                {user?.role}
              </span>
            </div>
          )}
          <button
            onClick={logout}
            title="Sign out"
            className={`w-full flex items-center justify-center gap-2 px-3 py-2 rounded-xl border border-slate-200 bg-white text-xs font-semibold text-[#172033] hover:bg-rose-50 hover:text-rose-700 hover:border-rose-200 transition-colors`}
          >
            <LogOut className="w-3.5 h-3.5 shrink-0" />
            {!collapsed && <span>Sign out</span>}
          </button>
        </div>
      </aside>

      <div className="flex-1 flex flex-col min-w-0">
        <header className="sticky top-0 z-20 h-16 bg-white/85 backdrop-blur border-b border-slate-200/80 px-4 sm:px-6 flex items-center justify-between gap-3">
          <div className="flex items-center gap-3 min-w-0">
            <button
              type="button"
              onClick={() => setMobileOpen(true)}
              aria-label="Open menu"
              className="lg:hidden p-2 rounded-xl border border-slate-200 text-slate-600"
            >
              <Menu className="w-4 h-4" />
            </button>
            <div className="min-w-0">
              <div className="text-[11px] text-[#98A2B3] hidden sm:block">LegalMind / Workspace</div>
              <div className="font-display font-bold text-sm sm:text-base text-[#172033] truncate">
                {pageTitle}
              </div>
            </div>
          </div>

          <div className="flex items-center gap-2.5">
            {traceId && (
              <button
                onClick={copyTrace}
                title="Copy latest Trace ID"
                className="inline-flex items-center gap-2 px-3 py-1.5 rounded-full bg-[#F4F1FF] hover:bg-indigo-100 text-[11px] font-mono text-[#6558F5] transition-colors"
              >
                <span className="w-2 h-2 rounded-full bg-[#18B89A]" />
                <span className="hidden sm:inline">Trace:</span>
                <span>{traceId.slice(0, 10)}…</span>
                {copied ? <Check className="w-3 h-3 text-[#18B89A]" /> : <Copy className="w-3 h-3" />}
              </button>
            )}
            <div className="w-8 h-8 rounded-full bg-gradient-to-br from-[#365CF5] to-[#6558F5] text-white text-xs font-bold grid place-items-center">
              {(user?.full_name || "U").slice(0, 1).toUpperCase()}
            </div>
          </div>
        </header>

        <main className="flex-1 p-4 sm:p-6 overflow-y-auto">
          <Outlet />
        </main>
      </div>
    </div>
  );
}