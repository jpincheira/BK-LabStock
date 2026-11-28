from django.urls import path
from rest_framework.routers import DefaultRouter

from . import views

router = DefaultRouter()
router.register("purchase-requests", views.PurchaseRequestViewSet, basename="purchase-request")
router.register("purchase-orders", views.PurchaseOrderViewSet, basename="purchase-order")

urlpatterns = [path("purchase-suggestions/", views.SuggestionsView.as_view())] + router.urls
