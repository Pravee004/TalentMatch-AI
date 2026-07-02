import csv
import gzip
import io
import json

from django.core.files.base import ContentFile
from django.http import FileResponse
from django.shortcuts import get_object_or_404
from rest_framework import status
from rest_framework.decorators import api_view, parser_classes
from rest_framework.parsers import MultiPartParser
from rest_framework.response import Response

from . import ranking_engine
from .file_parsing import extract_text, parse_jd_fields
from .models import Candidate, CandidateDataset, ExportHistory, Job, Ranking
from .serializers import (
    CandidateDatasetSerializer,
    ExportHistorySerializer,
    JobSerializer,
    RankingSerializer,
)


# ---------------------------------------------------------------------------
# Step 1: Upload JD / Confirm JD
# ---------------------------------------------------------------------------
@api_view(["POST"])
@parser_classes([MultiPartParser])
def upload_jd(request):
    file_obj = request.FILES.get("file")
    if not file_obj:
        return Response({"error": "No file uploaded. Field name must be 'file'."}, status=400)

    try:
        raw_text = extract_text(file_obj, file_obj.name)
    except ValueError as e:
        return Response({"error": str(e)}, status=400)

    if not raw_text.strip():
        return Response({"error": "Could not extract any text from the uploaded JD."}, status=400)

    parsed = parse_jd_fields(raw_text)
    job_name = request.data.get("job_name") or parsed["jd_title"] or "Untitled Job"

    file_obj.seek(0)
    job = Job.objects.create(
        name=job_name,
        jd_file=file_obj,
        jd_raw_text=raw_text,
        status="draft",
        **parsed,
    )
    return Response(JobSerializer(job).data, status=201)


@api_view(["POST"])
def confirm_jd(request, job_id):
    job = get_object_or_404(Job, pk=job_id)
    job.status = "jd_confirmed"
    job.save(update_fields=["status", "updated_at"])
    return Response(JobSerializer(job).data)


# ---------------------------------------------------------------------------
# Step 2: Upload Candidates / Confirm Candidates
# ---------------------------------------------------------------------------
def _iter_candidate_records(file_obj, filename: str):
    lower = filename.lower()
    raw = file_obj.read()
    if lower.endswith(".gz"):
        raw = gzip.decompress(raw)
        lower = lower[:-3]

    text = raw.decode("utf-8")
    if lower.endswith(".jsonl"):
        for line in text.splitlines():
            line = line.strip()
            if line:
                yield json.loads(line)
    elif lower.endswith(".json"):
        data = json.loads(text)
        if isinstance(data, list):
            yield from data
        else:
            yield data
    else:
        raise ValueError("Candidate dataset must be .json, .jsonl, or a gzipped version of either.")


@api_view(["POST"])
@parser_classes([MultiPartParser])
def upload_candidates(request, job_id):
    job = get_object_or_404(Job, pk=job_id)
    file_obj = request.FILES.get("file")
    if not file_obj:
        return Response({"error": "No file uploaded. Field name must be 'file'."}, status=400)

    try:
        records = list(_iter_candidate_records(file_obj, file_obj.name))
    except (ValueError, json.JSONDecodeError) as e:
        return Response({"error": f"Failed to parse candidate dataset: {e}"}, status=400)

    if not records:
        return Response({"error": "No candidate records found in uploaded file."}, status=400)

    file_obj.seek(0)
    dataset = CandidateDataset.objects.create(
        job=job,
        source_file=file_obj,
        original_filename=file_obj.name,
        total_candidates=len(records),
    )

    candidate_objs = []
    for record in records:
        cid = record.get("candidate_id")
        if not cid:
            continue
        profile = record.get("profile", {})
        candidate_objs.append(Candidate(
            dataset=dataset,
            candidate_id=cid,
            raw_data=record,
            current_title=profile.get("current_title", "")[:255],
            years_of_experience=profile.get("years_of_experience"),
        ))

    Candidate.objects.bulk_create(candidate_objs, batch_size=2000, ignore_conflicts=True)
    dataset.total_candidates = len(candidate_objs)
    dataset.save(update_fields=["total_candidates"])

    job.status = "candidates_loaded"
    job.save(update_fields=["status", "updated_at"])

    return Response({
        "dataset": CandidateDatasetSerializer(dataset).data,
        "job": JobSerializer(job).data,
    }, status=201)


