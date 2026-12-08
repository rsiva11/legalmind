import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import {
  ArrowRight,
  CheckCircle2,
  Clock,
  FileSearch,
  FileText,
  MessageSquare,
  ShieldAlert,
  ShieldCheck,
  Sparkles,
  Upload,
} from "lucide-react";
import { listDocuments } from "../api/documents";
import { getReviewQueue } from "../api/governance";
import { useAuth } from "../context/AuthContext";

function StatCard({ label, value, icon: Icon, gradient, textColor }) {
  return (
    <div className="lm-card-hover p-5 flex items-center justify-between">
      <div>
        <div className="text-xs font-medium text-[#667085]">{label}</div>
        <div className={`font-display text-3xl font-extrabold mt-1 ${textColor}`}>{value}</div>
      </div>
      <div className={`w-11 h-11 rounded-2xl ${gradient} text-white grid place-items-center shadow-sm`}>
        <Icon className="w-5 h-5" />
      </div>
    </div>
  );
}

export default function DashboardPage() {
  const { user, isReviewer } = useAuth();
  const [docs, setDocs] = useState([]);
  const [reviewCount, setReviewCount] = useState(0);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");

  useEffect(() => {
    const tasks = [listDocuments().then(setDocs)];
    if (isReviewer) {
      tasks.push(getReviewQueue().then((q) => setReviewCount(q.length)).catch(() => {}));
    }
    Promise.all(tasks)
      .catch((err) => setError(err.message))
      .finally(() => setLoading(false));
  }, [isReviewer]);

  const readyCount = docs.filter((d) => d.status === "ready").length;
  const processingCount = docs.filter((d) => d.status === "uploaded" || d.status === "processing").length;
  const failedCount = docs.filter((d) => d.status === "failed").length;

  return (
    <div className="max-w-6xl space-y-6 animate-page-in">
      <div className="rounded-3xl bg-gradient-to-r from-[#101B35] via-[#273B7A] to-[#365CF5] text-white p-6 sm:p-8 flex flex-wrap items-center justify-between gap-4 relative overflow-hidden shadow-md">
        <div className="absolute -right-12 -top-12 w-48 h-48 rounded-full bg-[#27C5E8]/20 blur-2xl" />
        <div className="relative z-10 max-w-xl space-y-1.5">
          <div className="inline-flex items-center gap-1.5 px-2.5 py-0.5 rounded-full bg-white/15 text-[11px] font-semibold text-[#27C5E8]">
            <Sparkles className="w-3.5 h-3.5" />
            LegalMind AI Workspace
          </div>
          <h1 className="font-display text-2xl sm:text-3xl font-extrabold">
            Good morning! Welcome to LegalMind.
          </h1>
          <p className="text-sm text-indigo-100">
            Your intelligent legal workspace is ready, {user?.full_name}. Let&apos;s simplify your legal work.
          </p>
        </div>
        <div className="relative z-10 flex flex-wrap gap-2.5">
          <Link
            to="/upload"
            className="inline-flex items-center gap-2 px-4 py-2.5 rounded-xl bg-white text-[#101B35] text-xs font-bold hover:bg-indigo-50 transition-colors shadow-sm"
          >
            <Upload className="w-4 h-4 text-[#365CF5]" />
            Upload Contract
          </Link>
          <Link
            to="/chat"
            className="inline-flex items-center gap-2 px-4 py-2.5 rounded-xl bg-white/15 text-white text-xs font-semibold hover:bg-white/25 transition-colors"
          >
            <MessageSquare className="w-4 h-4" />
            Ask Legal Chat
          </Link>
        </div>
      </div>

      {error && (
        <div className="rounded-xl bg-rose-50 border border-rose-200 p-3 text-xs text-rose-700 font-medium">
          {error}
        </div>
      )}

      <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-4">
        <StatCard
          label="Total Contracts"
          value={loading ? "…" : docs.length}
          icon={FileText}
          gradient="bg-gradient-to-br from-[#365CF5] to-[#6558F5]"
          textColor="text-[#172033]"
        />
        <StatCard
          label="Ready for Analysis"
          value={loading ? "…" : readyCount}
          icon={CheckCircle2}
          gradient="bg-gradient-to-br from-[#18B89A] to-[#27C5E8]"
          textColor="text-[#18B89A]"
        />
        <StatCard
          label="Processing"
          value={loading ? "…" : processingCount}
          icon={Clock}
          gradient="bg-gradient-to-br from-[#F5B942] to-amber-500"
          textColor="text-amber-600"
        />
        <StatCard
          label={isReviewer ? "Awaiting Human Review" : "Failed Processing"}
          value={loading ? "…" : isReviewer ? reviewCount : failedCount}
          icon={isReviewer ? ShieldCheck : ShieldAlert}
          gradient="bg-gradient-to-br from-[#9B6BFA] to-[#6558F5]"
          textColor="text-[#6558F5]"
        />
      </div>

      <div className="grid grid-cols-1 md:grid-cols-3 gap-4">
        <Link to="/documents" className="lm-card-hover p-5 flex items-center justify-between group">
          <div className="flex items-start gap-3">
            <div className="w-9 h-9 rounded-xl bg-[#F4F1FF] text-[#6558F5] grid place-items-center shrink-0">
              <FileSearch className="w-4 h-4" />
            </div>
            <div>
              <div className="font-semibold text-sm text-[#172033]">Document Analysis</div>
              <div className="text-xs text-[#667085] mt-0.5">Run 6-agent review &amp; export PDF</div>
            </div>
          </div>
          <ArrowRight className="w-4 h-4 text-slate-300 group-hover:text-[#365CF5] group-hover:translate-x-0.5 transition-all" />
        </Link>

        <Link to="/chat" className="lm-card-hover p-5 flex items-center justify-between group">
          <div className="flex items-start gap-3">
            <div className="w-9 h-9 rounded-xl bg-cyan-50 text-[#27C5E8] grid place-items-center shrink-0">
              <MessageSquare className="w-4 h-4" />
            </div>
            <div>
              <div className="font-semibold text-sm text-[#172033]">Legal Assistant Chat</div>
              <div className="text-xs text-[#667085] mt-0.5">Contract Q&amp;A &amp; legal concepts</div>
            </div>
          </div>
          <ArrowRight className="w-4 h-4 text-slate-300 group-hover:text-[#365CF5] group-hover:translate-x-0.5 transition-all" />
        </Link>

        <Link
          to={isReviewer ? "/review" : "/upload"}
          className="lm-card-hover p-5 flex items-center justify-between group"
        >
          <div className="flex items-start gap-3">
            <div className="w-9 h-9 rounded-xl bg-emerald-50 text-[#18B89A] grid place-items-center shrink-0">
              {isReviewer ? <ShieldCheck className="w-4 h-4" /> : <Upload className="w-4 h-4" />}
            </div>
            <div>
              <div className="font-semibold text-sm text-[#172033]">
                {isReviewer ? "Human Review Queue" : "Upload New Contract"}
              </div>
              <div className="text-xs text-[#667085] mt-0.5">
                {isReviewer ? "Approve or escalate flagged items" : "PDF, DOCX, or TXT up to 10 MB"}
              </div>
            </div>
          </div>
          <ArrowRight className="w-4 h-4 text-slate-300 group-hover:text-[#365CF5] group-hover:translate-x-0.5 transition-all" />
        </Link>
      </div>

      <div className="lm-card overflow-hidden">
        <div className="px-6 py-4 border-b border-slate-100 flex items-center justify-between">
          <h2 className="font-display font-bold text-sm text-[#172033]">Recent Documents</h2>
          <Link to="/documents" className="text-xs font-semibold text-[#365CF5] hover:underline">
            View all →
          </Link>
        </div>

        {loading ? (
          <div className="p-6 space-y-2.5">
            <div className="h-4 w-2/3 rounded bg-slate-100 animate-pulse" />
            <div className="h-4 w-1/2 rounded bg-slate-100 animate-pulse" />
          </div>
        ) : docs.length === 0 ? (
          <div className="p-10 text-center space-y-2">
            <FileText className="w-8 h-8 text-slate-300 mx-auto" />
            <div className="text-sm font-semibold text-[#172033]">No contracts yet</div>
            <p className="text-xs text-[#667085]">Upload your first contract to begin AI-assisted review.</p>
          </div>
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full text-sm">
              <thead className="bg-[#F5F7FC] text-left text-[11px] font-semibold uppercase tracking-wider text-[#667085]">
                <tr>
                  <th className="px-6 py-3">Contract</th>
                  <th className="px-6 py-3">Status</th>
                  <th className="px-6 py-3">Pages / Chunks</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100">
                {docs.slice(0, 5).map((d) => (
                  <tr key={d.document_id} className="hover:bg-slate-50/70 transition-colors">
                    <td className="px-6 py-3.5 font-medium text-[#172033]">{d.original_filename}</td>
                    <td className="px-6 py-3.5">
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
                    <td className="px-6 py-3.5 text-xs text-[#667085]">
                      {d.page_count ?? 0} pages · {d.chunk_count ?? 0} chunks
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </div>
    </div>
  );
}