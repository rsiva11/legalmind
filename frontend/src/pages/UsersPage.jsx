
import {
  useCallback,
  useEffect,
  useMemo,
  useRef,
  useState,
} from "react";

import {
  AlertCircle,
  AlertTriangle,
  CheckCircle2,
  ChevronLeft,
  ChevronRight,
  Clock3,
  Eye,
  EyeOff,
  KeyRound,
  LockKeyhole,
  Mail,
  RefreshCw,
  Search,
  Settings2,
  Shield,
  ShieldCheck,
  UserCheck,
  Users,
  UserX,
  X,
} from "lucide-react";

import {
  listUsers,
  createUser,
  resetUserPassword,
  deleteUser,
  updateUserRole,
} from "../api/governance";

import { useAuth } from "../context/AuthContext";

const PAGE_SIZE = 12;

const VALID_ROLES = new Set([
  "admin",
  "user",
]);

function formatDate(value) {
  if (!value) return "—";

  const date = new Date(value);

  return Number.isNaN(date.getTime())
    ? "—"
    : date.toLocaleString("en-IN");
}

function initials(user) {
  return String(
    user.full_name || user.email || "User"
  )
    .trim()
    .split(/\s+/)
    .slice(0, 2)
    .map((part) => part[0]?.toUpperCase())
    .join("") || "U";
}

function validateAccounts(response) {
  if (
    !Array.isArray(response) ||
    response.some(
      (account) =>
        !account ||
        typeof account.user_id !== "string" ||
        !VALID_ROLES.has(account.role) ||
        typeof account.is_active !== "boolean"
    )
  ) {
    throw new Error(
      "Unexpected account data. Verify the backend role migration."
    );
  }

  return response;
}

function EmptyState({
  icon: Icon = Users,
  title,
  description,
}) {
  return (
    <div className="flex min-h-[220px] flex-col items-center justify-center p-8 text-center">
      <div className="grid h-14 w-14 place-items-center rounded-2xl bg-orange-50 text-orange-500">
        <Icon className="h-7 w-7" />
      </div>

      <h3 className="mt-4 text-sm font-extrabold">
        {title}
      </h3>

      <p className="mt-2 max-w-sm text-xs leading-6 text-slate-500">
        {description}
      </p>
    </div>
  );
}

function MetricCard({
  icon: Icon,
  title,
  value,
  description,
  color,
}) {
  return (
    <article className="lm-card-hover relative overflow-hidden p-5">
      <div
        aria-hidden="true"
        className="pointer-events-none absolute -right-8 -top-8 h-24 w-24 rounded-full opacity-10 blur-2xl"
        style={{ backgroundColor: color }}
      />

      <div
        className="grid h-11 w-11 place-items-center rounded-xl"
        style={{
          color,
          backgroundColor: `${color}15`,
        }}
      >
        <Icon className="h-5 w-5" />
      </div>

      <p className="mt-4 text-3xl font-black tabular-nums">
        {value ?? "—"}
      </p>

      <h3 className="mt-2 text-xs font-extrabold">
        {title}
      </h3>

      <p className="mt-2 text-[11px] leading-5 text-slate-500">
        {description}
      </p>
    </article>
  );
}

function Avatar({ account, large = false }) {
  const admin = account.role === "admin";

  return (
    <div
      aria-hidden="true"
      className={`grid shrink-0 place-items-center font-black ${
        large
          ? "h-14 w-14 rounded-2xl text-lg"
          : "h-11 w-11 rounded-xl text-sm"
      } ${
        admin
          ? "bg-zinc-950 text-orange-400"
          : "bg-orange-50 text-orange-600"
      }`}
    >
      {initials(account)}
    </div>
  );
}

function RoleBadge({ role }) {
  const admin = role === "admin";

  return (
    <span
      className={`inline-flex items-center gap-1.5 rounded-lg px-2.5 py-1.5 text-[10px] font-bold ${
        admin
          ? "bg-zinc-950 text-orange-300"
          : "bg-slate-100 text-slate-600"
      }`}
    >
      {admin ? (
        <ShieldCheck className="h-3.5 w-3.5" />
      ) : (
        <Users className="h-3.5 w-3.5" />
      )}

      {admin ? "Administrator" : "User"}
    </span>
  );
}

function StatusBadge({ active }) {
  return (
    <span
      className={`inline-flex items-center gap-1.5 rounded-full px-2.5 py-1 text-[10px] font-bold ${
        active
          ? "bg-emerald-50 text-emerald-700"
          : "bg-slate-100 text-slate-500"
      }`}
    >
      <span
        className={`h-1.5 w-1.5 rounded-full ${
          active
            ? "bg-emerald-500"
            : "bg-slate-400"
        }`}
      />

      {active ? "Active" : "Inactive"}
    </span>
  );
}

