from django.urls import path
from rest_framework.routers import DefaultRouter

from . import about, assets, costs, lis, runs, temperatures, views

router = DefaultRouter()
router.register("lab-runs", runs.RunViewSet, basename="lab-run")
router.register("cost-sheets", costs.SheetViewSet, basename="cost-sheet")
router.register("temperatures", temperatures.TemperatureViewSet, basename="temperature")
router.register("instruments", assets.InstrumentViewSet, basename="instrument")
router.register("organization/nodes", views.NodeViewSet, basename="organization-node")
router.register("organization/units", views.UnitViewSet, basename="organization-unit")
router.register("organization/compartments", views.CompartmentViewSet, basename="organization-compartment")

urlpatterns = [
    path("lis/recovery/", lis.RecoveryInbox.as_view()),
    path("organization/options/", views.OptionsView.as_view()),
    path("organization/tree/", views.TreeView.as_view()),
    path("organization/contents/", views.ContentsView.as_view()),
    path("organization/locate/", views.LocateView.as_view()),
    path("organization/resolve/", views.ResolveView.as_view()),
    path("organization/stock-location/", views.StockLocationView.as_view()),
    path("organization/check/", views.CheckView.as_view()),
    path("organization/duplicates/", views.DuplicatesView.as_view()),
    path("organization/release-reservations/", views.ReleaseReservationsView.as_view()),
    path("organization/labels/", views.LabelView.as_view()),
    path("about/", about.AboutView.as_view()),
] + router.urls
