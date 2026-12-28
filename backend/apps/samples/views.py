"""API del módulo «Almacenamiento de muestras» (/api/samples/…). Permisos validados en el backend en cada acción."""
import datetime
import json
from decimal import Decimal, InvalidOperation

from django.db import IntegrityError, transaction
from django.db.models import Count, Q
from django.http import HttpResponse
from django.shortcuts import get_object_or_404
from django.utils import timezone
from rest_framework import mixins, viewsets
from rest_framework.decorators import action
from rest_framework.exceptions import PermissionDenied
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.core.audit import audit
from apps.core.exceptions import BusinessError
from apps.core.models import Section, SystemSetting
from apps.core.views import NoDeleteModelViewSet, crud_perms

from . import config, csv_batch, exports, labels, services
from .geometry import FILL_CHOICES, NAMING_CHOICES, preview
from .models import (ContainerType, Rack, RackMovement, RackPosition, RackTemplate, RetentionPolicy, Sample,
                     SampleDisposal, SampleEvent, SampleType, SampleWithdrawal, StorageCompartment, StorageEquipment,
                     StorageNode, StorageScanEvent, StorageSession)
from .serializers import (ContainerTypeSerializer, RackCreateSerializer, RackTemplateSerializer, RetentionPolicySerializer,
                          SampleRegisterSerializer, SampleTypeSerializer, SampleUpdateSerializer, StorageCompartmentSerializer,
                          StorageEquipmentSerializer, StorageNodeSerializer, event_row, rack_movement_row, rack_row, require,
                          sample_row)


class ModuleEnabled:
    """El módulo puede desactivarse desde la configuración: entonces su API responde 403 (salvo la configuración)."""

    always_available = False

    def initial(self, request, *args, **kwargs):
        super().initial(request, *args, **kwargs)
        if not self.always_available and not config.enabled():
            raise PermissionDenied("El módulo «Almacenamiento de muestras» está desactivado en la configuración.")


def _int(v):
    try:
        return int(v)
    except (TypeError, ValueError):
        return None


def _json(v, kind):
    """Campo JSON de un formulario multipart (o ya decodificado si la petición es JSON)."""
    if v in (None, ""):
        return None
    if isinstance(v, str):
        try:
            v = json.loads(v)
        except ValueError:
            raise BusinessError("Parámetros de la importación no válidos.")
    if not isinstance(v, kind):
        raise BusinessError("Parámetros de la importación no válidos.")
    return v


def _date(v):
    try:
        return datetime.date.fromisoformat(str(v)[:10]) if v else None
    except ValueError:
        raise BusinessError("Fecha no válida.")


def file_response(content, ctype, filename):
    resp = HttpResponse(content, content_type=ctype)
    resp["Content-Disposition"] = f'attachment; filename="{filename}"'
    return resp


# ------------------------------------------------------------------ estado y configuración

class StatusView(APIView):
    """¿Está activo el módulo? Lo usa el menú lateral de cualquier usuario autenticado."""

    perm_map = {"GET": None}

    def get(self, request):
        return Response({"enabled": config.enabled(), "sound": config.get()["sound"]})


class ConfigView(ModuleEnabled, APIView):
    always_available = True
    perm_map = {"GET": "samples.view", "PATCH": "samples.configure"}

    def get(self, request):
        return Response({**config.get(), "date_formats": list(config.DATE_FORMATS), "namings": NAMING_CHOICES,
                         "fill_orders": FILL_CHOICES, "today": config.local_today()})

    def patch(self, request):
        current = config.get()
        incoming = {k: v for k, v in request.data.items() if k in config.DEFAULTS}
        if "rack_date_format" in incoming and incoming["rack_date_format"] not in config.DATE_FORMATS:
            raise BusinessError("Formato de fecha no válido.")
        if "rack_section_label" in incoming and incoming["rack_section_label"] not in ("name", "code"):
            raise BusinessError("Elija nombre o código de la sección.")
        if "default_fill_mode" in incoming and incoming["default_fill_mode"] not in Rack.FillMode.values:
            raise BusinessError("Estrategia de llenado no válida.")
        for k in ("rack_digits", "barcode_min_length", "barcode_max_length", "repeat_window_seconds", "lock_timeout_minutes", "discard_warn_days"):
            if k in incoming:
                v = _int(incoming[k])
                if v is None or v < 0 or v > 1000:
                    raise BusinessError(f"Valor no válido para {k}.")
                incoming[k] = v
        if "rack_digits" in incoming and not 1 <= incoming["rack_digits"] <= 6:
            raise BusinessError("Los dígitos del correlativo deben estar entre 1 y 6.")
        if "barcode_pattern" in incoming and incoming["barcode_pattern"]:
            import re
            try:
                re.compile(incoming["barcode_pattern"])
            except re.error:
                raise BusinessError("La expresión regular del formato de código no es válida.")
        if "occupancy_thresholds" in incoming:
            try:
                incoming["occupancy_thresholds"] = sorted({int(x) for x in incoming["occupancy_thresholds"] if 1 <= int(x) <= 100})
            except (TypeError, ValueError):
                raise BusinessError("Umbrales de ocupación no válidos.")
        new = {**current, **incoming}
        changes = {k: [current.get(k), v] for k, v in new.items() if current.get(k) != v}
        stored = SystemSetting.get("samples") or {}
        SystemSetting.put("samples", {**stored, **incoming}, request.user)
        if changes:
            audit("settings_update", request=request, entity="samples_config", changes=changes,
                  detail="Configuración del módulo de muestras")
        return self.get(request)


class SampleTypeViewSet(ModuleEnabled, NoDeleteModelViewSet):
    queryset = SampleType.objects.all()
    serializer_class = SampleTypeSerializer
    perm_map = crud_perms("samples.view", "samples.configure")
    filterset_fields = ["is_active"]
    pagination_class = None


class ContainerTypeViewSet(ModuleEnabled, NoDeleteModelViewSet):
    queryset = ContainerType.objects.all()
    serializer_class = ContainerTypeSerializer
    perm_map = crud_perms("samples.view", "samples.configure")
    filterset_fields = ["is_active"]
    pagination_class = None


class RetentionPolicyViewSet(ModuleEnabled, NoDeleteModelViewSet):
    """Cada creación o modificación queda en auditoría (valor anterior y nuevo)."""

    queryset = RetentionPolicy.objects.select_related("sample_type", "section", "container_type")
    serializer_class = RetentionPolicySerializer
    perm_map = crud_perms("samples.view", "samples.retention_manage")
    filterset_fields = ["is_active", "sample_type", "section"]
    pagination_class = None


# ------------------------------------------------------------------ infraestructura física

class StorageNodeViewSet(ModuleEnabled, NoDeleteModelViewSet):
    queryset = StorageNode.objects.select_related("parent", "section")
    serializer_class = StorageNodeSerializer
    perm_map = crud_perms("samples.locations_view", "samples.equipment_manage")
    filterset_fields = ["is_active", "kind", "parent"]
    search_fields = ["code", "name"]
    pagination_class = None


