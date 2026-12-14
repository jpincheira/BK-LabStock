import datetime

from django.db.models import Count, DecimalField, F, OuterRef, Q, Subquery, Sum, Value
from django.db.models.functions import Coalesce, TruncMonth
from django.utils import timezone
from rest_framework import mixins, viewsets
from rest_framework.decorators import action
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.catalog.models import Product
from apps.core.audit import audit
from apps.core.models import SystemSetting
from apps.core.views import NoDeleteModelViewSet, crud_perms

from apps.organization import rules as R

from . import services
from .models import ConsumptionSession, Location, Lot, Receipt, StockBalance, StockMovement
from .serializers import (ConsumeInputSerializer, ConsumptionSessionSerializer, LocationSerializer, LotSerializer,
                          ReceiptInputSerializer, ReceiptSerializer, StockBalanceSerializer,
                          StockMovementSerializer)

DEC = DecimalField(max_digits=18, decimal_places=3)


def scoped(qs, user, field="section_id"):
    """Limita un queryset a lo que el usuario puede ver por sección.

    1.7.0: saldos y movimientos pueden no tener sección (stock compartido). En ese caso la visibilidad la da la
    autorización del producto, nunca la ubicación física compartida. Las ubicaciones se filtran por su modalidad de
    uso (general, o con alguna sección del usuario)."""
    ids = user.section_ids()
    if ids is None:
        return qs
    if field == "section_id":
        if qs.model is StockBalance:
            return qs.filter(R.stock_scope_q(user))
        if qs.model is StockMovement:
            return qs.filter(R.stock_scope_q(user, movements=True))
        if qs.model is Location:
            return qs.filter(location_scope_q(ids)).distinct()
    return qs.filter(**{f"{field}__in": ids})


def location_scope_q(ids, prefix=""):
    """Direcciones de stock utilizables por un usuario: heredadas de sus secciones, o ancladas a una unidad de uso
    general o autorizada para alguna de sus secciones."""
    p = prefix
    return (Q(**{f"{p}storage_unit__isnull": True, f"{p}section_id__in": ids})
            | Q(**{f"{p}storage_unit__isnull": True, f"{p}section__isnull": True})
            | Q(**{f"{p}storage_unit__usage_mode": "general"})
            | Q(**{f"{p}storage_unit__sections__in": ids}))


def physical_filters(qs, params, prefix="location__"):
    """Filtros de ubicación física, independientes del filtro por sección (1.7.0)."""
    from apps.organization import services as org
    from apps.samples.models import StorageCompartment, StorageNode

    for key in ("site", "building", "floor", "node"):
        if params.get(key):
            ids, frontier = [int(params[key])], [int(params[key])]
            while frontier:
                frontier = list(StorageNode.objects.filter(parent_id__in=frontier).values_list("id", flat=True))
                ids += frontier
            qs = qs.filter(**{f"{prefix}storage_unit__node_id__in": ids})
    if params.get("unit"):
        qs = qs.filter(**{f"{prefix}storage_unit_id": params["unit"]})
    if params.get("compartment"):
        comp = StorageCompartment.objects.filter(pk=params["compartment"]).first()
        ids = org.descendant_compartment_ids(compartment=comp) if comp else []
        qs = qs.filter(**{f"{prefix}compartment_id__in": ids})
    if params.get("usage_mode"):
        qs = qs.filter(**{f"{prefix}storage_unit__usage_mode": params["usage_mode"]})
    if params.get("unit_type"):
        qs = qs.filter(**{f"{prefix}storage_unit__equipment_type": params["unit_type"]})
    return qs


def section_filter(qs, section_id):
    """Filtro «por sección» de existencias: lo reservado a la sección y lo compartido que está autorizada a usar."""
    return qs.filter(R.section_stock_q(section_id))


