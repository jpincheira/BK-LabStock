"""API de «Organización del laboratorio» (/api/organization/…). Fuente central de la estructura funcional y física.

Los endpoints de 1.6.0 (/api/samples/nodes|equipment|compartments y /api/locations/) siguen disponibles con el mismo
contrato; estos son los que usa la interfaz desde 1.7.0 y no dependen de que el módulo de muestras esté activado.
"""
from django.db.models import Q
from django.http import HttpResponse
from django.shortcuts import get_object_or_404
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.core.audit import audit
from apps.core.exceptions import BusinessError
from apps.core.models import Section
from apps.core.views import NoDeleteModelViewSet
from apps.samples.models import (PURPOSE_KINDS, Purpose, StorageCompartment, StorageEquipment, StorageNode, UsageMode)
from apps.samples.serializers import StorageCompartmentSerializer, StorageEquipmentSerializer, StorageNodeSerializer

from . import labels, rules as R, services

VIEW = "organization.view"


def crud(manage):
    return {"list": VIEW, "retrieve": VIEW, "create": manage, "update": manage, "partial_update": manage}


class NodeViewSet(NoDeleteModelViewSet):
    """Infraestructura física: sede, edificio, piso, sala, área, bodega… Niveles libres y opcionales."""

    queryset = StorageNode.objects.select_related("parent")
    serializer_class = StorageNodeSerializer
    perm_map = crud("organization.infrastructure_manage")
    filterset_fields = ["is_active", "kind", "parent"]
    search_fields = ["code", "name"]
    pagination_class = None


class UnitViewSet(NoDeleteModelViewSet):
    """Unidades de almacenamiento: refrigeradores, congeladores, bodegas, armarios, estanterías…"""

    serializer_class = StorageEquipmentSerializer
    perm_map = crud("organization.units_manage")
    filterset_fields = ["is_active", "status", "equipment_type", "node", "usage_mode", "purpose"]
    search_fields = ["code", "name", "serial_number", "barcode"]
    pagination_class = None

    def get_queryset(self):
        qs = StorageEquipment.objects.select_related("node", "section").prefetch_related("sections", "responsibles")
        p = self.request.query_params
        if p.get("for") in ("reagents", "samples"):
            qs = qs.filter(purpose__in=[k for k, kinds in PURPOSE_KINDS.items() if p["for"] in kinds])
        if p.get("section"):
            qs = qs.filter(Q(usage_mode=UsageMode.GENERAL) | Q(sections=p["section"])).distinct()
        if p.get("usable") == "1":
            ids = self.request.user.section_ids()
            if ids is not None:
                qs = qs.filter(Q(usage_mode=UsageMode.GENERAL) | Q(sections__in=ids)).distinct()
        return qs


class CompartmentViewSet(NoDeleteModelViewSet):
    """Ubicaciones y compartimentos dentro de una unidad (estantes, cajones, bandejas, cajas, posiciones…)."""

    serializer_class = StorageCompartmentSerializer
    perm_map = crud("organization.compartments_manage")
    filterset_fields = ["is_active", "equipment", "parent", "kind"]
    search_fields = ["code", "name", "barcode"]
    pagination_class = None

    def get_queryset(self):
        return StorageCompartment.objects.select_related("equipment", "parent").prefetch_related("sections")


