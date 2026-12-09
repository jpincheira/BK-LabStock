from rest_framework.routers import DefaultRouter

from . import views

router = DefaultRouter()
router.register("categories", views.CategoryViewSet)
router.register("units", views.UnitViewSet)
router.register("suppliers", views.SupplierViewSet, basename="supplier")
router.register("brands", views.BrandViewSet, basename="brand")
router.register("supplier-contacts", views.SupplierContactViewSet, basename="supplier-contact")
router.register("catalog-migration", views.CatalogMigrationRecordViewSet, basename="catalog-migration")
router.register("exchange-rates", views.ExchangeRateViewSet, basename="exchange-rate")
router.register("products", views.ProductViewSet, basename="product")

urlpatterns = router.urls