class LocationViewSet(NoDeleteModelViewSet):
    queryset = Location.objects.select_related("section", "parent")
    serializer_class = LocationSerializer
    perm_map = crud_perms(None, "locations.manage")
    filterset_fields = ["section", "type", "is_active", "parent"]
    search_fields = ["code", "name"]

    def get_queryset(self):
        qs = scoped(super().get_queryset().select_related("storage_unit__node", "compartment"), self.request.user)
        p = self.request.query_params
        if p.get("for_section"):
            qs = qs.filter(location_scope_q([int(p["for_section"])])).distinct()
        if p.get("unit"):
            qs = qs.filter(storage_unit_id=p["unit"])
        return qs

    def perform_create(self, serializer):
        """Compatibilidad con la API de 1.6.0: crear una ubicación registra también su unidad de almacenamiento (si es
        raíz) o su compartimento (si tiene ubicación superior) en la estructura central, sin duplicar nada."""
        from django.db import transaction

        from apps.organization import services as org
        from apps.samples.models import StorageCompartment, StorageEquipment

        with transaction.atomic():
            super().perform_create(serializer)
            loc = serializer.instance
            parent = loc.parent
            if parent is not None and parent.storage_unit_id is None:
                return  # ubicación heredada sin anclar: conserva el comportamiento de 1.6.0
            if parent is None:
                code, i = loc.code, 2
                while StorageEquipment.objects.filter(code=code).exists():
                    code, i = f"{loc.code[:36]}-{i}", i + 1
                unit = StorageEquipment.objects.create(
                    code=code, name=loc.name, equipment_type=org_unit_type(loc.type), temp_min=loc.temp_min,
                    temp_max=loc.temp_max, purpose="reagents", section=loc.section,
                    usage_mode="exclusive" if loc.section_id else "general",
                    notes="Creada desde la API de ubicaciones (/api/locations/).")
                if loc.section_id:
                    unit.sections.add(loc.section_id)
                loc.storage_unit = unit
                loc.save(update_fields=["storage_unit"])
                audit("create", request=self.request, obj=unit, entity="storage_unit",
                      detail=f"Unidad creada junto con la ubicación {loc.code}")
            else:
                unit = parent.storage_unit
                comp = StorageCompartment.objects.create(
                    equipment=unit, parent=parent.compartment, code=org._unique_comp_code(unit, loc.code),
                    name=loc.name, kind=loc.type if loc.type in ("shelf", "drawer", "tray") else "compartment",
                    notes="Creado desde la API de ubicaciones (/api/locations/).")
                loc.storage_unit, loc.compartment = unit, comp
                loc.save(update_fields=["storage_unit", "compartment"])

    def perform_update(self, serializer):
        from apps.core.exceptions import BusinessError

        inst = serializer.instance
        if serializer.validated_data.get("is_active") is False and inst.is_active \
                and inst.balances.filter(quantity__gt=0).exists():
            raise BusinessError("No se puede desactivar la ubicación: contiene existencias. Trasládelas primero.",
                                reason="has_contents")
        super().perform_update(serializer)


def org_unit_type(location_type):
    return {"warehouse": "warehouse", "fridge": "fridge", "freezer": "freezer", "ult_freezer": "ult_freezer",
            "shelf": "shelving", "cabinet": "gabinete"}.get(location_type, "other")


