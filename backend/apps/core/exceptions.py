from rest_framework import status
from rest_framework.response import Response
from rest_framework.views import exception_handler as drf_exception_handler

from .models import ImmutableError


class BusinessError(Exception):
    """Regla de negocio incumplida. Se traduce a una respuesta HTTP con código legible."""

    http_status = status.HTTP_400_BAD_REQUEST
    code = "business_error"

    def __init__(self, message, **extra):
        super().__init__(message)
        self.message = message
        self.extra = extra


class ConfirmationRequired(BusinessError):
    """La operación es válida pero requiere confirmación explícita del usuario."""

    http_status = status.HTTP_409_CONFLICT
    code = "confirmation_required"


def exception_handler(exc, context):
    if isinstance(exc, BusinessError):
        return Response({"code": exc.code, "detail": exc.message, **exc.extra}, status=exc.http_status)
    if isinstance(exc, ImmutableError):
        return Response({"code": "immutable", "detail": str(exc)}, status=status.HTTP_409_CONFLICT)
    return drf_exception_handler(exc, context)
