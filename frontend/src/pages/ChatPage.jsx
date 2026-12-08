import { useEffect, useState } from "react";
import { Loader2, MessageSquarePlus, Send, Sparkles, Trash2 } from "lucide-react";
import { askChat, deleteChatSession, getChatSession, listChatSessions } from "../api/chat";
import { listDocuments } from "../api/documents";

const STARTERS = [
  "What is an NDA?",
  "What makes consent free under Indian contract law?",
  "What is a termination notice period?",
];

function AnswerCard({ turn }) {
  const res = turn.result;
  if (!res || res.status === "running") {
    return (
      <div className="flex items-center gap-2 text-xs text-slate-500 py-2">
        <Loader2 className="w-4 h-4 animate-spin text-indigo-600" />
        <span>Researching and verifying answer...</span>
      </div>
    );
  }

  if (res.status !== "released") {
    return (
      <div className="rounded-xl bg-amber-50 border border-amber-200 p-3 text-xs text-amber-800">
        <strong className="capitalize">{res.status.replace("_", " ")}:</strong> {res.notice}
      </div>
    );
  }

  const ans = res.document_answer || res.legal_answer;
  if (!ans) {
    return <div className="text-xs text-slate-500">No answer returned.</div>;
  }

  return (
    <div className="space-y-3 text-sm text-slate-800 animate-fade-in">
      <div className="flex flex-wrap items-center gap-2 text-[11px]">
        <span className="px-2.5 py-0.5 rounded-full bg-slate-200/70 text-slate-700 font-semibold uppercase">
          {ans.status}
        </span>
        {ans.source && (
          <span className="px-2.5 py-0.5 rounded-full bg-indigo-50 text-indigo-700 font-semibold">
            {ans.source === "knowledge_base"
              ? "Verified Knowledge Base"
              : ans.source === "llm_general"
                ? "General Legal Info"
                : ans.source}
          </span>
        )}
      </div>

      <p className="leading-relaxed whitespace-pre-wrap">{ans.answer}</p>

      {ans.key_points?.length > 0 && (
        <ul className="list-disc pl-5 space-y-1 text-xs text-slate-700">
          {ans.key_points.map((pt, idx) => (
            <li key={idx}>{pt}</li>
          ))}
        </ul>
      )}

      {ans.citations?.length > 0 && (
        <div className="border-t border-slate-200/70 pt-2 space-y-1.5">
          <div className="text-[10px] font-semibold text-slate-500 uppercase tracking-wider">Citations</div>
          <div className="flex flex-wrap gap-1.5">
            {ans.citations.map((c, idx) => (
              <span
                key={idx}
                className="text-[11px] px-2.5 py-1 rounded-lg bg-white border border-slate-200 text-slate-700"
              >
                [{c.label}] {c.source_title || c.document_id}
                {c.page_number ? ` (p. ${c.page_number})` : ""}
              </span>
            ))}
          </div>
        </div>
      )}

      {ans.disclaimer && <p className="text-[11px] text-slate-400 italic">{ans.disclaimer}</p>}
    </div>
  );
}