class LotViewSet(mixins.RetrieveModelMixin, mixins.UpdateModelMixin, mixins.ListModelMixin,
                 viewsets.GenericViewSet):
    serializer_class = LotSerializer
    perm_map = {"list": "inventory.view", "retrieve": "inventory.view", "partial_update": "lots.manage",
                "set_status": "lots.release", "trace": "movements.view"}
    http_method_names = ["get", "patch", "post", "head", "options"]
    filterset_fields = ["product", "quality_status", "supplier"]
    search_fields = ["lot_number", "internal_code", "product__name", "product__internal_code"]
    ordering_fields = ["expiry_date", "received_at", "lot_number"]

    def get_queryset(self):
        user = self.request.user
        ids = user.section_ids()
        scope = R.stock_scope_q(user)
        totals = (StockBalance.objects.filter(scope, lot=OuterRef("pk")).values("lot")
                  .annotate(t=Sum("quantity")).values("t"))
        qs = Lot.objects.select_related("product", "supplier").annotate(
            total=Coalesce(Subquery(totals, output_field=DEC), Value(0), output_field=DEC))
        if ids is not None:
            qs = qs.filter(pk__in=StockBalance.objects.filter(scope).values("lot_id"))
        p = self.request.query_params
        today = timezone.localdate()
        if p.get("in_stock") == "1":
            qs = qs.filter(total__gt=0)
        if p.get("expired") == "1":
            qs = qs.filter(expiry_date__lt=today)
        if p.get("expiring_days"):
            qs = qs.filter(expiry_date__gte=today,
                           expiry_date__lte=today + datetime.timedelta(days=int(p["expiring_days"])))
        return qs

    def perform_update(self, serializer):
        fields = list(serializer.validated_data.keys())
        before = {f: str(getattr(serializer.instance, f)) for f in fields}
        lot = serializer.save()
        changes = {f: [before[f], str(getattr(lot, f))] for f in fields if before[f] != str(getattr(lot, f))}
        if changes:
            audit("expiry_change" if "expiry_date" in changes else "update", request=self.request, obj=lot,
                  changes=changes)

    @action(detail=True, methods=["post"], url_path="set-status")
    def set_status(self, request, pk=None):
        lot = self.get_object()
        status = request.data.get("status")
        if status not in Lot.Quality.values:
            return Response({"detail": "Estado no válido."}, status=400)
        services.set_quality_status(lot=lot, status=status, user=request.user,
                                    notes=str(request.data.get("notes", "")), request=request)
        return Response(self.get_serializer(self.get_queryset().get(pk=lot.pk)).data)

    @action(detail=True, methods=["get"])
    def trace(self, request, pk=None):
        """Trazabilidad completa del lote: existencias actuales y todos sus movimientos."""
        lot = self.get_object()
        balances = scoped(lot.balances.select_related("product__unit", "lot__product", "location", "section"),
                          request.user)
        movements = scoped(lot.movements.select_related("product", "lot", "section", "location", "user",
                                                        "reversed_by"), request.user)
        ctx = self.get_serializer_context()
        return Response({
            "lot": self.get_serializer(lot).data,
            "balances": StockBalanceSerializer(balances, many=True, context=ctx).data,
            "movements": StockMovementSerializer(movements, many=True, context=ctx).data,
        })


class StockBalanceViewSet(viewsets.ReadOnlyModelViewSet):
    serializer_class = StockBalanceSerializer
    perm_map = {"list": "inventory.view", "retrieve": "inventory.view"}
    filterset_fields = {"location": ["exact"], "product": ["exact"], "lot": ["exact"],
                        "product__category": ["exact"], "product__brand": ["exact"],
                        "product__storage_temperature": ["exact"],
                        "lot__quality_status": ["exact"], "lot__supplier": ["exact"]}
    search_fields = ["product__name", "product__internal_code", "product__catalog_number", "lot__lot_number",
                     "lot__internal_code", "location__code"]
    ordering_fields = ["product__name", "lot__expiry_date", "quantity", "location__code"]
    ordering = ["product__name", "lot__expiry_date"]

    def get_queryset(self):
        qs = scoped(StockBalance.objects.select_related(
            "product__unit", "lot__product", "location__parent__parent", "location__storage_unit__node",
            "location__compartment", "section").prefetch_related("product__sections"), self.request.user)
        p = self.request.query_params
        today = timezone.localdate()
        if p.get("section"):
            # «Mi sección» = exclusivos, compartidos y generales que puede usar. Cada saldo físico aparece una vez.
            qs = section_filter(qs, p["section"])
        if p.get("reservation") == "shared":
            qs = qs.filter(section__isnull=True)
        elif p.get("reservation") == "reserved":
            qs = qs.filter(section__isnull=False)
        qs = physical_filters(qs, p)
        if p.get("include_empty") != "1":
            qs = qs.filter(quantity__gt=0)
        if p.get("state") == "expired":
            qs = qs.filter(lot__expiry_date__lt=today)
        elif p.get("state") == "expiring":
            from .alerts import AlertDays

            qs = AlertDays().filter_expiring(qs, today)
        elif p.get("state") == "blocked":
            qs = qs.exclude(lot__quality_status=Lot.Quality.APPROVED)
        return qs