function UserHero() {
  return (
    <section className="relative isolate overflow-hidden rounded-[28px] border border-zinc-800 bg-[#142019] p-6 text-white shadow-xl sm:p-8">
      <div
        aria-hidden="true"
        className="pointer-events-none absolute -right-24 -top-24 -z-10 h-96 w-96 rounded-full bg-orange-500/15 blur-[100px]"
      />

      <div className="flex flex-wrap items-center justify-between gap-6">
        <div>
          <p className="text-[10px] font-black uppercase tracking-[0.2em] text-orange-400">
            Identity and access management
          </p>

          <h2 className="mt-4 text-3xl font-black tracking-tight">
            Manage account access.
          </h2>

          <p className="mt-4 max-w-xl text-sm leading-7 text-zinc-400">
            Manage registered accounts,
            administrative privileges and
            activation status through a
            centralized access workspace.
          </p>

          <div className="mt-6 inline-flex items-center gap-2 rounded-xl border border-orange-500/20 bg-orange-500/10 px-4 py-3 text-xs font-bold text-orange-300">
            <LockKeyhole className="h-4 w-4" />
            Administrator access only
          </div>
        </div>

        <div className="motion-safe:animate-float-slow grid h-24 w-24 place-items-center rounded-[28px] border border-orange-500/30 bg-orange-500/10 text-orange-400">
          <Users className="h-12 w-12" />
        </div>
      </div>
    </section>
  );
}

function RoleGuide() {
  return (
    <section className="grid gap-4 lg:grid-cols-2">
      <article className="lm-card p-5">
        <div className="flex items-center gap-3">
          <div className="grid h-11 w-11 place-items-center rounded-xl bg-orange-50 text-orange-500">
            <Users className="h-5 w-5" />
          </div>

          <div>
            <h3 className="text-sm font-extrabold">
              Standard user
            </h3>

            <p className="mt-1 text-xs text-slate-500">
              Core application capabilities
            </p>
          </div>
        </div>

        <ul className="mt-5 space-y-3 text-xs text-slate-600">
          {[
            "Upload and manage permitted documents",
            "Run contract analysis and access released reports",
            "Use document Q&A and legal assistance",
            "Manage private conversation history",
          ].map((item) => (
            <li
              key={item}
              className="flex items-start gap-2"
            >
              <CheckCircle2 className="h-4 w-4 shrink-0 text-emerald-500" />
              {item}
            </li>
          ))}
        </ul>
      </article>

      <article className="lm-card p-5">
        <div className="flex items-center gap-3">
          <div className="grid h-11 w-11 place-items-center rounded-xl bg-black text-orange-400">
            <ShieldCheck className="h-5 w-5" />
          </div>

          <div>
            <h3 className="text-sm font-extrabold">
              Administrator
            </h3>

            <p className="mt-1 text-xs text-slate-500">
              Core capabilities and privileged oversight
            </p>
          </div>
        </div>

        <ul className="mt-5 space-y-3 text-xs text-slate-600">
          {[
            "All standard user application features",
            "Human review and release governance",
            "Audit, observability and cost analytics",
            "User access and role administration",
          ].map((item) => (
            <li
              key={item}
              className="flex items-start gap-2"
            >
              <CheckCircle2 className="h-4 w-4 shrink-0 text-emerald-500" />
              {item}
            </li>
          ))}
        </ul>
      </article>
    </section>
  );
}

