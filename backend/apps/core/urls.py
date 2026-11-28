from django.urls import path
from rest_framework.routers import DefaultRouter

from . import views

router = DefaultRouter()
router.register("sections", views.SectionViewSet)
router.register("option-lists", views.OptionListViewSet)
router.register("option-items", views.OptionItemViewSet)
router.register("audit-logs", views.AuditLogViewSet)

urlpatterns = [
    path("public-info/", views.PublicInfoView.as_view()),
    path("setup/", views.SetupView.as_view()),
    path("settings/", views.SettingsView.as_view()),
] + router.urls