class StockMovementViewSet(viewsets.ReadOnlyModelViewSet):
    serializer_class = StockMovementSerializer
    perm_map = {"list": "movements.view", "retrieve": "movements.view", "reverse": "movements.reverse"}
    filterset_fields = {"type": ["exact"], "section": ["exact"], "consumer_section": ["exact", "isnull"],
                        "location": ["exact"], "product": ["exact"], "relocation": ["exact", "isnull"],
                        "lot": ["exact"], "user": ["exact"], "reason": ["exact"], "session": ["exact"],
                        "created_at": ["gte", "lte", "date__gte", "date__lte"]}
    search_fields = ["product__name", "product__internal_code", "lot__lot_number", "notes", "justification"]

    def get_queryset(self):
        qs = scoped(StockMovement.objects.select_related(
            "product", "lot", "section", "consumer_section", "location", "user", "reversed_by", "equipment"),
            self.request.user)
        return physical_filters(qs, self.request.query_params)

    @action(detail=True, methods=["post"])
    def reverse(self, request, pk=None):
        movement = self.get_object()
        rev = services.reverse_movement(movement=movement, user=request.user,
                                        justification=str(request.data.get("justification", "")))
        audit("movement_reversed", request=request, obj=movement, detail=rev.justification)
        return Response(self.get_serializer(rev).data, status=201)


class ReceiptViewSet(mixins.CreateModelMixin, viewsets.ReadOnlyModelViewSet):
    serializer_class = ReceiptSerializer
    perm_map = {"list": "receipts.view", "retrieve": "receipts.view", "create": "receipts.create",
                "annul": "receipts.annul"}
    filterset_fields = {"section": ["exact"], "supplier": ["exact"], "received_at": ["gte", "lte"],
                        "purchase_order": ["exact"]}
    search_fields = ["number", "document_number", "purchase_order_number", "items__lot__lot_number"]

    def get_queryset(self):
        return scoped(Receipt.objects.select_related("section", "supplier", "received_by").prefetch_related(
            "items__product", "items__lot", "items__location"), self.request.user).distinct()

    def create(self, request, *args, **kwargs):
        ser = ReceiptInputSerializer(data=request.data, context={"request": request})
        ser.is_valid(raise_exception=True)
        data = dict(ser.validated_data)
        items = data.pop("items")
        receipt, warnings = services.register_receipt(user=request.user, items=items, **data)
        audit("receipt_created", request=request, obj=receipt, entity="receipt",
              detail=f"{receipt.number}: {len(items)} ítem(s)")
        out = ReceiptSerializer(self.get_queryset().get(pk=receipt.pk), context=self.get_serializer_context()).data
        out["warnings"] = warnings
        return Response(out, status=201)

    @action(detail=True, methods=["post"])
    def annul(self, request, pk=None):
        """Anula la recepción completa (1.5.0): revierte su stock y recalcula la orden y la solicitud."""
        receipt = services.annul_receipt(receipt=self.get_object(), user=request.user,
                                         justification=str(request.data.get("justification", "")), request=request)
        return Response(ReceiptSerializer(self.get_queryset().get(pk=receipt.pk),
                                          context=self.get_serializer_context()).data)


class ScanView(APIView):
    """Resuelve un código leído (interno, del fabricante o GS1) a sus existencias candidatas."""

    perm_map = {"POST": "consumption.create"}

    def post(self, request):
        section = _consumer_section(request)
        result = services.resolve_scan(str(request.data.get("code", "")), request.user, consumer_section=section)
        product, lot = result["product"], result["lot"]
        ctx = {"request": request}
        return Response({
            "product": {"id": product.id, "name": product.name, "internal_code": product.internal_code,
                        "unit": product.unit.name},
            "lot": {"id": lot.id, "lot_number": lot.lot_number} if lot else None,
            "unambiguous": len(result["candidates"]) == 1,
            "candidates": StockBalanceSerializer(result["candidates"], many=True, context=ctx).data,
            "gs1": result["gs1"],
        })


def _consumer_section(request):
    from apps.core.models import Section

    sid = request.data.get("consumer_section") or request.query_params.get("consumer_section")
    return Section.objects.filter(pk=sid).first() if sid else None