function AccountDialog({
  account,
  onClose,
  onSave,
  saving,
  error,
}) {
  const dialogRef = useRef(null);

  const [role, setRole] = useState(
    account.role
  );

  const [active, setActive] = useState(
    account.is_active
  );

  const [confirmed, setConfirmed] =
    useState(false);

  const changed =
    role !== account.role ||
    active !== account.is_active;

  const privilegeChange =
    role !== account.role;

  const activationChange =
    active !== account.is_active;

  useEffect(() => {
    const dialog = dialogRef.current;

    if (dialog && !dialog.open) {
      dialog.showModal();
    }

    return () => {
      if (dialog?.open) {
        dialog.close();
      }
    };
  }, []);

  function submit(event) {
    event.preventDefault();

    if (
      saving ||
      !changed ||
      !confirmed ||
      !VALID_ROLES.has(role)
    ) {
      return;
    }

    onSave({
      role,
      is_active: active,
    });
  }

  return (
    <dialog
      ref={dialogRef}
      aria-labelledby="account-dialog-title"
      onCancel={(event) => {
        event.preventDefault();

        if (!saving) onClose();
      }}
      className="m-auto max-h-[90dvh] w-[calc(100%-2rem)] max-w-lg overflow-y-auto rounded-[24px] border border-slate-200 bg-white p-0 shadow-2xl backdrop:bg-black/60 backdrop:backdrop-blur-sm"
    >
      <form onSubmit={submit}>
        <header className="flex items-start justify-between gap-4 border-b border-slate-100 p-6">
          <div>
            <p className="lm-eyebrow">
              Access administration
            </p>

            <h2
              id="account-dialog-title"
              className="mt-2 text-xl font-black"
            >
              Manage account
            </h2>
          </div>

          <button
            type="button"
            disabled={saving}
            onClick={onClose}
            aria-label="Close account dialog"
            className="rounded-xl p-2 text-slate-500 hover:bg-slate-100 disabled:opacity-50"
          >
            <X className="h-5 w-5" />
          </button>
        </header>

        <div className="space-y-5 p-6">
          <div className="flex items-center gap-3 rounded-2xl border border-slate-200 bg-slate-50 p-4">
            <Avatar account={account} large />

            <div className="min-w-0">
              <p className="break-words text-sm font-extrabold">
                {account.full_name || "Unnamed account"}
              </p>

              <p className="mt-2 break-all text-xs text-slate-500">
                {account.email || "—"}
              </p>

              <div className="mt-3 flex flex-wrap gap-2">
                <RoleBadge role={account.role} />

                <StatusBadge
                  active={account.is_active}
                />
              </div>
            </div>
          </div>

          <fieldset disabled={saving}>
            <legend className="lm-label">
              Application role
            </legend>

            <div className="mt-3 grid gap-3 sm:grid-cols-2">
              {[
                {
                  value: "user",
                  label: "Standard user",
                  icon: Users,
                },
                {
                  value: "admin",
                  label: "Administrator",
                  icon: ShieldCheck,
                },
              ].map((option) => {
                const Icon = option.icon;

                return (
                  <label
                    key={option.value}
                    className={`flex cursor-pointer items-center gap-3 rounded-xl border p-4 transition-colors ${
                      role === option.value
                        ? "border-orange-400 bg-orange-50"
                        : "border-slate-200 hover:border-orange-200"
                    }`}
                  >
                    <input
                      type="radio"
                      name="account-role"
                      value={option.value}
                      checked={role === option.value}
                      onChange={() => {
                        setRole(option.value);
                        setConfirmed(false);
                      }}
                      className="accent-orange-500"
                    />

                    <Icon className="h-4 w-4 shrink-0 text-orange-500" />

                    <span className="text-xs font-bold">
                      {option.label}
                    </span>
                  </label>
                );
              })}
            </div>
          </fieldset>

          <fieldset disabled={saving}>
            <legend className="lm-label">
              Account status
            </legend>

            <div className="mt-3 grid grid-cols-2 gap-3">
              {[
                [true, "Active"],
                [false, "Inactive"],
              ].map(([value, label]) => (
                <label
                  key={label}
                  className={`flex cursor-pointer items-center gap-3 rounded-xl border p-4 ${
                    active === value
                      ? "border-orange-400 bg-orange-50"
                      : "border-slate-200"
                  }`}
                >
                  <input
                    type="radio"
                    name="account-status"
                    checked={active === value}
                    onChange={() => {
                      setActive(value);
                      setConfirmed(false);
                    }}
                    className="accent-orange-500"
                  />

                  <span className="text-xs font-bold">
                    {label}
                  </span>
                </label>
              ))}
            </div>
          </fieldset>

          {changed && (
            <div className="rounded-xl border border-amber-200 bg-amber-50 p-4">
              <div className="flex items-center gap-2 text-xs font-extrabold text-amber-900">
                <AlertTriangle className="h-4 w-4" />
                Confirm access changes
              </div>

              <div className="mt-3 space-y-2 text-xs leading-6 text-amber-800">
                {privilegeChange && (
                  <p>
                    Role: {account.role} → {role}.
                    {" "}
                    {role === "admin"
                      ? "This grants administrative privileges."
                      : "This removes administrative privileges."}
                  </p>
                )}

                {activationChange && (
                  <p>
                    Status:{" "}
                    {account.is_active
                      ? "Active"
                      : "Inactive"}
                    {" → "}
                    {active ? "Active" : "Inactive"}.
                    {" "}
                    {!active
                      ? "The account will lose authorized application access."
                      : "The account will regain access according to its assigned role."}
                  </p>
                )}
              </div>

              <label className="mt-4 flex cursor-pointer items-start gap-3 text-xs font-semibold leading-5 text-amber-900">
                <input
                  type="checkbox"
                  checked={confirmed}
                  disabled={saving}
                  onChange={(event) =>
                    setConfirmed(event.target.checked)
                  }
                  className="mt-0.5 accent-orange-500"
                />

                I confirm these account access changes.
              </label>
            </div>
          )}

          {error && (
            <div
              role="alert"
              className="flex items-start gap-2 rounded-xl border border-red-200 bg-red-50 p-3 text-xs leading-6 text-red-700"
            >
              <AlertCircle className="mt-1 h-4 w-4 shrink-0" />

              <p className="break-words">
                {error}
              </p>
            </div>
          )}
        </div>

        <footer className="flex flex-wrap justify-end gap-3 border-t border-slate-100 bg-slate-50 p-5">
          <button
            type="button"
            disabled={saving}
            onClick={onClose}
            className="lm-btn-secondary"
          >
            Cancel
          </button>

          <button
            type="submit"
            disabled={
              saving ||
              !changed ||
              !confirmed
            }
            className="lm-btn-primary"
          >
            {saving ? (
              <RefreshCw className="h-4 w-4 animate-spin" />
            ) : (
              <ShieldCheck className="h-4 w-4" />
            )}

            {saving
              ? "Saving changes..."
              : "Save access changes"}
          </button>
        </footer>
      </form>
    </dialog>
  );
}

