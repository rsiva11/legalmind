
import {
  useCallback,
  useEffect,
  useMemo,
  useRef,
  useState,
} from "react";

import { Link } from "react-router-dom";

import {
  AlertCircle,
  ArrowDown,
  ArrowRight,
  BookOpen,
  Check,
  Clock3,
  Copy,
  FileText,
  History,
  Loader2,
  LockKeyhole,
  MessageSquare,
  MessageSquarePlus,
  PanelLeft,
  RefreshCw,
  Scale,
  Search,
  Send,
  ShieldCheck,
  Sparkles,
  Trash2,
  X,
} from "lucide-react";

import {
  askChat,
  deleteChatSession,
  getChatSession,
  listChatSessions,
  MAX_QUESTION_LENGTH,
} from "../api/chat";

import { listDocuments } from "../api/documents";
import { useAuth } from "../context/AuthContext";

const GENERAL_STARTERS = [
  {
    icon: Scale,
    title: "Indian contract law",
    question:
      "What are the essential elements of a valid contract under Indian law?",
  },
  {
    icon: LockKeyhole,
    title: "Confidentiality",
    question:
      "What is a non-disclosure agreement and what obligations does it create?",
  },
  {
    icon: BookOpen,
    title: "Dispute resolution",
    question:
      "What is an arbitration agreement under Indian law?",
  },
  {
    icon: FileText,
    title: "Contract termination",
    question:
      "What is the purpose of a termination notice period?",
  },
];

const DOCUMENT_STARTERS = [
  {
    icon: FileText,
    title: "Contract overview",
    question:
      "What are the main terms and obligations in this contract?",
  },
  {
    icon: Clock3,
    title: "Termination terms",
    question:
      "What termination conditions and notice periods are stated in this contract?",
  },
  {
    icon: ShieldCheck,
    title: "Liability clauses",
    question:
      "What liability and indemnification clauses are present in this contract?",
  },
  {
    icon: LockKeyhole,
    title: "Confidentiality",
    question:
      "What confidentiality obligations are specified in this contract?",
  },
];

const RUNNING_POLL_MS = 3000;
const REVIEW_POLL_MS = 15000;
const POLL_TIMEOUT_MS = 15 * 60 * 1000;

function formatDate(value) {
  if (!value) return "";

  const date = new Date(value);

  return Number.isNaN(date.getTime())
    ? ""
    : date.toLocaleString("en-IN");
}

function pretty(value) {
  return String(value || "Unknown")
    .replaceAll("_", " ");
}

function errorMessage(error, fallback) {
  return typeof error?.message === "string"
    ? error.message
    : fallback;
}

function isRunning(turn) {
  return (
    !turn.result ||
    turn.result.status === "running"
  );
}

function AssistantAvatar({ large = false }) {
  return (
    <div
      className={`grid shrink-0 place-items-center bg-[#ff7300] text-black shadow-sm ${
        large
          ? "h-16 w-16 rounded-[22px]"
          : "h-9 w-9 rounded-xl"
      }`}
    >
      <Scale
        className={
          large ? "h-8 w-8" : "h-5 w-5"
        }
      />
    </div>
  );
}

function CopyAnswer({ answer }) {
  const [status, setStatus] = useState("idle");
  const timer = useRef(null);
  const mounted = useRef(false);

  useEffect(() => {
    mounted.current = true;

    return () => {
      mounted.current = false;
      window.clearTimeout(timer.current);
    };
  }, []);

  async function copy() {
    window.clearTimeout(timer.current);

    const text = [
      answer.answer,
      ...(answer.key_points || []),
      ...(answer.citations || []).map(
        (citation) =>
          `[${citation.label || "Source"}] ${
            citation.source_title ||
            citation.document_id ||
            ""
          }${
            citation.page_number != null
              ? `, page ${citation.page_number}`
              : ""
          }`
      ),
      answer.disclaimer,
    ]
      .filter(Boolean)
      .join("\n\n");

    try {
      await navigator.clipboard.writeText(text);

      if (!mounted.current) return;

      setStatus("copied");
    } catch {
      if (!mounted.current) return;

      setStatus("failed");
    }

    timer.current = window.setTimeout(
      () => setStatus("idle"),
      2000
    );
  }

  return (
    <button
      type="button"
      onClick={copy}
      className="inline-flex items-center gap-2 rounded-lg px-2.5 py-2 text-[11px] font-semibold text-slate-500 transition-colors hover:bg-orange-50 hover:text-orange-600"
    >
      {status === "copied" ? (
        <Check className="h-4 w-4 text-emerald-500" />
      ) : (
        <Copy className="h-4 w-4" />
      )}

      {status === "copied"
        ? "Copied"
        : status === "failed"
          ? "Copy unavailable"
          : "Copy answer"}
    </button>
  );
}

function ProcessingAnswer() {
  return (
    <div
      role="status"
      className="rounded-2xl border border-orange-100 bg-orange-50/60 p-4"
    >
      <div className="flex items-center gap-3">
        <Loader2 className="h-5 w-5 animate-spin text-orange-500" />

        <div>
          <p className="text-xs font-extrabold text-slate-800">
            Processing your question
          </p>

          <p className="mt-1 text-[11px] leading-5 text-slate-500">
            Waiting for the legal analysis workflow.
          </p>
        </div>
      </div>

      <div
        aria-hidden="true"
        className="mt-4 flex gap-1.5"
      >
        {[0, 1, 2].map((index) => (
          <span
            key={index}
            className="h-2 w-2 rounded-full bg-orange-400 motion-safe:animate-bounce"
            style={{
              animationDelay: `${index * 150}ms`,
            }}
          />
        ))}
      </div>
    </div>
  );
}

