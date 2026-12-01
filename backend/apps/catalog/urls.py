from rest_framework.routers import DefaultRouter

from . import views

router = DefaultRouter()
router.register("categories", views.CategoryViewSet)
router.register("units", views.UnitViewSet)
router.register("suppliers", views.SupplierViewSet)
router.register("exchange-rates", views.ExchangeRateViewSet, basename="exchange-rate")
router.register("products", views.ProductViewSet, basename="product")

urlpatterns = router.urls
