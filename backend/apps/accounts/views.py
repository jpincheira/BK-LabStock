import time

from django.conf import settings
from django.contrib.auth import authenticate, login, logout
from django.core.cache import cache
from django.middleware.csrf import get_token
from django.utils.decorators import method_decorator
from django.views.decorators.csrf import csrf_protect, ensure_csrf_cookie
from rest_framework import serializers, viewsets
from rest_framework.decorators import action
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.core.audit import audit, client_ip
from apps.core.views import NoDeleteModelViewSet, crud_perms

from apps.core.models import SystemSetting

from . import tokens, totp
from .models import ApiToken, Role, User
from .permissions import TOKEN_FORBIDDEN, permission_groups
from .serializers import MeSerializer, PreferencesSerializer, RoleSerializer, UserSerializer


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
        if user.totp_enabled:
            # Contraseña correcta, pero falta el segundo factor: aún no se inicia sesión.
            request.session["pending_2fa"] = {"uid": user.pk, "backend": user.backend, "at": time.time()}
            return Response({"code": "2fa_required", "detail": "Ingrese el código de su aplicación de autenticación."},
                            status=202)
        cache.delete(key)
        login(request._request, user)
        return Response(MeSerializer(user).data)


PENDING_2FA_SECONDS = 300


def check_second_factor(user, code):
    """Valida un código TOTP o un código de recuperación (que se consume). Devuelve 'totp', 'recovery' o None."""
    step = totp.verify(user.totp_secret, code, user.totp_last_step)
    if step is not None:
        user.totp_last_step = step
        user.save(update_fields=["totp_last_step"])
        return "totp"
    if totp.looks_like_recovery(code):
        digest = totp.hash_recovery(code)
        if digest in user.totp_recovery_hashes:
            user.totp_recovery_hashes = [h for h in user.totp_recovery_hashes if h != digest]
            user.save(update_fields=["totp_recovery_hashes"])
            return "recovery"
    return None


@method_decorator(csrf_protect, name="dispatch")
class TwoFactorLoginView(APIView):
    """Segundo paso del inicio de sesión."""

    permission_classes = [AllowAny]
    authentication_classes = []

    def post(self, request):
        pending = request.session.get("pending_2fa")
        if not pending or time.time() - pending["at"] > PENDING_2FA_SECONDS:
            request.session.pop("pending_2fa", None)
            return Response({"code": "2fa_expired", "detail": "La verificación expiró. Ingrese nuevamente usuario y contraseña."},
                            status=400)
        user = User.objects.filter(pk=pending["uid"], is_active=True, totp_enabled=True).first()
        if user is None:
            request.session.pop("pending_2fa", None)
            return Response({"code": "2fa_expired", "detail": "Ingrese nuevamente usuario y contraseña."}, status=400)
        key = _lock_key(user.username, client_ip(request))
        if cache.get(key, 0) >= settings.LOGIN_MAX_ATTEMPTS:
            request.session.pop("pending_2fa", None)
            audit("login_blocked", request=request, entity="session", username=user.username)
            return Response(
                {"code": "locked", "detail": f"Demasiados intentos fallidos. Intente nuevamente en "
                                             f"{settings.LOGIN_LOCKOUT_MINUTES} minutos."}, status=429)
        method = check_second_factor(user, request.data.get("code"))
        if method is None:
            cache.set(key, cache.get(key, 0) + 1, settings.LOGIN_LOCKOUT_MINUTES * 60)
            audit("2fa_failed", request=request, entity="session", username=user.username)
            return Response({"code": "invalid_code", "detail": "Código incorrecto."}, status=400)
        cache.delete(key)
        user.backend = pending["backend"]
        request.session.pop("pending_2fa", None)
        login(request._request, user)  # rota la sesión; descarta pending_2fa
        if method == "recovery":
            audit("2fa_recovery_code_used", user=user, request=request, obj=user,
                  detail=f"Quedan {len(user.totp_recovery_hashes)} códigos de recuperación.")
        return Response(MeSerializer(user).data)


