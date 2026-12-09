from django.urls import path
from rest_framework.routers import DefaultRouter

from . import views, views_suppliers, views_workflow

router = DefaultRouter()
router.register("purchase-requests", views_workflow.PurchaseRequestViewSet, basename="purchase-request")
router.register("purchase-orders", views.PurchaseOrderViewSet, basename="purchase-order")
router.register("quotations", views_suppliers.QuotationViewSet, basename="quotation")
router.register("supplier-evaluations", views_suppliers.SupplierEvaluationViewSet, basename="supplier-evaluation")
router.register("approval-rules", views_workflow.ApprovalRuleViewSet, basename="approval-rule")
router.register("notification-templates", views_workflow.NotificationTemplateViewSet, basename="notification-template")
router.register("email-queue", views_workflow.OutgoingEmailViewSet, basename="email-queue")

urlpatterns = [
    path("purchase-suggestions/", views.SuggestionsView.as_view()),
    path("purchase-purchasable-items/", views_workflow.PurchasableItemsView.as_view()),
    path("purchasing-people/", views_workflow.FlowPeopleView.as_view()),
    path("purchasing-settings/", views_workflow.PurchasingSettingsView.as_view()),
    path("purchase-stats/", views_workflow.PurchaseStatsView.as_view()),
    path("approver-dashboard/", views_workflow.ApproverDashboardView.as_view()),
    path("suppliers/<int:pk>/performance/", views_suppliers.SupplierPerformanceView.as_view()),
] + router.urls