class StorageEquipmentViewSet(ModuleEnabled, NoDeleteModelViewSet):
    serializer_class = StorageEquipmentSerializer
    perm_map = {**crud_perms("samples.locations_view", "samples.equipment_manage"), "cards": "samples.locations_view"}
    filterset_fields = ["is_active", "status", "equipment_type", "section", "node"]
    search_fields = ["code", "name", "serial_number"]
    pagination_class = None

    def get_queryset(self):
        qs = StorageEquipment.objects.select_related("node", "section").prefetch_related("sections")
        ids = self.request.user.section_ids()
        # 1.7.0: unidades de uso general o autorizadas para alguna sección del usuario.
        return qs if ids is None else qs.filter(Q(usage_mode="general") | Q(sections__in=ids)).distinct()

    @action(detail=False, methods=["get"])
    def cards(self, request):
        """Tarjetas de equipos: ubicación, temperatura nominal, racks, capacidad y ocupación."""
        return Response(equipment_cards(self.get_queryset().filter(is_active=True), request.user))


def equipment_cards(equipment_qs, user):
    equipment = list(equipment_qs)
    racks = list(services.visible_racks(user).filter(equipment__in=equipment).exclude(state=Rack.State.ARCHIVED)
                 .values_list("id", "equipment_id"))
    counts = services.rack_counts([r for r, _ in racks])
    out = []
    for e in equipment:
        mine = [counts[r] for r, eq in racks if eq == e.id]
        cap = sum(c["enabled"] for c in mine)
        occ = sum(c["occupied"] for c in mine)
        info = services.place_info(e)
        out.append({"id": e.id, "code": e.code, "name": e.name, "type_label": e.get_equipment_type_display(),
                    "status": e.status, "status_label": e.get_status_display(), "location": info["text"],
                    "section": info["section"], "floor": info["floor"], "temperature": e.temperature_label,
                    "temp_min": e.temp_min, "temp_max": e.temp_max, "rack_count": len(mine), "capacity": cap,
                    "occupied": occ, "available": sum(c["free"] for c in mine),
                    "occupancy_pct": round(occ * 100 / cap, 1) if cap else 0})
    return out


class StorageCompartmentViewSet(ModuleEnabled, NoDeleteModelViewSet):
    serializer_class = StorageCompartmentSerializer
    perm_map = crud_perms("samples.locations_view", "samples.equipment_manage")
    filterset_fields = ["is_active", "equipment", "parent", "kind"]
    search_fields = ["code", "name"]
    pagination_class = None

    def get_queryset(self):
        return StorageCompartment.objects.select_related("equipment", "parent").prefetch_related("sections")


class TreeView(ModuleEnabled, APIView):
    """Jerarquía física completa para el navegador lateral: niveles → equipos → divisiones → racks."""

    perm_map = {"GET": "samples.locations_view"}

    def get(self, request):
        user = request.user
        nodes = list(StorageNode.objects.filter(is_active=True))
        ids = user.section_ids()
        eq_qs = StorageEquipment.objects.filter(is_active=True)
        if ids is not None:
            eq_qs = eq_qs.filter(Q(usage_mode="general") | Q(sections__in=ids)).distinct()
        equipment = list(eq_qs)
        comps = list(StorageCompartment.objects.filter(is_active=True, equipment__in=equipment))
        racks = list(services.visible_racks(user).exclude(state=Rack.State.ARCHIVED).select_related("section"))
        counts = services.rack_counts([r.id for r in racks])

        def rack_node(r):
            c = counts[r.id]
            return {"type": "rack", "id": r.id, "name": r.display_name, "barcode": r.barcode, "state": r.state,
                    "capacity": c["enabled"], "occupied": c["occupied"], "available": c["free"],
                    "status": services.rack_status(r, c)[1]}

        def comp_node(c):
            return {"type": "compartment", "id": c.id, "name": c.name, "code": c.code, "kind": c.get_kind_display(), "equipment_id": c.equipment_id,
                    "temperature": c.temperature_label,
                    "children": [comp_node(x) for x in comps if x.parent_id == c.id] +
                                [rack_node(r) for r in racks if r.compartment_id == c.id]}

        def eq_node(e):
            mine = [counts[r.id] for r in racks if r.equipment_id == e.id]
            return {"type": "equipment", "id": e.id, "name": e.name, "code": e.code, "temperature": e.temperature_label,
                    "status": e.status, "rack_count": len(mine), "capacity": sum(c["enabled"] for c in mine),
                    "occupied": sum(c["occupied"] for c in mine),
                    "children": [comp_node(c) for c in comps if c.equipment_id == e.id and c.parent_id is None] +
                                [rack_node(r) for r in racks if r.equipment_id == e.id and r.compartment_id is None]}

        def node(n):
            return {"type": "node", "id": n.id, "name": n.name, "kind": n.get_kind_display(),
                    "children": [node(x) for x in nodes if x.parent_id == n.id] +
                                [eq_node(e) for e in equipment if e.node_id == n.id]}

        tree = [node(n) for n in nodes if n.parent_id is None] + [eq_node(e) for e in equipment if e.node_id is None]
        unplaced = [rack_node(r) for r in racks if r.equipment_id is None]
        if unplaced:
            tree.append({"type": "unplaced", "id": 0, "name": "Racks sin ubicación física", "children": unplaced})
        return Response(tree)


# ------------------------------------------------------------------ plantillas

class RackTemplateViewSet(ModuleEnabled, mixins.ListModelMixin, mixins.RetrieveModelMixin, mixins.CreateModelMixin,
                          mixins.UpdateModelMixin, viewsets.GenericViewSet):
    serializer_class = RackTemplateSerializer
    perm_map = {**crud_perms("samples.locations_view", "samples.templates_manage"), "duplicate": "samples.templates_manage",
                "preview": None, "versions": "samples.locations_view"}
    filterset_fields = ["is_active"]
    search_fields = ["name", "rack_type"]
    pagination_class = None

    def get_queryset(self):
        return RackTemplate.objects.select_related("container_type").annotate(rack_count=Count("racks"))

    def perform_create(self, serializer):
        tpl = RackTemplate(created_by=self.request.user)
        serializer.instance = services.save_template(tpl, serializer.validated_data, user=self.request.user, request=self.request)

    def perform_update(self, serializer):
        services.save_template(serializer.instance, serializer.validated_data, user=self.request.user, request=self.request)

    @action(detail=True, methods=["post"])
    def duplicate(self, request, pk=None):
        src = self.get_object()
        name = (request.data.get("name") or f"{src.name} (copia)").strip()
        if RackTemplate.objects.filter(name=name).exists():
            raise BusinessError("Ya existe una plantilla con ese nombre.")
        data = {f.name: getattr(src, f.name) for f in RackTemplate._meta.fields
                if f.name not in ("id", "name", "version", "created_by", "created_at", "updated_at")}
        tpl = services.save_template(RackTemplate(created_by=request.user, name=name), data, user=request.user, request=request)
        return Response(RackTemplateSerializer(tpl).data, status=201)

    @action(detail=False, methods=["post"])
    def preview(self, request):
        """Vista previa del diseñador (sin guardar): etiquetas, recorrido y capacidad."""
        cfg = {k: request.data.get(k) for k in ("rows", "cols", "naming", "fill_order", "row_prefix", "col_prefix", "separator",
                                                "seq_digits", "disabled_positions")}
        try:
            cfg["rows"], cfg["cols"] = int(cfg["rows"]), int(cfg["cols"])
        except (TypeError, ValueError):
            return Response({"errors": ["Indique filas y columnas."]})
        return Response(preview(cfg))

    @action(detail=True, methods=["get"])
    def versions(self, request, pk=None):
        tpl = self.get_object()
        return Response([{"version": v.version, "created_at": v.created_at, "created_by": v.created_by.username if v.created_by_id else None,
                          "config": v.config, "racks": Rack.objects.filter(template_version=v).count()} for v in tpl.versions.all()])


