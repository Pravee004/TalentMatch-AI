"""
Extracts plain text from uploaded Job Description files (PDF or DOCX),
then does a structured pass to pull out title / required skills /
years-of-experience range / location / etc. so the "Confirm JD" screen
has something concrete to show the recruiter.

Structured extraction is LLM-based (Claude) rather than regex/header
matching, because real JDs vary wildly in format: skills get described
in prose instead of bullet lists, experience is usually a range ("5-9
years") not a single number, and section headers are never consistent
enough to hardcode. If the LLM call fails for any reason (no API key,
network issue, malformed response), we fall back to a best-effort
regex pass so the pipeline never hard-fails on a JD upload.
"""
import io
import json
import logging
import os
import re

import docx
from PyPDF2 import PdfReader

logger = logging.getLogger(__name__)

ANTHROPIC_MODEL = os.environ.get("ANTHROPIC_JD_MODEL", "claude-sonnet-5")

EXTRACTION_SYSTEM_PROMPT = """You extract structured data from job description documents.

Job descriptions vary enormously in format. Some list skills under a clean
"Required Skills" header as short bullets. Others describe requirements in
full paragraphs ("Production experience with embeddings-based retrieval
systems deployed to real users"). Others state experience as a single
number, others as a range ("5-9 years"), others as prose ("we're looking
for someone with 6-8 years, mostly in applied ML").

Your job: read the ENTIRE document and infer the structured fields below,
regardless of formatting. Do not require a literal header to match a field
name. Extract the substance, not just text that happens to sit under a
label.

Return ONLY a single JSON object (no markdown fences, no commentary) with
exactly this shape:

{
  "title": string,                      // role title, best guess if not explicit
  "company": string | null,
  "employment_type": string | null,      // e.g. "Full-time", "Contract"
  "location": string | null,             // full location text, including remote/hybrid notes
  "required_skills": string[],           // hard requirements, inferred from prose if needed
  "nice_to_have_skills": string[],       // explicitly optional / bonus / preferred
  "min_years_experience": number | null,
  "max_years_experience": number | null, // null if no upper bound is given
  "experience_notes": string | null,     // any nuance on the range (e.g. "flexible outside band if strong")
  "disqualifiers": string[],             // explicit dealbreakers / red flags called out in the JD
  "ideal_candidate_summary": string | null  // 1-3 sentence synthesis of what they're really looking for
}

Rules:
- If a field truly isn't present anywhere in the document, use null (or [] for lists) — do not invent data.
- For skills, prefer specific technologies/techniques over vague category words when the JD gives specifics.
- Do not pad required_skills with things only mentioned as nice-to-have, and vice versa.
- experience numbers must be plain numbers (e.g. 5, 9, 4.5), not strings.
"""


def extract_text(file_obj, filename: str) -> str:
    """file_obj: an open file-like object (Django UploadedFile works fine)."""
    lower = filename.lower()
    if lower.endswith(".pdf"):
        reader = PdfReader(file_obj)
        return "\n".join(page.extract_text() or "" for page in reader.pages)
    if lower.endswith(".docx"):
        document = docx.Document(io.BytesIO(file_obj.read()))
        parts = [p.text for p in document.paragraphs]
        for table in document.tables:
            for row in table.rows:
                parts.append(" | ".join(cell.text for cell in row.cells))
        return "\n".join(parts)
    raise ValueError("Unsupported JD file type — please upload a PDF or DOCX.")


def _clean_json_response(text: str) -> str:
    """Strips markdown code fences if the model wraps its JSON in them anyway."""
    text = text.strip()
    text = re.sub(r"^```(?:json)?\s*", "", text)
    text = re.sub(r"\s*```$", "", text)
    return text.strip()


def _llm_extract(raw_text: str) -> dict:
    """
    Calls Claude to extract structured fields from the full JD text.
    Raises on any failure so the caller can fall back to regex extraction.
    """
    import anthropic  # local import so the module still loads if the package isn't installed

    api_key = os.environ.get("ANTHROPIC_API_KEY")
    if not api_key:
        raise RuntimeError("ANTHROPIC_API_KEY is not set")

    client = anthropic.Anthropic(api_key=api_key)

    # Guard against extremely long JDs blowing the context window / cost budget.
    text_for_model = raw_text[:60000]

    response = client.messages.create(
        model=ANTHROPIC_MODEL,
        max_tokens=2000,
        temperature=0,
        system=EXTRACTION_SYSTEM_PROMPT,
        messages=[
            {
                "role": "user",
                "content": f"Extract structured fields from this job description:\n\n{text_for_model}",
            }
        ],
    )

    text_blocks = [block.text for block in response.content if block.type == "text"]
    raw_json = _clean_json_response("".join(text_blocks))
    data = json.loads(raw_json)

    # Normalize/validate shape defensively — an LLM occasionally omits a key
    # or returns a string where a list was expected.
    def _as_list(v):
        if isinstance(v, list):
            return [str(i).strip() for i in v if str(i).strip()]
        if isinstance(v, str) and v.strip():
            return [v.strip()]
        return []

    def _as_number(v):
        try:
            return float(v) if v is not None else None
        except (TypeError, ValueError):
            return None

    return {
        "jd_title": (data.get("title") or "")[:255],
        "jd_company": data.get("company"),
        "jd_employment_type": data.get("employment_type"),
        "jd_location": (data.get("location") or "")[:255],
        "jd_required_skills": _as_list(data.get("required_skills")),
        "jd_nice_to_have_skills": _as_list(data.get("nice_to_have_skills")),
        "jd_min_years_experience": _as_number(data.get("min_years_experience")),
        "jd_max_years_experience": _as_number(data.get("max_years_experience")),
        "jd_experience_notes": data.get("experience_notes"),
        "jd_disqualifiers": _as_list(data.get("disqualifiers")),
        "jd_ideal_candidate_summary": data.get("ideal_candidate_summary"),
    }


