import hashlib
import secrets

from django.utils import timezone
from rest_framework import exceptions
from rest_framework.authentication import BaseAuthentication, get_authorization_header

from .models import ApiToken

PREFIX = "lsk_"


def hash_key(key):
    return hashlib.sha256(key.encode()).hexdigest()


def generate():
    key = PREFIX + secrets.token_urlsafe(32)
    return key, key[:12], hash_key(key)


class ApiTokenAuthentication(BaseAuthentication):
    """Autenticación `Authorization: Bearer lsk_…` para integraciones. No usa cookies ni CSRF."""

    def authenticate_header(self, request):
        return "Bearer"

    def authenticate(self, request):
        parts = get_authorization_header(request).split()
        if len(parts) != 2 or parts[0].lower() != b"bearer":
            return None
        try:
            key = parts[1].decode()
        except UnicodeDecodeError:
            raise exceptions.AuthenticationFailed("Token no válido.")
        if not key.startswith(PREFIX):
            return None
        token = ApiToken.objects.select_related("user").filter(key_hash=hash_key(key)).first()
        if token is None or not token.is_active or not token.user.is_active:
            raise exceptions.AuthenticationFailed("Token no válido o revocado.")
        if token.expires_at and token.expires_at < timezone.now():
            raise exceptions.AuthenticationFailed("El token expiró.")
        now = timezone.now()
        if token.last_used_at is None or (now - token.last_used_at).total_seconds() > 60:
            ApiToken.objects.filter(pk=token.pk).update(last_used_at=now)
        return token.user, token
