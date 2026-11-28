from django.urls import path

from . import views

urlpatterns = [
    path("reports/", views.ReportListView.as_view()),
    path("reports/<slug:code>/", views.ReportView.as_view()),
    path("stats/", views.StatsView.as_view()),
    path("forecast/", views.ForecastView.as_view()),
]
