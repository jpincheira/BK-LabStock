from django.urls import path
from rest_framework.routers import DefaultRouter

from . import branding, views

router = DefaultRouter()
router.register("custom-fields", views.FieldDefinitionViewSet, basename="custom-field")
router.register("form-layouts", views.FormLayoutViewSet, basename="form-layout")
router.register("custom-modules", views.CustomModuleViewSet, basename="custom-module")
router.register("custom-records", views.CustomRecordViewSet, basename="custom-record")
router.register("automations", views.AutomationRuleViewSet, basename="automation")
router.register("tasks", views.TaskViewSet, basename="task")
router.register("dashboards", views.DashboardViewSet, basename="dashboard")
router.register("report-definitions", views.ReportDefinitionViewSet, basename="report-definition")
router.register("saved-views", views.SavedViewViewSet, basename="saved-view")
router.register("config-versions", views.ConfigVersionViewSet, basename="config-version")

urlpatterns = [
    path("personalization/", views.PersonalizationView.as_view()),
    path("branding/icon/", branding.IconView.as_view()),
    path("branding/manifest.webmanifest", branding.ManifestView.as_view()),
    path("ui-preferences/<str:key>/", views.UserPreferenceView.as_view()),
    path("config/export/", views.ConfigExportView.as_view()),
    path("config/import/", views.ConfigImportView.as_view()),
] + router.urls