class TwoFactorView(APIView):
    """Verificación en dos pasos de la propia cuenta: estado, inscripción, activación y desactivación."""

    perm_map = {"GET": None, "POST": None, "DELETE": None}
    allow_without_2fa = True

    def get(self, request):
        u = request.user
        return Response({"enabled": u.totp_enabled, "recovery_codes_left": len(u.totp_recovery_hashes),
                         "required": bool(SystemSetting.get("require_2fa"))})

    def post(self, request):
        u = request.user
        action = request.data.get("action")
        if action == "start":
            if u.totp_enabled:
                return Response({"detail": "La verificación en dos pasos ya está activa."}, status=400)
            secret = totp.new_secret()
            request.session["totp_setup"] = secret
            issuer = SystemSetting.get("app_name") or "LabStock Manager"
            uri = totp.provisioning_uri(secret, u.username, issuer)
            return Response({"secret": secret, "uri": uri, "qr_svg": totp.qr_svg(uri)})
        if action == "confirm":
            secret = request.session.get("totp_setup")
            if not secret or u.totp_enabled:
                return Response({"detail": "Inicie nuevamente la configuración."}, status=400)
            step = totp.verify(secret, request.data.get("code"))
            if step is None:
                return Response({"code": "invalid_code", "detail": "Código incorrecto. Revise la hora del teléfono."}, status=400)
            codes, hashes = totp.new_recovery_codes()
            u.totp_secret, u.totp_last_step, u.totp_recovery_hashes, u.totp_enabled = secret, step, hashes, True
            u.save(update_fields=["totp_secret", "totp_last_step", "totp_recovery_hashes", "totp_enabled"])
            request.session.pop("totp_setup", None)
            audit("2fa_enabled", request=request, obj=u)
            return Response({"enabled": True, "recovery_codes": codes})
        if action == "regenerate_codes":
            if not u.totp_enabled or check_second_factor(u, request.data.get("code")) != "totp":
                return Response({"code": "invalid_code", "detail": "Código incorrecto."}, status=400)
            codes, hashes = totp.new_recovery_codes()
            u.totp_recovery_hashes = hashes
            u.save(update_fields=["totp_recovery_hashes"])
            audit("2fa_recovery_codes_regenerated", request=request, obj=u)
            return Response({"recovery_codes": codes})
        return Response({"detail": "Acción desconocida."}, status=400)

    def delete(self, request):
        u = request.user
        if SystemSetting.get("require_2fa"):
            return Response({"detail": "La institución exige la verificación en dos pasos; no puede desactivarse."},
                            status=400)
        if not u.totp_enabled:
            return Response(status=204)
        if not u.check_password(str(request.data.get("password", ""))) or \
                check_second_factor(u, request.data.get("code")) is None:
            return Response({"code": "invalid_code", "detail": "Contraseña o código incorrectos."}, status=400)
        disable_2fa(u)
        audit("2fa_disabled", request=request, obj=u)
        return Response(status=204)


def disable_2fa(user):
    user.totp_enabled, user.totp_secret, user.totp_last_step, user.totp_recovery_hashes = False, "", None, []
    user.save(update_fields=["totp_enabled", "totp_secret", "totp_last_step", "totp_recovery_hashes"])


class LogoutView(APIView):
    perm_map = {"POST": None}
    allow_without_2fa = True

    def post(self, request):
        logout(request._request)
        return Response(status=204)


class MeView(APIView):
    perm_map = {"GET": None}
    allow_without_2fa = True

    def get(self, request):
        return Response(MeSerializer(request.user).data)


class PreferencesView(APIView):
    """Preferencias de notificación por correo del propio usuario."""

    perm_map = {"GET": None, "PATCH": None}

    def get(self, request):
        return Response(PreferencesSerializer(request.user).data)

    def patch(self, request):
        ser = PreferencesSerializer(request.user, data=request.data, partial=True)
        ser.is_valid(raise_exception=True)
        before = {k: getattr(request.user, k) for k in ser.validated_data}
        ser.save()
        changes = {k: [before[k], v] for k, v in ser.validated_data.items() if before[k] != v}
        if changes:
            audit("preferences_update", request=request, obj=request.user, changes=changes)
        return Response(ser.data)


class PermissionCatalogView(APIView):
    perm_map = {"GET": "users.view"}

    def get(self, request):
        return Response([{"group": g, "permissions": [{"code": c, "label": l} for c, l in perms]}
                         for g, perms in permission_groups()])


class UserViewSet(NoDeleteModelViewSet):
    session_only = True  # no accesible con tokens de API
    queryset = User.objects.prefetch_related("roles", "sections")
    serializer_class = UserSerializer
    perm_map = {**crud_perms("users.view", "users.manage"), "reset_2fa": "users.manage"}
    filterset_fields = ["is_active", "roles", "sections"]
    search_fields = ["username", "first_name", "last_name", "email"]

    def perform_update(self, serializer):
        # La contraseña nunca se registra en auditoría; solo el hecho de que cambió.
        changed_password = "password" in serializer.validated_data
        super().perform_update(serializer)
        if changed_password:
            audit("password_reset", request=self.request, obj=serializer.instance)

    @action(detail=True, methods=["post"], url_path="reset-2fa")
    def reset_2fa(self, request, pk=None):
        """Para quien perdió el teléfono y sus códigos de recuperación. Debe configurarlo de nuevo al ingresar."""
        user = self.get_object()
        if user.is_superuser and not request.user.is_superuser:
            return Response({"detail": "Solo un superadministrador puede modificar esta cuenta."}, status=403)
        disable_2fa(user)
        audit("2fa_reset", request=request, obj=user)
        return Response(status=204)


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
