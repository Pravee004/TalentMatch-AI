import axios from "axios";
import type { ExportFormat, Job, RankingsResponse } from "../types";

const api = axios.create({ baseURL: "/api" });

export async function listJobs(): Promise<Job[]> {
  const { data } = await api.get("/jobs/");
  return data;
}

export async function deleteJob(jobId: number): Promise<void> {
  await api.delete(`/jobs/${jobId}/delete/`);
}

export async function uploadJD(file: File, jobName?: string): Promise<Job> {
  const form = new FormData();
  form.append("file", file);
  if (jobName) form.append("job_name", jobName);
  const { data } = await api.post("/jobs/upload_jd/", form, {
    headers: { "Content-Type": "multipart/form-data" },
  });
  return data;
}

export async function confirmJD(jobId: number): Promise<Job> {
  const { data } = await api.post(`/jobs/${jobId}/confirm_jd/`);
  return data;
}

export async function uploadCandidates(
  jobId: number,
  file: File
): Promise<{ job: Job; dataset: { total_candidates: number } }> {
  const form = new FormData();
  form.append("file", file);
  const { data } = await api.post(`/jobs/${jobId}/upload_candidates/`, form, {
    headers: { "Content-Type": "multipart/form-data" },
  });
  return data;
}

export async function confirmCandidates(jobId: number): Promise<Job> {
  const { data } = await api.post(`/jobs/${jobId}/confirm_candidates/`);
  return data;
}

export async function runRanking(
  jobId: number
): Promise<{ job: Job; ranked_count: number; honeypot_suspects_in_top_100: number }> {
  const { data } = await api.post(`/jobs/${jobId}/run_ranking/`);
  return data;
}

export async function getRankings(
  jobId: number,
  page: number,
  pageSize = 10
): Promise<RankingsResponse> {
  const { data } = await api.get(`/jobs/${jobId}/rankings/`, {
    params: { page, page_size: pageSize },
  });
  return data;
}

export async function exportResults(
  jobId: number,
  format: ExportFormat,
  count: number
): Promise<{ file: string }> {
  const { data } = await api.post(`/jobs/${jobId}/export/`, { format, count });
  return data;
}

export default api;