function ResultNotice({ result, isAdmin }) {
  const pending =
    result.status === "pending_review";

  const failed =
    result.status === "failed";

  const rejected =
    result.status === "rejected";

  const title = pending
    ? "Awaiting human review"
    : failed
      ? "Analysis unsuccessful"
      : rejected
        ? "Response not approved"
        : "Response unavailable";

  const description = pending
    ? "This response is held until the required review is completed."
    : failed
      ? "The workflow could not produce a released answer."
      : rejected
        ? "The response was not approved for release."
        : "No released response is currently available.";

  return (
    <div
      className={`rounded-2xl border p-4 ${
        pending
          ? "border-amber-200 bg-amber-50 text-amber-900"
          : "border-red-100 bg-red-50 text-red-800"
      }`}
    >
      <div className="flex items-start gap-3">
        {pending ? (
          <Clock3 className="mt-0.5 h-5 w-5 shrink-0" />
        ) : (
          <AlertCircle className="mt-0.5 h-5 w-5 shrink-0" />
        )}

        <div className="min-w-0 flex-1">
          <p className="text-sm font-extrabold">
            {title}
          </p>

          <p className="mt-2 text-xs leading-6">
            {result.notice || description}
          </p>

          {pending && isAdmin && (
            <Link
              to="/review"
              className="mt-3 inline-flex items-center gap-2 text-xs font-bold"
            >
              Open human review
              <ArrowRight className="h-4 w-4" />
            </Link>
          )}
        </div>
      </div>
    </div>
  );
}

function CitationList({ citations }) {
  if (
    !Array.isArray(citations) ||
    citations.length === 0
  ) {
    return null;
  }

  return (
    <section className="rounded-2xl border border-slate-200 bg-slate-50/70 p-4">
      <h4 className="flex items-center gap-2 text-xs font-extrabold">
        <BookOpen className="h-4 w-4 text-orange-500" />
        Supporting sources
      </h4>

      <div className="mt-3 space-y-2">
        {citations.map((citation, index) => (
          <article
            key={`${citation.label || "source"}-${index}`}
            className="rounded-xl border border-slate-200 bg-white p-3"
          >
            <div className="flex items-start gap-3">
              <div className="grid h-8 w-8 shrink-0 place-items-center rounded-lg bg-orange-50 text-orange-500">
                <FileText className="h-4 w-4" />
              </div>

              <div className="min-w-0 flex-1">
                <p className="break-words text-xs font-bold">
                  {citation.source_title ||
                    citation.document_id ||
                    "Referenced source"}
                </p>

                <div className="mt-2 flex flex-wrap gap-2 text-[10px] text-slate-500">
                  {citation.label && (
                    <span className="rounded-md bg-orange-50 px-2 py-1 font-bold text-orange-600">
                      {citation.label}
                    </span>
                  )}

                  {citation.page_number != null && (
                    <span className="rounded-md bg-slate-100 px-2 py-1">
                      Page {citation.page_number}
                    </span>
                  )}
                </div>
              </div>
            </div>

            {typeof citation.quote === "string" &&
              citation.quote.trim() && (
                <blockquote className="mt-3 whitespace-pre-wrap break-words border-l-2 border-orange-300 pl-3 text-xs leading-6 text-slate-600">
                  {citation.quote}
                </blockquote>
              )}
          </article>
        ))}
      </div>
    </section>
  );
}

function AnswerCard({ turn, isAdmin }) {
  const result = turn.result;

  if (isRunning(turn)) {
    return <ProcessingAnswer />;
  }

  // Never render answer content from an
  // unreleased workflow result.
  if (result.status !== "released") {
    return (
      <ResultNotice
        result={result}
        isAdmin={isAdmin}
      />
    );
  }

  const answer =
    result.document_answer ||
    result.legal_answer;

  if (!answer) {
    return (
      <div className="rounded-xl border border-slate-200 p-4 text-xs text-slate-500">
        No released answer was returned.
      </div>
    );
  }

  const sourceLabel =
    answer.source === "knowledge_base"
      ? "Knowledge base"
      : answer.source === "llm_general"
        ? "General legal information"
        : answer.source
          ? pretty(answer.source)
          : "";

  return (
    <article className="space-y-4">
      <div className="flex flex-wrap items-center gap-2">
        <span className="inline-flex items-center gap-1.5 rounded-full bg-emerald-50 px-2.5 py-1 text-[10px] font-bold text-emerald-700">
          <ShieldCheck className="h-3.5 w-3.5" />
          Released
        </span>

        {answer.status && (
          <span className="rounded-full bg-slate-100 px-2.5 py-1 text-[10px] font-bold capitalize text-slate-600">
            {pretty(answer.status)}
          </span>
        )}

        {sourceLabel && (
          <span className="rounded-full bg-orange-50 px-2.5 py-1 text-[10px] font-bold capitalize text-orange-600">
            {sourceLabel}
          </span>
        )}

        {result.reviewed && (
          <span className="rounded-full bg-violet-50 px-2.5 py-1 text-[10px] font-bold text-violet-700">
            Human reviewed
          </span>
        )}
      </div>

      <div className="whitespace-pre-wrap break-words text-sm leading-7 text-slate-800">
        {answer.answer}
      </div>

      {Array.isArray(answer.key_points) &&
        answer.key_points.length > 0 && (
          <section className="rounded-2xl border border-orange-100 bg-orange-50/40 p-4">
            <h4 className="text-xs font-extrabold">
              Key points
            </h4>

            <ul className="mt-3 space-y-3">
              {answer.key_points.map(
                (point, index) => (
                  <li
                    key={index}
                    className="flex items-start gap-2.5 text-xs leading-6 text-slate-700"
                  >
                    <span className="mt-2 h-1.5 w-1.5 shrink-0 rounded-full bg-orange-500" />
                    <span className="min-w-0 break-words">
                      {point}
                    </span>
                  </li>
                )
              )}
            </ul>
          </section>
        )}

      <CitationList citations={answer.citations} />

      {Array.isArray(result.warnings) &&
        result.warnings.length > 0 && (
          <section className="rounded-xl border border-amber-100 bg-amber-50 p-3">
            <h4 className="flex items-center gap-2 text-xs font-bold text-amber-900">
              <AlertCircle className="h-4 w-4" />
              Analysis limitations
            </h4>

            <ul className="mt-2 list-disc space-y-1 pl-5 text-[11px] leading-6 text-amber-800">
              {result.warnings.map(
                (warning, index) => (
                  <li key={index}>
                    {String(warning)}
                  </li>
                )
              )}
            </ul>
          </section>
        )}

      {answer.disclaimer && (
        <p className="text-[11px] leading-6 text-slate-500">
          {answer.disclaimer}
        </p>
      )}

      <div className="flex flex-wrap items-center gap-2 border-t border-slate-100 pt-2">
        <CopyAnswer answer={answer} />
      </div>
    </article>
  );
}

