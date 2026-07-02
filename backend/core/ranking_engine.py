"""
Core AI ranking logic for TalentMind AI.

Approach (declared honestly here so it can be defended in a Stage-5 interview):

1. SEMANTIC SCORE (sentence-transformers, all-MiniLM-L6-v2 + cosine similarity)
   Embed the JD text and a constructed "candidate document" (headline, summary,
   current title, career history descriptions, skill names) and take cosine
   similarity. This captures fit that keyword matching misses (e.g. a candidate
   describing "built ETL pipelines with Spark" against a JD asking for "data
   engineering experience").

2. RULE-BASED SIGNAL SCORE, five components:
   - skills match (required vs nice-to-have overlap, weighted by proficiency +
     endorsements + duration_months so keyword-stuffed skill lists with no
     depth score lower than genuinely used skills)
   - title / career trajectory match against the JD title
   - years of experience vs JD minimum
   - location match / willingness to relocate / remote flexibility
   - education tier

3. BEHAVIORAL MODIFIER from redrob_signals (profile_completeness, recruiter
   response rate, verified flags, recent activity) applied as a multiplier
   (0.85–1.10) on top of the combined score — an engaged, verified, responsive
   candidate should edge out an equally-qualified but dormant/unverified one.

4. HONEYPOT / TRAP HEURISTICS — internal-consistency checks (see
   `flag_honeypot_suspect`). Flagged profiles are not hard-excluded (a false
   positive would unfairly punish a real candidate) but get a score penalty
   and a note in `reasoning`, keeping the honeypot rate in the top 100 low.

final_score = (0.5 * semantic_score + 0.5 * signal_score) * behavioral_modifier
              * (0.5 if honeypot_suspect else 1.0)
"""
from __future__ import annotations

import math
from datetime import date, datetime
from functools import lru_cache

import numpy as np
from sentence_transformers import SentenceTransformer
from sklearn.metrics.pairwise import cosine_similarity

from django.conf import settings

COMPANY_SIZE_ORDER = [
    "1-10", "11-50", "51-200", "201-500", "501-1000",
    "1001-5000", "5001-10000", "10001+",
]


@lru_cache(maxsize=1)
def get_model() -> SentenceTransformer:
    """Loaded once per process and cached — this is the only place the model
    is instantiated, so ranking a large candidate pool doesn't reload it
    per-candidate."""
    return SentenceTransformer(settings.EMBEDDING_MODEL_NAME)


def _parse_date(value):
    if not value:
        return None
    try:
        return datetime.strptime(value, "%Y-%m-%d").date()
    except (ValueError, TypeError):
        return None


def build_candidate_document(candidate: dict) -> str:
    """Flattens the parts of a candidate record that matter semantically into
    one text blob for embedding."""
    profile = candidate.get("profile", {})
    parts = [
        profile.get("headline", ""),
        profile.get("summary", ""),
        f"Current role: {profile.get('current_title', '')} at {profile.get('current_company', '')}",
        f"Industry: {profile.get('current_industry', '')}",
    ]
    for role in candidate.get("career_history", []):
        parts.append(f"{role.get('title', '')} at {role.get('company', '')}: {role.get('description', '')}")
    skill_names = [s.get("name", "") for s in candidate.get("skills", [])]
    if skill_names:
        parts.append("Skills: " + ", ".join(skill_names))
    return "\n".join(p for p in parts if p)


def compute_semantic_scores(jd_text: str, candidate_docs: list[str]) -> np.ndarray:
    """Returns a 0-100 scaled cosine-similarity score per candidate document."""
    model = get_model()
    jd_embedding = model.encode([jd_text], normalize_embeddings=True)
    doc_embeddings = model.encode(candidate_docs, normalize_embeddings=True, batch_size=64, show_progress_bar=False)
    sims = cosine_similarity(jd_embedding, doc_embeddings)[0]  # range roughly -1..1
    return np.clip((sims + 1) / 2 * 100, 0, 100)


