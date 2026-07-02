import { useEffect, useState } from "react";
import { NavLink, useNavigate } from "react-router-dom";
import { deleteJob, listJobs } from "../api/client";
import { onJobsChanged } from "../lib/jobEvents";
import type { Job } from "../types";

const navItemClass = ({ isActive }: { isActive: boolean }) =>
  [
    "flex items-center gap-3 rounded-lg px-3 py-2.5 text-sm font-medium transition-colors focus-ring",
    isActive
      ? "bg-accent-soft text-accent"
      : "text-ink/60 hover:bg-ink/[0.04] hover:text-ink",
  ].join(" ");

const STATUS_DOT: Record<Job["status"], string> = {
  draft: "bg-ink/20",
  jd_confirmed: "bg-accent",
  candidates_loaded: "bg-accent",
  ranked: "bg-signal",
  failed: "bg-red-500",
};

const RECENT_JOBS_LIMIT = 8;

export default function Sidebar() {
  const [jobs, setJobs] = useState<Job[]>([]);
  const [deletingId, setDeletingId] = useState<number | null>(null);
  const navigate = useNavigate();

  async function refresh() {
    try {
      const data = await listJobs();
      setJobs(data);
    } catch {
      // Sidebar staying stale on a transient fetch failure isn't worth
      // surfacing an error UI for — the Jobs page itself will show it.
    }
  }

  useEffect(() => {
    refresh();
    // Refetch whenever NewChat.tsx signals a job was created or finished
    // ranking, so a just-completed job shows up here without a manual reload.
    return onJobsChanged(refresh);
  }, []);

  async function handleDelete(e: React.MouseEvent, job: Job) {
    e.stopPropagation();
    e.preventDefault();
    if (!window.confirm(`Delete "${job.name || "Untitled job"}"? This can't be undone.`)) return;
    
    setDeletingId(job.id);
    const prevJobs = jobs;
    setJobs((prev) => prev.filter((j) => j.id !== job.id)); // optimistic update

    try {
      await deleteJob(job.id);
    } catch {
      setJobs(prevJobs); // roll back on failure
    } finally {
      setDeletingId(null);
    }
  }

  const recent = jobs
    .slice()
    .sort((a, b) => new Date(b.created_at).getTime() - new Date(a.created_at).getTime())
    .slice(0, RECENT_JOBS_LIMIT);

  return (
    <aside className="flex h-screen w-60 flex-col border-r border-line bg-white px-4 py-6">
      <div className="mb-8 flex items-center gap-2 px-2">
        <div className="flex h-8 w-8 items-center justify-center rounded-md bg-ink font-display text-sm font-semibold text-white">
          T
        </div>
        <span className="font-display text-[15px] font-semibold tracking-tight">
          TalentMind AI
        </span>
      </div>

      <nav className="flex flex-col gap-1">
        <NavLink to="/" className={navItemClass} end>
          <span className="text-base">＋</span>
          New Chat
        </NavLink>
        <NavLink to="/jobs" className={navItemClass}>
          <span className="text-base">☰</span>
          Jobs
        </NavLink>
      </nav>

      {recent.length > 0 && (
        <div className="mt-6 min-h-0 flex-1 overflow-y-auto">
          <p className="px-3 font-mono text-[10px] font-medium uppercase tracking-wider text-ink/35">
            Recent
          </p>
          <div className="mt-1.5 flex flex-col gap-0.5">
            {recent.map((job) => (
              <div key={job.id} className="group relative">
                <button
                  onClick={() => navigate("/jobs", { state: { openJobId: job.id } })}
                  className="focus-ring flex w-full items-center gap-2 rounded-lg py-2 pl-3 pr-8 text-left text-sm text-ink/60 transition-colors hover:bg-ink/[0.04] hover:text-ink"
                  title={job.name}
                >
                  <span className={`h-1.5 w-1.5 shrink-0 rounded-full ${STATUS_DOT[job.status]}`} />
                  <span className="truncate">{job.name || "Untitled job"}</span>
                </button>
                <button
                  onClick={(e) => handleDelete(e, job)}
                  disabled={deletingId === job.id}
                  aria-label={`Delete ${job.name || "job"}`}
                  title="Delete"
                  className="focus-ring absolute right-1.5 top-1/2 -translate-y-1/2 rounded-md p-1 text-ink/30 opacity-0 transition-opacity hover:bg-red-50 hover:text-red-600 group-hover:opacity-100 disabled:opacity-50"
                >
                  <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2">
                    <path d="M3 6h18" strokeLinecap="round" />
                    <path d="M8 6V4a2 2 0 0 1 2-2h4a2 2 0 0 1 2 2v2" strokeLinecap="round" />
                    <path d="M19 6l-1 14a2 2 0 0 1-2 2H8a2 2 0 0 1-2-2L5 6" strokeLinecap="round" />
                    <path d="M10 11v6M14 11v6" strokeLinecap="round" />
                  </svg>
                </button>
              </div>
            ))}
          </div>
        </div>
      )}

      {/* <div className="mt-auto px-2 pt-4 text-[11px] leading-relaxed text-ink/40">
        <p className="font-mono uppercase tracking-wide">Runtime</p>
        <p className="mt-1">Ranking runs locally. No candidate data leaves this environment.</p>
      </div> */}
    </aside>
  );
}