# ------------------------------------------------------------------ racks

class RackViewSet(ModuleEnabled, viewsets.GenericViewSet):
    perm_map = {"list": "samples.locations_view", "retrieve": "samples.locations_view", "create": "samples.racks_create",
                "remove": "samples.locations_manage", "partial_update": "samples.locations_manage", "grid": "samples.locations_view",
                "by_code": "samples.locations_view", "move": "samples.racks_move", "set_state": "samples.locations_manage",
                "position_state": "samples.locations_manage", "geometry_plan": "samples.locations_manage",
                "geometry": "samples.locations_manage", "history": "samples.audit", "reconcile": "samples.audit", "next_identity": "samples.racks_create"}
    http_method_names = ["get", "post", "patch", "head", "options"]

    def get_queryset(self):
        return services.visible_racks(self.request.user).select_related(
            "section", "template", "template_version", "container_type", "equipment__node", "equipment__section", "compartment")

    def _get(self, pk):
        return get_object_or_404(self.get_queryset(), pk=pk)

    def list(self, request):
        p = request.query_params
        qs = self.get_queryset()
        for key, field in (("section", "section_id"), ("equipment", "equipment_id"), ("compartment", "compartment_id"),
                           ("container_type", "container_type_id"), ("template", "template_id")):
            if p.get(key):
                qs = qs.filter(**{field: p[key]})
        if p.get("state"):
            qs = qs.filter(state__in=p["state"].split(","))
        elif not p.get("include_archived"):
            qs = qs.exclude(state=Rack.State.ARCHIVED)
        if p.get("q"):
            q = p["q"].strip()
            qs = qs.filter(Q(display_name__icontains=q) | Q(barcode__iexact=q) | Q(barcode__icontains=q))
        racks = list(qs[:1000])
        counts = services.rack_counts([r.id for r in racks])
        rows = [rack_row(r, counts) for r in racks]
        if p.get("temperature"):
            t = p["temperature"].strip().lower()
            rows = [r for r in rows if t in (r["temperature"] or "").lower()]
        if p.get("accepts") == "1":
            rows = [r for r in rows if r["state"] == "active" and r["equipment"] and r["summary"]["available"] > 0]
        if _int(p.get("min_available")):
            rows = [r for r in rows if r["summary"]["available"] >= _int(p["min_available"])]
        if p.get("occupancy"):
            rows = [r for r in rows if r["summary"]["occupancy"] == p["occupancy"]]
        return Response(rows)

    def retrieve(self, request, pk=None):
        rack = self._get(pk)
        return Response(rack_row(rack, services.rack_counts([rack.id])))

    def create(self, request):
        ser = RackCreateSerializer(data=request.data)
        ser.is_valid(raise_exception=True)
        d = ser.validated_data
        section = get_object_or_404(Section, pk=d["section"])
        rack = services.create_rack(user=request.user, section=section, template=d["template"], container_type=d.get("container_type"),
                                    equipment=d.get("equipment"), compartment=d.get("compartment"), notes=d.get("notes", ""),
                                    temperature_label=d.get("temperature_label", ""), temp_min=d.get("temp_min"),
                                    temp_max=d.get("temp_max"), fill_mode=d.get("fill_mode"), request=request)
        rack = self._get(rack.pk)
        return Response(rack_row(rack, services.rack_counts([rack.id])), status=201)

    @action(detail=False, methods=["get"])
    def next_identity(self, request):
        """Vista previa del identificador que recibiría un rack nuevo (sin reservar el número)."""
        section = get_object_or_404(Section, pk=request.query_params.get("section"))
        from .models import RackSequence
        today = config.local_today()
        seq = RackSequence.objects.filter(section=section, date=today).first()
        display, barcode = services.rack_identity(section, today, (seq.last_number if seq else 0) + 1)
        return Response({"display_name": display, "barcode": barcode, "date": today})

    @action(detail=True, methods=["post"])
    @transaction.atomic
    def remove(self, request, pk=None):
        rack = get_object_or_404(services.visible_racks(request.user).select_for_update(), pk=pk)
        if request.data.get("barcode") != rack.barcode:
            raise BusinessError("Confirme el código del rack.")
        if rack.sessions.filter(status="active").exists():
            raise BusinessError("Finalice la sesión de almacenamiento antes de eliminar el rack.")
        if rack.positions.filter(reserved_for__isnull=False).exists():
            raise BusinessError("Hay posiciones reservadas para devoluciones pendientes.")
        samples = list(Sample.objects.select_for_update(of=("self",)).filter(position__rack=rack).order_by("pk"))
        if len(samples) != request.data.get("count"):
            raise BusinessError("La ocupación cambió. Actualice el rack antes de confirmar.")
        reason = "Eliminación del rack " + rack.barcode
        if samples:
            if not request.user.has_code("samples.discard"):
                raise PermissionDenied("Se requiere permiso de descarte.")
            services.discard(samples=samples, user=request.user, reason=reason, rack=rack, request=request)
        rack = services.set_rack_state(rack, Rack.State.ARCHIVED, user=request.user, reason=reason, request=request)
        rack.deleted = True
        rack.save(update_fields=["deleted"])
        audit("delete", request=request, obj=rack, entity="rack", detail=reason)
        return Response({"removed": len(samples)})

    @transaction.atomic
    def partial_update(self, request, pk=None):
        """Datos administrativos. La ubicación se cambia con «move», el estado con «state» y la geometría con «geometry»."""
        rack = get_object_or_404(services.visible_racks(request.user).select_for_update(), pk=pk)
        allowed = {"display_name", "notes", "temperature_label", "temp_min", "temp_max", "fill_mode"}
        changes = {}
        for k in sorted(allowed & set(request.data)):
            v = request.data[k]
            if k in ("temp_min", "temp_max"):
                try:
                    v = None if v in ("", None) else Decimal(str(v)).quantize(Decimal("0.1"))
                except InvalidOperation:
                    raise BusinessError("Temperatura no válida.")
            elif v is None:
                v = ""
            if k == "display_name":
                if not isinstance(v, str) or not 1 <= len(v.strip()) <= 160:
                    raise BusinessError("El nombre debe tener entre 1 y 160 caracteres.")
                v = v.strip()
            if k == "fill_mode" and v not in Rack.FillMode.values:
                raise BusinessError("Estrategia de llenado no válida.")
            old = getattr(rack, k)
            if old != v:
                changes[k] = [str(old) if old is not None else None, str(v) if v is not None else None]
                setattr(rack, k, v)
        if rack.temp_min is not None and rack.temp_max is not None and rack.temp_min > rack.temp_max:
            raise BusinessError("La temperatura máxima debe ser mayor o igual que la mínima.")
        if changes:
            try:
                rack.save()
            except IntegrityError as exc:
                raise BusinessError("Ya existe un rack con ese nombre.") from exc
            audit("update", request=request, obj=rack, entity="rack", changes=changes)
        rack = self._get(pk)
        return Response(rack_row(rack, services.rack_counts([rack.id])))

    @action(detail=False, methods=["get"], url_path="by-code")
    def by_code(self, request):
        code = services.normalize_code(request.query_params.get("code"))
        rack = self.get_queryset().filter(Q(barcode__iexact=code) | Q(display_name__iexact=code) |
                                          (Q(uid=code) if services._is_uuid(code) else Q(pk=None))).first()
        if rack is None:
            raise BusinessError(f"No existe un rack con el código «{code}» o no tiene acceso a él.", reason="not_found")
        return Response(rack_row(rack, services.rack_counts([rack.id])))

    @action(detail=True, methods=["get"])
    def grid(self, request, pk=None):
        """Cuadrícula: ejes, posiciones con su estado y la muestra que ocupa cada una."""
        rack = self._get(pk)
        return Response(rack_grid(rack, request.user))

    @action(detail=True, methods=["post"])
    def reconcile(self, request, pk=None):
        rack = self._get(pk)
        return Response(services.reconcile_rack(rack, request.data.get("positions"), request.user, request))

    @action(detail=True, methods=["post"])
    def move(self, request, pk=None):
        rack = self._get(pk)
        eq = get_object_or_404(StorageEquipment, pk=request.data.get("equipment")) if request.data.get("equipment") else None
        comp = get_object_or_404(StorageCompartment, pk=request.data.get("compartment")) if request.data.get("compartment") else None
        rack, mv = services.move_rack(rack=rack, equipment=eq, compartment=comp, user=request.user, reason=(request.data.get("reason") or "").strip(),
                                      confirm_temperature=bool(request.data.get("confirm_temperature")), request=request)
        rack = self._get(rack.pk)
        return Response({"rack": rack_row(rack, services.rack_counts([rack.id])), "movement": rack_movement_row(mv)})

    @action(detail=True, methods=["post"], url_path="state")
    def set_state(self, request, pk=None):
        rack = services.set_rack_state(self._get(pk), request.data.get("state"), user=request.user,
                                       reason=(request.data.get("reason") or "").strip(), request=request)
        rack = self._get(rack.pk)
        return Response(rack_row(rack, services.rack_counts([rack.id])))

    @action(detail=True, methods=["post"], url_path="position-state")
    def position_state(self, request, pk=None):
        rack = self._get(pk)
        pos = get_object_or_404(RackPosition, pk=request.data.get("position"), rack=rack)
        services.set_position_state(pos, request.data.get("state"), user=request.user, reason=(request.data.get("reason") or "").strip(),
                                    request=request)
        return Response(rack_grid(rack, request.user))

    @action(detail=True, methods=["post"], url_path="geometry-plan")
    def geometry_plan(self, request, pk=None):
        rack = self._get(pk)
        cfg = {**rack.geometry, **{k: v for k, v in request.data.items() if k in ("rows", "cols", "naming", "fill_order", "row_prefix",
                                                                              "col_prefix", "separator", "seq_digits", "disabled_positions")}}
        cfg["rows"], cfg["cols"] = int(cfg["rows"]), int(cfg["cols"])
        return Response(services.geometry_change_plan(rack, cfg))

    @action(detail=True, methods=["post"])
    def geometry(self, request, pk=None):
        rack = self._get(pk)
        cfg = {k: v for k, v in request.data.items() if k in ("rows", "cols", "naming", "fill_order", "row_prefix", "col_prefix",
                                                              "separator", "seq_digits", "disabled_positions")}
        for k in ("rows", "cols"):
            if k in cfg:
                cfg[k] = int(cfg[k])
        rack, plan = services.change_geometry(rack, cfg, user=request.user, confirm=bool(request.data.get("confirm")),
                                              reason=(request.data.get("reason") or "").strip(), request=request)
        return Response({"plan": plan, "grid": rack_grid(self._get(rack.pk), request.user)})

    @action(detail=True, methods=["get"])
    def history(self, request, pk=None):
        rack = self._get(pk)
        return Response([rack_movement_row(m) for m in rack.movements.select_related("user", "rack")[:500]])


