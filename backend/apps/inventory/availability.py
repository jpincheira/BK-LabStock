"""Stock para consumo habitual. Los filtros de sección se aplican antes de agrupar."""
from django.db.models import DateField, ExpressionWrapper, F, Q, Sum
from django.db.models.functions import Least
from django.utils import timezone

from .models import Lot


def dated(qs):
    """Mismo mínimo que Lot.effective_expiry. PostgreSQL ignora argumentos nulos en LEAST."""
    prefix = "" if qs.model is Lot else "lot__"

    def deadline(event, stability):
        return ExpressionWrapper(F(prefix + event) + F(prefix + "product__" + stability), output_field=DateField())

    return qs.alias(valid_until=Least(
        F(prefix + "expiry_date"),
        deadline("opened_at", "stability_after_opening_days"),
        deadline("reconstituted_at", "stability_after_reconstitution_days"),
    ))


def usable(qs):
    return dated(qs).filter(
        Q(valid_until__isnull=True) | Q(valid_until__gte=timezone.localdate()),
        lot__quality_status=Lot.Quality.APPROVED,
    )


def by_product(qs):
    rows = usable(qs).order_by().values("product_id").annotate(total=Sum("quantity"))
    return {row["product_id"]: row["total"] for row in rows}
