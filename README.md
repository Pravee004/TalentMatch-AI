# TalentMind AI

A full-stack recruiter tool: upload a job description, upload a candidate
dataset, and get an AI-ranked top-100 shortlist with per-candidate reasoning.
Built for a two-page app — **New Chat** (the ranking workflow) and **Jobs**
(history of past ranking runs).

```
talentmind-ai/
├── backend/     Django + DRF API, PostgreSQL models, ranking engine
├── frontend/    React + TypeScript + Tailwind
└── README.md    You are here
```

## How it works

1. **New Chat → Upload JD** (PDF/DOCX) → text + title/skills/experience/location
   are extracted and shown for **Confirm JD**.
2. **Upload candidate dataset** (JSON/JSONL, any size) → every record is parsed
   and stored → **Confirm Candidates**.
3. **Run Ranking** → `sentence-transformers` (`all-MiniLM-L6-v2`) embeds the JD
   and each candidate, cosine similarity gives a semantic score; that's
   combined with a rule-based score (skills, title/career, experience,
   location, education) and a behavioral modifier from the candidate's
   platform-activity signals. See `backend/core/ranking_engine.py` — every
   scoring decision is commented there.
4. **Results table** renders every field in your dataset automatically (no
   hardcoded columns), 10 rows per page, with an **Export** button
   (CSV / PDF / DOCX, choose how many candidates).
5. **Jobs** page lists every run and lets you reopen its results.

---

## Prerequisites

| Tool | Version | Check |
|---|---|---|
| Python | 3.11+ | `python3 --version` |
| Node.js | 18+ | `node --version` |
| PostgreSQL | 14+ | `psql --version` |

---

## 1. PostgreSQL setup

Create the database and user (adjust password as you like):

```bash
psql -U postgres -c "CREATE DATABASE talentmind;"
psql -U postgres -c "CREATE USER talentmind WITH PASSWORD 'talentmind';"
psql -U postgres -c "GRANT ALL PRIVILEGES ON DATABASE talentmind TO talentmind;"
```

## 2. Backend setup

```bash
cd backend
python3 -m venv venv
source venv/bin/activate          # Windows: venv\Scripts\activate

pip install -r requirements.txt

cp .env.example .env              # edit if your DB creds differ

python manage.py migrate
python manage.py createsuperuser  # optional, for /admin/

python manage.py runserver        # http://localhost:8000
```

> First ranking run downloads the `all-MiniLM-L6-v2` model (~90 MB) from
> HuggingFace and caches it locally — that one run needs network access.
> Every ranking run after that is fully offline, matching the hackathon's
> "no network during ranking" compute constraint.

## 3. Frontend setup

In a second terminal:

```bash
cd frontend
npm install
npm run dev                       # http://localhost:5173
```

The Vite dev server proxies `/api` and `/media` to `http://localhost:8000`
(see `frontend/vite.config.ts`), so just open the frontend URL — no CORS
config needed for local dev.

## 4. Use it

1. Open `http://localhost:5173`.
2. **New Chat** → upload `job_description.docx` (or your JD PDF) → Confirm JD.
3. Upload your candidate dataset — `.jsonl` works directly; if you only have
   the gzipped `candidates.jsonl.gz` from the hackathon bundle, unzip it first
   (`gunzip -k candidates.jsonl.gz`) or upload the `.gz` as-is — the backend
   handles gzipped JSON/JSONL too.
4. Confirm candidates → ranking runs automatically → results table appears.
5. Click **Export**, pick a format and count, download the file.
6. Check **Jobs** to revisit past runs.

---

## Running the AI model standalone (sanity check)

```bash
cd backend
source venv/bin/activate
python manage.py shell
```
```python
from core import ranking_engine
ranking_engine.get_model()  # forces model download/load, confirms it works
```

## Testing the full workflow end-to-end without the UI

```bash
# 1. Upload a JD
curl -F "file=@../job_description.docx" http://localhost:8000/api/jobs/upload_jd/
# note the returned "id" as JOB_ID

curl -X POST http://localhost:8000/api/jobs/JOB_ID/confirm_jd/

# 2. Upload candidates
curl -F "file=@../candidates.jsonl" http://localhost:8000/api/jobs/JOB_ID/upload_candidates/
curl -X POST http://localhost:8000/api/jobs/JOB_ID/confirm_candidates/

# 3. Rank
curl -X POST http://localhost:8000/api/jobs/JOB_ID/run_ranking/

# 4. Read results
curl http://localhost:8000/api/jobs/JOB_ID/rankings/?page=1&page_size=10

# 5. Export
curl -X POST -H "Content-Type: application/json" \
  -d '{"format":"csv","count":100}' \
  http://localhost:8000/api/jobs/JOB_ID/export/
```

---

## API reference

| Method | Path | Purpose |
|---|---|---|
| GET  | `/api/jobs/` | List all jobs |
| POST | `/api/jobs/upload_jd/` | Upload JD file (`file`, optional `job_name`) → creates Job |
| POST | `/api/jobs/<id>/confirm_jd/` | Confirm JD, advance workflow |
| POST | `/api/jobs/<id>/upload_candidates/` | Upload candidate dataset (`file`, .json/.jsonl/.gz) |
| POST | `/api/jobs/<id>/confirm_candidates/` | Confirm candidates loaded |
| POST | `/api/jobs/<id>/run_ranking/` | Run the AI ranking engine, store top 100 |
| GET  | `/api/jobs/<id>/rankings/?page=&page_size=` | Paginated ranked results |
| POST | `/api/jobs/<id>/export/` | Export results (`format`: csv/pdf/docx, `count`) |
| GET  | `/api/jobs/<id>/exports/` | List past exports for a job |

---

## A note if this is for the Redrob hackathon

Your bundle's `README` states plainly that the evaluation is designed so
AI-assisted work with real engineering behind it succeeds, while AI-only
submissions fail at Stages 3–5 — and that top performers get interviewed and
have to defend their architecture. This codebase gives you a real, working
system, but before you submit anything built from it:

- Read `backend/core/ranking_engine.py` end to end and be ready to explain
  *why* each scoring component is weighted the way it is — the weights here
  are reasonable defaults, not tuned against the actual 100k dataset or the
  hackathon's honeypot set.
- Check `redrob_signals_doc.docx` against `flag_honeypot_suspect()` — the
  heuristics in this build are a starting point, not a validated defense
  against the specific trap types described there.
- Fill out `submission_metadata_template.yaml` honestly, including the AI
  tools declaration.
- Run `validate_submission.py` against your exported CSV before uploading.