class ConsumerSectionsView(APIView):
    """Secciones entre las que el usuario puede elegir la sección consumidora, su predeterminada y la activa."""

    perm_map = {"GET": "consumption.create", "POST": "consumption.create"}

    def get(self, request):
        from apps.core.models import Section

        user = request.user
        qs = Section.objects.filter(is_active=True)
        ids = user.section_ids()
        if ids is not None:
            qs = qs.filter(pk__in=ids)
        session = ConsumptionSession.objects.filter(user=user, closed_at__isnull=True).first()
        active = (session.section_id if session and session.section_id else None) or user.default_section_id
        rows = [{"id": s.id, "code": s.code, "name": s.name} for s in qs]
        if active not in {r["id"] for r in rows}:
            active = rows[0]["id"] if len(rows) == 1 else None
        return Response({"sections": rows, "default": user.default_section_id, "active": active})

    def post(self, request):
        """Cambia la sección activa de la sesión de escaneo."""
        section = _consumer_section(request)
        if section is None or not request.user.can_access_section(section.pk):
            return Response({"detail": "Sección no válida."}, status=400)
        session = services.get_or_open_session(request.user, section)
        return Response({"active": session.section_id})


class RelocationView(APIView):
    """Traslados físicos de existencias entre ubicaciones (1.7.0)."""

    perm_map = {"GET": "movements.view", "POST": "inventory.relocate"}

    def get(self, request):
        from .models import StockRelocation

        qs = (StockRelocation.objects.filter(R.stock_scope_q(request.user))
              .select_related("product", "lot", "user", "section", "from_location", "to_location"))
        p = request.query_params
        for key, field in (("product", "product_id"), ("lot", "lot_id"), ("user", "user_id")):
            if p.get(key):
                qs = qs.filter(**{field: p[key]})
        if p.get("location"):
            qs = qs.filter(Q(from_location_id=p["location"]) | Q(to_location_id=p["location"]))
        if p.get("date_from"):
            qs = qs.filter(created_at__date__gte=p["date_from"])
        if p.get("date_to"):
            qs = qs.filter(created_at__date__lte=p["date_to"])
        return Response([relocation_row(r) for r in qs[:500]])

    def post(self, request):
        d = request.data
        try:
            lot = Lot.objects.get(pk=d.get("lot"))
            origin = Location.objects.get(pk=d.get("from_location"))
            dest = Location.objects.get(pk=d.get("to_location"))
        except (Lot.DoesNotExist, Location.DoesNotExist, ValueError, TypeError):
            return Response({"detail": "Lote o ubicación no válidos."}, status=400)
        rel = services.relocate(user=request.user, lot=lot, from_location=origin, to_location=dest,
                                quantity=str(d.get("quantity") or "0"), reason=str(d.get("reason") or ""),
                                notes=str(d.get("notes") or ""), confirm_temperature=bool(d.get("confirm_temperature")),
                                idempotency_key=d.get("idempotency_key") or request.headers.get("Idempotency-Key"),
                                request=request)
        return Response(relocation_row(rel), status=201)


def relocation_row(r):
    return {"id": r.id, "uid": str(r.uid), "created_at": r.created_at, "product": r.product.name, "product_id": r.product_id,
            "lot": r.lot.lot_number, "lot_id": r.lot_id, "quantity": r.quantity, "from_location": r.from_location_id,
            "to_location": r.to_location_id, "from_path": r.from_path, "to_path": r.to_path, "reason": r.reason,
            "notes": r.notes, "warnings": r.warnings, "user": r.user.username,
            "reserved_section": r.section.name if r.section_id else None}


class ConsumeView(APIView):
    perm_map = {"POST": "consumption.create"}

    def post(self, request):
        ser = ConsumeInputSerializer(data=request.data, context={"request": request})
        ser.is_valid(raise_exception=True)
        d = dict(ser.validated_data)
        key = d.pop("idempotency_key") or request.headers.get("Idempotency-Key") or None
        session = services.get_or_open_session(request.user, d.get("consumer_section")) if d.pop("use_session") else None
        if d.get("consumer_section") is None and session is not None and session.section_id:
            # La sección activa de la sesión de escaneo se mantiene entre lecturas.
            d["consumer_section"] = session.section
        movement = services.consume(user=request.user, idempotency_key=key, session=session, **d)
        return Response(StockMovementSerializer(movement, context={"request": request}).data, status=201)