def score_skills(candidate: dict, required_skills: list[str], nice_to_have: list[str]) -> float:
    skills = candidate.get("skills", [])
    if not required_skills and not nice_to_have:
        return 50.0  # JD gave us nothing to match against

    proficiency_weight = {"beginner": 0.4, "intermediate": 0.65, "advanced": 0.85, "expert": 1.0}
    by_name = {s.get("name", "").lower(): s for s in skills}

    def matched_weight(skill_name: str) -> float:
        s = by_name.get(skill_name.lower())
        if not s:
            return 0.0
        prof = proficiency_weight.get(s.get("proficiency", "intermediate"), 0.5)
        # Depth trust: endorsements + duration guard against keyword-stuffed skill lists
        # that list a skill with no endorsements and no real duration behind it.
        depth = min(1.0, (s.get("endorsements", 0) / 10.0) * 0.5 + (s.get("duration_months", 0) / 24.0) * 0.5)
        depth = max(depth, 0.3)  # never fully zero out a claimed skill
        return prof * depth

    required_score = (
        sum(matched_weight(s) for s in required_skills) / len(required_skills) * 100
        if required_skills else 70.0
    )
    nice_score = (
        sum(matched_weight(s) for s in nice_to_have) / len(nice_to_have) * 100
        if nice_to_have else 0.0
    )
    return round(required_score * 0.85 + nice_score * 0.15, 2)


def score_title_and_career(candidate: dict, jd_title: str) -> float:
    profile = candidate.get("profile", {})
    current_title = (profile.get("current_title") or "").lower()
    jd_title_lower = (jd_title or "").lower()
    if not jd_title_lower:
        return 50.0

    jd_words = {w for w in jd_title_lower.split() if len(w) > 2}
    title_words = {w for w in current_title.split() if len(w) > 2}
    overlap = len(jd_words & title_words) / max(len(jd_words), 1)
    score = overlap * 70

    # Career trajectory: reward relevant recent roles, not just the current title.
    history = candidate.get("career_history", [])
    relevant_roles = 0
    for role in history:
        role_words = {w for w in (role.get("title") or "").lower().split() if len(w) > 2}
        if role_words & jd_words:
            relevant_roles += 1
    if history:
        score += (relevant_roles / len(history)) * 30
    return round(min(score, 100), 2)


def score_experience(candidate: dict, min_years) -> float:
    years = candidate.get("profile", {}).get("years_of_experience", 0) or 0
    if min_years is None:
        return 70.0
    if years >= min_years:
        # Slight penalty for being wildly over-qualified (flight-risk / cost signal),
        # but never punish hard — an excellent senior candidate still ranks well.
        overshoot = years - min_years
        return round(max(70.0, 100 - overshoot * 1.5), 2)
    deficit = min_years - years
    return round(max(0.0, 70 - deficit * 15), 2)


def score_location(candidate: dict, jd_location: str) -> float:
    if not jd_location:
        return 70.0
    profile = candidate.get("profile", {})
    signals = candidate.get("redrob_signals", {})
    candidate_location = f"{profile.get('location', '')} {profile.get('country', '')}".lower()
    jd_loc_lower = jd_location.lower()

    if any(tok in candidate_location for tok in jd_loc_lower.split(",")):
        return 100.0
    if signals.get("preferred_work_mode") in ("remote", "flexible"):
        return 85.0
    if signals.get("willing_to_relocate"):
        return 60.0
    return 30.0


def score_education(candidate: dict) -> float:
    tier_score = {"tier_1": 100, "tier_2": 80, "tier_3": 60, "tier_4": 40, "unknown": 50}
    education = candidate.get("education", [])
    if not education:
        return 50.0
    best = max(tier_score.get(e.get("tier", "unknown"), 50) for e in education)
    return float(best)


def behavioral_modifier(signals: dict) -> float:
    """0.85 - 1.10 multiplier from platform engagement signals."""
    completeness = signals.get("profile_completeness_score", 50) / 100
    response_rate = signals.get("recruiter_response_rate", 0.5)
    verified = (1 if signals.get("verified_email") else 0) + (1 if signals.get("verified_phone") else 0)
    interview_completion = signals.get("interview_completion_rate", 0.5)

    raw = (completeness * 0.35 + response_rate * 0.30 + (verified / 2) * 0.15 + interview_completion * 0.20)
    return round(0.85 + raw * 0.25, 4)  # maps [0,1] -> [0.85, 1.10]


