from django.urls import path
from rest_framework.routers import DefaultRouter

from . import views, views_ops, supply_views

router = DefaultRouter()
router.register("locations", views.LocationViewSet)
router.register("lots", views.LotViewSet, basename="lot")
router.register("stock", views.StockBalanceViewSet, basename="stock")
router.register("movements", views.StockMovementViewSet, basename="movement")
router.register("receipts", views.ReceiptViewSet, basename="receipt")
router.register("consumption-sessions", views.ConsumptionSessionViewSet, basename="consumption-session")
router.register("transfers", views_ops.TransferViewSet, basename="transfer")
router.register("evaluation-forms", views_ops.EvaluationFormViewSet, basename="evaluation-form")
router.register("label-templates", views_ops.LabelTemplateViewSet, basename="label-template")
router.register("count-schedules", views_ops.CountScheduleViewSet, basename="count-schedule")
router.register("physical-inventories", views_ops.PhysicalInventoryViewSet, basename="physical-inventory")
router.register("opened-reagents", views_ops.OpenedReagentViewSet, basename="opened-reagent")
router.register("quality-evaluations", views_ops.QualityEvaluationViewSet, basename="quality-evaluation")
router.register("notifications", views_ops.NotificationViewSet, basename="notification")

urlpatterns = [
    path("supply/", supply_views.SupplyView.as_view()),
    path("supply/planning/", supply_views.PlanningView.as_view()),
    path("supply/preferences/", supply_views.PreferencesView.as_view()),
    path("labels/", views_ops.LabelView.as_view()),
    path("scan/", views.ScanView.as_view()),
    path("consume/", views.ConsumeView.as_view()),
    path("consumer-sections/", views.ConsumerSectionsView.as_view()),
    path("relocations/", views.RelocationView.as_view()),
    path("dashboard/", views.DashboardView.as_view()),
] + router.urls
