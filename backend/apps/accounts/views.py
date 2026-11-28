from django.conf import settings
from django.contrib.auth import authenticate, login, logout
from django.core.cache import cache
from django.middleware.csrf import get_token
from django.utils.decorators import method_decorator
from django.views.decorators.csrf import csrf_protect, ensure_csrf_cookie
from rest_framework import serializers, viewsets
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.core.audit import audit, client_ip
from apps.core.views import NoDeleteModelViewSet, crud_perms

from . import tokens
from .models import ApiToken, Role, User
from .permissions import PERMISSION_GROUPS, TOKEN_FORBIDDEN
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
    session_only = True  # no accesible con tokens de API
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
    session_only = True  # no accesible con tokens de API
    queryset = Role.objects.all()
    serializer_class = RoleSerializer
    perm_map = crud_perms("users.view", "users.manage")
    pagination_class = None


class ApiTokenSerializer(serializers.ModelSerializer):
    username = serializers.CharField(source="user.username", read_only=True)

    class Meta:
        model = ApiToken
        fields = ["id", "name", "prefix", "username", "scopes", "expires_at", "last_used_at", "is_active",
                  "created_at"]
        read_only_fields = ["prefix", "last_used_at", "created_at"]

    def validate_scopes(self, value):
        request = self.context["request"]
        value = sorted(set(value))
        forbidden = set(value) & TOKEN_FORBIDDEN
        if forbidden:
            raise serializers.ValidationError(f"No pueden delegarse en un token: {', '.join(sorted(forbidden))}.")
        missing = [c for c in value if not request.user.has_code(c)]
        if missing:
            raise serializers.ValidationError(f"No puede otorgar permisos que usted no tiene: {', '.join(missing)}.")
        if not value:
            raise serializers.ValidationError("Seleccione al menos un permiso.")
        return value


class ApiTokenViewSet(NoDeleteModelViewSet):
    """Tokens para integraciones. La clave completa solo se entrega al crear el token."""

    queryset = ApiToken.objects.select_related("user")
    serializer_class = ApiTokenSerializer
    perm_map = crud_perms("api_tokens.manage", "api_tokens.manage")
    session_only = True
    pagination_class = None

    def create(self, request, *args, **kwargs):
        ser = self.get_serializer(data=request.data)
        ser.is_valid(raise_exception=True)
        key, prefix, key_hash = tokens.generate()
        token = ser.save(user=request.user, created_by=request.user, prefix=prefix, key_hash=key_hash)
        audit("api_token_created", request=request, obj=token, changes={"scopes": [None, token.scopes]})
        return Response({**self.get_serializer(token).data, "key": key}, status=201)

    def perform_update(self, serializer):
        before = serializer.instance.is_active
        token = serializer.save()
        if before != token.is_active:
            audit("api_token_revoked" if not token.is_active else "api_token_enabled", request=self.request, obj=token)
