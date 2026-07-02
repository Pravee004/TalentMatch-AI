export type JobStatus =
  | "draft"
  | "jd_confirmed"
  | "candidates_loaded"
  | "ranked"
  | "failed";

export interface Job {
  id: number;
  name: string;
  status: JobStatus;
  jd_raw_text: string;
  jd_title: string;
  jd_required_skills: string[];
  jd_nice_to_have_skills: string[];
  jd_min_years_experience: number | null;
  jd_location: string;
  total_candidates: number;
  created_at: string;
  updated_at: string;
}

export interface RankingRow {
  rank: number;
  final_score: number;
  semantic_score: number;
  signal_score: number;
  is_honeypot_suspect: boolean;
  reasoning: string;
  candidate_id: string;
  raw_data: Record<string, unknown>;
}

export interface RankingsResponse {
  job: Job;
  total: number;
  page: number;
  page_size: number;
  results: RankingRow[];
}

export type ExportFormat = "csv" | "pdf" | "docx";
