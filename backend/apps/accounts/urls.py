from django.urls import path
from rest_framework.routers import DefaultRouter

from . import views

router = DefaultRouter()
router.register("users", views.UserViewSet)
router.register("roles", views.RoleViewSet)
router.register("api-tokens", views.ApiTokenViewSet)

urlpatterns = [
    path("auth/csrf/", views.CsrfView.as_view()),
    path("auth/login/", views.LoginView.as_view()),
    path("auth/logout/", views.LogoutView.as_view()),
    path("auth/me/", views.MeView.as_view()),
    path("auth/2fa/login/", views.TwoFactorLoginView.as_view()),
    path("auth/2fa/", views.TwoFactorView.as_view()),
    path("auth/preferences/", views.PreferencesView.as_view()),
    path("permissions/", views.PermissionCatalogView.as_view()),
] + router.urls
