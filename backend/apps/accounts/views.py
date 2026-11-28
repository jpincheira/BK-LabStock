from django.conf import settings
from django.contrib.auth import authenticate, login, logout
from django.core.cache import cache
from django.middleware.csrf import get_token
from django.utils.decorators import method_decorator
from django.views.decorators.csrf import csrf_protect, ensure_csrf_cookie
from rest_framework import viewsets
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.core.audit import audit, client_ip
from apps.core.views import NoDeleteModelViewSet, crud_perms

from .models import Role, User
from .permissions import PERMISSION_GROUPS
from .serializers import MeSerializer, RoleSerializer, UserSerializer


@method_decorator(ensure_csrf_cookie, name="dispatch")
class CsrfView(APIView):
    permission_classes = [AllowAny]
    authentication_classes = []

    def get(self, request):
        return Response({"csrfToken": get_token(request)})


def _lock_key(username, ip):
    return f"login-fail:{username.lower()}:{ip}"


@method_decorator(csrf_protect, name="dispatch")
class LoginView(APIView):
    permission_classes = [AllowAny]
    authentication_classes = []

    def post(self, request):
        username = str(request.data.get("username", "")).strip()
        password = str(request.data.get("password", ""))
        key = _lock_key(username, client_ip(request))
        if cache.get(key, 0) >= settings.LOGIN_MAX_ATTEMPTS:
            audit("login_blocked", request=request, entity="session", username=username)
            return Response(
                {"code": "locked", "detail": f"Demasiados intentos fallidos. Intente nuevamente en "
                                             f"{settings.LOGIN_LOCKOUT_MINUTES} minutos."}, status=429)
        user = authenticate(request._request, username=username, password=password)
        if user is None:
            cache.set(key, cache.get(key, 0) + 1, settings.LOGIN_LOCKOUT_MINUTES * 60)
            audit("login_failed", request=request, entity="session", username=username)
            return Response({"code": "invalid_credentials", "detail": "Usuario o contraseña incorrectos."}, status=400)
        cache.delete(key)
        login(request._request, user)
        return Response(MeSerializer(user).data)


class LogoutView(APIView):
    perm_map = {"POST": None}

    def post(self, request):
        logout(request._request)
        return Response(status=204)


class MeView(APIView):
    perm_map = {"GET": None}

    def get(self, request):
        return Response(MeSerializer(request.user).data)


class PermissionCatalogView(APIView):
    perm_map = {"GET": "users.view"}

    def get(self, request):
        return Response([{"group": g, "permissions": [{"code": c, "label": l} for c, l in perms]}
                         for g, perms in PERMISSION_GROUPS])


class UserViewSet(NoDeleteModelViewSet):
    queryset = User.objects.prefetch_related("roles", "sections")
    serializer_class = UserSerializer
    perm_map = crud_perms("users.view", "users.manage")
    filterset_fields = ["is_active", "roles", "sections"]
    search_fields = ["username", "first_name", "last_name", "email"]

    def perform_update(self, serializer):
        # La contraseña nunca se registra en auditoría; solo el hecho de que cambió.
        changed_password = "password" in serializer.validated_data
        super().perform_update(serializer)
        if changed_password:
            audit("password_reset", request=self.request, obj=serializer.instance)


class RoleViewSet(NoDeleteModelViewSet):
    queryset = Role.objects.all()
    serializer_class = RoleSerializer
    perm_map = crud_perms("users.view", "users.manage")
    pagination_class = None
