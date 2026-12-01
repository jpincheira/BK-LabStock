from django.urls import path
from rest_framework.routers import DefaultRouter

from . import views

router = DefaultRouter()
router.register("reception-drafts", views.ReceptionDraftViewSet, basename="reception-draft")
router.register("product-codes", views.ProductCodeViewSet, basename="product-code")
router.register("barcode-rules", views.BarcodeRuleViewSet, basename="barcode-rule")

urlpatterns = [
    path("barcode/interpret/", views.InterpretView.as_view()),
    path("reception-trace/", views.ReceptionTraceView.as_view()),
] + router.urls
