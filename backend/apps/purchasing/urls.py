from django.urls import path
from rest_framework.routers import DefaultRouter

from . import views, views_suppliers

router = DefaultRouter()
router.register("purchase-requests", views.PurchaseRequestViewSet, basename="purchase-request")
router.register("purchase-orders", views.PurchaseOrderViewSet, basename="purchase-order")
router.register("quotations", views_suppliers.QuotationViewSet, basename="quotation")
router.register("supplier-evaluations", views_suppliers.SupplierEvaluationViewSet, basename="supplier-evaluation")

urlpatterns = [
    path("purchase-suggestions/", views.SuggestionsView.as_view()),
    path("suppliers/<int:pk>/performance/", views_suppliers.SupplierPerformanceView.as_view()),
] + router.urls