def flag_honeypot_suspect(candidate: dict) -> tuple[bool, list[str]]:
    """Internal-consistency checks. Returns (is_suspect, reasons)."""
    reasons = []
    profile = candidate.get("profile", {})
    signals = candidate.get("redrob_signals", {})
    history = candidate.get("career_history", [])

    stated_years = profile.get("years_of_experience", 0) or 0
    history_years = sum((r.get("duration_months", 0) or 0) for r in history) / 12.0
    if history_years > 0 and abs(stated_years - history_years) > max(2.0, stated_years * 0.4):
        reasons.append("years_of_experience inconsistent with sum of career_history durations")

    if not signals.get("open_to_work_flag") and signals.get("applications_submitted_30d", 0) > 0:
        reasons.append("marked not open-to-work but has active applications in last 30 days")

    connections = signals.get("connection_count", 0) or 0
    endorsements = signals.get("endorsements_received", 0) or 0
    if connections > 0 and endorsements > connections * 5:
        reasons.append("endorsements_received implausibly high relative to connection_count")

    response_rate = signals.get("recruiter_response_rate", 0)
    avg_response = signals.get("avg_response_time_hours", 1)
    if response_rate >= 0.95 and avg_response is not None and avg_response < 0.05:
        reasons.append("near-perfect recruiter response rate with implausibly fast average response time")

    last_active = _parse_date(signals.get("last_active_date"))
    signup = _parse_date(signals.get("signup_date"))
    if last_active and signup and last_active < signup:
        reasons.append("last_active_date is before signup_date")

    return (len(reasons) > 0, reasons)


def build_reasoning(candidate: dict, job, is_suspect: bool, suspect_reasons: list[str]) -> str:
    """
    Human-readable, submission-style reasoning — mirrors the competition's
    expected format ('HR Manager with 6.1 yrs; 9 AI core skills; response
    rate 0.76.') instead of exposing our internal score breakdown.
    NOTE: "AI core skills" is assumed to mean the count of the candidate's
    listed skills that overlap the JD's required + nice-to-have skill lists.
    If the competition actually means something else (e.g. a fixed AI/ML
    skill taxonomy independent of the JD), swap the `matched_skill_count`
    calculation below.
    """
    profile = candidate.get("profile", {})
    signals = candidate.get("redrob_signals", {})
    title = profile.get("current_title") or "Candidate"
    years = profile.get("years_of_experience") or 0
    relevant_skills = {s.lower() for s in (job.jd_required_skills or []) + (job.jd_nice_to_have_skills or [])}
    candidate_skills = {s.get("name", "").lower() for s in candidate.get("skills", []) if s.get("name")}
    matched_skill_count = len(candidate_skills & relevant_skills) if relevant_skills else len(candidate_skills)
    response_rate = signals.get("recruiter_response_rate", 0) or 0
    reasoning = (
        f"{title} with {years:.1f} yrs; "
        f"{matched_skill_count} AI core skills; "
        f"response rate {response_rate:.2f}."
    )
    if is_suspect:
        reasoning += f" Flagged for review: {'; '.join(suspect_reasons)}."
    return reasoning


def rank_candidates(job, candidates: list[dict]) -> list[dict]:
    """
    Main entrypoint. `job` is a core.models.Job instance (already holding the
    parsed JD fields). `candidates` is a list of raw candidate dicts matching
    candidate_schema.json.

    Returns a list of dicts sorted best-first, each with:
    candidate_id, final_score, semantic_score, signal_score, is_honeypot_suspect, reasoning
    """
    jd_text_parts = [job.jd_title, job.jd_raw_text]
    jd_text = "\n".join(p for p in jd_text_parts if p)

    docs = [build_candidate_document(c) for c in candidates]
    semantic_scores = compute_semantic_scores(jd_text, docs) if jd_text.strip() else np.zeros(len(candidates))

    results = []
    for candidate, semantic_score in zip(candidates, semantic_scores):
        skills_s = score_skills(candidate, job.jd_required_skills, job.jd_nice_to_have_skills)
        title_s = score_title_and_career(candidate, job.jd_title)
        exp_s = score_experience(candidate, job.jd_min_years_experience)
        loc_s = score_location(candidate, job.jd_location)
        edu_s = score_education(candidate)

        signal_score = (
            skills_s * 0.35 + title_s * 0.25 + exp_s * 0.20 + loc_s * 0.10 + edu_s * 0.10
        )

        modifier = behavioral_modifier(candidate.get("redrob_signals", {}))
        is_suspect, suspect_reasons = flag_honeypot_suspect(candidate)

        final_score = (0.5 * semantic_score + 0.5 * signal_score) * modifier
        if is_suspect:
            final_score *= 0.5

        reasoning = build_reasoning(candidate, job, is_suspect, suspect_reasons)

        results.append({
            "candidate_id": candidate.get("candidate_id"),
            "final_score": round(float(final_score), 4),
            "semantic_score": round(float(semantic_score), 4),
            "signal_score": round(float(signal_score), 4),
            "is_honeypot_suspect": is_suspect,
            "reasoning": reasoning,
        })

    # Sort by score desc, tie-break by candidate_id ascending (matches validate_submission.py rules)
    results.sort(key=lambda r: (-r["final_score"], r["candidate_id"]))
    for i, r in enumerate(results, start=1):
        r["rank"] = i
    return results