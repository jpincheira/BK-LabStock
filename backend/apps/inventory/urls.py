from django.urls import path
from rest_framework.routers import DefaultRouter

from . import views

router = DefaultRouter()
router.register("locations", views.LocationViewSet)
router.register("lots", views.LotViewSet, basename="lot")
router.register("stock", views.StockBalanceViewSet, basename="stock")
router.register("movements", views.StockMovementViewSet, basename="movement")
router.register("receipts", views.ReceiptViewSet, basename="receipt")
router.register("consumption-sessions", views.ConsumptionSessionViewSet, basename="consumption-session")

urlpatterns = [
    path("scan/", views.ScanView.as_view()),
    path("consume/", views.ConsumeView.as_view()),
    path("dashboard/", views.DashboardView.as_view()),
] + router.urls