function ConversationTurn({ turn, isAdmin }) {
  return (
    <article className="animate-page-in space-y-5">
      <div className="flex justify-end">
        <div className="max-w-[90%] sm:max-w-[80%]">
          <div className="rounded-2xl rounded-tr-sm bg-zinc-950 px-4 py-3 text-sm leading-7 text-white shadow-sm">
            <p className="whitespace-pre-wrap break-words">
              {turn.question}
            </p>
          </div>

          <p className="mt-2 text-right text-[10px] text-slate-400">
            {formatDate(turn.created_at)}
          </p>
        </div>
      </div>

      <div className="flex items-start gap-3">
        <AssistantAvatar />

        <div className="min-w-0 flex-1">
          <div className="mb-3 flex items-center gap-2">
            <p className="text-xs font-extrabold">
              LegalMind AI
            </p>

            <Sparkles className="h-3.5 w-3.5 text-orange-500" />
          </div>

          <AnswerCard
            turn={turn}
            isAdmin={isAdmin}
          />
        </div>
      </div>
    </article>
  );
}

function WelcomeScreen({
  documentMode,
  onStarter,
  disabled,
}) {
  const starters = documentMode
    ? DOCUMENT_STARTERS
    : GENERAL_STARTERS;

  return (
    <div className="mx-auto flex min-h-[420px] max-w-2xl flex-col justify-center py-8">
      <div className="text-center">
        <div className="mx-auto flex w-fit motion-safe:animate-float-slow">
          <AssistantAvatar large />
        </div>

        <p className="mt-6 text-[10px] font-black uppercase tracking-[0.2em] text-orange-500">
          Intelligent legal workspace
        </p>

        <h2 className="mt-3 text-2xl font-black tracking-tight text-slate-900 sm:text-3xl">
          {documentMode
            ? "Understand your contract."
            : "How can I assist you today?"}
        </h2>

        <p className="mx-auto mt-4 max-w-md text-xs leading-7 text-slate-500 sm:text-sm">
          {documentMode
            ? "Ask questions about the selected document and inspect the supporting evidence returned by the analysis workflow."
            : "Explore legal concepts, contractual obligations and Indian legal information."}
        </p>
      </div>

      <div className="lm-stagger mt-8 grid gap-3 sm:grid-cols-2">
        {starters.map((starter) => {
          const Icon = starter.icon;

          return (
            <button
              key={starter.title}
              type="button"
              disabled={disabled}
              onClick={() =>
                onStarter(starter.question)
              }
              className="group rounded-2xl border border-slate-200 bg-white p-4 text-left transition-all hover:-translate-y-0.5 hover:border-orange-300 hover:shadow-md disabled:opacity-50"
            >
              <div className="flex items-center justify-between">
                <div className="grid h-9 w-9 place-items-center rounded-xl bg-orange-50 text-orange-500">
                  <Icon className="h-4 w-4" />
                </div>

                <ArrowRight className="h-4 w-4 text-slate-300 transition-colors group-hover:text-orange-500" />
              </div>

              <p className="mt-3 text-xs font-extrabold">
                {starter.title}
              </p>

              <p className="mt-2 text-[11px] leading-6 text-slate-500">
                {starter.question}
              </p>
            </button>
          );
        })}
      </div>

      <p className="mt-6 text-center text-[11px] leading-6 text-slate-400">
        LegalMind provides legal information and
        document intelligence, not a substitute
        for professional legal advice.
      </p>
    </div>
  );
}

