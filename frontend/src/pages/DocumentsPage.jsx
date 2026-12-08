import { useEffect, useState } from "react";
import { useNavigate } from "react-router-dom";
import {
  AlertTriangle,
  BookOpen,
  CheckCircle2,
  ExternalLink,
  FileDown,
  FileText,
  Loader2,
  Play,
  RefreshCw,
  Search,
  ShieldAlert,
  Trash2,
} from "lucide-react";
import {
  downloadReportPdf,
  getComplianceReport,
  getJobResult,
  getRiskReport,
  submitFullAnalysis,
} from "../api/analysis";
import { deleteDocument, listDocuments } from "../api/documents";
import OrchestrationPipeline from "../components/OrchestrationPipeline";

const JOBS_KEY = "legalmind_doc_jobs";
const ACTIVE_KEY = "legalmind_active_job";

const BOILERPLATE = new Set([
  "A potential risk was identified by the configured review rules.",
  "This item was evaluated against the configured policy rules.",
]);

function cleanExplanation(explanation, detail) {
  if (explanation && !BOILERPLATE.has(explanation.trim())) {
    return explanation.trim();
  }
  return (detail || "").trim();
}

function loadJobs() {
  try {
    return JSON.parse(localStorage.getItem(JOBS_KEY) || "{}");
  } catch {
    return {};
  }
}