@api_view(["POST"])
def confirm_candidates(request, job_id):
    job = get_object_or_404(Job, pk=job_id)
    if job.status != "candidates_loaded":
        return Response({"error": "Upload a candidate dataset before confirming."}, status=400)
    return Response(JobSerializer(job).data)


# ---------------------------------------------------------------------------
# Step 3: Run Ranking / Get Top 100
# ---------------------------------------------------------------------------
@api_view(["POST"])
def run_ranking(request, job_id):
    job = get_object_or_404(Job, pk=job_id)
    dataset = job.datasets.order_by("-uploaded_at").first()
    if not dataset:
        return Response({"error": "No candidate dataset uploaded for this job."}, status=400)

    candidates_qs = list(dataset.candidates.all())
    if not candidates_qs:
        return Response({"error": "Candidate dataset is empty."}, status=400)

    try:
        raw_candidates = [c.raw_data for c in candidates_qs]
        results = ranking_engine.rank_candidates(job, raw_candidates)
    except Exception as e:  # noqa: BLE001 — surface ranking failures to the UI
        job.status = "failed"
        job.save(update_fields=["status", "updated_at"])
        return Response({"error": f"Ranking failed: {e}"}, status=500)

    by_candidate_id = {c.candidate_id: c for c in candidates_qs}

    Ranking.objects.filter(job=job).delete()
    top_results = results[:100]
    ranking_objs = [
        Ranking(
            job=job,
            candidate=by_candidate_id[r["candidate_id"]],
            rank=r["rank"],
            final_score=r["final_score"],
            semantic_score=r["semantic_score"],
            signal_score=r["signal_score"],
            is_honeypot_suspect=r["is_honeypot_suspect"],
            reasoning=r["reasoning"],
        )
        for r in top_results
        if r["candidate_id"] in by_candidate_id
    ]
    Ranking.objects.bulk_create(ranking_objs, batch_size=500)

    job.status = "ranked"
    job.save(update_fields=["status", "updated_at"])

    honeypot_count = sum(1 for r in top_results if r["is_honeypot_suspect"])
    return Response({
        "job": JobSerializer(job).data,
        "ranked_count": len(ranking_objs),
        "honeypot_suspects_in_top_100": honeypot_count,
    })


@api_view(["GET"])
def get_rankings(request, job_id):
    job = get_object_or_404(Job, pk=job_id)
    page = int(request.GET.get("page", 1))
    page_size = int(request.GET.get("page_size", 10))

    qs = Ranking.objects.filter(job=job).select_related("candidate").order_by("rank")
    total = qs.count()
    start = (page - 1) * page_size
    page_items = qs[start:start + page_size]

    return Response({
        "job": JobSerializer(job).data,
        "total": total,
        "page": page,
        "page_size": page_size,
        "results": RankingSerializer(page_items, many=True).data,
    })


# ---------------------------------------------------------------------------
# Job list & management
# ---------------------------------------------------------------------------
@api_view(["GET"])
def list_jobs(request):
    jobs = Job.objects.order_by("-created_at")
    return Response(JobSerializer(jobs, many=True).data)


@api_view(["DELETE"])
def delete_job(request, job_id):
    job = get_object_or_404(Job, pk=job_id)
    job.delete()  # cascades to datasets, candidates, rankings, exports
    return Response(status=204)


# ---------------------------------------------------------------------------
# Export
# ---------------------------------------------------------------------------
def _flatten_columns(rankings):
    """Union of every top-level candidate field across all rows, so the export
    (like the results table) never hardcodes column names."""
    columns = ["rank", "final_score", "semantic_score", "signal_score", "is_honeypot_suspect", "reasoning"]
    seen = set(columns)
    for r in rankings:
        for key in r.candidate.raw_data.keys():
            if key not in seen:
                seen.add(key)
                columns.append(key)
    return columns