def rack_grid(rack, user):
    from .geometry import Geometry
    g = Geometry.from_config(rack.geometry)
    rows, cols = g.axis_labels()
    today = config.local_today()
    warn_days = config.get()["discard_warn_days"]
    positions = list(RackPosition.objects.filter(rack=rack, removed=False).select_related(
        "sample__sample_type", "sample__container_type", "sample__parent", "reserved_for"))
    next_pos, reason = services.next_position(rack)
    session = StorageSession.objects.filter(rack=rack, status="active").select_related("user").first()
    out = []
    for p in positions:
        s = getattr(p, "sample", None)
        item = {"id": p.id, "row": p.row, "col": p.col, "label": p.label, "fill_index": p.fill_index, "state": p.state,
                "note": p.note, "exists": p.fill_index is not None,
                "reserved_for": p.reserved_for.barcode if p.reserved_for_id else None, "sample": None}
        if s is not None:
            overdue = bool(s.discard_due and s.discard_due < today and not s.on_hold)
            item["sample"] = {"id": s.id, "barcode": s.barcode, "external_code": s.external_code,
                              "sample_type": s.sample_type.name if s.sample_type_id else "",
                              "container_type": s.container_type.name if s.container_type_id else "",
                              "stored_at": s.stored_at, "discard_due": s.discard_due, "overdue": overdue,
                              "due_soon": bool(s.discard_due and not overdue and (s.discard_due - today).days <= warn_days),
                              "on_hold": s.on_hold, "parent": s.parent.barcode if s.parent_id else None, "status": s.status}
        out.append(item)
    return {"rack": rack_row(rack, services.rack_counts([rack.id])), "row_labels": rows, "col_labels": cols,
            "shape": rack.geometry.get("shape") or "circle", "orientation": rack.geometry.get("orientation") or "horizontal",
            "fill_order": g.fill_order, "naming": g.naming, "positions": out,
            "next_position": next_pos.label if next_pos else None, "next_position_id": next_pos.id if next_pos else None,
            "next_reason": reason, "fill_cursor": rack.fill_cursor,
            "session": {"id": session.id, "user": session.user.username, "mine": session.user_id == user.id,
                        "started_at": session.started_at, "last_activity_at": session.last_activity_at} if session else None}


# ------------------------------------------------------------------ sesiones de almacenamiento

