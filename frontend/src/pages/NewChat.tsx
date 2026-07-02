import { useEffect, useState } from "react";
import {
  confirmCandidates,
  confirmJD,
  exportResults,
  getRankings,
  runRanking,
  uploadCandidates,
  uploadJD,
} from "../api/client";
import ExportModal from "../components/ExportModal";
import ResultsTable from "../components/ResultsTable";
import { notifyJobsChanged } from "../lib/jobEvents";
import type { ExportFormat, Job, RankingRow } from "../types";

type Step = "upload_jd" | "confirm_jd" | "upload_candidates" | "confirm_candidates" | "ranking" | "results";

const STEP_LABELS: { key: Step; label: string }[] = [
  { key: "upload_jd", label: "Job description" },
  { key: "upload_candidates", label: "Candidate dataset" },
  { key: "ranking", label: "AI ranking" },
  { key: "results", label: "Results" },
];

// Cycled during the ranking step so it reads as "still working through stages"
// rather than one static line the whole time.
const RANKING_MESSAGES = [
  "Embedding candidates…",
  "Comparing against the job description…",
  "Scoring semantic + signal matches…",
  "Checking for honeypot / low-availability candidates…",
  "Sorting final rankings…",
];

function stepIndex(step: Step): number {
  if (step === "upload_jd" || step === "confirm_jd") return 0;
  if (step === "upload_candidates" || step === "confirm_candidates") return 1;
  if (step === "ranking") return 2;
  return 3;
}

/** Small inline spinner — used anywhere we need "this is actively working". */
function Spinner({ className = "h-4 w-4" }: { className?: string }) {
  return (
    <svg className={`animate-spin ${className}`} viewBox="0 0 24 24" fill="none" aria-hidden="true">
      <circle className="opacity-20" cx="12" cy="12" r="10" stroke="currentColor" strokeWidth="3" />
      <path
        className="opacity-90"
        d="M22 12a10 10 0 0 0-10-10"
        stroke="currentColor"
        strokeWidth="3"
        strokeLinecap="round"
      />
    </svg>
  );
}

/**
 * Rotating-corner box loader. Two squares chase each other around the
 * corners of a 65px frame via `inset` keyframes. Plain <style> (not
 * <style jsx>, which is Next.js-only and doesn't work in Vite) so it's a
 * drop-in global keyframe — safe here since only one instance mounts at a
 * time (the ranking step), but if you ever render this twice on one page,
 * move the <style> block up into index.css once instead of inlining it.
 */
function CornerBoxLoader() {
  return (
    <div className="relative aspect-square w-[65px]">
      <span className="loader-box absolute rounded-[10px] shadow-[inset_0_0_0_3px] shadow-ink" />
      <span className="loader-box loader-box-delay absolute rounded-[10px] shadow-[inset_0_0_0_3px] shadow-accent" />
      <style>{`
        @keyframes loaderCornerAnim {
          0%    { inset: 0 35px 35px 0; }
          12.5% { inset: 0 35px 0 0; }
          25%   { inset: 35px 35px 0 0; }
          37.5% { inset: 35px 0 0 0; }
          50%   { inset: 35px 0 0 35px; }
          62.5% { inset: 0 0 0 35px; }
          75%   { inset: 0 0 35px 35px; }
          87.5% { inset: 0 0 35px 0; }
          100%  { inset: 0 35px 35px 0; }
        }
        .loader-box {
          animation: loaderCornerAnim 2.5s infinite;
        }
        .loader-box-delay {
          animation-delay: -1.25s;
        }
      `}</style>
    </div>
  );
}

/**
 * Full-panel loader for the ranking step. Cycles through status messages and
 * shows elapsed seconds so a slow-but-fine run is visually distinguishable
 * from a hang — if this is still at 0:05 forever, something's actually stuck.
 */
function RankingLoader() {
  const [elapsedMs, setElapsedMs] = useState(0);
  const [messageIndex, setMessageIndex] = useState(0);

  useEffect(() => {
    const start = Date.now();
    const tick = setInterval(() => setElapsedMs(Date.now() - start), 100);
    // Advance the status message every ~3.5s — purely cosmetic, not tied to
    // real backend progress (we don't have granular progress events yet).
    const messageTick = setInterval(() => {
      setMessageIndex((i) => (i + 1) % RANKING_MESSAGES.length);
    }, 3500);
    return () => {
      clearInterval(tick);
      clearInterval(messageTick);
    };
  }, []);

  const seconds = (elapsedMs / 1000).toFixed(1);

  return (
    <div className="rounded-xl border border-line bg-white p-10 text-center">
      <div className="flex flex-col items-center gap-4">
        <CornerBoxLoader />
        <div>
          <p className="font-mono text-sm text-ink/70">{RANKING_MESSAGES[messageIndex]}</p>
          <p className="mt-1 font-mono text-xs text-ink/35">{seconds}s elapsed</p>
        </div>
        <p className="max-w-sm text-xs text-ink/40">
          Large candidate sets can take a while on first run while the embedding model loads. This won't
          time out — leave the tab open.
        </p>
      </div>
    </div>
  );
}

