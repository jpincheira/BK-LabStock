from django.urls import path
from rest_framework.routers import DefaultRouter

from . import views

router = DefaultRouter()
router.register("samples/sample-types", views.SampleTypeViewSet, basename="sample-type")
router.register("samples/container-types", views.ContainerTypeViewSet, basename="container-type")
router.register("samples/policies", views.RetentionPolicyViewSet, basename="retention-policy")
router.register("samples/nodes", views.StorageNodeViewSet, basename="storage-node")
router.register("samples/equipment", views.StorageEquipmentViewSet, basename="storage-equipment")
router.register("samples/compartments", views.StorageCompartmentViewSet, basename="storage-compartment")
router.register("samples/templates", views.RackTemplateViewSet, basename="rack-template")
router.register("samples/racks", views.RackViewSet, basename="rack")
router.register("samples/sessions", views.StorageSessionViewSet, basename="storage-session")
router.register("samples/items", views.SampleViewSet, basename="sample")

urlpatterns = [
    path("samples/status/", views.StatusView.as_view()),
    path("samples/config/", views.ConfigView.as_view()),
    path("samples/options/", views.OptionsView.as_view()),
    path("samples/tree/", views.TreeView.as_view()),
    path("samples/dashboard/", views.DashboardView.as_view()),
    path("samples/withdrawals/", views.WithdrawalListView.as_view()),
    path("samples/due/", views.DueView.as_view()),
    path("samples/disposals/", views.DisposalView.as_view()),
    path("samples/movements/", views.MovementListView.as_view()),
    path("samples/export/<slug:kind>/", views.ExportView.as_view()),
    path("samples/labels/", views.LabelView.as_view()),
] + router.urls