class StorageSessionViewSet(ModuleEnabled, viewsets.GenericViewSet):
    perm_map = {"create": "samples.store", "retrieve": "samples.store", "list": "samples.store", "scan": "samples.store",
                "heartbeat": "samples.store", "target": "samples.store", "mode": "samples.store", "finish": "samples.store",
                "summary": "samples.store", "csv_preview": "samples.store", "csv_commit": "samples.store"}
    http_method_names = ["get", "post", "head", "options"]

    def get_queryset(self):
        qs = StorageSession.objects.select_related("rack__section", "rack__equipment", "user", "next_target")
        if not self.request.user.has_code("samples.configure"):
            qs = qs.filter(Q(user=self.request.user) | Q(rack__in=services.visible_racks(self.request.user)))
        return qs

    def _mine(self, pk):
        s = get_object_or_404(self.get_queryset(), pk=pk)
        return s

    def list(self, request):
        """Sesiones activas (para recuperar una interrumpida) y las últimas finalizadas del usuario."""
        p = request.query_params
        qs = self.get_queryset()
        if p.get("status"):
            qs = qs.filter(status=p["status"])
        if p.get("mine", "1") == "1":
            qs = qs.filter(user=request.user)
        return Response([session_row(s) for s in qs[:50]])

    def create(self, request):
        rack = get_object_or_404(services.visible_racks(request.user), pk=request.data.get("rack"))
        session, resumed = services.start_session(user=request.user, rack=rack, defaults=request.data.get("defaults") or {},
                                                  fill_mode=request.data.get("fill_mode") or None,
                                                  takeover=bool(request.data.get("takeover")), request=request)
        return Response({**session_detail(session), "resumed": resumed}, status=200 if resumed else 201)

    def retrieve(self, request, pk=None):
        return Response(session_detail(self._mine(pk)))

    @action(detail=True, methods=["post"])
    def scan(self, request, pk=None):
        session = self._mine(pk)
        result = services.scan(session=session, user=request.user, code=request.data.get("code"),
                               additional_tube=request.data.get("additional_tube") is True,
                               client_id=request.data.get("client_id"), new_aliquot_of=_int(request.data.get("aliquot_of")),
                               request=request)
        return Response(result)

    @action(detail=True, methods=["post"])
    def heartbeat(self, request, pk=None):
        services.heartbeat(self._mine(pk), request.user)
        return Response(status=204)

    @action(detail=True, methods=["post"])
    def target(self, request, pk=None):
        session = self._mine(pk)
        pos = get_object_or_404(RackPosition, pk=request.data["position"]) if request.data.get("position") else None
        services.set_next_target(session, request.user, pos)
        return Response(session_detail(self._mine(pk)))

    @action(detail=True, methods=["post"])
    def mode(self, request, pk=None):
        services.set_session_mode(self._mine(pk), request.user, request.data.get("fill_mode"))
        return Response(session_detail(self._mine(pk)))

    @action(detail=True, methods=["post"])
    def finish(self, request, pk=None):
        return Response(services.finish_session(self._mine(pk), request.user, request=request))

    @action(detail=True, methods=["get"])
    def summary(self, request, pk=None):
        return Response(services.session_summary(self._mine(pk)))

    # ---- 1.8.0: almacenamiento masivo desde el CSV de un equipo de extracción (escaneo masivo virtual)

    def _csv(self, request, pk, commit):
        session = self._mine(pk)
        upload = request.FILES.get("file")
        if upload is None:
            raise BusinessError("Adjunte el archivo CSV exportado por el equipo de extracción.")
        result = csv_batch.run(session=session, user=request.user, upload=upload, commit=commit, request=request,
                               mapping=_json(request.data.get("mapping"), dict), excluded=_json(request.data.get("excluded"), list),
                               limit=request.data.get("limit") or None,
                               selected=_json(request.data.get("selected"), list) if "selected" in request.data else None,
                               preview_id=str(request.data.get("preview_id") or ""),
                               idempotency_key=str(request.data.get("idempotency_key") or ""))
        if commit:
            result["session"] = session_detail(self._mine(pk))
        return result

    @action(detail=True, methods=["post"], url_path="csv-preview")
    def csv_preview(self, request, pk=None):
        """Lee el CSV, ordena las muestras por columnas del extractor y propone sus posiciones. No guarda nada."""
        return Response(self._csv(request, pk, commit=False))

    @action(detail=True, methods=["post"], url_path="csv-commit")
    def csv_commit(self, request, pk=None):
        """Almacena el lote completo aceptado en la vista previa (todo o nada, idempotente)."""
        result = self._csv(request, pk, commit=True)
        return Response(result, status=200 if result.get("replayed") else 201)


def session_row(s):
    return {"id": s.id, "uid": str(s.uid), "status": s.status, "rack": s.rack_id, "rack_name": s.rack.display_name,
            "user": s.user.username, "started_at": s.started_at, "last_activity_at": s.last_activity_at, "ended_at": s.ended_at,
            "stored_count": s.stored_count, "rejected_count": s.rejected_count, "first_label": s.first_label,
            "last_label": s.last_label, "location": s.location_text}


def session_detail(s):
    scans = [{"seq": e.seq, "client_id": e.client_id, "code": e.code, "result": e.result, "reason": e.reason, "message": e.message,
              "position": e.position_label, "created_at": e.created_at, "sample": e.sample_id,
              "source": "csv" if e.batch_id else "scan", "source_position": e.source_position}
             for e in s.scans.order_by("-seq")[:30]]
    return {**session_row(s), "fill_mode": s.fill_mode, "fill_mode_label": s.get_fill_mode_display(), "defaults": s.defaults,
            "next_target": s.next_target.label if s.next_target_id else None, "next_target_id": s.next_target_id,
            "scans": scans, "rack_summary": services.rack_summary(s.rack), "location": services.rack_location(s.rack)}


# ------------------------------------------------------------------ muestras

