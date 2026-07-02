from rest_framework import serializers

from .models import Candidate, CandidateDataset, ExportHistory, Job, Ranking


class JobSerializer(serializers.ModelSerializer):
    total_candidates = serializers.SerializerMethodField()

    class Meta:
        model = Job
        fields = [
            "id", "name", "status", "jd_raw_text", "jd_title",
            "jd_company", "jd_employment_type",
            "jd_required_skills", "jd_nice_to_have_skills",
            "jd_min_years_experience", "jd_max_years_experience", "jd_experience_notes",
            "jd_location", "jd_disqualifiers", "jd_ideal_candidate_summary",
            "total_candidates", "created_at", "updated_at",
        ]

    def get_total_candidates(self, obj):
        dataset = obj.datasets.order_by("-uploaded_at").first()
        return dataset.total_candidates if dataset else 0


class CandidateDatasetSerializer(serializers.ModelSerializer):
    class Meta:
        model = CandidateDataset
        fields = ["id", "job", "original_filename", "total_candidates", "uploaded_at"]


class RankingSerializer(serializers.ModelSerializer):
    candidate_id = serializers.CharField(source="candidate.candidate_id")
    raw_data = serializers.JSONField(source="candidate.raw_data")

    class Meta:
        model = Ranking
        fields = [
            "rank", "final_score", "semantic_score", "signal_score",
            "is_honeypot_suspect", "reasoning", "candidate_id", "raw_data",
        ]


class ExportHistorySerializer(serializers.ModelSerializer):
    class Meta:
        model = ExportHistory
        fields = ["id", "job", "export_format", "candidate_count", "file", "created_at"]