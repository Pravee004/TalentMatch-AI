from django.urls import path

from . import views

urlpatterns = [
    path("jobs/", views.list_jobs, name="list_jobs"),
    path("jobs/upload_jd/", views.upload_jd, name="upload_jd"),
    path("jobs/<int:job_id>/confirm_jd/", views.confirm_jd, name="confirm_jd"),
    path("jobs/<int:job_id>/upload_candidates/", views.upload_candidates, name="upload_candidates"),
    path("jobs/<int:job_id>/confirm_candidates/", views.confirm_candidates, name="confirm_candidates"),
    path("jobs/<int:job_id>/run_ranking/", views.run_ranking, name="run_ranking"),
    path("jobs/<int:job_id>/rankings/", views.get_rankings, name="get_rankings"),
    path("jobs/<int:job_id>/export/", views.export_results, name="export_results"),
    path("jobs/<int:job_id>/exports/", views.list_exports, name="list_exports"),
]