export default function ChatPage() {
  const [sessions, setSessions] = useState([]);
  const [docs, setDocs] = useState([]);
  const [activeSession, setActiveSession] = useState(null);
  const [selectedDocId, setSelectedDocId] = useState("");
  const [question, setQuestion] = useState("");
  const [sending, setSending] = useState(false);
  const [error, setError] = useState("");

  useEffect(() => {
    listChatSessions().then(setSessions).catch(() => {});
    listDocuments()
      .then((all) => setDocs(all.filter((d) => d.status === "ready")))
      .catch(() => {});
  }, []);

  const hasRunningTurn = activeSession?.turns?.some(
    (t) => !t.result || t.result.status === "running"
  );

  useEffect(() => {
    if (!activeSession?.session_id || !hasRunningTurn) return;
    const timer = setInterval(async () => {
      try {
        setActiveSession(await getChatSession(activeSession.session_id));
      } catch (err) {
        setError(err.message);
      }
    }, 2500);
    return () => clearInterval(timer);
  }, [activeSession?.session_id, hasRunningTurn]);

  async function selectSession(sessionId) {
    setError("");
    try {
      const detail = await getChatSession(sessionId);
      setActiveSession(detail);
      setSelectedDocId(detail.document_id || "");
    } catch (err) {
      setError(err.message);
    }
  }

  async function handleDeleteSession(e, sessionId) {
    e.stopPropagation();
    setError("");
    try {
      await deleteChatSession(sessionId);
      setSessions((prev) => prev.filter((s) => s.session_id !== sessionId));
      if (activeSession?.session_id === sessionId) setActiveSession(null);
    } catch (err) {
      setError(err.message);
    }
  }

  async function sendQuestion(text) {
    if (!text.trim()) return;
    setError("");
    setSending(true);
    try {
      const res = await askChat({
        question: text.trim(),
        documentId: activeSession ? activeSession.document_id : selectedDocId || null,
        sessionId: activeSession?.session_id || null,
      });
      setQuestion("");
      setActiveSession(await getChatSession(res.session_id));
      setSessions(await listChatSessions());
    } catch (err) {
      setError(err.message);
    } finally {
      setSending(false);
    }
  }

  return (
    <div className="h-[calc(100vh-6.5rem)] flex gap-5 animate-fade-in">
      <aside className="w-64 bg-white rounded-2xl border border-slate-200/80 flex flex-col overflow-hidden shrink-0 shadow-sm">
        <div className="p-3 border-b border-slate-100">
          <button
            onClick={() => {
              setActiveSession(null);
              setError("");
            }}
            className="w-full flex items-center justify-center gap-2 rounded-xl bg-slate-900 text-white py-2.5 text-xs font-semibold hover:bg-slate-800 transition-colors"
          >
            <MessageSquarePlus className="w-4 h-4" />
            New Chat
          </button>
        </div>
        <div className="flex-1 overflow-y-auto p-2 space-y-1">
          {sessions.length === 0 ? (
            <div className="p-3 text-xs text-slate-400">No chat history yet.</div>
          ) : (
            sessions.map((s) => (
              <div
                key={s.session_id}
                onClick={() => selectSession(s.session_id)}
                className={`group flex items-center justify-between gap-2 px-3 py-2.5 rounded-xl text-xs cursor-pointer transition-colors ${
                  activeSession?.session_id === s.session_id
                    ? "bg-indigo-50 text-indigo-900 font-medium"
                    : "text-slate-700 hover:bg-slate-100"
                }`}
              >
                <div className="min-w-0 flex-1">
                  <div className="truncate">{s.title}</div>
                  <div className="text-[10px] text-slate-400 mt-0.5">
                    {s.document_id ? "Document Q&A" : "General Legal"} • {s.turn_count} turn(s)
                  </div>
                </div>
                <button
                  type="button"
                  onClick={(e) => handleDeleteSession(e, s.session_id)}
                  title="Delete chat"
                  className="opacity-0 group-hover:opacity-100 p-1 rounded-lg text-slate-400 hover:text-rose-600 hover:bg-rose-50 transition-opacity"
                >
                  <Trash2 className="w-3.5 h-3.5" />
                </button>
              </div>
            ))
          )}
        </div>
      </aside>

      <section className="flex-1 bg-white rounded-2xl border border-slate-200/80 flex flex-col overflow-hidden shadow-sm">
        <div className="px-5 py-3.5 border-b border-slate-100 flex flex-wrap items-center justify-between gap-4">
          <div>
            <h1 className="text-base font-bold text-slate-900">
              {activeSession ? activeSession.title : "LegalMind Assistant"}
            </h1>
            <p className="text-xs text-slate-500">
              Pick a contract for grounded Document Q&amp;A, or ask general legal questions.
            </p>
          </div>
          <select
            value={activeSession ? activeSession.document_id || "" : selectedDocId}
            disabled={Boolean(activeSession)}
            onChange={(e) => setSelectedDocId(e.target.value)}
            className="rounded-xl border border-slate-300 px-3 py-1.5 text-xs bg-white disabled:bg-slate-100"
          >
            <option value="">General Legal Assistant (no document)</option>
            {docs.map((d) => (
              <option key={d.document_id} value={d.document_id}>
                Contract: {d.original_filename}
              </option>
            ))}
          </select>
        </div>

        <div className="flex-1 overflow-y-auto p-5 space-y-5">
          {error && (
            <div className="rounded-xl bg-rose-50 border border-rose-200 p-3 text-xs text-rose-700">
              {error}
            </div>
          )}

          {!activeSession && (
            <div className="max-w-lg mx-auto text-center space-y-4 mt-14">
              <div className="w-11 h-11 rounded-2xl bg-indigo-50 flex items-center justify-center mx-auto">
                <Sparkles className="w-5 h-5 text-indigo-600" />
              </div>
              <div className="text-sm font-medium text-slate-700">
                Ask about a clause in your contract, or try a starter question:
              </div>
              <div className="flex flex-wrap justify-center gap-2">
                {STARTERS.map((q) => (
                  <button
                    key={q}
                    onClick={() => sendQuestion(q)}
                    className="px-3 py-1.5 rounded-full border border-slate-200 bg-slate-50 hover:bg-indigo-50 hover:border-indigo-300 text-xs text-slate-700 transition-colors"
                  >
                    {q}
                  </button>
                ))}
              </div>
            </div>
          )}

          {activeSession?.turns?.map((turn) => (
            <div key={turn.job_id} className="space-y-3">
              <div className="flex justify-end">
                <div className="max-w-xl rounded-2xl rounded-tr-sm bg-slate-900 text-white px-4 py-2.5 text-sm shadow-sm">
                  {turn.question}
                </div>
              </div>
              <div className="max-w-2xl rounded-2xl rounded-tl-sm bg-slate-50 border border-slate-200/80 p-4">
                <AnswerCard turn={turn} />
              </div>
            </div>
          ))}
        </div>

        <form
          onSubmit={(e) => {
            e.preventDefault();
            sendQuestion(question);
          }}
          className="p-4 border-t border-slate-100 flex gap-2 bg-slate-50/40"
        >
          <input
            type="text"
            value={question}
            onChange={(e) => setQuestion(e.target.value)}
            placeholder="Ask a legal or contract question..."
            className="flex-1 rounded-xl border border-slate-300 bg-white px-4 py-2.5 text-sm focus:outline-none focus:ring-2 focus:ring-indigo-500"
          />
          <button
            type="submit"
            disabled={sending || !question.trim()}
            className="inline-flex items-center gap-1.5 rounded-xl bg-indigo-600 text-white px-5 py-2.5 text-sm font-semibold hover:bg-indigo-700 disabled:opacity-50 transition-colors"
          >
            <Send className="w-4 h-4" />
            Ask
          </button>
        </form>
      </section>
    </div>
  );
}