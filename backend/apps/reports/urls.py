from django.urls import path
from rest_framework.routers import DefaultRouter

from . import views

router = DefaultRouter()
router.register("report-schedules", views.ReportScheduleViewSet, basename="report-schedule")

urlpatterns = [
    path("reports/", views.ReportListView.as_view()),
    path("reports/<slug:code>/", views.ReportView.as_view()),
    path("reports/<slug:code>/email/", views.ReportEmailView.as_view()),
    path("stats/", views.StatsView.as_view()),
    path("forecast/", views.ForecastView.as_view()),
] + router.urls