class SampleViewSet(ModuleEnabled, viewsets.GenericViewSet):
    perm_map = {"list": "samples.search", "retrieve": "samples.search", "create": "samples.register",
                "partial_update": "samples.register", "move": "samples.move", "withdraw": "samples.withdraw",
                "return_sample": "samples.return", "extend": "samples.retention_manage", "hold": "samples.retention_manage",
                "history": "samples.search", "retrieval": "samples.search", "lookup": "samples.search"}
    http_method_names = ["get", "post", "patch", "head", "options"]

    def get_queryset(self):
        return services.visible_samples(self.request.user).select_related(
            "position__rack__equipment__node", "position__rack__equipment__section", "position__rack__compartment",
            "position__rack__section", "section", "sample_type", "container_type", "parent", "retention_policy", "created_by")

    def _get(self, pk):
        return get_object_or_404(self.get_queryset(), pk=pk)

    def list(self, request):
        p = request.query_params
        filters = {k: p.get(k) for k in ("sample_type", "section", "status", "equipment", "rack", "container_type")}
        filters["stored_from"], filters["stored_to"] = _date(p.get("stored_from")), _date(p.get("stored_to"))
        limit = min(_int(p.get("limit")) or 100, 500)
        results, exact = services.search(request.user, p.get("q", ""), filters=filters, limit=limit)
        return Response({"exact": exact, "count": len(results), "results": [sample_row(s) for s in results]})

    @action(detail=False, methods=["get"])
    def lookup(self, request):
        """Consulta inmediata por código (pistola o LIS): ubicación actual exacta o última conocida."""
        code = services.normalize_code(request.query_params.get("code"))
        if not code:
            raise BusinessError("Indique el código de la muestra.")
        results, exact = services.search(request.user, code, limit=20)
        exact_rows = [s for s in results if s.barcode == code or str(s.uid) == code]
        if not exact_rows:
            ext = [s for s in results if s.external_code == code]
            exact_rows = ext
        if not exact_rows:
            return Response({"found": False, "code": code, "partial": [sample_row(s, with_location=False) for s in results[:20]]}, status=404)
        main = exact_rows[0]
        return Response({"found": True, "code": code, "sample": sample_row(main),
                         "aliquots": [sample_row(a) for a in self.get_queryset().filter(parent=main)],
                         "others": [sample_row(s) for s in exact_rows[1:]]})

    def retrieve(self, request, pk=None):
        s = self._get(pk)
        out = sample_row(s)
        out["aliquots"] = [sample_row(a) for a in self.get_queryset().filter(parent=s)]
        out["history"] = [event_row(e) for e in s.events.select_related("user", "sample")[:200]]
        out["withdrawal"] = withdrawal_row(s.withdrawals.filter(returned_at__isnull=True).first())
        return Response(out)

    def create(self, request):
        ser = SampleRegisterSerializer(data=request.data)
        ser.is_valid(raise_exception=True)
        d = ser.validated_data
        section = get_object_or_404(Section, pk=d["section"])
        s = services.register_sample(user=request.user, barcode=d["barcode"], section=section, sample_type=d.get("sample_type"),
                                     container_type=d.get("container_type"), external_code=d.get("external_code", ""),
                                     volume_ml=d.get("volume_ml"), received_date=d.get("received_date"), notes=d.get("notes", ""),
                                     parent=d.get("parent"), request=request)
        return Response(sample_row(self._get(s.pk)), status=201)

    def partial_update(self, request, pk=None):
        s = self._get(pk)
        ser = SampleUpdateSerializer(data=request.data, partial=True)
        ser.is_valid(raise_exception=True)
        data = dict(ser.validated_data)
        reason = data.pop("reason", "")
        services.update_sample(s, data, user=request.user, reason=reason, request=request)
        return Response(sample_row(self._get(pk)))

    @action(detail=True, methods=["post"])
    def move(self, request, pk=None):
        s = self._get(pk)
        rack = get_object_or_404(services.visible_racks(request.user), pk=request.data.get("rack"))
        pos = get_object_or_404(RackPosition, pk=request.data["position"], rack=rack) if request.data.get("position") else None
        services.move_sample(sample=s, rack=rack, position=pos, user=request.user, reason=(request.data.get("reason") or "").strip(),
                             request=request)
        return Response(sample_row(self._get(pk)))

    @action(detail=True, methods=["post"])
    def withdraw(self, request, pk=None):
        s = self._get(pk)
        services.withdraw(sample=s, user=request.user, reason=(request.data.get("reason") or "").strip(),
                          destination=(request.data.get("destination") or "").strip(), reserve=request.data.get("reserve", True) not in (False, "0", "false"),
                          expected_position=request.data.get("expected_position"), scanned=request.data.get("scanned"),
                          request=request)
        return Response(sample_row(self._get(pk)))

    @action(detail=True, methods=["post"], url_path="return")
    def return_sample(self, request, pk=None):
        s = self._get(pk)
        mode = request.data.get("mode") or "original"
        if mode not in ("original", "auto", "position"):
            raise BusinessError("Modo de devolución no válido.")
        rack = get_object_or_404(services.visible_racks(request.user), pk=request.data["rack"]) if request.data.get("rack") else None
        pos = get_object_or_404(RackPosition, pk=request.data["position"]) if request.data.get("position") else None
        services.return_sample(sample=s, user=request.user, mode=mode, rack=rack, position=pos,
                               reason=(request.data.get("reason") or "").strip(), request=request)
        return Response(sample_row(self._get(pk)))

    @action(detail=True, methods=["post"])
    def extend(self, request, pk=None):
        s = self._get(pk)
        services.extend_retention(sample=s, user=request.user, new_date=_date(request.data.get("discard_due")),
                                  indefinite=bool(request.data.get("indefinite")), reason=(request.data.get("reason") or "").strip(),
                                  request=request)
        return Response(sample_row(self._get(pk)))

    @action(detail=True, methods=["post"])
    def hold(self, request, pk=None):
        s = self._get(pk)
        services.set_hold(sample=s, user=request.user, hold=bool(request.data.get("hold")),
                          reason=(request.data.get("reason") or "").strip(), request=request)
        return Response(sample_row(self._get(pk)))

    @action(detail=True, methods=["get"])
    def history(self, request, pk=None):
        s = self._get(pk)
        return Response([event_row(e) for e in s.events.select_related("user", "sample")])

    @action(detail=False, methods=["post"])
    def retrieval(self, request):
        """Búsqueda múltiple: lista de recuperación agrupada por equipo, compartimento y rack."""
        codes = request.data.get("codes") or []
        if isinstance(codes, str):
            codes = [c for c in codes.replace(",", "\n").replace(";", "\n").splitlines()]
        if len(codes) > 2000:
            raise BusinessError("Máximo 2.000 códigos por búsqueda.")
        result = services.retrieval_list(request.user, codes)
        fmt = request.data.get("output")
        if fmt in ("pdf", "xlsx", "csv"):
            if not request.user.has_code("samples.export"):
                raise PermissionDenied("No tiene permiso para exportar.")
            return exports.retrieval_file(result, fmt, request.user)
        return Response(result)


def withdrawal_row(w):
    if w is None:
        return None
    return {"id": w.id, "sample": w.sample_id, "barcode": w.sample.barcode, "withdrawn_at": w.withdrawn_at,
            "withdrawn_by": w.withdrawn_by.username, "reason": w.reason, "destination": w.destination,
            "original_location": w.original_location, "original_position": w.original_position.label if w.original_position_id else None,
            "original_rack": w.original_position.rack_id if w.original_position_id else None,
            "reserved": w.reserved, "returned_at": w.returned_at, "returned_by": w.returned_by.username if w.returned_by_id else None,
            "return_location": w.return_location}


class WithdrawalListView(ModuleEnabled, APIView):
    perm_map = {"GET": "samples.search"}

    def get(self, request):
        qs = SampleWithdrawal.objects.select_related("sample", "withdrawn_by", "returned_by", "original_position").filter(
            sample__in=services.visible_samples(request.user))
        if request.query_params.get("open", "1") == "1":
            qs = qs.filter(returned_at__isnull=True)
        return Response([withdrawal_row(w) for w in qs[:500]])


# ------------------------------------------------------------------ conservación y descarte

class DueView(ModuleEnabled, APIView):
    """Muestras próximas a cumplir o que ya cumplieron su plazo de conservación (nunca se descartan solas)."""

    perm_map = {"GET": "samples.search"}

    def get(self, request):
        days = _int(request.query_params.get("days"))
        days = config.get()["discard_warn_days"] if days is None else days
        qs = due_queryset(request.user, days, request.query_params)
        if request.query_params.get("output") in ("pdf", "xlsx", "csv"):
            if not request.user.has_code("samples.export"):
                raise PermissionDenied("No tiene permiso para exportar.")
            return exports.samples_file("Muestras próximas a descarte", list(qs[:5000]), request.query_params["output"], request.user)
        today = config.local_today()
        return Response([{**sample_row(s), "days_left": (s.discard_due - today).days} for s in qs[:500]])


def due_queryset(user, days, params=None):
    today = config.local_today()
    qs = services.visible_samples(user).filter(discard_due__isnull=False, discard_due__lte=today + datetime.timedelta(days=days)) \
        .exclude(status=Sample.Status.DISCARDED).select_related(
            "position__rack__equipment__node", "position__rack__compartment", "position__rack__section", "section", "sample_type",
            "container_type", "parent", "retention_policy", "created_by").order_by("discard_due", "barcode")
    if params and params.get("overdue") == "1":
        qs = qs.filter(discard_due__lt=today)
    if params and params.get("include_hold") != "1":
        qs = qs.filter(on_hold=False)
    if params and params.get("section"):
        qs = qs.filter(section_id=params["section"])
    if params and params.get("rack"):
        qs = qs.filter(position__rack_id=params["rack"])
    return qs


