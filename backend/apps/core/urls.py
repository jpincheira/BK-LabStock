from django.urls import path
from rest_framework.routers import DefaultRouter

from . import attachments, views, views_admin

router = DefaultRouter()
router.register("sections", views.SectionViewSet)
router.register("option-lists", views.OptionListViewSet)
router.register("option-items", views.OptionItemViewSet)
router.register("audit-logs", views.AuditLogViewSet)
router.register("backups", views_admin.BackupViewSet)
router.register("attachments", attachments.AttachmentViewSet, basename="attachment")
router.register("email-logs", views.EmailLogViewSet, basename="email-log")
router.register("help-articles", views.HelpArticleViewSet, basename="help-article")

urlpatterns = [
    path("public-info/", views.PublicInfoView.as_view()),
    path("setup/", views.SetupView.as_view()),
    path("setup/demo/", views.DemoDataView.as_view()),
    path("settings/", views.SettingsView.as_view()),
    path("email-settings/", views.EmailSettingsView.as_view()),
    path("email-settings/test/", views.EmailTestView.as_view()),
    path("imports/", views_admin.ImportCatalogView.as_view()),
    path("imports/<slug:entity>/", views_admin.ImportView.as_view()),
] + router.urls
