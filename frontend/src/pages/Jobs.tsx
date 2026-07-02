import { useEffect, useState } from "react";
import { getRankings, listJobs } from "../api/client";
import ResultsTable from "../components/ResultsTable";
import type { Job, RankingRow } from "../types";

const STATUS_LABEL: Record<Job["status"], string> = {
  draft: "Draft",
  jd_confirmed: "JD confirmed",
  candidates_loaded: "Candidates loaded",
  ranked: "Ranked",
  failed: "Failed",
};

const STATUS_TONE: Record<Job["status"], string> = {
  draft: "bg-ink/5 text-ink/50",
  jd_confirmed: "bg-accent-soft text-accent",
  candidates_loaded: "bg-accent-soft text-accent",
  ranked: "bg-signal/10 text-signal",
  failed: "bg-red-100 text-red-700",
};

export default function Jobs() {
  const [jobs, setJobs] = useState<Job[]>([]);
  const [selected, setSelected] = useState<Job | null>(null);
  const [rows, setRows] = useState<RankingRow[]>([]);
  const [page, setPage] = useState(1);
  const [total, setTotal] = useState(0);
  const pageSize = 10;

  useEffect(() => {
    listJobs().then(setJobs);
  }, []);

  async function openJob(job: Job) {
    setSelected(job);
    if (job.status !== "ranked") {
      setRows([]);
      return;
    }
    const resp = await getRankings(job.id, 1, pageSize);
    setRows(resp.results);
    setTotal(resp.total);
    setPage(1);
  }

  async function changePage(newPage: number) {
    if (!selected) return;
    const resp = await getRankings(selected.id, newPage, pageSize);
    setRows(resp.results);
    setPage(newPage);
  }

  const totalPages = Math.max(1, Math.ceil(total / pageSize));
  const extraColumns = ["profile.current_title", "profile.current_company", "profile.years_of_experience", "profile.location"];

  return (
    <div className="flex-1 overflow-y-auto px-10 py-8">
      <div className="mx-auto max-w-5xl">
        <header className="mb-8">
          <p className="font-mono text-xs uppercase tracking-wide text-ink/40">Jobs</p>
          <h1 className="mt-1 font-display text-2xl font-semibold">Every ranking job you've run</h1>
        </header>

        {!selected && (
          <div className="overflow-x-auto rounded-xl border border-line">
            <table className="min-w-full divide-y divide-line text-left text-sm">
              <thead className="bg-ink/[0.02]">
                <tr>
                  <th className="px-4 py-3 font-mono text-xs font-medium uppercase tracking-wide text-ink/50">Job name</th>
                  <th className="px-4 py-3 font-mono text-xs font-medium uppercase tracking-wide text-ink/50">Created</th>
                  <th className="px-4 py-3 font-mono text-xs font-medium uppercase tracking-wide text-ink/50">Total candidates</th>
                  <th className="px-4 py-3 font-mono text-xs font-medium uppercase tracking-wide text-ink/50">Status</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-line">
                {jobs.map((job) => (
                  <tr key={job.id} className="cursor-pointer hover:bg-ink/[0.02]" onClick={() => openJob(job)}>
                    <td className="px-4 py-3 font-medium">{job.name}</td>
                    <td className="px-4 py-3 text-ink/60">{new Date(job.created_at).toLocaleString()}</td>
                    <td className="px-4 py-3 text-ink/60">{job.total_candidates.toLocaleString()}</td>
                    <td className="px-4 py-3">
                      <span className={`rounded-full px-2.5 py-1 text-xs font-medium ${STATUS_TONE[job.status]}`}>
                        {STATUS_LABEL[job.status]}
                      </span>
                    </td>
                  </tr>
                ))}
                {jobs.length === 0 && (
                  <tr>
                    <td colSpan={4} className="px-4 py-10 text-center text-ink/40">
                      No jobs yet — start one from New Chat.
                    </td>
                  </tr>
                )}
              </tbody>
            </table>
          </div>
        )}

        {selected && (
          <div>
            <button className="focus-ring mb-4 text-sm text-ink/50 hover:text-ink" onClick={() => setSelected(null)}>
              ← Back to jobs
            </button>
            <h2 className="mb-4 font-display text-lg font-semibold">{selected.name}</h2>
            {selected.status !== "ranked" ? (
              <p className="text-sm text-ink/50">This job hasn't finished ranking yet ({STATUS_LABEL[selected.status]}).</p>
            ) : (
              <>
                <ResultsTable rows={rows} extraColumns={extraColumns} />
                <div className="mt-4 flex items-center justify-between text-sm">
                  <span className="text-ink/40">Page {page} of {totalPages}</span>
                  <div className="flex gap-2">
                    <button className="focus-ring rounded-lg border border-line px-3 py-1.5 disabled:opacity-40" disabled={page <= 1} onClick={() => changePage(page - 1)}>
                      Previous
                    </button>
                    <button className="focus-ring rounded-lg border border-line px-3 py-1.5 disabled:opacity-40" disabled={page >= totalPages} onClick={() => changePage(page + 1)}>
                      Next
                    </button>
                  </div>
                </div>
              </>
            )}
          </div>
        )}
      </div>
    </div>
  );
}