class DisposalView(ModuleEnabled, APIView):
    perm_map = {"GET": "samples.search", "POST": "samples.discard"}

    def get(self, request):
        qs = SampleDisposal.objects.select_related("user", "rack")[:200]
        return Response([{"id": d.id, "created_at": d.created_at, "user": d.user.username, "reason": d.reason, "method": d.method,
                          "sample_count": d.sample_count, "rack": d.rack.display_name if d.rack_id else None} for d in qs])

    def post(self, request):
        reason = (request.data.get("reason") or "").strip()
        method = (request.data.get("method") or "").strip()
        rack = None
        if request.data.get("rack"):
            rack = get_object_or_404(services.visible_racks(request.user), pk=request.data["rack"])
            services.check_rack(request.user, rack)
            samples = list(Sample.objects.filter(position__rack=rack))
            if not samples:
                raise BusinessError("El rack no contiene muestras.")
        else:
            ids = [i for i in (_int(x) for x in request.data.get("samples") or []) if i]
            samples = list(services.visible_samples(request.user).filter(pk__in=ids))
            if len(samples) != len(set(ids)):
                raise BusinessError("Alguna de las muestras no existe o no tiene acceso a ella.")
        expected = _int(request.data.get("expected_count"))
        if expected is not None and expected != len(samples):
            raise BusinessError("El contenido cambió desde que se preparó el descarte. Revise nuevamente.")
        d = services.discard(samples=samples, user=request.user, reason=reason, method=method, rack=rack, request=request)
        return Response({"id": d.id, "sample_count": d.sample_count}, status=201)


# ------------------------------------------------------------------ movimientos e historial

class MovementListView(ModuleEnabled, APIView):
    """Historial de muestras (traslados, retiros, devoluciones, descartes…) y de racks."""

    perm_map = {"GET": "samples.audit"}

    def get(self, request):
        p = request.query_params
        if p.get("kind") == "racks":
            qs = RackMovement.objects.select_related("rack", "user").filter(rack__in=services.visible_racks(request.user))
            if p.get("rack"):
                qs = qs.filter(rack_id=p["rack"])
            if p.get("action"):
                qs = qs.filter(action=p["action"])
            return Response([rack_movement_row(m) for m in qs[:500]])
        qs = SampleEvent.objects.select_related("sample", "user").filter(sample__in=services.visible_samples(request.user))
        if p.get("action"):
            qs = qs.filter(action__in=p["action"].split(","))
        if p.get("q"):
            qs = qs.filter(Q(sample__barcode__icontains=p["q"]) | Q(reason__icontains=p["q"]))
        if p.get("user"):
            qs = qs.filter(user__username=p["user"])
        if p.get("date_from"):
            qs = qs.filter(created_at__date__gte=_date(p["date_from"]))
        if p.get("date_to"):
            qs = qs.filter(created_at__date__lte=_date(p["date_to"]))
        if p.get("output") in ("pdf", "xlsx", "csv"):
            if not request.user.has_code("samples.export"):
                raise PermissionDenied("No tiene permiso para exportar.")
            return exports.history_file(list(qs[:20000]), p["output"], request.user)
        return Response([event_row(e) for e in qs[:500]])


# ------------------------------------------------------------------ dashboard

class DashboardView(ModuleEnabled, APIView):
    perm_map = {"GET": "samples.view"}

    def get(self, request):
        return Response(dashboard(request.user, request.query_params))


def dashboard(user, p):
    cfg = config.get()
    racks = services.visible_racks(user).exclude(state=Rack.State.ARCHIVED).select_related("equipment__node", "equipment__section",
                                                                                          "compartment", "section")
    for key, field in (("section", "section_id"), ("equipment", "equipment_id"), ("container_type", "container_type_id")):
        if p.get(key):
            racks = racks.filter(**{field: p[key]})
    if p.get("floor"):
        racks = racks.filter(Q(equipment__node_id=p["floor"]) | Q(equipment__node__parent_id=p["floor"]) |
                             Q(equipment__node__parent__parent_id=p["floor"]))
    racks = list(racks)
    if p.get("temperature"):
        t = p["temperature"].lower()
        racks = [r for r in racks if t in (services.effective_temperature(rack=r)["label"] or "").lower()]
    counts = services.rack_counts([r.id for r in racks])
    occ_by = {"empty": 0, "partial": 0, "full": 0}
    for r in racks:
        if r.state == Rack.State.ACTIVE:
            occ_by[services.occupancy_label(counts[r.id])] += 1
    physical = sum(r.rows * r.cols for r in racks)
    useful = sum(counts[r.id]["enabled"] for r in racks)
    occupied = sum(counts[r.id]["occupied"] for r in racks)
    samples = services.visible_samples(user)
    if p.get("sample_type"):
        samples = samples.filter(sample_type_id=p["sample_type"])
    if p.get("section"):
        samples = samples.filter(section_id=p["section"])
    if p.get("date_from"):
        samples = samples.filter(stored_at__date__gte=_date(p["date_from"]))
    if p.get("date_to"):
        samples = samples.filter(stored_at__date__lte=_date(p["date_to"]))
    today = config.local_today()
    active = samples.exclude(status=Sample.Status.DISCARDED)
    by_eq, by_sec = {}, {}
    for r in racks:
        c = counts[r.id]
        if r.equipment_id:
            e = by_eq.setdefault(r.equipment_id, {"name": r.equipment.name, "temperature": r.equipment.temperature_label, "capacity": 0, "occupied": 0})
            e["capacity"] += c["enabled"]
            e["occupied"] += c["occupied"]
        s = by_sec.setdefault(r.section_id, {"name": r.section.name, "capacity": 0, "occupied": 0})
        s["capacity"] += c["enabled"]
        s["occupied"] += c["occupied"]
    for d in list(by_eq.values()) + list(by_sec.values()):
        d["pct"] = round(d["occupied"] * 100 / d["capacity"], 1) if d["capacity"] else 0
    thresholds = sorted(cfg["occupancy_thresholds"] or [], reverse=True)
    alerts = []
    for kind, data in (("Equipo", by_eq), ("Sección", by_sec)):
        for d in data.values():
            hit = next((t for t in thresholds if d["pct"] >= t), None)
            if hit is not None:
                alerts.append({"kind": kind, "name": d["name"], "pct": d["pct"], "threshold": hit,
                               "severity": "critical" if hit == max(thresholds) else "warning"})
    stored_qs = active.filter(status=Sample.Status.STORED)
    by_type = list(stored_qs.values("sample_type__name").annotate(n=Count("id")).order_by("-n"))
    return {
        "total_stored": stored_qs.count(), "total_active": active.count(),
        "racks_active": sum(1 for r in racks if r.state == Rack.State.ACTIVE), "racks_total": len(racks),
        "racks_empty": occ_by["empty"], "racks_partial": occ_by["partial"], "racks_full": occ_by["full"],
        "racks_closed": sum(1 for r in racks if r.state == Rack.State.CLOSED),
        "physical_capacity": physical, "useful_capacity": useful, "occupied": occupied,
        "available": sum(counts[r.id]["free"] for r in racks), "reserved": sum(counts[r.id]["reserved"] for r in racks),
        "blocked": sum(counts[r.id]["blocked"] for r in racks),
        "occupancy_pct": round(occupied * 100 / useful, 1) if useful else 0,
        "due_soon": active.filter(discard_due__gte=today, discard_due__lte=today + datetime.timedelta(days=cfg["discard_warn_days"]), on_hold=False).count(),
        "overdue": active.filter(discard_due__lt=today, on_hold=False).count(),
        "withdrawn": active.filter(status=Sample.Status.WITHDRAWN).count(),
        "by_equipment": sorted(by_eq.values(), key=lambda d: -d["pct"]), "by_section": sorted(by_sec.values(), key=lambda d: -d["pct"]),
        "by_sample_type": [{"name": x["sample_type__name"] or "Sin tipo", "count": x["n"]} for x in by_type],
        "alerts": sorted(alerts, key=lambda a: -a["pct"]), "thresholds": cfg["occupancy_thresholds"], "warn_days": cfg["discard_warn_days"],
        "recent_sessions": [session_row(s) for s in StorageSession.objects.filter(rack__in=[r.id for r in racks]).select_related("rack", "user")[:8]],
    }