export default function DocumentsPage() {
  const navigate = useNavigate();
  const [docs, setDocs] = useState([]);
  const [search, setSearch] = useState("");
  const [statusFilter, setStatusFilter] = useState("all");
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [jobs, setJobs] = useState(loadJobs);
  const [activeJobId, setActiveJobId] = useState(() => localStorage.getItem(ACTIVE_KEY) || "");
  const [result, setResult] = useState(null);
  const [compliance, setCompliance] = useState(null);
  const [risks, setRisks] = useState(null);

  async function refreshDocs() {
    setError("");
    try {
      setDocs(await listDocuments());
    } catch (err) {
      setError(err.message);
    } finally {
      setLoading(false);
    }
  }

  useEffect(() => {
    refreshDocs();
  }, []);

  useEffect(() => {
    if (!activeJobId) return;
    localStorage.setItem(ACTIVE_KEY, activeJobId);

    let cancelled = false;
    async function poll() {
      try {
        const r = await getJobResult(activeJobId);
        if (cancelled) return;
        setResult(r);
        if (r.status === "released") {
          const [comp, rsk] = await Promise.all([
            getComplianceReport(activeJobId).catch(() => null),
            getRiskReport(activeJobId).catch(() => null),
          ]);
          if (!cancelled) {
            setCompliance(comp);
            setRisks(rsk);
          }
        }
      } catch (err) {
        if (!cancelled) setError(err.message);
      }
    }

    poll();
    const timer = setInterval(() => {
      if (!result || result.status === "running") poll();
    }, 3000);
    return () => {
      cancelled = true;
      clearInterval(timer);
    };
  }, [activeJobId, result?.status]);

  async function handleAnalyze(docId) {
    setError("");
    setResult(null);
    setCompliance(null);
    setRisks(null);
    try {
      const sub = await submitFullAnalysis(docId);
      const next = { ...jobs, [docId]: sub.job_id };
      setJobs(next);
      localStorage.setItem(JOBS_KEY, JSON.stringify(next));
      setActiveJobId(sub.job_id);
    } catch (err) {
      setError(err.message);
    }
  }

  function handleView(jobId) {
    setError("");
    setResult(null);
    setCompliance(null);
    setRisks(null);
    setActiveJobId(jobId);
  }

  async function handleDelete(docId) {
    if (!window.confirm("Delete this document and its associated reviews?")) return;
    setError("");
    try {
      await deleteDocument(docId);
      setDocs((prev) => prev.filter((d) => d.document_id !== docId));
      const next = { ...jobs };
      if (next[docId] === activeJobId) {
        setActiveJobId("");
        setResult(null);
        localStorage.removeItem(ACTIVE_KEY);
      }
      delete next[docId];
      setJobs(next);
      localStorage.setItem(JOBS_KEY, JSON.stringify(next));
    } catch (err) {
      setError(err.message);
    }
  }

  const filteredDocs = docs.filter((d) => {
    const matchesSearch = d.original_filename.toLowerCase().includes(search.toLowerCase());
    const matchesStatus = statusFilter === "all" || d.status === statusFilter;
    return matchesSearch && matchesStatus;
  });

  const isFlagged = Boolean(result?.notice && !result?.reviewed && result?.status === "released");

  return (
    <div className="max-w-6xl space-y-6 animate-page-in">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="font-display text-2xl font-bold text-[#172033]">Documents &amp; Analysis</h1>
          <p className="text-sm text-[#667085] mt-1">
            Manage contracts and inspect the complete plain-English multi-agent analysis on one page.
          </p>
        </div>
        <button onClick={() => navigate("/upload")} className="lm-btn-primary">
          <FileText className="w-4 h-4" /> Upload Contract
        </button>
      </div>

      {error && (
        <div role="alert" className="rounded-xl bg-rose-50 border border-rose-200 p-3.5 text-xs text-rose-700 font-medium">
          {error}
        </div>
      )}

      <div className="lm-card overflow-hidden">
        <div className="px-5 py-4 border-b border-slate-100 flex flex-wrap items-center justify-between gap-3">
          <div className="flex flex-wrap items-center gap-2.5">
            <div className="relative">
              <Search className="w-3.5 h-3.5 text-slate-400 absolute left-3 top-1/2 -translate-y-1/2" />
              <input
                type="text"
                value={search}
                onChange={(e) => setSearch(e.target.value)}
                placeholder="Search contracts..."
                className="pl-8 pr-3 py-1.5 rounded-xl border border-slate-200 text-xs bg-slate-50/70 focus:bg-white focus:outline-none focus:ring-2 focus:ring-[#365CF5]/30"
              />
            </div>
            <select
              value={statusFilter}
              onChange={(e) => setStatusFilter(e.target.value)}
              className="rounded-xl border border-slate-200 px-3 py-1.5 text-xs bg-white"
            >
              <option value="all">All statuses</option>
              <option value="ready">Ready</option>
              <option value="processing">Processing</option>
              <option value="failed">Failed</option>
            </select>
          </div>
          <button onClick={refreshDocs} className="lm-btn-secondary py-1.5 px-3" title="Refresh">
            <RefreshCw className="w-3.5 h-3.5" /> Refresh
          </button>
        </div>

        {loading ? (
          <div className="p-6 text-sm text-[#667085]">Loading documents...</div>
        ) : filteredDocs.length === 0 ? (
          <div className="p-8 text-center text-sm text-[#667085]">No matching documents found.</div>
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full text-sm">
              <thead className="bg-[#F5F7FC] text-left text-[11px] font-semibold uppercase tracking-wider text-[#667085]">
                <tr>
                  <th className="px-5 py-3">Document</th>
                  <th className="px-5 py-3">Status</th>
                  <th className="px-5 py-3">Pages / Chunks</th>
                  <th className="px-5 py-3 text-right">Actions</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100">
                {filteredDocs.map((d) => (
                  <tr key={d.document_id} className="hover:bg-slate-50/70 transition-colors">
                    <td className="px-5 py-3.5">
                      <div className="font-semibold text-[#172033]">{d.original_filename}</div>
                      <div className="text-[11px] font-mono text-[#98A2B3]">{d.document_id}</div>
                    </td>
                    <td className="px-5 py-3.5">
                      <span
                        className={`inline-flex px-2.5 py-0.5 rounded-full text-[11px] font-semibold capitalize ${
                          d.status === "ready"
                            ? "bg-emerald-50 text-[#18B89A]"
                            : d.status === "failed"
                              ? "bg-rose-50 text-[#F47777]"
                              : "bg-amber-50 text-amber-700"
                        }`}
                      >
                        {d.status}
                      </span>
                    </td>
                    <td className="px-5 py-3.5 text-xs text-[#667085]">
                      {d.page_count ?? 0} pages · {d.chunk_count ?? 0} chunks
                    </td>
                    <td className="px-5 py-3.5 text-right space-x-2">
                      {jobs[d.document_id] && (
                        <button onClick={() => handleView(jobs[d.document_id])} className="lm-btn-secondary py-1.5 px-3">
                          View Report
                        </button>
                      )}
                      <button
                        onClick={() => handleAnalyze(d.document_id)}
                        disabled={d.status !== "ready"}
                        className="lm-btn-primary py-1.5 px-3"
                      >
                        <Play className="w-3.5 h-3.5" /> Analyze
                      </button>
                      <button
                        onClick={() => handleDelete(d.document_id)}
                        aria-label={`Delete ${d.original_filename}`}
                        className="inline-flex items-center p-2 rounded-xl border border-slate-200 text-rose-600 hover:bg-rose-50"
                      >
                        <Trash2 className="w-3.5 h-3.5" />
                      </button>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </div>

      {activeJobId && (
        <div className="space-y-5 animate-page-in">
          {result?.orchestration && <OrchestrationPipeline orchestration={result.orchestration} />}

          <div className="lm-card p-6 sm:p-8 space-y-7">
            <div className="flex flex-wrap items-center justify-between gap-3 border-b border-slate-100 pb-4">
              <div>
                <h2 className="font-display text-xl font-bold text-[#172033]">Contract Intelligence Report</h2>
                <div className="text-xs font-mono text-[#98A2B3]">Job: {activeJobId}</div>
              </div>
              {result?.status === "released" && (
                <button
                  onClick={() => downloadReportPdf(activeJobId).catch((e) => setError(e.message))}
                  className="lm-btn-primary"
                >
                  <FileDown className="w-4 h-4" /> Download PDF
                </button>
              )}
            </div>

            {(!result || result.status === "running") && (
              <div className="rounded-2xl bg-[#F4F1FF] border border-indigo-200/70 p-4 flex items-center gap-3 text-sm text-[#172033]">
                <Loader2 className="w-5 h-5 animate-spin text-[#6558F5] shrink-0" />
                <div>
                  <div className="font-semibold">Multi-Agent Pipeline Running</div>
                  <div className="text-xs text-[#667085] mt-0.5">
                    Running Contract → Research → Compliance → Risk → Verification → Summary (continues safely if you switch pages).
                  </div>
                </div>
              </div>
            )}

            {isFlagged && (
              <div className="rounded-2xl bg-amber-50 border border-amber-200 p-4 flex flex-wrap items-center justify-between gap-3">
                <div className="flex items-start gap-2.5 text-xs text-amber-900">
                  <AlertTriangle className="w-4 h-4 text-amber-600 shrink-0 mt-0.5" />
                  <div>
                    <div className="font-bold">Human Review Recommended</div>
                    <div className="mt-0.5">{result.notice}</div>
                  </div>
                </div>
                <button
                  onClick={() => navigate("/review")}
                  className="inline-flex items-center gap-1.5 px-3.5 py-2 rounded-xl bg-amber-600 text-white text-xs font-semibold hover:bg-amber-700"
                >
                  Open Human Review <ExternalLink className="w-3.5 h-3.5" />
                </button>
              </div>
            )}

            {(result?.status === "pending_review" || result?.status === "rejected" || result?.status === "failed") && (
              <div className="rounded-2xl bg-amber-50 border border-amber-200 p-4 text-sm text-amber-900">
                <strong className="capitalize">{result.status.replaceAll("_", " ")}:</strong> {result.notice}
                {result.reviewer_note && <div className="mt-1 text-xs">Note: {result.reviewer_note}</div>}
              </div>
            )}

            {result?.status === "released" && result.summary && (
              <div className="space-y-8">
                {/* 1. Overall Contract Summary */}
                <section className="space-y-2">
                  <h3 className="text-xs font-bold uppercase tracking-wider text-[#6558F5]">
                    1. Overall Contract Summary
                  </h3>
                  <p className="text-sm text-[#172033] leading-relaxed bg-[#F5F7FC] rounded-2xl p-4 border border-slate-200/70">
                    {result.summary.overview}
                  </p>
                </section>

                {/* 2. Key Contract Facts */}
                {result.summary.key_facts?.length > 0 && (
                  <section className="space-y-2.5">
                    <h3 className="text-xs font-bold uppercase tracking-wider text-[#365CF5]">
                      2. Key Contract Facts
                    </h3>
                    <ul className="list-disc pl-5 space-y-1.5 text-sm text-[#172033]">
                      {result.summary.key_facts.slice(0, 10).map((fact, idx) => (
                        <li key={idx}>{typeof fact === "string" ? fact : fact?.text}</li>
                      ))}
                    </ul>
                  </section>
                )}

                {/* 3. Contract Risks */}
                {risks && (
                  <section className="space-y-3">
                    <div className="flex flex-wrap items-center justify-between gap-2">
                      <h3 className="text-xs font-bold uppercase tracking-wider text-[#F47777] flex items-center gap-1.5">
                        <ShieldAlert className="w-4 h-4" />
                        3. Contract Risks
                      </h3>
                      <span className="px-3 py-1 rounded-full text-xs font-bold uppercase bg-rose-50 text-rose-700 border border-rose-200">
                        Overall: {risks.score.level.replaceAll("_", " ")} ({risks.score.total_points} pts)
                      </span>
                    </div>

                    <ul className="space-y-2.5">
                      {risks.findings.map((f, idx) => (
                        <li key={idx} className="rounded-2xl border border-slate-200 p-4 space-y-1.5">
                          <div className="flex flex-wrap items-center justify-between gap-2">
                            <span className="font-semibold text-sm text-[#172033]">{f.rule_name}</span>
                            <span className="text-[11px] font-semibold uppercase px-2.5 py-0.5 rounded-full bg-slate-100 text-[#172033]">
                              {f.severity} · {f.outcome.replaceAll("_", " ")}
                            </span>
                          </div>
                          <p className="text-xs text-[#667085] leading-relaxed">
                            {cleanExplanation(f.explanation, f.detail)}
                          </p>
                          {f.evidence?.length > 0 && (
                            <div className="text-[11px] text-[#98A2B3] italic">
                              Evidence: &ldquo;{f.evidence[0].quote}&rdquo; [{f.evidence[0].label}]
                            </div>
                          )}
                        </li>
                      ))}

                      {risks.candidates?.map((c, idx) => (
                        <li key={`cand-${idx}`} className="rounded-2xl border border-amber-200 bg-amber-50/40 p-4 space-y-1.5">
                          <div className="flex flex-wrap items-center justify-between gap-2">
                            <span className="font-semibold text-sm text-[#172033]">{c.title}</span>
                            <span className="text-[11px] font-semibold uppercase px-2.5 py-0.5 rounded-full bg-amber-100 text-amber-800">
                              {c.category} · Suggested for review
                            </span>
                          </div>
                          <p className="text-xs text-[#667085] leading-relaxed">{c.description}</p>
                          {c.evidence?.length > 0 && (
                            <div className="text-[11px] text-[#98A2B3] italic">
                              Evidence: &ldquo;{c.evidence[0].quote}&rdquo; [{c.evidence[0].label}]
                            </div>
                          )}
                        </li>
                      ))}
                    </ul>
                  </section>
                )}

                {/* 4. Compliance Checks */}
                {compliance && (
                  <section className="space-y-3">
                    <h3 className="text-xs font-bold uppercase tracking-wider text-[#18B89A] flex items-center gap-1.5">
                      <CheckCircle2 className="w-4 h-4" />
                      4. Compliance Checks
                    </h3>
                    <ul className="space-y-2.5">
                      {compliance.findings.map((f, idx) => (
                        <li key={idx} className="rounded-2xl border border-slate-200 p-4 space-y-1.5">
                          <div className="flex flex-wrap items-center justify-between gap-2">
                            <span className="font-semibold text-sm text-[#172033]">{f.rule_name}</span>
                            <span
                              className={`text-[11px] font-semibold uppercase px-2.5 py-0.5 rounded-full ${
                                f.status === "compliant"
                                  ? "bg-emerald-50 text-[#18B89A]"
                                  : f.status === "non_compliant"
                                    ? "bg-rose-50 text-rose-700"
                                    : "bg-amber-50 text-amber-700"
                              }`}
                            >
                              {f.status.replaceAll("_", " ")}
                            </span>
                          </div>
                          <p className="text-xs text-[#667085] leading-relaxed">
                            {cleanExplanation(f.explanation, f.detail)}
                          </p>
                          {f.evidence?.length > 0 && (
                            <div className="text-[11px] text-[#98A2B3] italic">
                              Evidence: &ldquo;{f.evidence[0].quote}&rdquo; [{f.evidence[0].label}]
                            </div>
                          )}
                        </li>
                      ))}
                    </ul>
                  </section>
                )}

                {/* 5. Recommendations */}
                {(result.recommendations?.length > 0 ||
                  result.orchestration?.legal_references?.length > 0) && (
                  <section className="space-y-2.5">
                    <h3 className="text-xs font-bold uppercase tracking-wider text-[#365CF5] flex items-center gap-1.5">
                      <BookOpen className="w-4 h-4" />
                      5. Recommendations
                    </h3>
                    <ul className="list-disc pl-5 space-y-1.5 text-sm text-[#172033]">
                      {result.recommendations?.map((rec, idx) => (
                        <li key={idx}>{rec.text}</li>
                      ))}
                      {result.orchestration?.legal_references?.map((ref, idx) => (
                        <li key={`ref-${idx}`}>
                          Cross-check against <strong>{ref.source_title}</strong>
                          {ref.page_number ? ` (p. ${ref.page_number})` : ""} in the Legal Knowledge Base.
                        </li>
                      ))}
                    </ul>
                  </section>
                )}
              </div>
            )}
          </div>
        </div>
      )}
    </div>
  );
}