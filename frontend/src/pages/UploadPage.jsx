import { useEffect, useState } from "react";
import { useNavigate } from "react-router-dom";
import { CheckCircle2, FileText, Loader2, UploadCloud } from "lucide-react";
import { getDocument, uploadDocument } from "../api/documents";

const ALLOWED_EXTS = [".pdf", ".docx", ".txt"];

export default function UploadPage() {
  const navigate = useNavigate();
  const [file, setFile] = useState(null);
  const [dragOver, setDragOver] = useState(false);
  const [doc, setDoc] = useState(null);
  const [uploading, setUploading] = useState(false);
  const [error, setError] = useState("");

  useEffect(() => {
    if (!doc || (doc.status !== "uploaded" && doc.status !== "processing")) return;
    const timer = setInterval(async () => {
      try {
        setDoc(await getDocument(doc.document_id));
      } catch (err) {
        setError(err.message);
      }
    }, 2000);
    return () => clearInterval(timer);
  }, [doc]);

  function pickFile(selected) {
    setError("");
    if (!selected) return;
    const lower = selected.name.toLowerCase();
    if (!ALLOWED_EXTS.some((ext) => lower.endsWith(ext))) {
      setError("Unsupported file type. Please choose a .pdf, .docx, or .txt file.");
      return;
    }
    if (selected.size > 10 * 1024 * 1024) {
      setError("File exceeds the 10 MB upload limit.");
      return;
    }
    setFile(selected);
  }

  async function handleUpload(e) {
    e.preventDefault();
    if (!file) return;
    setError("");
    setUploading(true);
    try {
      setDoc(await uploadDocument(file));
    } catch (err) {
      setError(err.message);
    } finally {
      setUploading(false);
    }
  }

  const stage = !doc
    ? 0
    : doc.status === "uploaded"
      ? 1
      : doc.status === "processing"
        ? 2
        : doc.status === "ready"
          ? 3
          : 0;

  return (
    <div className="max-w-2xl space-y-6 animate-page-in">
      <div>
        <h1 className="font-display text-2xl font-bold text-[#172033]">Upload Contract</h1>
        <p className="text-sm text-[#667085] mt-1">
          Drop your contract below. Supported formats: <strong>PDF, DOCX, TXT</strong> (max 10 MB).
        </p>
      </div>

      {error && (
        <div role="alert" className="rounded-xl bg-rose-50 border border-rose-200 p-3.5 text-xs text-rose-700 font-medium">
          {error}
        </div>
      )}

      <form onSubmit={handleUpload} className="lm-card p-6 space-y-5">
        <label
          onDragOver={(e) => {
            e.preventDefault();
            setDragOver(true);
          }}
          onDragLeave={() => setDragOver(false)}
          onDrop={(e) => {
            e.preventDefault();
            setDragOver(false);
            pickFile(e.dataTransfer.files?.[0]);
          }}
          className={`flex flex-col items-center justify-center border-2 border-dashed rounded-2xl p-10 cursor-pointer transition-all ${
            dragOver
              ? "border-[#365CF5] bg-[#F4F1FF]"
              : "border-slate-300 hover:border-[#365CF5] hover:bg-[#F5F7FC]"
          }`}
        >
          <div className="w-14 h-14 rounded-2xl bg-gradient-to-br from-[#365CF5]/15 to-[#6558F5]/20 flex items-center justify-center mb-3">
            <UploadCloud className="w-7 h-7 text-[#365CF5]" />
          </div>
          <span className="text-sm font-semibold text-[#172033]">
            {file ? file.name : "Drag & drop your contract here, or click to browse"}
          </span>
          <span className="text-xs text-[#98A2B3] mt-1">
            {file ? `${(file.size / 1024).toFixed(1)} KB selected` : "PDF, DOCX, or TXT up to 10 MB"}
          </span>
          <input
            type="file"
            accept=".pdf,.docx,.txt"
            className="hidden"
            onChange={(e) => pickFile(e.target.files?.[0])}
          />
        </label>

        <button type="submit" disabled={!file || uploading} className="w-full lm-btn-primary py-3 text-sm">
          {uploading && <Loader2 className="w-4 h-4 animate-spin" />}
          {uploading ? "Uploading to LegalMind..." : "Upload & Process Contract"}
        </button>
      </form>

      {doc && (
        <div className="lm-card p-5 space-y-4 animate-page-in">
          <div className="flex items-center justify-between">
            <div className="flex items-center gap-3">
              <div className="w-9 h-9 rounded-xl bg-[#F4F1FF] text-[#6558F5] grid place-items-center">
                <FileText className="w-4 h-4" />
              </div>
              <div>
                <div className="font-semibold text-sm text-[#172033]">{doc.original_filename}</div>
                <div className="text-[11px] font-mono text-[#98A2B3]">{doc.document_id}</div>
              </div>
            </div>
            <span className="px-3 py-1 rounded-full text-xs font-semibold capitalize bg-[#F4F1FF] text-[#6558F5]">
              {doc.status}
            </span>
          </div>

          <div className="grid grid-cols-3 gap-2 text-[11px]">
            {["1. Uploaded", "2. Indexing & Guardrails", "3. Ready"].map((label, i) => (
              <div
                key={label}
                className={`rounded-xl py-2 px-3 text-center font-semibold transition-colors ${
                  stage >= i + 1
                    ? "bg-emerald-50 text-[#18B89A] border border-emerald-200"
                    : "bg-slate-50 text-[#98A2B3]"
                }`}
              >
                {label}
              </div>
            ))}
          </div>

          {(doc.status === "uploaded" || doc.status === "processing") && (
            <div className="flex items-center gap-2 text-xs text-[#667085]">
              <Loader2 className="w-4 h-4 animate-spin text-[#365CF5]" />
              <span>Parsing text, extracting metadata, and indexing embeddings...</span>
            </div>
          )}

          {doc.status === "ready" && (
            <div className="flex flex-wrap items-center justify-between gap-3 pt-1">
              <div className="flex items-center gap-2 text-xs font-semibold text-[#18B89A]">
                <CheckCircle2 className="w-4 h-4" />
                <span>
                  Ready — {doc.page_count} pages · {doc.chunk_count} chunks
                  {doc.withheld_count ? ` · ${doc.withheld_count} withheld` : ""}
                </span>
              </div>
              <button onClick={() => navigate("/documents")} className="lm-btn-primary">
                Analyze This Contract →
              </button>
            </div>
          )}

          {doc.status === "failed" && (
            <div className="rounded-xl bg-rose-50 border border-rose-200 p-3 text-xs text-rose-700">
              Processing failed: {doc.error_message || doc.error_code || "Unknown error"}
            </div>
          )}
        </div>
      )}
    </div>
  );
}