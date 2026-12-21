"""Archivo interno para cotejar el mapeo con el proveedor, sin publicación ni conexión al ERP."""
import csv
import datetime
from pathlib import Path

from django.contrib.auth import get_user_model
from django.core.management.base import BaseCommand, CommandError
from django.utils import timezone

from apps.core.audit import audit
from apps.inventory.models import StockMovement
from apps.organization.rules import stock_scope_q


def safe(text):
    v = str(text or "").replace("\n", " ").replace("\r", " ").replace("\t", " ")
    return "'" + v if v.lstrip().startswith(("=", "+", "-", "@")) else v


class Command(BaseCommand):
    help = "Exporta movimientos para revisión manual del mapeo a Softland."

    def add_arguments(self, parser):
        parser.add_argument("--user", required=True)
        parser.add_argument("--output", required=True)
        parser.add_argument("--start", type=datetime.date.fromisoformat, required=True)
        parser.add_argument("--end", type=datetime.date.fromisoformat, required=True)

    def handle(self, *args, **opts):
        start, end = opts["start"], opts["end"]
        dest = Path(opts["output"])
        if start > end or dest.suffix.lower() != ".csv" or dest.exists():
            raise CommandError("Verifique el período y elija un CSV nuevo.")
        user = get_user_model().objects.filter(username=opts["user"], is_active=True).first()
        if not user or not all(user.has_code(p) for p in ("movements.view", "products.view_prices", "reports.view")):
            raise CommandError("Se requieren permisos de movimientos, precios e informes.")
        movements = StockMovement.objects.filter(stock_scope_q(user, movements=True),
            created_at__date__range=(start, end)).select_related("product__unit", "lot", "location",
                                                                "consumer_section", "section", "reverses").order_by("pk")
        count = 0
        with dest.open("x", encoding="utf-8-sig", newline="") as f:
            writer = csv.writer(f, delimiter=";")
            writer.writerow(["ID", "Fecha", "Tipo", "Producto", "Lote", "Ubicacion", "Seccion", "CentroCosto",
                             "Unidad", "CantidadFirmada", "PrecioUnitario", "Moneda", "ReversionDe"])
            for m in movements.iterator():
                sec = m.consumer_section or m.section
                writer.writerow([m.uid, timezone.localtime(m.created_at).isoformat(), m.type,
                                 safe(m.product.internal_code), safe(m.lot.lot_number), safe(m.location.code),
                                 safe(sec.code if sec else ""), safe(sec.cost_center if sec else ""),
                                 safe(m.product.unit.code), m.quantity, m.unit_price, m.currency,
                                 str(m.reverses.uid) if m.reverses_id else ""])
                count += 1
        audit("softland_review_export", user=user, entity="stockmovement", detail=f"{start} a {end} · {count} filas")
        self.stdout.write(f"Exportación de revisión · {count} movimientos. Sin envío a Softland.")
