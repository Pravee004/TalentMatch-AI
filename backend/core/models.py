"""
Database models for TalentMind AI.

Table design follows the "New Chat" workflow directly:
Job (one JD) -> CandidateDataset (one uploaded file) -> Candidate (one row each)
-> Ranking (one score per candidate per job) -> ExportHistory (one record per export click)
"""
from django.db import models


class Job(models.Model):
    STATUS_CHOICES = [
        ("draft", "Draft — JD uploaded, not confirmed"),
        ("jd_confirmed", "JD confirmed — awaiting candidates"),
        ("candidates_loaded", "Candidates loaded — awaiting ranking"),
        ("ranked", "Ranked — results ready"),
        ("failed", "Ranking failed"),
    ]

    name = models.CharField(max_length=255)
    status = models.CharField(max_length=32, choices=STATUS_CHOICES, default="draft")

    # Raw uploaded JD file, kept for audit / re-processing.
    jd_file = models.FileField(upload_to="job_descriptions/", null=True, blank=True)
    jd_raw_text = models.TextField(blank=True, default="")

    # Structured fields pulled out of the JD text by core.file_parsing.parse_jd_fields().
    jd_title = models.CharField(max_length=255, blank=True, default="")
    jd_company = models.CharField(max_length=255, null=True, blank=True)
    jd_employment_type = models.CharField(max_length=64, null=True, blank=True)
    jd_required_skills = models.JSONField(default=list, blank=True)
    jd_nice_to_have_skills = models.JSONField(default=list, blank=True)
    jd_min_years_experience = models.FloatField(null=True, blank=True)
    jd_max_years_experience = models.FloatField(null=True, blank=True)
    jd_experience_notes = models.TextField(null=True, blank=True)
    jd_location = models.CharField(max_length=255, blank=True, default="")
    jd_disqualifiers = models.JSONField(default=list, blank=True)
    jd_ideal_candidate_summary = models.TextField(null=True, blank=True)

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    def __str__(self):
        return f"Job #{self.pk} — {self.name} ({self.status})"


class CandidateDataset(models.Model):
    job = models.ForeignKey(Job, on_delete=models.CASCADE, related_name="datasets")
    source_file = models.FileField(upload_to="candidate_datasets/", null=True, blank=True)
    original_filename = models.CharField(max_length=255, blank=True, default="")
    total_candidates = models.IntegerField(default=0)
    uploaded_at = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return f"Dataset #{self.pk} for {self.job.name} ({self.total_candidates} candidates)"


class Candidate(models.Model):
    """
    One row per candidate per dataset upload. `raw_data` keeps the full original
    JSON record so the frontend can render every field dynamically (per the
    'do not hardcode any column names' requirement) without needing schema
    migrations whenever the dataset shape changes.
    """
    dataset = models.ForeignKey(CandidateDataset, on_delete=models.CASCADE, related_name="candidates")
    candidate_id = models.CharField(max_length=64, db_index=True)
    raw_data = models.JSONField()

    # Denormalized fields used often enough to deserve their own indexed columns.
    current_title = models.CharField(max_length=255, blank=True, default="")
    years_of_experience = models.FloatField(null=True, blank=True)

    class Meta:
        indexes = [models.Index(fields=["dataset", "candidate_id"])]
        unique_together = ("dataset", "candidate_id")

    def __str__(self):
        return self.candidate_id


class Ranking(models.Model):
    job = models.ForeignKey(Job, on_delete=models.CASCADE, related_name="rankings")
    candidate = models.ForeignKey(Candidate, on_delete=models.CASCADE, related_name="rankings")

    rank = models.IntegerField()
    final_score = models.FloatField()
    semantic_score = models.FloatField(help_text="Cosine similarity between JD and candidate embedding, 0-100 scaled")
    signal_score = models.FloatField(help_text="Rule-based score from redrob_signals + skills/title/experience/location/education")
    is_honeypot_suspect = models.BooleanField(default=False)
    reasoning = models.TextField()

    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["rank"]
        indexes = [models.Index(fields=["job", "rank"])]

    def __str__(self):
        return f"#{self.rank} {self.candidate.candidate_id} ({self.final_score:.2f})"


class ExportHistory(models.Model):
    FORMAT_CHOICES = [("csv", "CSV"), ("pdf", "PDF"), ("docx", "DOCX")]

    job = models.ForeignKey(Job, on_delete=models.CASCADE, related_name="exports")
    export_format = models.CharField(max_length=8, choices=FORMAT_CHOICES)
    candidate_count = models.IntegerField()
    file = models.FileField(upload_to="exports/", null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return f"Export #{self.pk} ({self.export_format}, top {self.candidate_count}) for {self.job.name}"