function PasswordField({ id, label, value, onChange }) {
  const [visible, setVisible] = useState(false);
  const Icon = visible ? EyeOff : Eye;

  return (
    <div>
      <label htmlFor={id} className="block text-sm font-semibold">
        {label}
      </label>
      <div className="relative mt-1">
        <input
          id={id}
          className="lm-input w-full"
          style={{ paddingRight: "3rem" }}
          type={visible ? "text" : "password"}
          autoComplete="new-password"
          required
          minLength={8}
          maxLength={72}
          value={value}
          onChange={(event) => onChange(event.target.value)}
        />
        <button
          type="button"
          aria-label={`${visible ? "Hide" : "Show"} ${label.toLowerCase()}`}
          aria-controls={id}
          aria-pressed={visible}
          onClick={() => setVisible((current) => !current)}
          className="absolute right-2 top-1/2 grid h-10 w-10 -translate-y-1/2 place-items-center rounded-lg text-slate-500 transition-colors hover:bg-slate-100 hover:text-slate-900 focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-slate-600 disabled:opacity-50"
        >
          <Icon aria-hidden="true" className="h-5 w-5" />
        </button>
      </div>
    </div>
  );
}

function AccountActionDialog({ action, account, onClose, onComplete }) {
  const dialog = useRef(null);
  const lock = useRef(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [name, setName] = useState("");
  const [email, setEmail] = useState("");
  const [role, setRole] = useState("user");
  const [password, setPassword] = useState("");
  const [confirmation, setConfirmation] = useState("");
  const creating = action === "create";
  const deleting = action === "delete";
  const title = creating ? "Create new user" : deleting ? "Delete account" : "Reset password";

  useEffect(() => {
    const element = dialog.current;
    if (element && !element.open) element.showModal();
    return () => { if (element?.open) element.close(); };
  }, []);

  async function submit(event) {
    event.preventDefault();
    if (lock.current) return;
    setError("");
    if (deleting ? confirmation !== account.email :
        password.length < 8 || new TextEncoder().encode(password).length > 72 ||
        password !== confirmation) {
      setError(deleting ? "Enter the account email exactly to confirm deletion." :
        "Passwords must match and contain at least 8 characters and at most 72 UTF-8 bytes.");
      return;
    }
    lock.current = true;
    setBusy(true);
    try {
      if (creating) await createUser({ full_name: name.trim(), email: email.trim(), role, password });
      else if (deleting) await deleteUser(account.user_id);
      else await resetUserPassword(account.user_id, password);
      setPassword("");
      setConfirmation("");
      onComplete(creating ? "New user created." : deleting ? "Account deleted." : "Password reset. Previous sessions are no longer valid.");
    } catch (err) {
      setError(err?.message || "The request could not be completed.");
    } finally {
      lock.current = false;
      setBusy(false);
    }
  }

  return (
    <dialog ref={dialog} aria-labelledby="account-action-title"
      onCancel={(event) => { event.preventDefault(); if (!lock.current) onClose(); }}
      className="m-auto max-h-[90vh] w-[calc(100%-2rem)] max-w-lg overflow-auto rounded-2xl border border-slate-200 bg-white p-6 text-slate-900 shadow-xl backdrop:bg-black/50">
      <h2 id="account-action-title" className="text-xl font-bold">{title}</h2>
      <p className="mt-2 text-sm text-slate-600">
        {creating ? "Set up an account and select its access level." :
          deleting ? `Permanently remove sign-in access for ${account.email}. Existing documents and audit records are retained.` :
          `Set a new password for ${account.email}. Existing sessions will be invalidated.`}
      </p>
      {error && <p role="alert" className="mt-4 rounded-lg bg-red-50 p-3 text-sm text-red-700">{error}</p>}
      <form onSubmit={submit} className="mt-5 space-y-4" aria-busy={busy}>
        <fieldset disabled={busy} className="space-y-4">
          {creating && <>
            <label className="block text-sm font-semibold">Full name
              <input className="lm-input mt-1 w-full" autoComplete="off" required maxLength={120} value={name} onChange={(e) => setName(e.target.value)} />
            </label>
            <label className="block text-sm font-semibold">Email address
              <input className="lm-input mt-1 w-full" type="email" autoComplete="off" required maxLength={254} value={email} onChange={(e) => setEmail(e.target.value)} />
            </label>
            <label className="block text-sm font-semibold">Account role
              <select className="lm-input mt-1 w-full" value={role} onChange={(e) => setRole(e.target.value)}>
                <option value="user">Standard user</option><option value="admin">Administrator</option>
              </select>
            </label>
          </>}
          {deleting ? (
            <label className="block text-sm font-semibold">
              Type the account email to confirm
              <input className="lm-input mt-1 w-full" type="email" autoComplete="off" required value={confirmation} onChange={(e) => setConfirmation(e.target.value)} />
            </label>
          ) : (
            <>
              <PasswordField
                id="account-new-password"
                label="New password"
                value={password}
                onChange={setPassword}
              />
              <PasswordField
                id="account-confirm-password"
                label="Confirm password"
                value={confirmation}
                onChange={setConfirmation}
              />
            </>
          )}
        </fieldset>
        <div className="flex flex-wrap justify-end gap-2">
          <button type="button" disabled={busy} onClick={onClose} className="lm-btn-secondary">Cancel</button>
          <button type="submit" disabled={busy} className={deleting ? "lm-btn-danger" : "lm-btn-primary"}>{busy ? "Saving..." : title}</button>
        </div>
      </form>
    </dialog>
  );
}

function UserWorkspace({ currentUser }) {
  const [accountAction, setAccountAction] = useState(null);
  const [accounts, setAccounts] =
    useState(null);

  const [query, setQuery] = useState("");
  const [roleFilter, setRoleFilter] =
    useState("all");

  const [statusFilter, setStatusFilter] =
    useState("all");

  const [page, setPage] = useState(1);

  const [loading, setLoading] =
    useState(true);

  const [saving, setSaving] =
    useState(false);

  const [selected, setSelected] =
    useState(null);

  const [error, setError] = useState("");
  const [saveError, setSaveError] =
    useState("");

  const [success, setSuccess] =
    useState("");

  const [updatedAt, setUpdatedAt] =
    useState(null);

  const mounted = useRef(false);
  const generation = useRef(0);
  const loadLock = useRef(false);
  const saveLock = useRef(false);

  const refresh = useCallback(async () => {
    if (
      loadLock.current ||
      saveLock.current
    ) {
      return;
    }

    loadLock.current = true;

    const current = ++generation.current;

    setLoading(true);
    setError("");
    setSuccess("");

    try {
      const response = validateAccounts(
        await listUsers()
      );

      if (
        !mounted.current ||
        current !== generation.current
      ) {
        return;
      }

      setAccounts(response);
      setUpdatedAt(new Date());
      setPage(1);
    } catch (err) {
      if (
        mounted.current &&
        current === generation.current
      ) {
        setAccounts(null);

        setError(
          typeof err?.message === "string"
            ? err.message
            : "Unable to retrieve registered accounts."
        );
      }
    } finally {
      if (current === generation.current) {
        loadLock.current = false;

        if (mounted.current) {
          setLoading(false);
        }
      }
    }
  }, []);

  useEffect(() => {
    mounted.current = true;
    loadLock.current = false;

    refresh();

    return () => {
      mounted.current = false;
      generation.current += 1;
      loadLock.current = false;
    };
  }, [refresh]);

  const records = useMemo(
    () => accounts || [],
    [accounts]
  );

  const stats = useMemo(() => {
    if (accounts === null) return null;

    return {
      total: records.length,

      active: records.filter(
        (account) => account.is_active
      ).length,

      inactive: records.filter(
        (account) => !account.is_active
      ).length,

      admins: records.filter(
        (account) => account.role === "admin"
      ).length,
    };
  }, [accounts, records]);

  const filtered = useMemo(() => {
    const search = query.trim().toLowerCase();

    return records
      .filter((account) => {
        const matchesSearch =
          !search ||
          [
            account.full_name,
            account.email,
            account.user_id,
          ]
            .join(" ")
            .toLowerCase()
            .includes(search);

        const matchesRole =
          roleFilter === "all" ||
          account.role === roleFilter;

        const matchesStatus =
          statusFilter === "all" ||
          account.is_active ===
            (statusFilter === "active");

        return (
          matchesSearch &&
          matchesRole &&
          matchesStatus
        );
      })
      .sort((left, right) => {
        const leftSelf =
          left.user_id === currentUser.user_id;

        const rightSelf =
          right.user_id === currentUser.user_id;

        if (leftSelf !== rightSelf) {
          return leftSelf ? -1 : 1;
        }

        return String(
          left.full_name || left.email || ""
        ).localeCompare(
          String(
            right.full_name || right.email || ""
          )
        );
      });
  }, [
    records,
    query,
    roleFilter,
    statusFilter,
    currentUser.user_id,
  ]);

  const totalPages = Math.max(
    1,
    Math.ceil(filtered.length / PAGE_SIZE)
  );

  const currentPage = Math.min(
    page,
    totalPages
  );

  const start = (currentPage - 1) * PAGE_SIZE;

  const visible = filtered.slice(
    start,
    start + PAGE_SIZE
  );

  function openAccount(account) {
    if (
      !currentUser.user_id ||
      account.user_id === currentUser.user_id ||
      saving ||
      loading
    ) {
      return;
    }

    setSuccess("");
    setSaveError("");
    setSelected(account);
  }

  function closeAccount() {
    if (saveLock.current) return;

    setSelected(null);
    setSaveError("");
  }

  async function saveAccount(changes) {
    if (
      !selected ||
      !currentUser.user_id ||
      selected.user_id === currentUser.user_id ||
      !VALID_ROLES.has(changes.role) ||
      typeof changes.is_active !== "boolean" ||
      saveLock.current ||
      loadLock.current
    ) {
      return;
    }

    const targetId = selected.user_id;
    const current = generation.current;

    saveLock.current = true;

    setSaving(true);
    setSaveError("");
    setSuccess("");

    try {
      const response = await updateUserRole(
        targetId,
        changes
      );

      const [updated] = validateAccounts([
        response,
      ]);

      if (
        updated.user_id !== targetId ||
        updated.role !== changes.role ||
        updated.is_active !== changes.is_active
      ) {
        throw new Error(
          "The returned account does not match the requested changes. Refresh before retrying."
        );
      }

      if (
        !mounted.current ||
        current !== generation.current
      ) {
        return;
      }

      setAccounts((previous) =>
        previous?.map((account) =>
          account.user_id === targetId
            ? updated
            : account
        ) || null
      );

      setSelected(null);

      setSuccess(
        `Access settings updated for ${
          updated.full_name ||
          updated.email ||
          "the selected account"
        }.`
      );
    } catch (err) {
      if (
        mounted.current &&
        current === generation.current
      ) {
        setSaveError(
          `${
            typeof err?.message === "string"
              ? err.message
              : "Unable to update account access."
          } Verify the current account state before retrying.`
        );
      }
    } finally {
      saveLock.current = false;

      if (
        mounted.current &&
        current === generation.current
      ) {
        setSaving(false);
      }
    }
  }

  return (
    <div className="space-y-6">
      <header className="flex flex-wrap items-end justify-between gap-4">
        <div>
          <p className="lm-eyebrow">
            Administrative control center
          </p>

          <h1 className="lm-page-title mt-2">
            User management
          </h1>

          <p className="lm-page-description">
            Create accounts, reset passwords and manage who can access LegalMind.
          </p>
        </div>

        <div className="flex flex-wrap gap-2">
        <button type="button" className="lm-btn-primary" disabled={loading || saving || Boolean(selected) || Boolean(accountAction)} onClick={() => setAccountAction({ action: "create" })}>
          Create new user
        </button>
        <button
          type="button"
          disabled={
            loading ||
            saving ||
            Boolean(selected) || Boolean(accountAction)
          }
          onClick={refresh}
          className="lm-btn-secondary"
        >
          <RefreshCw
            className={`h-4 w-4 ${
              loading ? "animate-spin" : ""
            }`}
          />

          Refresh accounts
        </button>
        </div>
      </header>

      <p className="flex items-center gap-2 text-xs text-slate-500">
        <Clock3 className="h-4 w-4" />
        Last retrieved: {formatDate(updatedAt)}
      </p>

      <UserHero />

      {error && (
        <div
          role="alert"
          className="flex items-start gap-3 rounded-xl border border-red-200 bg-red-50 p-4 text-sm text-red-700"
        >
          <AlertCircle className="mt-0.5 h-5 w-5 shrink-0" />

          <p className="break-words">
            {error}
          </p>
        </div>
      )}

      {success && (
        <div
          role="status"
          className="flex items-start gap-3 rounded-xl border border-emerald-200 bg-emerald-50 p-4 text-sm text-emerald-800"
        >
          <CheckCircle2 className="mt-0.5 h-5 w-5 shrink-0" />

          <p className="min-w-0 flex-1 break-words">
            {success}
          </p>

          <button
            type="button"
            onClick={() => setSuccess("")}
            aria-label="Dismiss success message"
          >
            <X className="h-4 w-4" />
          </button>
        </div>
      )}

      <div className="lm-stagger grid grid-cols-2 gap-4 xl:grid-cols-4">
        <MetricCard
          title="Loaded accounts"
          value={stats?.total}
          description="Current account directory sample"
          icon={Users}
          color="#b8ff5d"
        />

        <MetricCard
          title="Active accounts"
          value={stats?.active}
          description="Active accounts in loaded sample"
          icon={UserCheck}
          color="#059669"
        />

        <MetricCard
          title="Administrators"
          value={stats?.admins}
          description="Loaded privileged accounts"
          icon={ShieldCheck}
          color="#8b5cf6"
        />

        <MetricCard
          title="Inactive accounts"
          value={stats?.inactive}
          description="Disabled accounts in loaded sample"
          icon={UserX}
          color="#dc2626"
        />
      </div>

      <section className="lm-card min-w-0 overflow-hidden">
        <header className="p-5 sm:p-6">
          <h2 className="text-lg font-extrabold">
            Account directory
          </h2>

          <p className="mt-2 text-xs leading-6 text-slate-500">
            Search registered accounts and
            manage their assigned privileges.
          </p>

          <div className="mt-5 grid gap-3 md:grid-cols-[minmax(0,1fr)_160px_160px]">
            <div className="relative">
              <Search className="pointer-events-none absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-slate-400" />

              <input
                type="search"
                aria-label="Search registered accounts"
                value={query}
                onChange={(event) => {
                  setQuery(event.target.value);
                  setPage(1);
                }}
                placeholder="Search name or email..."
                className="lm-input"
                style={{ paddingLeft: "2.5rem" }}
              />
            </div>

            <select
              aria-label="Filter account role"
              value={roleFilter}
              onChange={(event) => {
                setRoleFilter(event.target.value);
                setPage(1);
              }}
              className="lm-input"
            >
              <option value="all">
                All roles
              </option>

              <option value="admin">
                Administrators
              </option>

              <option value="user">
                Standard users
              </option>
            </select>

            <select
              aria-label="Filter account status"
              value={statusFilter}
              onChange={(event) => {
                setStatusFilter(event.target.value);
                setPage(1);
              }}
              className="lm-input"
            >
              <option value="all">
                All statuses
              </option>

              <option value="active">
                Active
              </option>

              <option value="inactive">
                Inactive
              </option>
            </select>
          </div>

          <div className="mt-4 flex flex-wrap items-center justify-between gap-3">
            <p className="text-xs text-slate-500">
              {accounts === null
                ? "Account directory unavailable"
                : `${filtered.length} matching of ${records.length} loaded accounts`}
            </p>

            <button
              type="button"
              onClick={() => {
                setQuery("");
                setRoleFilter("all");
                setStatusFilter("all");
                setPage(1);
              }}
              className="text-xs font-bold text-orange-600 hover:text-orange-700"
            >
              Clear filters
            </button>
          </div>
        </header>

        {loading ? (
          <div
            role="status"
            aria-label="Loading accounts"
            className="space-y-3 border-t border-slate-100 p-5"
          >
            {Array.from(
              { length: 5 },
              (_, index) => (
                <div
                  key={index}
                  className="lm-skeleton h-16"
                />
              )
            )}
          </div>
        ) : accounts === null ? (
          <EmptyState
            title="Account directory unavailable"
            description="Refresh the workspace to retrieve registered accounts."
          />
        ) : filtered.length === 0 ? (
          <EmptyState
            title="No matching accounts"
            description="Change the search or account filters."
          />
        ) : (
          <>
            <div className="overflow-x-auto">
              <table className="w-full min-w-[780px] text-xs">
                <thead className="border-y border-slate-200 bg-slate-50 text-left text-slate-500">
                  <tr>
                    <th scope="col" className="p-4">
                      Account
                    </th>

                    <th scope="col" className="p-4">
                      Assigned role
                    </th>

                    <th scope="col" className="p-4">
                      Status
                    </th>

                    <th scope="col" className="p-4 text-right">
                      Management
                    </th>
                  </tr>
                </thead>

                <tbody className="divide-y divide-slate-100">
                  {visible.map((account) => {
                    const self =
                      account.user_id ===
                      currentUser.user_id;

                    return (
                      <tr
                        key={account.user_id}
                        className="transition-colors hover:bg-orange-50/30"
                      >
                        <td className="p-4">
                          <div className="flex items-center gap-3">
                            <Avatar account={account} />

                            <div className="min-w-0">
                              <div className="flex flex-wrap items-center gap-2">
                                <p className="break-words text-sm font-extrabold">
                                  {account.full_name ||
                                    "Unnamed account"}
                                </p>

                                {self && (
                                  <span className="rounded-md bg-orange-50 px-2 py-1 text-[10px] font-bold text-orange-600">
                                    You
                                  </span>
                                )}
                              </div>

                              <p className="mt-2 flex items-center gap-1.5 break-all text-[11px] text-slate-500">
                                <Mail className="h-3 w-3 shrink-0" />

                                {account.email || "—"}
                              </p>

                              
                            </div>
                          </div>
                        </td>

                        <td className="p-4">
                          <RoleBadge
                            role={account.role}
                          />
                        </td>

                        <td className="p-4">
                          <StatusBadge
                            active={account.is_active}
                          />
                        </td>

                        <td className="p-4 text-right">
                          {self ? (
                            <span className="inline-flex items-center gap-1.5 text-[11px] font-semibold text-slate-400">
                              <LockKeyhole className="h-3.5 w-3.5" />
                              Protected account
                            </span>
                          ) : (
                            <div className="flex flex-wrap justify-end gap-2">
                            <button
                              type="button"
                              disabled={
                                loading ||
                                saving ||
                                Boolean(accountAction) ||
                                !currentUser.user_id
                              }
                              onClick={() =>
                                openAccount(account)
                              }
                              className="lm-btn-secondary"
                            >
                              <Settings2 className="h-4 w-4" />
                              Manage access
                            </button>
                            <button type="button" className="lm-btn-secondary" disabled={loading || saving || Boolean(accountAction)} onClick={() => setAccountAction({ action: "reset", account })}>Reset password</button>
                            <button type="button" className="lm-btn-danger" disabled={loading || saving || Boolean(accountAction)} onClick={() => setAccountAction({ action: "delete", account })}>Delete user</button>
                            </div>
                          )}
                        </td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </div>

            <footer className="flex flex-wrap items-center justify-between gap-4 border-t border-slate-100 p-5">
              <p className="text-xs text-slate-500">
                Showing {start + 1}–
                {Math.min(
                  start + PAGE_SIZE,
                  filtered.length
                )}{" "}
                of {filtered.length} accounts
              </p>

              <div className="flex items-center gap-3">
                <button
                  type="button"
                  disabled={currentPage <= 1}
                  onClick={() =>
                    setPage(currentPage - 1)
                  }
                  aria-label="Previous page"
                  className="lm-btn-secondary"
                >
                  <ChevronLeft className="h-4 w-4" />
                </button>

                <span className="text-xs font-bold tabular-nums">
                  {currentPage} / {totalPages}
                </span>

                <button
                  type="button"
                  disabled={currentPage >= totalPages}
                  onClick={() =>
                    setPage(currentPage + 1)
                  }
                  aria-label="Next page"
                  className="lm-btn-secondary"
                >
                  <ChevronRight className="h-4 w-4" />
                </button>
              </div>
            </footer>
          </>
        )}

        <div className="border-t border-slate-100 bg-slate-50 p-4 text-[11px] leading-6 text-slate-500">
          The existing account endpoint returns
          a limited directory sample, with a
          default maximum of 50 accounts.
          Search, statistics and pagination
          operate on that loaded sample.
        </div>
      </section>

      <RoleGuide />

      <section className="lm-card p-5">
        <div className="flex items-start gap-3">
          <div className="grid h-10 w-10 shrink-0 place-items-center rounded-xl bg-orange-50 text-orange-500">
            <KeyRound className="h-5 w-5" />
          </div>

          <div>
            <h3 className="text-sm font-extrabold">
              Account protection policy
            </h3>

            <div className="mt-3 space-y-2 text-xs leading-6 text-slate-500">
              <p>
                Administrators cannot demote
                or deactivate their own accounts.
              </p>

              <p>
                Role and activation changes
                require explicit confirmation.
                Backend authorization remains
                the enforcement boundary.
              </p>

              <p>
                Deactivation changes account
                access status. It does not delete
                the account or its stored records.
              </p>
            </div>
          </div>
        </div>
      </section>

      {accountAction && (
        <AccountActionDialog
          action={accountAction.action}
          account={accountAction.account}
          onClose={() => setAccountAction(null)}
          onComplete={(message) => {
            setAccountAction(null);
            refresh();
            setSuccess(message);
          }}
        />
      )}
      {selected && (
        <AccountDialog
          key={selected.user_id}
          account={selected}
          onClose={closeAccount}
          onSave={saveAccount}
          saving={saving}
          error={saveError}
        />
      )}
    </div>
  );
}

export default function UsersPage() {
  const { user, loading } = useAuth();

  if (loading) {
    return (
      <div
        role="status"
        className="lm-card flex min-h-[300px] items-center justify-center"
      >
        <RefreshCw className="h-7 w-7 animate-spin text-orange-500" />
      </div>
    );
  }

  if (
    user?.role !== "admin" ||
    user.is_active === false ||
    !user.user_id
  ) {
    return (
      <section className="lm-card">
        <EmptyState
          icon={Shield}
          title="Administrator access required"
          description="Account management is restricted to authenticated administrators."
        />
      </section>
    );
  }

  return (
    <UserWorkspace
      key={user.user_id}
      currentUser={user}
    />
  );
}