@api_view(["POST"])
def export_results(request, job_id):
    job = get_object_or_404(Job, pk=job_id)
    export_format = request.data.get("format", "csv").lower()
    count = int(request.data.get("count", 100))

    rankings = list(
        Ranking.objects.filter(job=job).select_related("candidate").order_by("rank")[:count]
    )
    if not rankings:
        return Response({"error": "No rankings available for this job yet — run ranking first."}, status=400)

    if export_format == "csv":
        # Matches the competition's sample_submission.csv exactly:
        # candidate_id,rank,score,reasoning — score on a 0-1 scale, 4 decimals.
        # NOTE: final_score is stored 0-100 in the DB (matches the UI badge),
        # so it's normalized here by /100. If the competition defines "score"
        # differently than final_score/100, adjust this line.
        buf = io.StringIO()
        writer = csv.writer(buf)
        writer.writerow(["candidate_id", "rank", "score", "reasoning"])
        for r in rankings:
            normalized_score = round(r.final_score / 100.0, 4)
            writer.writerow([
                r.candidate.candidate_id,
                r.rank,
                f"{normalized_score:.4f}",
                r.reasoning,
            ])
        content = buf.getvalue().encode("utf-8")
        filename = f"job_{job.id}_top_{count}_submission.csv"

    elif export_format == "docx":
        # Full-detail export — not constrained by the submission schema, so it
        # keeps every discovered field for human review purposes.
        columns = _flatten_columns(rankings)
        import docx as docx_lib
        document = docx_lib.Document()
        document.add_heading(f"{job.name} — Top {count} candidates", level=1)
        table = document.add_table(rows=1, cols=len(columns))
        for i, col in enumerate(columns):
            table.rows[0].cells[i].text = str(col)
        for r in rankings:
            cells = table.add_row().cells
            values = [r.rank, r.final_score, r.semantic_score, r.signal_score, r.is_honeypot_suspect, r.reasoning]
            values += [r.candidate.raw_data.get(c, "") for c in columns[6:]]
            for i, v in enumerate(values):
                cells[i].text = str(v)
        bio = io.BytesIO()
        document.save(bio)
        content = bio.getvalue()
        filename = f"job_{job.id}_top_{count}.docx"

    elif export_format == "pdf":
        columns = _flatten_columns(rankings)
        from reportlab.lib import colors
        from reportlab.lib.pagesizes import landscape, A2
        from reportlab.platypus import SimpleDocTemplate, Table, TableStyle

        bio = io.BytesIO()
        doc = SimpleDocTemplate(bio, pagesize=landscape(A2))
        display_cols = columns[:8]  # PDF tables can't reasonably hold every dynamic field
        data = [display_cols] + [
            [str(getattr(r, c, r.candidate.raw_data.get(c, "")))[:60] for c in display_cols]
            for r in rankings
        ]
        table = Table(data, repeatRows=1)
        table.setStyle(TableStyle([
            ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#1e293b")),
            ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
            ("FONTSIZE", (0, 0), (-1, -1), 7),
            ("GRID", (0, 0), (-1, -1), 0.25, colors.grey),
        ]))
        doc.build([table])
        content = bio.getvalue()
        filename = f"job_{job.id}_top_{count}.pdf"

    else:
        return Response({"error": f"Unsupported export format '{export_format}'."}, status=400)

    export = ExportHistory.objects.create(
        job=job, export_format=export_format, candidate_count=len(rankings)
    )
    export.file.save(filename, ContentFile(content))
    export.save()

    return Response(ExportHistorySerializer(export).data, status=201)


@api_view(["GET"])
def list_exports(request, job_id):
    job = get_object_or_404(Job, pk=job_id)
    exports = ExportHistory.objects.filter(job=job).order_by("-created_at")
    return Response(ExportHistorySerializer(exports, many=True).data)