function HistoryPanel({
  sessions,
  activeId,
  loading,
  disabled,
  onNew,
  onSelect,
  onDelete,
  onRefresh,
  onClose,
}) {
  const [search, setSearch] = useState("");

  const filtered = useMemo(() => {
    const query = search.trim().toLowerCase();

    return sessions.filter(
      (session) =>
        !query ||
        String(session.title || "")
          .toLowerCase()
          .includes(query)
    );
  }, [sessions, search]);

  return (
    <aside className="flex h-full min-h-0 flex-col overflow-hidden rounded-2xl border border-zinc-800 bg-[#09090b] text-white">
      <header className="border-b border-zinc-800 p-4">
        <div className="flex items-center justify-between gap-3">
          <div className="flex items-center gap-2">
            <History className="h-4 w-4 text-orange-400" />

            <h2 className="text-xs font-extrabold">
              Conversations
            </h2>
          </div>

          <button
            type="button"
            onClick={onClose}
            aria-label="Hide conversation history"
            className="rounded-lg p-1.5 text-zinc-400 hover:bg-zinc-800 hover:text-white"
          >
            <PanelLeft className="h-4 w-4" />
          </button>
        </div>

        <button
          type="button"
          disabled={disabled}
          onClick={onNew}
          className="mt-4 flex w-full items-center justify-center gap-2 rounded-xl bg-[#ff7300] px-3 py-3 text-xs font-extrabold text-black transition-colors hover:bg-orange-400 disabled:opacity-50"
        >
          <MessageSquarePlus className="h-4 w-4" />
          New conversation
        </button>

        <div className="relative mt-4">
          <Search className="pointer-events-none absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-zinc-500" />

          <input
            type="search"
            value={search}
            onChange={(event) =>
              setSearch(event.target.value)
            }
            aria-label="Search conversations"
            placeholder="Search conversations..."
            className="w-full rounded-xl border border-zinc-800 bg-zinc-900 py-2.5 pl-9 pr-3 text-xs text-white placeholder:text-zinc-500 focus:border-orange-500 focus:outline-none"
          />
        </div>
      </header>

      <div className="min-h-0 flex-1 overflow-y-auto p-2">
        {loading ? (
          <div
            role="status"
            className="flex items-center justify-center gap-2 p-6 text-xs text-zinc-400"
          >
            <Loader2 className="h-4 w-4 animate-spin text-orange-400" />
            Loading history
          </div>
        ) : filtered.length === 0 ? (
          <div className="p-5 text-center text-xs leading-6 text-zinc-500">
            {search
              ? "No matching conversations."
              : "No conversations yet."}
          </div>
        ) : (
          <div className="space-y-1">
            {filtered.map((session) => {
              const selected =
                activeId === session.session_id;

              return (
                <div
                  key={session.session_id}
                  className={`group flex items-center gap-1 rounded-xl border transition-colors ${
                    selected
                      ? "border-orange-500/30 bg-orange-500/10"
                      : "border-transparent hover:bg-zinc-900"
                  }`}
                >
                  <button
                    type="button"
                    disabled={disabled}
                    onClick={() =>
                      onSelect(session.session_id)
                    }
                    className="flex min-w-0 flex-1 items-start gap-2.5 p-3 text-left disabled:opacity-50"
                  >
                    {session.document_id ? (
                      <FileText className="mt-0.5 h-4 w-4 shrink-0 text-orange-400" />
                    ) : (
                      <MessageSquare className="mt-0.5 h-4 w-4 shrink-0 text-zinc-400" />
                    )}

                    <div className="min-w-0 flex-1">
                      <p className="truncate text-xs font-semibold">
                        {session.title || "Conversation"}
                      </p>

                      <p className="mt-2 text-[10px] leading-5 text-zinc-500">
                        {session.document_id
                          ? "Document Q&A"
                          : "General legal"}
                        {" · "}
                        {session.turn_count ?? 0} turns
                      </p>
                    </div>
                  </button>

                  <button
                    type="button"
                    disabled={disabled}
                    onClick={() => onDelete(session)}
                    aria-label={`Delete ${
                      session.title || "conversation"
                    }`}
                    className="mr-2 rounded-lg p-2 text-zinc-500 hover:bg-red-500/10 hover:text-red-400 disabled:opacity-40"
                  >
                    <Trash2 className="h-3.5 w-3.5" />
                  </button>
                </div>
              );
            })}
          </div>
        )}
      </div>

      <footer className="border-t border-zinc-800 p-3">
        <button
          type="button"
          disabled={disabled || loading}
          onClick={onRefresh}
          className="flex w-full items-center justify-center gap-2 rounded-xl border border-zinc-800 p-2.5 text-xs text-zinc-400 hover:border-orange-500/40 hover:text-orange-400 disabled:opacity-50"
        >
          <RefreshCw
            className={`h-3.5 w-3.5 ${
              loading ? "animate-spin" : ""
            }`}
          />
          Refresh history
        </button>

        <p className="mt-3 flex items-center justify-center gap-2 text-[10px] text-zinc-500">
          <LockKeyhole className="h-3 w-3" />
          Private account history
        </p>
      </footer>
    </aside>
  );
}

function DeleteDialog({
  session,
  deleting,
  onCancel,
  onConfirm,
  error,
}) {
  const ref = useRef(null);

  useEffect(() => {
    const dialog = ref.current;

    if (dialog && !dialog.open) {
      dialog.showModal();
    }

    return () => {
      if (dialog?.open) dialog.close();
    };
  }, []);

  return (
    <dialog
      ref={ref}
      aria-labelledby="delete-chat-title"
      onCancel={(event) => {
        event.preventDefault();

        if (!deleting) onCancel();
      }}
      className="m-auto w-[calc(100%-2rem)] max-w-md rounded-3xl border border-slate-200 bg-white p-6 shadow-2xl backdrop:bg-black/60"
    >
      <div className="grid h-12 w-12 place-items-center rounded-xl bg-red-50 text-red-600">
        <Trash2 className="h-6 w-6" />
      </div>

      <h2
        id="delete-chat-title"
        className="mt-4 text-lg font-black"
      >
        Delete conversation?
      </h2>

      <p className="mt-3 break-words text-sm font-semibold">
        {session.title || "Conversation"}
      </p>

      <p className="mt-3 text-xs leading-6 text-slate-500">
        This removes the conversation from your
        chat history. It does not delete the
        associated contract or guarantee
        cancellation of background analysis jobs.
      </p>

      {error && (
        <p
          role="alert"
          className="mt-4 rounded-xl bg-red-50 p-3 text-xs leading-6 text-red-700"
        >
          {error}
        </p>
      )}

      <div className="mt-6 flex justify-end gap-3">
        <button
          type="button"
          disabled={deleting}
          onClick={onCancel}
          className="lm-btn-secondary"
        >
          Cancel
        </button>

        <button
          type="button"
          disabled={deleting}
          onClick={onConfirm}
          className="lm-btn-danger"
        >
          {deleting ? (
            <Loader2 className="h-4 w-4 animate-spin" />
          ) : (
            <Trash2 className="h-4 w-4" />
          )}

          {deleting ? "Deleting..." : "Delete"}
        </button>
      </div>
    </dialog>
  );
}