# ------------------------------------------------------------------ exportaciones y etiquetas

class ExportView(ModuleEnabled, APIView):
    """Exportaciones: inventory | rack | map | occupancy (CSV, Excel o PDF)."""

    perm_map = {"GET": "samples.export"}

    def get(self, request, kind):
        fmt = request.query_params.get("output", "xlsx")
        if fmt not in ("pdf", "xlsx", "csv"):
            raise BusinessError("Formato no válido.")
        user = request.user
        if kind == "inventory":
            qs = services.visible_samples(user).exclude(status=Sample.Status.DISCARDED) if request.query_params.get("include_discarded") != "1" \
                else services.visible_samples(user)
            qs = qs.select_related("position__rack__equipment__node", "position__rack__compartment", "position__rack__section",
                                   "section", "sample_type", "container_type", "parent", "retention_policy", "created_by")
            resp = exports.samples_file("Inventario de muestras", list(qs.order_by("barcode")[:50000]), fmt, user)
        elif kind in ("rack", "map"):
            rack = get_object_or_404(services.visible_racks(user), pk=request.query_params.get("rack"))
            resp = exports.rack_file(rack, rack_grid(rack, user), fmt, user, as_map=kind == "map")
        elif kind == "occupancy":
            resp = exports.occupancy_file(dashboard(user, request.query_params), fmt, user)
        else:
            raise BusinessError("Exportación no válida.")
        audit("samples_export", request=request, entity="samples", detail=f"{kind} ({fmt})")
        return resp


class LabelView(ModuleEnabled, APIView):
    """Etiquetas PDF (QR + Code 128) de racks, muestras, alícuotas, equipos y divisiones."""

    perm_map = {"POST": "samples.export"}

    def post(self, request):
        kind = request.data.get("kind")
        ids = [i for i in (_int(x) for x in request.data.get("ids") or []) if i]
        codes = [services.normalize_code(c) for c in (request.data.get("codes") or []) if str(c).strip()]
        if kind == "sample" and codes:
            found = dict(services.visible_samples(request.user).filter(barcode__in=codes).exclude(status=Sample.Status.DISCARDED)
                         .values_list("barcode", "id"))
            missing = [c for c in codes if c not in found]
            if missing:
                raise BusinessError("No se encontraron estas muestras: " + ", ".join(missing[:20]) + ("…" if len(missing) > 20 else ""))
            ids = [found[c] for c in codes]
        if not ids:
            raise BusinessError("Seleccione al menos un elemento.")
        include_location = bool(request.data.get("include_location"))
        user = request.user
        if kind == "rack":
            data = [labels.rack_label(r, include_location) for r in services.visible_racks(user).filter(pk__in=ids)]
        elif kind == "sample":
            data = [labels.sample_label(s, include_location) for s in services.visible_samples(user).filter(pk__in=ids)
                    .select_related("sample_type", "container_type", "section", "parent", "position__rack")]
        elif kind == "equipment":
            data = [labels.equipment_label(e) for e in StorageEquipment.objects.filter(pk__in=ids)]
        elif kind == "compartment":
            data = [labels.compartment_label(c) for c in StorageCompartment.objects.filter(pk__in=ids).select_related("equipment")]
        elif kind == "node":
            data = [labels.node_label(n) for n in StorageNode.objects.filter(pk__in=ids)]
        else:
            raise BusinessError("Tipo de etiqueta no válido.")
        if not data:
            raise BusinessError("No hay elementos para imprimir.")
        try:
            width = float(request.data.get("width_mm") or 60)
            height = float(request.data.get("height_mm") or 30)
            copies = max(1, min(int(request.data.get("copies") or 1), 20))
        except (TypeError, ValueError):
            raise BusinessError("Dimensiones no válidas.")
        if not (15 <= width <= 210 and 8 <= height <= 297):
            raise BusinessError("Dimensiones de etiqueta fuera de rango (15–210 × 8–297 mm).")
        pdf = labels.render(data, width_mm=width, height_mm=height, copies=copies, sheet=bool(request.data.get("sheet")),
                            style={"show_qr": request.data.get("show_qr", True), "show_barcode": request.data.get("show_barcode", True)})
        audit("labels_printed", request=request, entity="samples_label", detail=f"{len(data) * copies} etiqueta(s) de {kind}")
        return file_response(pdf, "application/pdf", f"etiquetas-{kind}.pdf")


class OptionsView(ModuleEnabled, APIView):
    """Catálogos para formularios (en una sola llamada)."""

    perm_map = {"GET": "samples.view"}

    def get(self, request):
        user = request.user
        ids = user.section_ids()
        sections = Section.objects.filter(is_active=True)
        if ids is not None:
            sections = sections.filter(pk__in=ids)
        # 1.7.0: solo unidades cuya finalidad admite muestras y que el usuario puede usar (uso general o autorizadas
        # para alguna de sus secciones). Las unidades solo para reactivos no se ofrecen.
        eq = StorageEquipment.objects.filter(is_active=True, purpose__in=["samples", "both"])
        if ids is not None:
            eq = eq.filter(Q(usage_mode="general") | Q(sections__in=ids)).distinct()
        return Response({
            "sections": [{"id": s.id, "code": s.code, "name": s.name} for s in sections],
            "all_sections": [{"id": s.id, "code": s.code, "name": s.name} for s in Section.objects.filter(is_active=True)],
            "sample_types": SampleTypeSerializer(SampleType.objects.filter(is_active=True), many=True).data,
            "container_types": ContainerTypeSerializer(ContainerType.objects.filter(is_active=True), many=True).data,
            "templates": [{"id": t.id, "name": t.name, "rows": t.rows, "cols": t.cols, "container_type": t.container_type_id,
                           "capacity": t.rows * t.cols - len(t.disabled_positions or [])} for t in RackTemplate.objects.filter(is_active=True)],
            "equipment": [{"id": e.id, "code": e.code, "name": e.name, "temperature": e.temperature_label, "status": e.status,
                           "section": e.section_id, "usage_mode": e.usage_mode, "sections": [x.id for x in e.sections.all()],
                           "location": services.place_info(e)["text"]}
                          for e in eq.select_related("node", "section").prefetch_related("sections")],
            "compartments": [{"id": c.id, "equipment": c.equipment_id, "name": c.name, "code": c.code, "path": " / ".join(x.name for x in c.chain()),
                              "temperature": c.temperature_label}
                             for c in StorageCompartment.objects.filter(is_active=True, equipment__in=eq).select_related("parent")],
            "policies": [{"id": p.id, "name": p.name, "days": p.days} for p in RetentionPolicy.objects.filter(is_active=True)],
            "nodes": [{"id": n.id, "name": n.name, "kind": n.kind, "kind_label": n.get_kind_display(), "parent": n.parent_id}
                      for n in StorageNode.objects.filter(is_active=True)],
            "rack_states": Rack.State.choices, "fill_modes": Rack.FillMode.choices,
            "equipment_types": StorageEquipment.Type.choices, "equipment_statuses": StorageEquipment.Status.choices,
            "compartment_kinds": StorageCompartment.Kind.choices, "node_kinds": StorageNode.Kind.choices,
            "sample_statuses": Sample.Status.choices, "event_actions": SampleEvent.Action.choices,
            "today": config.local_today(), "config": {k: v for k, v in config.get().items() if k in ("default_fill_mode", "sound", "discard_warn_days", "repeat_window_seconds")},
        })