# ---------------------------------------------------------------------------
# Regex fallback — only used if the LLM call fails. Deliberately simple;
# it exists so a JD upload never hard-errors, not to be a primary extractor.
# ---------------------------------------------------------------------------

SECTION_HEADERS = {
    "required_skills": [
        r"required skills", r"must[ -]have skills", r"core skills",
        r"key skills", r"skills required",
    ],
    "nice_to_have_skills": [
        r"nice[ -]to[ -]have", r"preferred skills", r"good[ -]to[ -]have",
        r"bonus (?:skills|points)", r"desirable skills",
    ],
    "experience": [
        r"min(?:imum)?\.? experience", r"years? of experience",
        r"experience required", r"experience level",
    ],
    "location": [
        r"location", r"work location",
    ],
}

_ITEM_SPLIT_RE = re.compile(r"[•\u2022\u25CF\-\*\n,;/]|(?:\s{2,})")


def _find_section_spans(raw_text: str) -> list:
    spans = []
    for key, patterns in SECTION_HEADERS.items():
        for pat in patterns:
            for m in re.finditer(pat, raw_text, re.IGNORECASE):
                spans.append((m.start(), m.end(), key))
    spans.sort(key=lambda s: s[0])
    return spans


def _extract_section_text(raw_text: str, spans: list, index: int) -> str:
    _, header_end, _ = spans[index]
    next_start = spans[index + 1][0] if index + 1 < len(spans) else len(raw_text)
    return raw_text[header_end:next_start]


def _split_items(section_text: str) -> list:
    section_text = re.sub(r"^\s*[:\-\u2013]\s*", "", section_text)
    raw_items = [i.strip(" \t.:-\u2013\u2014") for i in _ITEM_SPLIT_RE.split(section_text)]
    items = []
    for item in raw_items:
        if not item:
            continue
        if len(item) < 2 or len(item) > 120:  # widened from 60 — still just a fallback guard
            continue
        items.append(item)
    seen = set()
    deduped = []
    for item in items:
        key = item.lower()
        if key not in seen:
            seen.add(key)
            deduped.append(item)
    return deduped


def _regex_extract(raw_text: str) -> dict:
    title = ""
    for line in raw_text.splitlines():
        line = line.strip()
        if line:
            title = line[:255]
            break

    spans = _find_section_spans(raw_text)
    section_text = {}
    for i, (_, _, key) in enumerate(spans):
        text = _extract_section_text(raw_text, spans, i)
        if key not in section_text or len(text) > len(section_text[key]):
            section_text[key] = text

    required_skills = _split_items(section_text.get("required_skills", ""))
    nice_to_have_skills = [
        s for s in _split_items(section_text.get("nice_to_have_skills", ""))
        if s.lower() not in {r.lower() for r in required_skills}
    ]

    experience_text = section_text.get("experience", "") or raw_text
    # Try a range first ("5-9 years" / "5 to 9 years"), then fall back to a single number.
    range_match = re.search(
        r"(\d+(?:\.\d+)?)\s*(?:-|to|–|—)\s*(\d+(?:\.\d+)?)\s*\+?\s*years?",
        experience_text, re.IGNORECASE,
    )
    if range_match:
        min_years, max_years = float(range_match.group(1)), float(range_match.group(2))
    else:
        single_match = re.search(r"(\d+(?:\.\d+)?)\s*\+?\s*years?", experience_text, re.IGNORECASE)
        min_years = float(single_match.group(1)) if single_match else None
        max_years = None

    location_text = section_text.get("location", "")
    location = (
        re.split(r"[\n|]", location_text.strip())[0].strip(" :-\u2013\u2014")[:255]
        if location_text else ""
    )

    return {
        "jd_title": title,
        "jd_company": None,
        "jd_employment_type": None,
        "jd_location": location,
        "jd_required_skills": required_skills,
        "jd_nice_to_have_skills": nice_to_have_skills,
        "jd_min_years_experience": min_years,
        "jd_max_years_experience": max_years,
        "jd_experience_notes": None,
        "jd_disqualifiers": [],
        "jd_ideal_candidate_summary": None,
    }


def parse_jd_fields(raw_text: str) -> dict:
    try:
        return _llm_extract(raw_text)
    except Exception as exc:  # noqa: BLE001 — intentionally broad: any failure should fall back, not 500
        logger.warning("LLM JD extraction failed, falling back to regex extraction: %s", exc)
        return _regex_extract(raw_text)