class ConsumptionSessionViewSet(viewsets.ReadOnlyModelViewSet):
    serializer_class = ConsumptionSessionSerializer
    perm_map = {"list": "consumption.create", "retrieve": "consumption.create", "current": "consumption.create",
                "close": "consumption.create"}

    def get_queryset(self):
        qs = ConsumptionSession.objects.select_related("user")
        user = self.request.user
        return qs if user.has_code("movements.view") else qs.filter(user=user)

    @action(detail=False, methods=["get"])
    def current(self, request):
        session = ConsumptionSession.objects.filter(user=request.user, closed_at__isnull=True).first()
        if session is None:
            return Response({"session": None, "movements": []})
        movements = session.movements.select_related("product", "lot", "section", "location", "user", "reversed_by")
        return Response({"session": self.get_serializer(session).data,
                         "movements": StockMovementSerializer(movements, many=True, context={"request": request}).data})

    @action(detail=True, methods=["post"])
    def close(self, request, pk=None):
        """Limpia el listado de la sesión; los movimientos registrados se conservan."""
        session = self.get_object()
        if session.user_id != request.user.id:
            return Response({"detail": "Solo puede cerrar sus propias sesiones."}, status=403)
        if session.closed_at is None:
            session.closed_at = timezone.now()
            session.save(update_fields=["closed_at"])
        return Response(self.get_serializer(session).data)


