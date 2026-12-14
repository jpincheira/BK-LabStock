from django.urls import include, path
from drf_spectacular.views import SpectacularAPIView, SpectacularSwaggerView


class SchemaView(SpectacularAPIView):
    perm_map = {"GET": None}  # cualquier usuario autenticado


class DocsView(SpectacularSwaggerView):
    perm_map = {"GET": None}


urlpatterns = [
    path("api/", include("apps.core.urls")),
    path("api/", include("apps.accounts.urls")),
    path("api/", include("apps.catalog.urls")),
    path("api/", include("apps.inventory.urls")),
    path("api/", include("apps.purchasing.urls")),
    path("api/", include("apps.reports.urls")),
    path("api/", include("apps.custom.urls")),
    path("api/", include("apps.receiving.urls")),
    path("api/", include("apps.samples.urls")),
    path("api/", include("apps.organization.urls")),
    path("api/schema/", SchemaView.as_view(), name="schema"),
    path("api/docs/", DocsView.as_view(url_name="schema"), name="docs"),
]
