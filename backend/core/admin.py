from django.contrib import admin

from .models import Candidate, CandidateDataset, ExportHistory, Job, Ranking


@admin.register(Job)
class JobAdmin(admin.ModelAdmin):
    list_display = ("id", "name", "status", "jd_title", "created_at")
    list_filter = ("status",)


@admin.register(CandidateDataset)
class CandidateDatasetAdmin(admin.ModelAdmin):
    list_display = ("id", "job", "original_filename", "total_candidates", "uploaded_at")


@admin.register(Candidate)
class CandidateAdmin(admin.ModelAdmin):
    list_display = ("id", "candidate_id", "dataset", "current_title", "years_of_experience")
    search_fields = ("candidate_id", "current_title")


@admin.register(Ranking)
class RankingAdmin(admin.ModelAdmin):
    list_display = ("job", "rank", "candidate", "final_score", "is_honeypot_suspect")
    list_filter = ("is_honeypot_suspect",)


@admin.register(ExportHistory)
class ExportHistoryAdmin(admin.ModelAdmin):
    list_display = ("job", "export_format", "candidate_count", "created_at")