class DashboardView(APIView):
    perm_map = {"GET": "dashboard.view"}

    def get(self, request):
        user = request.user
        today = timezone.localdate()
        alert_days = int(SystemSetting.get("expiry_alert_days"))
        balances = scoped(StockBalance.objects.filter(quantity__gt=0), user)
        movements = scoped(StockMovement.objects.all(), user)
        p = request.query_params
        section = p.get("section")
        if section:
            # Filtro por SECCIÓN (quién usa): exclusivos, compartidos y generales que la sección puede usar. Los
            # movimientos se atribuyen a la sección consumidora registrada.
            balances = section_filter(balances, section)
            movements = movements.filter(Q(consumer_section_id=section) |
                                         Q(consumer_section__isnull=True, section_id=section))
        # Filtros por UBICACIÓN FÍSICA (dónde está): independientes del filtro por sección.
        balances, movements = physical_filters(balances, p), physical_filters(movements, p)
        category = p.get("category")
        if category:
            balances = balances.filter(product__category_id=category)
            movements = movements.filter(product__category_id=category)
        if p.get("brand"):
            balances = balances.filter(product__brand_id=p["brand"])
            movements = movements.filter(product__brand_id=p["brand"])
        if p.get("temperature"):
            balances = balances.filter(product__storage_temperature_id=p["temperature"])
            movements = movements.filter(product__storage_temperature_id=p["temperature"])
        physical = any(p.get(k) for k in ("site", "building", "floor", "node", "unit", "compartment", "usage_mode",
                                           "unit_type"))

        stock = {r["product_id"]: r["t"] for r in balances.values("product_id").annotate(t=Sum("quantity"))}
        products = Product.objects.filter(is_active=True)
        if category:
            products = products.filter(category_id=category)
        if p.get("brand"):
            products = products.filter(brand_id=p["brand"])
        if p.get("temperature"):
            products = products.filter(storage_temperature_id=p["temperature"])
        ids = user.section_ids()
        if ids is not None:
            products = products.filter(Q(sections__isnull=True) | Q(sections__in=ids)).distinct()
        if section:
            products = products.filter(Q(sections__isnull=True) | Q(sections=section)).distinct()
        if physical:
            # Con filtro físico, «sin stock» y «bajo mínimo» solo tienen sentido para productos presentes allí.
            products = products.filter(pk__in=balances.values("product_id"))
        prod_rows = list(products.values("id", "name", "internal_code", "min_stock"))
        out_of_stock = [p for p in prod_rows if stock.get(p["id"], 0) <= 0]
        low = [dict(p, stock=stock.get(p["id"], 0)) for p in prod_rows
               if 0 < stock.get(p["id"], 0) < p["min_stock"]]

        expired = balances.filter(lot__expiry_date__lt=today)
        from .alerts import AlertDays

        expiring = AlertDays().filter_expiring(balances, today)
        month_start = today.replace(day=1)
        month = movements.filter(created_at__date__gte=month_start)
        ins = month.filter(quantity__gt=0).aggregate(t=Sum("quantity"))["t"] or 0
        outs = month.filter(quantity__lt=0).aggregate(t=Sum("quantity"))["t"] or 0

        data = {
            "active_products": len(prod_rows),
            "total_units": balances.aggregate(t=Sum("quantity"))["t"] or 0,
            # 1.7.0: cada saldo físico se cuenta UNA vez aunque el producto sirva a varias secciones.
            "stock_lines": balances.count(),
            "shared_lines": balances.filter(section__isnull=True).count(),
            "reserved_lines": balances.filter(section__isnull=False).count(),
            "filters": {k: p.get(k) for k in ("section", "category", "brand", "temperature", "site", "building",
                                              "floor", "unit", "compartment", "usage_mode") if p.get(k)},
            "out_of_stock": len(out_of_stock),
            "below_min": len(low),
            "expiring_lots": expiring.values("lot_id").distinct().count(),
            "expired_lots": expired.values("lot_id").distinct().count(),
            "quarantine_lots": balances.filter(lot__quality_status__in=Lot.UNRELEASED).values("lot_id")
            .distinct().count(),
            "month_in": ins,
            "month_out": -outs,
            "alert_days": alert_days,
            "low_stock": sorted(low, key=lambda p: p["stock"] / p["min_stock"])[:8],
            "expiring": [
                {"lot_id": b.lot_id, "product": b.product.name, "lot_number": b.lot.lot_number,
                 "expiry_date": b.lot.expiry_date, "quantity": b.quantity, "location": b.location.code}
                for b in expiring.select_related("product", "lot", "location").order_by("lot__expiry_date")[:8]],
        }
        if user.has_code("products.view_prices"):
            value = balances.filter(lot__unit_price__isnull=False).values("lot__currency").annotate(
                v=Sum(F("quantity") * F("lot__unit_price"), output_field=DEC))
            data["inventory_value"] = {r["lot__currency"]: r["v"] for r in value}

        # Consumo neto (egresos menos sus reversiones) de los últimos 6 meses.
        first = (month_start - datetime.timedelta(days=155)).replace(day=1)
        net_out = movements.filter(created_at__date__gte=first).filter(
            Q(type=StockMovement.Type.OUT) | Q(type=StockMovement.Type.REVERSAL, reverses__type=StockMovement.Type.OUT))
        net_in = movements.filter(created_at__date__gte=first).filter(
            Q(type=StockMovement.Type.IN) | Q(type=StockMovement.Type.REVERSAL, reverses__type=StockMovement.Type.IN))
        series = {}
        cursor = first
        while cursor <= month_start:
            series[cursor.strftime("%Y-%m")] = {"month": cursor.strftime("%Y-%m"), "out": 0, "in": 0}
            cursor = (cursor + datetime.timedelta(days=32)).replace(day=1)
        for qs, key, sign in ((net_out, "out", -1), (net_in, "in", 1)):
            for r in qs.annotate(m=TruncMonth("created_at")).values("m").annotate(t=Sum("quantity")):
                k = timezone.localtime(r["m"]).strftime("%Y-%m")
                if k in series:
                    series[k][key] = sign * r["t"]
        data["monthly"] = list(series.values())
        from apps.reports.definitions import consumer_label

        # Consumo por sección CONSUMIDORA registrada en cada movimiento (1.7.0).
        data["by_section"] = [
            {"section": r["csec"], "out": -r["t"]}
            for r in net_out.annotate(csec=consumer_label()).values("csec").annotate(t=Sum("quantity")).order_by("t")
            if r["t"]]
        data["top_consumed"] = [
            {"product": r["product__name"], "out": -r["t"]}
            for r in net_out.values("product__name").annotate(t=Sum("quantity")).order_by("t")[:5] if r["t"]]
        return Response(data)