function ChatWorkspace({ isAdmin }) {
  const [sessions, setSessions] = useState([]);
  const [documents, setDocuments] = useState([]);

  const [activeSession, setActiveSession] =
    useState(null);

  const [activeId, setActiveId] = useState(null);
  const [selectedDocId, setSelectedDocId] =
    useState("");

  const [question, setQuestion] = useState("");
  const [submittedQuestion, setSubmittedQuestion] =
    useState("");

  const [historyOpen, setHistoryOpen] =
    useState(true);

  const [historyLoading, setHistoryLoading] =
    useState(true);

  const [documentsLoading, setDocumentsLoading] =
    useState(true);

  const [sessionLoading, setSessionLoading] =
    useState(false);

  const [sending, setSending] = useState(false);
  const [deleting, setDeleting] = useState(false);

  const [deleteTarget, setDeleteTarget] =
    useState(null);

  const [error, setError] = useState("");
  const [historyError, setHistoryError] =
    useState("");

  const [documentsError, setDocumentsError] =
    useState("");

  const [deleteError, setDeleteError] =
    useState("");

  const [pollError, setPollError] =
    useState("");

  const [pollVersion, setPollVersion] =
    useState(0);

  const mounted = useRef(false);
  const selectionVersion = useRef(0);
  const historyVersion = useRef(0);
  const documentsVersion = useRef(0);

  const mutationLock = useRef(false);

  const scrollRef = useRef(null);
  const composerRef = useRef(null);

  const refreshHistory = useCallback(async () => {
    const version = ++historyVersion.current;

    setHistoryLoading(true);
    setHistoryError("");

    try {
      const response = await listChatSessions(100);

      if (
        mounted.current &&
        version === historyVersion.current
      ) {
        setSessions(response);
      }
    } catch (err) {
      if (
        mounted.current &&
        version === historyVersion.current
      ) {
        setHistoryError(
          errorMessage(
            err,
            "Unable to retrieve conversation history."
          )
        );
      }
    } finally {
      if (
        mounted.current &&
        version === historyVersion.current
      ) {
        setHistoryLoading(false);
      }
    }
  }, []);

  const refreshDocuments = useCallback(async () => {
    const version = ++documentsVersion.current;

    setDocumentsLoading(true);
    setDocumentsError("");

    try {
      const response = await listDocuments(100);

      if (!Array.isArray(response)) {
        throw new Error(
          "Unexpected document list response."
        );
      }

      if (
        mounted.current &&
        version === documentsVersion.current
      ) {
        setDocuments(
          response.filter(
            (document) =>
              document.status === "ready"
          )
        );
      }
    } catch (err) {
      if (
        mounted.current &&
        version === documentsVersion.current
      ) {
        setDocumentsError(
          errorMessage(
            err,
            "Unable to retrieve ready documents."
          )
        );
      }
    } finally {
      if (
        mounted.current &&
        version === documentsVersion.current
      ) {
        setDocumentsLoading(false);
      }
    }
  }, []);

  useEffect(() => {
    mounted.current = true;

    refreshHistory();
    refreshDocuments();

    return () => {
      mounted.current = false;
      selectionVersion.current += 1;
      historyVersion.current += 1;
      documentsVersion.current += 1;
    };
  }, [refreshHistory, refreshDocuments]);

  const turns = activeSession?.turns || [];

  const hasRunning = turns.some(isRunning);

  const hasPendingReview = turns.some(
    (turn) =>
      turn.result?.status === "pending_review"
  );

  const needsPolling =
    Boolean(activeId) &&
    (hasRunning || hasPendingReview);

  const busy = sending || deleting;

  const documentId = activeId
    ? activeSession?.document_id ||
      selectedDocId ||
      ""
    : selectedDocId;

  const selectedDocument = documents.find(
    (document) =>
      document.document_id === documentId
  );

  useEffect(() => {
    if (
      !needsPolling ||
      !activeId ||
      sending ||
      deleting ||
      sessionLoading ||
      pollError
    ) {
      return;
    }

    let cancelled = false;
    let timer = null;

    const version = selectionVersion.current;
    const startedAt = Date.now();

    async function poll() {
      if (
        cancelled ||
        !mounted.current ||
        version !== selectionVersion.current
      ) {
        return;
      }

      if (
        Date.now() - startedAt >
        POLL_TIMEOUT_MS
      ) {
        setPollError(
          "Automatic updates paused. Refresh the conversation to check its current status."
        );

        return;
      }

      try {
        const detail = await getChatSession(
          activeId
        );

        if (
          cancelled ||
          !mounted.current ||
          version !== selectionVersion.current
        ) {
          return;
        }

        setActiveSession(detail);

        const running = detail.turns.some(
          isRunning
        );

        const pending = detail.turns.some(
          (turn) =>
            turn.result?.status ===
            "pending_review"
        );

        if (running || pending) {
          timer = window.setTimeout(
            poll,
            running
              ? RUNNING_POLL_MS
              : REVIEW_POLL_MS
          );
        }
      } catch (err) {
        if (
          !cancelled &&
          mounted.current &&
          version === selectionVersion.current
        ) {
          setPollError(
            errorMessage(
              err,
              "Conversation updates paused."
            )
          );
        }
      }
    }

    timer = window.setTimeout(
      poll,
      hasRunning
        ? RUNNING_POLL_MS
        : REVIEW_POLL_MS
    );

    return () => {
      cancelled = true;
      window.clearTimeout(timer);
    };
  }, [
    activeId,
    needsPolling,
    hasRunning,
    sending,
    deleting,
    sessionLoading,
    pollError,
    pollVersion,
  ]);

  useEffect(() => {
    const container = scrollRef.current;

    if (container) {
      container.scrollTop =
        container.scrollHeight;
    }
  }, [activeId, turns.length, sending]);

  async function selectSession(sessionId) {
    if (mutationLock.current) return;

    const version = ++selectionVersion.current;

    setActiveId(sessionId);
    setActiveSession(null);
    setSelectedDocId("");
    setSessionLoading(true);
    setQuestion("");
    setError("");
    setPollError("");

    try {
      const detail = await getChatSession(
        sessionId
      );

      if (
        !mounted.current ||
        version !== selectionVersion.current
      ) {
        return;
      }

      setActiveSession(detail);
      setSelectedDocId(
        detail.document_id || ""
      );

      if (
        window.matchMedia(
          "(max-width: 1023px)"
        ).matches
      ) {
        setHistoryOpen(false);
      }
    } catch (err) {
      if (
        mounted.current &&
        version === selectionVersion.current
      ) {
        setError(
          errorMessage(
            err,
            "Unable to open conversation."
          )
        );
      }
    } finally {
      if (
        mounted.current &&
        version === selectionVersion.current
      ) {
        setSessionLoading(false);
      }
    }
  }

  async function refreshSession() {
    if (
      !activeId ||
      mutationLock.current ||
      sessionLoading
    ) {
      return;
    }

    const version = ++selectionVersion.current;

    setSessionLoading(true);
    setError("");
    setPollError("");

    try {
      const detail = await getChatSession(
        activeId
      );

      if (
        mounted.current &&
        version === selectionVersion.current
      ) {
        setActiveSession(detail);
        setSelectedDocId(
          detail.document_id || ""
        );

        setPollVersion(
          (previous) => previous + 1
        );
      }
    } catch (err) {
      if (
        mounted.current &&
        version === selectionVersion.current
      ) {
        setPollError(
          errorMessage(
            err,
            "Unable to refresh conversation."
          )
        );
      }
    } finally {
      if (
        mounted.current &&
        version === selectionVersion.current
      ) {
        setSessionLoading(false);
      }
    }
  }

  function newConversation() {
    if (mutationLock.current) return;

    selectionVersion.current += 1;

    setActiveId(null);
    setActiveSession(null);
    setSelectedDocId("");
    setQuestion("");
    setSubmittedQuestion("");
    setSessionLoading(false);
    setError("");
    setPollError("");

    if (
      window.matchMedia(
        "(max-width: 1023px)"
      ).matches
    ) {
      setHistoryOpen(false);
    }

    composerRef.current?.focus();
  }

  async function sendQuestion(value) {
    const text = String(value || "").trim();

    if (
      !text ||
      text.length > MAX_QUESTION_LENGTH ||
      mutationLock.current ||
      sessionLoading ||
      hasRunning ||
      (activeId && !activeSession)
    ) {
      return;
    }

    if (
      !activeId &&
      selectedDocId &&
      !documents.some(
        (document) =>
          document.document_id === selectedDocId
      )
    ) {
      setError(
        "Select an available ready document."
      );

      return;
    }

    const version = ++selectionVersion.current;

    mutationLock.current = true;

    setSending(true);
    setError("");
    setPollError("");
    setSubmittedQuestion(text);

    let accepted = false;

    try {
      const response = await askChat({
        question: text,

        documentId: activeId
          ? activeSession.document_id || null
          : selectedDocId || null,

        sessionId: activeId || null,
      });

      accepted = true;

      if (
        !mounted.current ||
        version !== selectionVersion.current
      ) {
        return;
      }

      setQuestion("");
      setActiveId(response.session_id);

      const detail = await getChatSession(
        response.session_id
      );

      if (
        !mounted.current ||
        version !== selectionVersion.current
      ) {
        return;
      }

      setActiveSession(detail);
      setSelectedDocId(
        detail.document_id || ""
      );

      setPollVersion(
        (previous) => previous + 1
      );
    } catch (err) {
      if (
        mounted.current &&
        version === selectionVersion.current
      ) {
        setError(
          accepted
            ? "Your question was accepted, but the conversation could not be retrieved. Refresh the conversation before sending another question."
            : `${errorMessage(
                err,
                "Unable to submit question."
              )} Check conversation history before retrying if the request may have reached the server.`
        );

        if (accepted) {
          setActiveSession(null);
        }
      }
    } finally {
      mutationLock.current = false;

      if (
        mounted.current &&
        version === selectionVersion.current
      ) {
        setSending(false);
        setSubmittedQuestion("");
        refreshHistory();
      }
    }
  }

  async function confirmDelete() {
    if (
      !deleteTarget ||
      mutationLock.current
    ) {
      return;
    }

    const targetId = deleteTarget.session_id;

    mutationLock.current = true;

    setDeleting(true);
    setDeleteError("");

    try {
      await deleteChatSession(targetId);

      if (!mounted.current) return;

      setSessions((previous) =>
        previous.filter(
          (session) =>
            session.session_id !== targetId
        )
      );

      if (activeId === targetId) {
        selectionVersion.current += 1;

        setActiveId(null);
        setActiveSession(null);
        setSelectedDocId("");
        setQuestion("");
        setError("");
        setPollError("");
        setSessionLoading(false);
      }

      setDeleteTarget(null);
      refreshHistory();
    } catch (err) {
      if (mounted.current) {
        setDeleteError(
          errorMessage(
            err,
            "Unable to delete conversation."
          )
        );
      }
    } finally {
      mutationLock.current = false;

      if (mounted.current) {
        setDeleting(false);
      }
    }
  }

  const composerDisabled =
    busy ||
    sessionLoading ||
    hasRunning ||
    Boolean(activeId && !activeSession);

  return (
    <div className="space-y-4">
      <header>
        <p className="lm-eyebrow">
          Evidence-grounded legal intelligence
        </p>

        <h1 className="lm-page-title mt-2">
          LegalMind AI Chat
        </h1>

        <p className="lm-page-description">
          Legal assistance and contract-specific
          questions in a private workspace.
        </p>
      </header>

      {(historyError || documentsError) && (
        <div
          role="alert"
          className="rounded-xl border border-amber-200 bg-amber-50 p-4 text-xs leading-6 text-amber-800"
        >
          {historyError && (
            <div className="flex flex-wrap items-center justify-between gap-2">
              <span>{historyError}</span>

              <button
                type="button"
                disabled={historyLoading}
                onClick={refreshHistory}
                className="font-bold underline"
              >
                Retry history
              </button>
            </div>
          )}

          {documentsError && (
            <div className="flex flex-wrap items-center justify-between gap-2">
              <span>{documentsError}</span>

              <button
                type="button"
                disabled={documentsLoading}
                onClick={refreshDocuments}
                className="font-bold underline"
              >
                Retry documents
              </button>
            </div>
          )}
        </div>
      )}

      <div
        className={`grid min-h-[640px] gap-4 lg:h-[calc(100dvh-220px)] ${
          historyOpen
            ? "lg:grid-cols-[270px_minmax(0,1fr)]"
            : "grid-cols-1"
        }`}
      >
        {historyOpen && (
          <div className="h-[280px] min-h-0 lg:h-full">
            <HistoryPanel
              sessions={sessions}
              activeId={activeId}
              loading={historyLoading}
              disabled={busy}
              onNew={newConversation}
              onSelect={selectSession}
              onDelete={(session) => {
                setDeleteError("");
                setDeleteTarget(session);
              }}
              onRefresh={refreshHistory}
              onClose={() =>
                setHistoryOpen(false)
              }
            />
          </div>
        )}

        <section className="flex min-h-[640px] min-w-0 flex-col overflow-hidden rounded-2xl border border-slate-200 bg-white shadow-sm lg:min-h-0">
          <header className="border-b border-slate-100 p-4 sm:p-5">
            <div className="flex items-center gap-3">
              {!historyOpen && (
                <button
                  type="button"
                  onClick={() =>
                    setHistoryOpen(true)
                  }
                  aria-label="Show conversation history"
                  className="rounded-xl border border-slate-200 p-2.5 text-slate-600 hover:border-orange-200 hover:text-orange-500"
                >
                  <PanelLeft className="h-5 w-5" />
                </button>
              )}

              <AssistantAvatar />

              <div className="min-w-0 flex-1">
                <h2 className="truncate text-sm font-extrabold">
                  {activeSession?.title ||
                    "LegalMind Assistant"}
                </h2>

                <p className="mt-1 text-[11px] text-slate-500">
                  {documentId
                    ? "Document Q&A"
                    : "General legal assistance"}
                </p>
              </div>

              {activeId && (
                <button
                  type="button"
                  disabled={busy || sessionLoading}
                  onClick={refreshSession}
                  aria-label="Refresh conversation"
                  className="rounded-xl border border-slate-200 p-2.5 text-slate-500 hover:border-orange-200 hover:text-orange-500 disabled:opacity-40"
                >
                  <RefreshCw
                    className={`h-4 w-4 ${
                      sessionLoading
                        ? "animate-spin"
                        : ""
                    }`}
                  />
                </button>
              )}
            </div>

            <div className="mt-4 flex flex-wrap items-center gap-3">
              <div className="flex min-w-0 flex-1 items-center gap-2 rounded-xl border border-slate-200 bg-slate-50 px-3">
                <FileText className="h-4 w-4 shrink-0 text-orange-500" />

                <select
                  aria-label="Conversation document"
                  value={documentId}
                  disabled={
                    Boolean(activeId) ||
                    busy ||
                    documentsLoading
                  }
                  onChange={(event) =>
                    setSelectedDocId(
                      event.target.value
                    )
                  }
                  className="min-w-0 flex-1 bg-transparent py-3 text-xs font-semibold text-slate-700 outline-none disabled:opacity-70"
                >
                  <option value="">
                    General legal assistant
                  </option>

                  {documentId &&
                    !selectedDocument && (
                      <option value={documentId}>
                        Linked document ({documentId})
                      </option>
                    )}

                  {documents.map((document) => (
                    <option
                      key={document.document_id}
                      value={document.document_id}
                    >
                      {document.original_filename ||
                        document.document_id}
                    </option>
                  ))}
                </select>
              </div>

              {!activeId && (
                <Link
                  to="/upload"
                  className="inline-flex items-center gap-2 text-xs font-bold text-orange-600"
                >
                  Upload contract
                  <ArrowRight className="h-3.5 w-3.5" />
                </Link>
              )}
            </div>

            {activeId && (
              <p className="mt-2 text-[10px] leading-5 text-slate-400">
                Start a new conversation to change
                the associated document.
              </p>
            )}
          </header>

          <div
            ref={scrollRef}
            className="min-h-[340px] flex-1 overflow-y-auto overscroll-contain px-4 py-5 sm:px-7"
          >
            <div className="mx-auto max-w-3xl space-y-7">
              {error && (
                <div
                  role="alert"
                  className="flex items-start gap-3 rounded-xl border border-red-200 bg-red-50 p-4 text-xs leading-6 text-red-700"
                >
                  <AlertCircle className="mt-1 h-4 w-4 shrink-0" />

                  <p className="min-w-0 flex-1 break-words">
                    {error}
                  </p>

                  <button
                    type="button"
                    onClick={() => setError("")}
                    aria-label="Dismiss error"
                  >
                    <X className="h-4 w-4" />
                  </button>
                </div>
              )}

              {pollError && (
                <div
                  role="alert"
                  className="rounded-xl border border-amber-200 bg-amber-50 p-4 text-xs leading-6 text-amber-800"
                >
                  <p>{pollError}</p>

                  <button
                    type="button"
                    disabled={busy || sessionLoading}
                    onClick={refreshSession}
                    className="mt-2 inline-flex items-center gap-2 font-bold"
                  >
                    <RefreshCw className="h-3.5 w-3.5" />
                    Resume updates
                  </button>
                </div>
              )}

              {sessionLoading && !activeSession ? (
                <div
                  role="status"
                  className="flex min-h-[300px] items-center justify-center gap-3 text-xs text-slate-500"
                >
                  <Loader2 className="h-6 w-6 animate-spin text-orange-500" />
                  Loading conversation
                </div>
              ) : !activeId && !sending ? (
                <WelcomeScreen
                  documentMode={Boolean(documentId)}
                  onStarter={sendQuestion}
                  disabled={composerDisabled}
                />
              ) : activeId &&
                !activeSession &&
                !sending ? (
                <div className="flex min-h-[250px] flex-col items-center justify-center gap-4 text-center">
                  <MessageSquare className="h-9 w-9 text-orange-400" />

                  <p className="text-sm font-bold">
                    Conversation unavailable
                  </p>

                  <button
                    type="button"
                    onClick={refreshSession}
                    className="lm-btn-secondary"
                  >
                    <RefreshCw className="h-4 w-4" />
                    Retrieve conversation
                  </button>
                </div>
              ) : (
                <>
                  {turns.map((turn) => (
                    <ConversationTurn
                      key={turn.job_id}
                      turn={turn}
                      isAdmin={isAdmin}
                    />
                  ))}

                  {sending && submittedQuestion && (
                    <article className="space-y-5">
                      <div className="flex justify-end">
                        <div className="max-w-[90%] rounded-2xl rounded-tr-sm bg-zinc-950 px-4 py-3 text-sm leading-7 text-white">
                          <p className="whitespace-pre-wrap break-words">
                            {submittedQuestion}
                          </p>
                        </div>
                      </div>

                      <div className="flex items-center gap-3">
                        <AssistantAvatar />

                        <div
                          role="status"
                          className="flex items-center gap-2 text-xs text-slate-500"
                        >
                          <Loader2 className="h-4 w-4 animate-spin text-orange-500" />
                          Submitting question...
                        </div>
                      </div>
                    </article>
                  )}
                </>
              )}
            </div>
          </div>

          <footer className="border-t border-slate-100 bg-slate-50/60 p-3 sm:p-5">
            <div className="mx-auto max-w-3xl">
              {hasRunning && (
                <p className="mb-3 flex items-center gap-2 text-[11px] text-orange-600">
                  <Loader2 className="h-3.5 w-3.5 animate-spin" />
                  A question is currently processing.
                </p>
              )}

              {hasPendingReview && (
                <p className="mb-3 flex items-center gap-2 text-[11px] text-amber-700">
                  <Clock3 className="h-3.5 w-3.5" />
                  One or more responses await human review.
                </p>
              )}

              <form
                onSubmit={(event) => {
                  event.preventDefault();
                  sendQuestion(question);
                }}
                className="rounded-2xl border border-slate-200 bg-white p-3 shadow-sm transition-colors focus-within:border-orange-400"
              >
                <textarea
                  ref={composerRef}
                  value={question}
                  disabled={composerDisabled}
                  maxLength={MAX_QUESTION_LENGTH}
                  rows={3}
                  aria-label="Legal or contract question"
                  onChange={(event) =>
                    setQuestion(event.target.value)
                  }
                  onKeyDown={(event) => {
                    if (
                      event.key === "Enter" &&
                      !event.shiftKey &&
                      !event.nativeEvent.isComposing
                    ) {
                      event.preventDefault();

                      if (!composerDisabled) {
                        sendQuestion(question);
                      }
                    }
                  }}
                  placeholder={
                    composerDisabled
                      ? "Waiting for the current operation..."
                      : documentId
                        ? "Ask about the selected contract..."
                        : "Ask a legal question..."
                  }
                  className="w-full resize-y bg-transparent px-2 py-2 text-sm leading-6 text-slate-800 outline-none placeholder:text-slate-400 disabled:opacity-60"
                />

                <div className="flex flex-wrap items-center justify-between gap-3 border-t border-slate-100 pt-3">
                  <div className="flex items-center gap-2 text-[10px] text-slate-400">
                    {documentId ? (
                      <FileText className="h-4 w-4 text-orange-500" />
                    ) : (
                      <Scale className="h-4 w-4 text-orange-500" />
                    )}

                    {documentId
                      ? "Document mode"
                      : "Legal mode"}

                    <span>·</span>

                    <span className="tabular-nums">
                      {question.length}/
                      {MAX_QUESTION_LENGTH}
                    </span>
                  </div>

                  <div className="flex items-center gap-2">
                    <button
                      type="button"
                      aria-label="Scroll to latest message"
                      onClick={() => {
                        const container =
                          scrollRef.current;

                        if (container) {
                          container.scrollTop =
                            container.scrollHeight;
                        }
                      }}
                      className="rounded-xl border border-slate-200 p-2.5 text-slate-500 hover:text-orange-500"
                    >
                      <ArrowDown className="h-4 w-4" />
                    </button>

                    <button
                      type="submit"
                      disabled={
                        composerDisabled ||
                        !question.trim()
                      }
                      className="lm-btn-primary"
                    >
                      {sending ? (
                        <Loader2 className="h-4 w-4 animate-spin" />
                      ) : (
                        <Send className="h-4 w-4" />
                      )}

                      {sending
                        ? "Sending..."
                        : "Ask LegalMind"}
                    </button>
                  </div>
                </div>
              </form>

              <p className="mt-3 text-center text-[10px] leading-5 text-slate-400">
                AI-generated legal information may
                be incomplete. Verify important
                conclusions with qualified legal
                professionals.
              </p>
            </div>
          </footer>
        </section>
      </div>

      {deleteTarget && (
        <DeleteDialog
          key={deleteTarget.session_id}
          session={deleteTarget}
          deleting={deleting}
          error={deleteError}
          onCancel={() => {
            if (!mutationLock.current) {
              setDeleteTarget(null);
              setDeleteError("");
            }
          }}
          onConfirm={confirmDelete}
        />
      )}
    </div>
  );
}

export default function ChatPage() {
  const { user, loading } = useAuth();

  if (loading) {
    return (
      <div
        role="status"
        className="lm-card flex min-h-[300px] items-center justify-center"
      >
        <Loader2 className="h-7 w-7 animate-spin text-orange-500" />
      </div>
    );
  }

  if (
    !user ||
    !["admin", "user"].includes(user.role) ||
    user.is_active === false
  ) {
    return (
      <div className="lm-card p-8 text-center">
        <LockKeyhole className="mx-auto h-8 w-8 text-orange-500" />

        <h2 className="mt-4 text-sm font-extrabold">
          Authentication required
        </h2>

        <p className="mt-2 text-xs text-slate-500">
          Sign in to access your private
          legal assistant workspace.
        </p>
      </div>
    );
  }

  return (
    <ChatWorkspace
      key={user.user_id || user.id || user.email}
      isAdmin={user.role === "admin"}
    />
  );
}