export default function NewChat() {
  const [step, setStep] = useState<Step>("upload_jd");
  const [job, setJob] = useState<Job | null>(null);
  const [candidateCount, setCandidateCount] = useState(0);
  const [rows, setRows] = useState<RankingRow[]>([]);
  const [page, setPage] = useState(1);
  const [total, setTotal] = useState(0);
  const [honeypotCount, setHoneypotCount] = useState(0);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [showExport, setShowExport] = useState(false);

  const pageSize = 10;
  const extraColumns = ["profile.current_title", "profile.current_company", "profile.years_of_experience", "profile.location"];

  async function handleJDUpload(file: File) {
    setBusy(true);
    setError("");
    try {
      const created = await uploadJD(file);
      setJob(created);
      setStep("confirm_jd");
      notifyJobsChanged(); // new job now exists — let the sidebar/Jobs page know
    } catch (e) {
      setError("Couldn't read that file. Upload a PDF or DOCX job description.");
    } finally {
      setBusy(false);
    }
  }

  async function handleConfirmJD() {
    if (!job) return;
    setBusy(true);
    try {
      const updated = await confirmJD(job.id);
      setJob(updated);
      setStep("upload_candidates");
    } finally {
      setBusy(false);
    }
  }

  async function handleCandidatesUpload(file: File) {
    if (!job) return;
    setBusy(true);
    setError("");
    try {
      const { job: updatedJob, dataset } = await uploadCandidates(job.id, file);
      setJob(updatedJob);
      setCandidateCount(dataset.total_candidates);
      setStep("confirm_candidates");
    } catch (e) {
      setError("Couldn't parse that dataset. Upload a .json or .jsonl candidate file.");
    } finally {
      setBusy(false);
    }
  }

  async function handleConfirmCandidates() {
    if (!job) return;
    setBusy(true);
    try {
      await confirmCandidates(job.id);
      setStep("ranking");
      await runAndLoadResults(job.id);
    } finally {
      setBusy(false);
    }
  }

  async function runAndLoadResults(jobId: number) {
    setError("");
    try {
      const result = await runRanking(jobId);
      setHoneypotCount(result.honeypot_suspects_in_top_100);
      const rankingsResp = await getRankings(jobId, 1, pageSize);
      setRows(rankingsResp.results);
      setTotal(rankingsResp.total);
      setPage(1);
      setStep("results");
      notifyJobsChanged(); // status is now "ranked" — refresh anywhere jobs are listed
    } catch (e) {
      setError("Ranking failed. Check the backend logs — most likely the embedding model couldn't load.");
      setStep("confirm_candidates");
    }
  }

  async function changePage(newPage: number) {
    if (!job) return;
    const resp = await getRankings(job.id, newPage, pageSize);
    setRows(resp.results);
    setPage(newPage);
  }

  const totalPages = Math.max(1, Math.ceil(total / pageSize));

  return (
    <div className="min-h-0 flex-1 overflow-y-auto px-10 py-8">
      <div className="mx-auto max-w-5xl">
        <header className="mb-8">
          <p className="font-mono text-xs uppercase tracking-wide text-ink/40">New Chat</p>
          <h1 className="mt-1 font-display text-2xl font-semibold">Rank candidates against a job description</h1>
        </header>

        {/* Progress rail */}
        <div className="mb-8 flex items-center gap-2">
          {STEP_LABELS.map((s, i) => (
            <div key={s.key} className="flex items-center gap-2">
              <div
                className={`flex h-6 w-6 items-center justify-center rounded-full font-mono text-[11px] font-medium ${
                  i < stepIndex(step)
                    ? "bg-signal text-white"
                    : i === stepIndex(step)
                    ? "bg-accent text-white"
                    : "bg-ink/[0.06] text-ink/40"
                }`}
              >
                {i === stepIndex(step) && (step === "upload_candidates" || step === "ranking") ? (
                  <Spinner className="h-3.5 w-3.5 text-white" />
                ) : (
                  i + 1
                )}
              </div>
              <span className={`text-sm ${i === stepIndex(step) ? "font-medium text-ink" : "text-ink/40"}`}>{s.label}</span>
              {i < STEP_LABELS.length - 1 && <div className="mx-2 h-px w-8 bg-line" />}
            </div>
          ))}
        </div>

        {error && (
          <div className="mb-6 rounded-lg border border-red-200 bg-red-50 px-4 py-3 text-sm text-red-700">{error}</div>
        )}

        {step === "upload_jd" && (
          <UploadCard
            title="Upload the job description"
            hint="Supported formats: PDF and DOCX"
            accept=".pdf,.docx"
            busy={busy}
            onFile={handleJDUpload}
          />
        )}

        {step === "confirm_jd" && job && (
          <div className="rounded-xl border border-line bg-white p-6">
            <h2 className="font-display text-lg font-semibold">{job.jd_title || job.name}</h2>
            <dl className="mt-4 grid grid-cols-2 gap-4 text-sm">
              <div>
                <dt className="font-mono text-xs uppercase text-ink/40">Min. experience</dt>
                <dd className="mt-1">{job.jd_min_years_experience ?? "—"} years</dd>
              </div>
              <div>
                <dt className="font-mono text-xs uppercase text-ink/40">Location</dt>
                <dd className="mt-1">{job.jd_location || "—"}</dd>
              </div>
            </dl>

            <div className="mt-6">
              <p className="font-mono text-xs uppercase text-ink/40">Full extracted text</p>
              <p className="mt-1 text-xs text-ink/40">
                Everything below was pulled from the uploaded file, including anything the summary above
                didn't categorize. This is also what the AI ranking step reads in full.
              </p>
              <div className="mt-2 max-h-72 overflow-y-auto whitespace-pre-wrap rounded-lg border border-line bg-ink/[0.02] p-4 text-sm text-ink/80">
                {job.jd_raw_text || "No text could be extracted from this file."}
              </div>
            </div>

            <button
              className="focus-ring mt-6 rounded-lg bg-ink px-5 py-2.5 text-sm font-medium text-white hover:bg-ink/90 disabled:opacity-50"
              onClick={handleConfirmJD}
              disabled={busy}
            >
              Confirm JD
            </button>
          </div>
        )}

        {step === "upload_candidates" && (
          <UploadCard
            title="Upload the candidate dataset"
            hint="Supported formats: JSON and JSONL"
            accept=".json,.jsonl,.gz"
            busy={busy}
            busyHint="Parsing candidates — large files can take a minute, this tab is still working."
            onFile={handleCandidatesUpload}
          />
        )}

        {step === "confirm_candidates" && (
          <div className="rounded-xl border border-line bg-white p-6">
            <p className="text-sm text-ink/70">
              Loaded <span className="font-mono font-medium text-ink">{candidateCount.toLocaleString()}</span> candidates.
            </p>
            <button
              className="focus-ring mt-5 inline-flex items-center gap-2 rounded-lg bg-ink px-5 py-2.5 text-sm font-medium text-white hover:bg-ink/90 disabled:opacity-50"
              onClick={handleConfirmCandidates}
              disabled={busy}
            >
              {busy && <Spinner className="h-4 w-4 text-white" />}
              Confirm candidates & run ranking
            </button>
          </div>
        )}

        {step === "ranking" && <RankingLoader />}

        {step === "results" && (
          <div>
            <div className="mb-4 flex items-center justify-between">
              <p className="text-sm text-ink/60">
                Top {total} candidates
                {honeypotCount > 0 && (
                  <span className="ml-2 text-red-600">· {honeypotCount} flagged as possible traps</span>
                )}
              </p>
              <button
                className="focus-ring rounded-lg border border-line bg-white px-4 py-2 text-sm font-medium hover:bg-ink/5"
                onClick={() => setShowExport(true)}
              >
                Export
              </button>
            </div>

            <ResultsTable rows={rows} extraColumns={extraColumns} />

            <div className="mt-4 flex items-center justify-between text-sm">
              <span className="text-ink/40">
                Page {page} of {totalPages}
              </span>
              <div className="flex gap-2">
                <button
                  className="focus-ring rounded-lg border border-line px-3 py-1.5 disabled:opacity-40"
                  disabled={page <= 1}
                  onClick={() => changePage(page - 1)}
                >
                  Previous
                </button>
                <button
                  className="focus-ring rounded-lg border border-line px-3 py-1.5 disabled:opacity-40"
                  disabled={page >= totalPages}
                  onClick={() => changePage(page + 1)}
                >
                  Next
                </button>
              </div>
            </div>

            {showExport && job && (
              <ExportModal
                onClose={() => setShowExport(false)}
                onExport={async (format: ExportFormat, count: number) => {
                  const { file } = await exportResults(job.id, format, count);
                  window.open(file, "_blank");
                }}
              />
            )}
          </div>
        )}
      </div>
    </div>
  );
}

function UploadCard({
  title,
  hint,
  accept,
  busy,
  busyHint,
  onFile,
}: {
  title: string;
  hint: string;
  accept: string;
  busy: boolean;
  busyHint?: string;
  onFile: (file: File) => void;
}) {
  return (
    <div className="rounded-xl border border-dashed border-line bg-white p-10 text-center">
      <h2 className="font-display text-lg font-semibold">{title}</h2>
      <p className="mx-auto mt-2 max-w-md text-sm text-ink/50">{hint}</p>
      <label className="focus-ring mt-6 inline-flex cursor-pointer items-center gap-2 rounded-lg bg-ink px-5 py-2.5 text-sm font-medium text-white hover:bg-ink/90">
        {busy && <Spinner className="h-4 w-4 text-white" />}
        {busy ? "Uploading…" : "Choose file"}
        <input
          type="file"
          accept={accept}
          className="hidden"
          disabled={busy}
          onChange={(e) => {
            const file = e.target.files?.[0];
            if (file) onFile(file);
          }}
        />
      </label>
      {busy && busyHint && <p className="mt-3 text-xs text-ink/40">{busyHint}</p>}
    </div>
  );
}