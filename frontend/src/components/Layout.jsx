
import {
  useEffect,
  useLayoutEffect,
  useRef,
  useState,
} from "react";

import {
  NavLink,
  Outlet,
  useLocation,
  useNavigationType,
} from "react-router-dom";

import {
  Activity,
  ChevronLeft,
  ChevronRight,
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

import { useAuth } from "../context/AuthContext";

const WORKSPACE = [
  {
    to: "/",
    label: "Dashboard",
    icon: LayoutDashboard,
  },
  {
    to: "/upload",
    label: "Upload contract",
    icon: Upload,
  },
  {
    to: "/documents",
    label: "Documents & analysis",
    icon: FileText,
  },
  {
    to: "/chat",
    label: "Legal assistant",
    icon: MessageSquare,
  },
];

const ADMINISTRATION = [
  {
    to: "/review",
    label: "Human review",
    icon: ShieldCheck,
  },
  {
    to: "/governance",
    label: "Security & governance",
    icon: Lock,
  },
  {
    to: "/observability",
    label: "Observability",
    icon: Activity,
  },
  {
    to: "/costs",
    label: "Cost analytics",
    icon: DollarSign,
  },
  {
    to: "/audit",
    label: "Audit history",
    icon: History,
  },
  {
    to: "/users",
    label: "User management",
    icon: Users,
  },
];

const PAGE_TITLES = Object.fromEntries(
  [...WORKSPACE, ...ADMINISTRATION].map(
    ({ to, label }) => [to, label]
  )
);

function NavigationGroup({
  title,
  items,
  collapsed,
  onNavigate,
  conversationSlot,
}) {
  return (
    <section className="space-y-1">
      <div
        className={
          collapsed
            ? "mx-3 my-3 border-t border-white/10"
            : "px-3 pb-2 pt-4 text-[10px] font-bold uppercase tracking-[0.16em] text-zinc-400"
        }
      >
        {!collapsed && title}
      </div>

      {items.map(
        ({ to, label, icon: Icon }) => (
          <div key={to}>
          <NavLink
            to={to}
            end={to === "/"}
            onClick={() => { if (to === "/chat" && collapsed) onNavigate(to); else onNavigate(); }}
            title={collapsed ? label : undefined}
            aria-label={label}
            aria-expanded={to === "/chat" ? Boolean(conversationSlot) : undefined}
            className={({ isActive }) =>
              [
                "group relative flex min-h-11 items-center",
                "gap-3 rounded-xl px-3 py-3 text-[13px]",
                "font-medium transition-all duration-200",
                collapsed
                  ? "justify-center"
                  : "",
                isActive
                  ? "bg-[#b8ff5d] font-bold text-black shadow-lg shadow-orange-500/15"
                  : "text-zinc-300 hover:bg-white/10 hover:text-white",
              ].join(" ")
            }
          >
            <Icon className="h-[18px] w-[18px] shrink-0" />

            {!collapsed && (
              <>
                <span className="min-w-0 flex-1 truncate">
                  {label}
                </span>

                <ChevronRight className="h-3.5 w-3.5 opacity-0 transition-opacity group-hover:opacity-100" />
              </>
            )}
          </NavLink>
          {to === "/chat" && conversationSlot}
          </div>
        )
      )}
    </section>
  );
}

function SignOutDialog({ dialogRef, name, onConfirm }) {
  return (
    <dialog
      ref={dialogRef}
      aria-labelledby="sign-out-title"
      aria-describedby="sign-out-description"
      className="m-auto w-[calc(100%-2rem)] max-w-md max-h-[90dvh] overflow-y-auto rounded-2xl border border-slate-200 bg-white p-6 text-slate-900 shadow-2xl backdrop:bg-black/55 backdrop:backdrop-blur-sm sm:p-7"
    >
      <div className="flex items-start justify-between gap-4">
        <div className="grid h-12 w-12 shrink-0 place-items-center rounded-2xl bg-rose-50 text-rose-600">
          <LogOut aria-hidden="true" className="h-6 w-6" />
        </div>
        <button
          type="button"
          aria-label="Close sign-out confirmation"
          onClick={() => dialogRef.current?.close()}
          className="grid h-9 w-9 place-items-center rounded-lg text-slate-500 hover:bg-slate-100 focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-2"
        >
          <X aria-hidden="true" className="h-5 w-5" />
        </button>
      </div>
      <h2 id="sign-out-title" className="mt-5 text-xl font-extrabold tracking-tight">
        Sign out of LegalMind?
      </h2>
      <p id="sign-out-description" className="mt-2 text-sm leading-6 text-slate-600">
        {name ? `${name}, your session will end in this browser tab.` : "Your session will end in this browser tab."} You can sign in again to access your saved documents and analyses.
      </p>
      <p className="mt-3 text-sm leading-6 text-slate-500">
        Make sure you have saved any unsaved changes before signing out.
      </p>
      <div className="mt-6 grid grid-cols-1 gap-3 border-t border-slate-100 pt-5 min-[360px]:grid-cols-2">
        <button
          type="button"
          data-sign-out-cancel
          onClick={() => dialogRef.current?.close()}
          className="lm-btn-secondary min-h-11 w-full justify-center"
        >
          Stay signed in
        </button>
        <button
          type="button"
          onClick={onConfirm}
          className="lm-btn-danger min-h-11 w-full justify-center"
        >
          <LogOut aria-hidden="true" className="h-4 w-4" />
          Sign out
        </button>
      </div>
    </dialog>
  );
}

export default function Layout() {
  const {
    user,
    isAdmin,
    logout,
  } = useAuth();

  const location = useLocation();
  const navigationType = useNavigationType();
  const isChat = location.pathname === "/chat";
  const [conversationHost, setConversationHost] = useState(null);
  const rememberedConversation = useRef(null);
  const scrollPositions = useRef(new Map());
  const previousLocation = useRef(null);
  const contentRef = useRef(null);

  useLayoutEffect(() => {
    const previous = previousLocation.current;
    previousLocation.current = location;
    if (previous && previous.pathname === location.pathname && !location.hash && navigationType !== "POP") return;
    const position = navigationType === "POP" ? scrollPositions.current.get(location.key) || 0 : 0;
    const restore = () => {
      if (location.hash) {
        let id;
        try { id = decodeURIComponent(location.hash.slice(1)); } catch { return; }
        const target = document.getElementById(id);
        if (target) { target.scrollIntoView({ behavior: "instant" }); return; }
      }
      window.scrollTo({ top: position, behavior: "instant" });
    };
    restore();
    if (previous && previous.pathname !== location.pathname && !location.hash) contentRef.current?.focus({ preventScroll: true });
    const frame = requestAnimationFrame(restore);
    return () => cancelAnimationFrame(frame);
  }, [location, navigationType]);

  useEffect(() => {
    const record = () => {
      scrollPositions.current.set(location.key, window.scrollY);
      if (scrollPositions.current.size > 100) scrollPositions.current.delete(scrollPositions.current.keys().next().value);
    };
    window.addEventListener("scroll", record, { passive: true });
    return () => window.removeEventListener("scroll", record);
  }, [location.key]);


  const [collapsed, setCollapsed] = useState(false);
  const [mobileOpen, setMobileOpen] = useState(false);

  const menuButton = useRef(null);
  const closeButton = useRef(null);
  const sidebar = useRef(null);
  const signOutDialog = useRef(null);

  const title =
    PAGE_TITLES[location.pathname] ||
    "Workspace";

  const initials = (
    user?.full_name ||
    user?.email ||
    "User"
  )
    .trim()
    .split(/\s+/)
    .slice(0, 2)
    .map((part) => part[0]?.toUpperCase())
    .join("");


  useEffect(() => {
    if (!mobileOpen) {
      return;
    }

    closeButton.current?.focus();

    function onKeyDown(event) {
      // The native modal owns keyboard navigation while it is open.
      if (signOutDialog.current?.open || event.defaultPrevented) return;
      if (event.key === "Escape") {
        setMobileOpen(false);
        menuButton.current?.focus();
      }

      if (event.key === "Tab") {
        const focusable = Array.from(
          sidebar.current?.querySelectorAll(
            'a[href], button:not([disabled]), input:not([disabled]), select:not([disabled]), textarea:not([disabled])'
          ) || []
        ).filter(
          (element) => element.getClientRects().length > 0
        );

        const first = focusable[0];
        const last = focusable[focusable.length - 1];

        if (
          event.shiftKey &&
          document.activeElement === first
        ) {
          event.preventDefault();
          last?.focus();
        } else if (
          !event.shiftKey &&
          document.activeElement === last
        ) {
          event.preventDefault();
          first?.focus();
        }
      }
    }

    const previousOverflow =
      document.body.style.overflow;

    document.body.style.overflow = "hidden";

    window.addEventListener(
      "keydown",
      onKeyDown
    );

    return () => {
      document.body.style.overflow =
        previousOverflow;

      window.removeEventListener(
        "keydown",
        onKeyDown
      );
    };
  }, [mobileOpen]);

  useEffect(() => {
    const media = window.matchMedia(
      "(min-width: 1024px)"
    );

    function onResize(event) {
      if (event.matches) {
        setMobileOpen(false);
      }
    }

    media.addEventListener("change", onResize);

    return () => {
      media.removeEventListener(
        "change",
        onResize
      );
    };
  }, []);

  function closeNavigation(to) {
    setMobileOpen(false);
    if (to === "/chat") setCollapsed(false);
  }


  return (
    <div className={`lm-app-shell ${isChat ? "lm-app-shell-chat" : ""}`}>
      <SignOutDialog
        dialogRef={signOutDialog}
        name={user?.full_name?.trim()}
        onConfirm={() => {
          signOutDialog.current?.close();
          logout();
        }}
      />
      <a
        href="#main-content"
        className="sr-only focus:not-sr-only focus:fixed focus:left-4 focus:top-4 focus:z-[100] lm-btn-primary"
      >
        Skip to content
      </a>

      {mobileOpen && (
        <button
          type="button"
          aria-label="Close navigation"
          onClick={closeNavigation}
          className="fixed inset-0 z-40 bg-black/60 backdrop-blur-sm lg:hidden"
        />
      )}

      <aside
        ref={sidebar}
        id="main-navigation"
        className={[
          "fixed inset-y-0 left-0 z-50",
          "flex w-[272px] flex-col bg-[#142019]",
          "text-white shadow-2xl",
          "transition-[width,transform,visibility] duration-300",
          "lg:sticky lg:top-0 lg:h-screen",
          "lg:visible lg:translate-x-0",
          collapsed
            ? "lg:w-[84px]"
            : "lg:w-[272px]",
          mobileOpen
            ? "visible translate-x-0"
            : "invisible -translate-x-full",
        ].join(" ")}
      >
        <div className="flex h-[84px] shrink-0 items-center gap-3 border-b border-white/10 px-4">
          <NavLink
            to="/"
            onClick={closeNavigation}
            className="flex min-w-0 flex-1 items-center gap-3"
            aria-label="LegalMind dashboard"
          >
            <div className="grid h-11 w-11 shrink-0 place-items-center rounded-2xl bg-[#b8ff5d] text-black shadow-lg shadow-orange-500/20">
              <Scale className="h-6 w-6" />
            </div>

            <div
              className={
                collapsed
                  ? "min-w-0 lg:hidden"
                  : "min-w-0"
              }
            >
              <div className="text-xl font-black tracking-tight">
                Legal<span className="text-[#b8ff5d]">Mind</span>
              </div>

              <div className="mt-0.5 text-[9px] font-semibold uppercase tracking-widest text-zinc-400">
                Legal intelligence
              </div>
            </div>
          </NavLink>

          <button
            ref={closeButton}
            type="button"
            onClick={closeNavigation}
            aria-label="Close menu"
            className="rounded-lg p-2 text-zinc-400 hover:bg-white/10 lg:hidden"
          >
            <X className="h-5 w-5" />
          </button>
        </div>

        <nav
          aria-label="Main navigation"
          className="lm-navigation-scroll flex-1 min-h-0 space-y-3 overflow-y-auto px-3 pb-4"
        >
          <div className="hidden lg:flex justify-end pt-3">
            <button
              type="button"
              onClick={() =>
                setCollapsed((value) => !value)
              }
              aria-label={
                collapsed
                  ? "Expand sidebar"
                  : "Collapse sidebar"
              }
              aria-expanded={!collapsed}
              className="grid h-8 w-8 place-items-center rounded-lg border border-white/10 text-zinc-400 transition-colors hover:border-orange-500 hover:text-orange-500"
            >
              {collapsed ? (
                <ChevronRight className="h-4 w-4" />
              ) : (
                <ChevronLeft className="h-4 w-4" />
              )}
            </button>
          </div>

          <NavigationGroup
            conversationSlot={isChat && (!collapsed || mobileOpen) ? <div ref={setConversationHost} className="lm-conversation-slot" /> : null}
            title="Workspace"
            items={WORKSPACE}
            collapsed={collapsed && !mobileOpen}
            onNavigate={closeNavigation}
          />

          {isAdmin && (
            <NavigationGroup
              title="Administration"
              items={ADMINISTRATION}
              collapsed={collapsed && !mobileOpen}
              onNavigate={closeNavigation}
            />
          )}
        </nav>

        <div className="shrink-0 border-t border-white/10 p-3">
          <div className="flex items-center gap-3 rounded-2xl bg-white/5 p-3">
            <div className="grid h-10 w-10 shrink-0 place-items-center rounded-xl bg-gradient-to-br from-orange-400 to-[#b8ff5d] text-sm font-black text-black">
              {initials}
            </div>

            <div
              className={
                collapsed
                  ? "min-w-0 lg:hidden"
                  : "min-w-0"
              }
            >
              <div className="truncate text-sm font-semibold">
                {user?.full_name || "LegalMind user"}
              </div>

              <div className="truncate text-[11px] text-zinc-400">
                {isAdmin
                  ? "Administrator"
                  : "Standard user"}
              </div>
            </div>
          </div>

          <button
            type="button"
            onClick={() => { const dialog = signOutDialog.current; if (dialog && !dialog.open) { dialog.showModal(); dialog.querySelector("[data-sign-out-cancel]")?.focus(); } }}
            aria-haspopup="dialog"
            aria-label="Sign out"
            title="Sign out"
            className="mt-3 flex w-full items-center justify-center gap-2 rounded-xl border border-white/10 py-3 text-xs font-semibold text-zinc-300 transition-colors hover:border-red-500/30 hover:bg-red-500/10 hover:text-red-300"
          >
            <LogOut className="h-4 w-4 shrink-0" />

            <span
              className={
                collapsed ? "lg:hidden" : ""
              }
            >
              Sign out
            </span>
          </button>
        </div>
      </aside>

      <div className="lm-workspace">
        <header className="lm-workspace-header sticky top-0 z-30 flex h-[64px] shrink-0 items-center justify-between gap-3 border-b border-slate-200/80 bg-white/95 px-4 backdrop-blur-xl sm:px-7">
          <div className="flex min-w-0 items-center gap-3">
            <button
              ref={menuButton}
              type="button"
              onClick={() => setMobileOpen(true)}
              aria-label="Open navigation"
              aria-controls="main-navigation"
              aria-expanded={mobileOpen}
              className="grid h-10 w-10 shrink-0 place-items-center rounded-xl border border-slate-200 text-slate-700 lg:hidden"
            >
              <Menu className="h-5 w-5" />
            </button>

            <div className="min-w-0">
              <div className="hidden text-[11px] font-medium text-slate-500 sm:block">
                LegalMind / Workspace
              </div>

              <h1 className="truncate text-base font-extrabold text-zinc-950 sm:text-lg">
                {title}
              </h1>
            </div>
          </div>

          <div className="flex shrink-0 items-center gap-3">
            

            <span className="hidden items-center gap-1.5 rounded-full border border-slate-200 px-3 py-1.5 text-[11px] font-bold text-slate-700 sm:inline-flex">
              {isAdmin ? (
                <ShieldCheck className="h-3.5 w-3.5 text-orange-600" />
              ) : (
                <Lock className="h-3.5 w-3.5 text-slate-500" />
              )}

              {isAdmin ? "Admin" : "User"}
            </span>

            <div
              title={user?.full_name || "Account"}
              className="grid h-10 w-10 place-items-center rounded-xl bg-black text-xs font-bold text-white"
            >
              {initials}
            </div>
          </div>
        </header>

        <main
          id="main-content"
          ref={contentRef}
          tabIndex={-1}
          className={isChat ? "lm-main lm-main-chat" : "lm-main"}
        >
          <div
            key={location.pathname}
            className={isChat ? "lm-chat-outlet" : "animate-page-in"}
          >
            <Outlet context={{ conversationHost, rememberedConversation, closeNavigation, openConversationNavigation: () => { setCollapsed(false); if (window.matchMedia("(max-width: 1023px)").matches) setMobileOpen(true); } }} />
          </div>

          {!isChat && <footer className="lm-workspace-footer mt-auto flex flex-wrap items-center justify-between gap-3 border-t border-slate-200 pt-5 text-xs text-slate-500">
            <span>
              © {new Date().getFullYear()} LegalMind
            </span>

            <span>
              AI-assisted legal intelligence · Human oversight
            </span>
          </footer>}
        </main>
      </div>
    </div>
  );
}