class OptionsView(APIView):
    """Catálogos del módulo y textos de ayuda (diferencia entre sección, infraestructura, unidad y compartimento)."""

    perm_map = {"GET": None}

    def get(self, request):
        from apps.core.models import SystemSetting

        return Response({
            "node_kinds": [{"value": v, "label": l} for v, l in StorageNode.Kind.choices],
            "unit_types": [{"value": v, "label": l, "ambient": v in StorageEquipment.AMBIENT_TYPES}
                           for v, l in StorageEquipment.Type.choices],
            "unit_statuses": [{"value": v, "label": l} for v, l in StorageEquipment.Status.choices],
            "compartment_kinds": [{"value": v, "label": l} for v, l in StorageCompartment.Kind.choices],
            "usage_modes": [{"value": v, "label": l} for v, l in UsageMode.choices],
            "purposes": [{"value": v, "label": l} for v, l in Purpose.choices],
            "temperature_policy": SystemSetting.get("storage_temperature_policy") or "warn",
            "sections": [{"id": s.id, "code": s.code, "name": s.name}
                         for s in Section.objects.filter(is_active=True).order_by("name")],
            "help": {
                "section": "Sección: unidad funcional del laboratorio. Identifica QUIÉN usa o administra un reactivo, "
                           "una muestra o un rack. No es un lugar físico.",
                "infrastructure": "Infraestructura física: sedes, edificios, pisos, salas y bodegas. Identifica DÓNDE "
                                  "está instalada una unidad. Todos los niveles son opcionales.",
                "unit": "Unidad de almacenamiento: refrigerador, congelador, bodega, armario o estantería. Se registra "
                        "una sola vez y la comparten inventario y muestras según su finalidad.",
                "compartment": "Ubicación o compartimento: división interna de una unidad (estante, cajón, bandeja). "
                               "Hereda las restricciones de su unidad y solo puede restringirlas más.",
            },
        })


class TreeView(APIView):
    perm_map = {"GET": VIEW}

    def get(self, request):
        return Response(services.tree(request.user))


def _target(request):
    p = request.query_params if request.method == "GET" else request.data
    comp_id, unit_id = p.get("compartment"), p.get("unit")
    if comp_id:
        comp = get_object_or_404(StorageCompartment.objects.select_related("equipment"), pk=comp_id)
        return comp.equipment, comp
    return get_object_or_404(StorageEquipment, pk=unit_id), None


class ContentsView(APIView):
    """Contenido de una unidad o compartimento, limitado a lo que el usuario está autorizado a ver."""

    perm_map = {"GET": VIEW}

    def get(self, request):
        unit, comp = _target(request)
        user = request.user
        data = services.contents(user, unit, comp)
        # Cada pestaña exige además el permiso de consulta correspondiente.
        if not user.has_code("inventory.view"):
            data.update(products=[], lots=[], relocations=[])
            data["tabs"]["reagents"] = False
            data["history"] = [h for h in data["history"] if h["kind"] != "stock"]
            data["summary"].update(products=0, lots=0)
        if not user.has_code("samples.locations_view"):
            data.update(racks=[], samples=[])
            data["tabs"]["samples"] = False
            data["history"] = [h for h in data["history"] if h["kind"] != "rack"]
            data["summary"].update(racks=0, samples=0, rack_capacity=0, rack_occupied=0)
        elif not user.has_code("samples.search"):
            data["samples"] = []
        return Response(data)


class LocateView(APIView):
    """Búsqueda de reactivos, muestras y lugares con su ruta física completa."""

    perm_map = {"GET": VIEW}

    def get(self, request):
        user = request.user
        data = services.locate(user, request.query_params.get("q", ""))
        if not user.has_code("inventory.view"):
            data["reagents"] = []
        if not user.has_code("samples.search"):
            data["samples"] = []
        return Response(data)


class ResolveView(APIView):
    """Identifica una unidad o compartimento por su código de barras o QR (y su dirección de stock)."""

    perm_map = {"GET": None}

    def get(self, request):
        unit, comp = services.resolve_place_code(request.query_params.get("code", ""))
        if unit is None:
            return Response({"found": False})
        loc = (services.sync_compartment(comp, cascade=False) if comp else services.unit_location(unit))
        return Response({"found": True, "unit": unit.id, "compartment": comp.id if comp else None,
                         "location": loc.id if loc else None, "path": services.physical_path(unit, comp)})


class StockLocationView(APIView):
    """Dirección de stock (id de /api/locations/) de una unidad completa o de un compartimento, para ingresar o
    trasladar reactivos. Se crea al pedirla si la ubicación admite reactivos."""

    perm_map = {"GET": "inventory.view"}

    def get(self, request):
        unit, comp = _target(request)
        rules = R.effective(unit, comp)
        if not rules.allows_kind("reagents"):
            raise BusinessError(f"{rules.name} no está autorizada para almacenar reactivos e insumos.", reason="purpose")
        loc = services.sync_compartment(comp, cascade=False) if comp else services.unit_location(unit)
        return Response({"location": loc.id, "code": loc.code, "path": services.physical_path(unit, comp)})


class CheckView(APIView):
    """Verificación previa de un almacenamiento (temperatura, finalidad, secciones, estado, capacidad) sin registrar
    nada. Distingue restricciones obligatorias (`blocked`) de advertencias configurables (`warnings`)."""

    perm_map = {"POST": VIEW}

    def post(self, request):
        from apps.catalog.models import Product

        unit, comp = _target(request)
        rules = R.effective(unit, comp)
        kind = request.data.get("kind") or "reagents"
        temperature = None
        what = "el elemento"
        if request.data.get("product"):
            product = get_object_or_404(Product, pk=request.data["product"])
            lo, hi = product.temperature_limits()
            temperature = None if lo is None and hi is None else (lo, hi)
            what = product.name
        try:
            warnings = R.check_store(rules, kind=kind, section_id=request.data.get("section") or None,
                                     temperature=temperature, confirm_temperature=None, what=what)
        except BusinessError as exc:
            return Response({"ok": False, "blocked": exc.message, "reason": exc.extra.get("reason"), "warnings": []})
        return Response({"ok": True, "blocked": None, "warnings": warnings})


class DuplicatesView(APIView):
    """Candidatos a duplicado tras la migración (o en cualquier momento). Nunca se fusionan automáticamente."""

    perm_map = {"GET": "organization.units_manage", "POST": "organization.units_manage"}

    def get(self, request):
        return Response(services.duplicate_candidates())

    def post(self, request):
        action = request.data.get("action")
        a = get_object_or_404(StorageEquipment, pk=request.data.get("source") or request.data.get("unit_a"))
        b = get_object_or_404(StorageEquipment, pk=request.data.get("target") or request.data.get("unit_b"))
        notes = str(request.data.get("notes") or "")
        if action == "distinct":
            services.mark_distinct(a, b, user=request.user, notes=notes, request=request)
            return Response({"ok": True})
        if action == "consolidate":
            if not request.user.has_code("organization.restrictions_manage"):
                return Response({"detail": "Integrar unidades requiere el permiso para modificar restricciones."}, status=403)
            if request.data.get("confirm") is not True:
                raise BusinessError("Confirme explícitamente la integración.", reason="confirm")
            comp = services.consolidate(a, b, user=request.user, notes=notes, request=request)
            return Response({"ok": True, "compartment": comp.id, "unit": b.id})
        return Response({"detail": "Acción no válida."}, status=400)


class ReleaseReservationsView(APIView):
    """Convierte en stock compartido las existencias reservadas a una sección dentro de una unidad o compartimento."""

    perm_map = {"GET": "organization.restrictions_manage", "POST": "organization.restrictions_manage"}

    def get(self, request):
        from apps.inventory.models import StockBalance

        unit, comp = _target(request)
        rows = (StockBalance.objects.filter(location__in=services.scope_locations(unit, comp), section__isnull=False,
                                            quantity__gt=0).select_related("product__unit", "lot", "section", "location"))
        return Response([{"product": b.product.name, "lot": b.lot.lot_number, "quantity": b.quantity,
                          "unit": b.product.unit.name, "section": b.section.name, "location": b.location.path}
                         for b in rows])

    def post(self, request):
        unit, comp = _target(request)
        n = services.release_reservations(unit, comp, user=request.user, reason=str(request.data.get("reason") or ""),
                                          request=request)
        return Response({"released": n})


class LabelView(APIView):
    """Etiqueta identificativa (PDF con QR) de unidades y compartimentos."""

    perm_map = {"POST": VIEW}

    def post(self, request):
        units = list(StorageEquipment.objects.filter(pk__in=request.data.get("units") or []))
        comps = list(StorageCompartment.objects.select_related("equipment").filter(
            pk__in=request.data.get("compartments") or []))
        if not units and not comps:
            raise BusinessError("Seleccione al menos una unidad o compartimento.")
        pdf = labels.render(units, comps, size=request.data.get("size") or "62x29")
        audit("organization_labels", request=request, entity="storage_unit",
              detail=f"{len(units)} unidad(es), {len(comps)} compartimento(s)")
        resp = HttpResponse(pdf, content_type="application/pdf")
        resp["Content-Disposition"] = 'inline; filename="etiquetas-ubicaciones.pdf"'
        return resp
