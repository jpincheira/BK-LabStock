"""API de personalización (sección 36)."""
import datetime
import re

from django.conf import settings
from django.db import transaction
from django.db.models import Q
from django.shortcuts import get_object_or_404
from django.utils import timezone
from rest_framework import mixins, serializers, viewsets
from rest_framework.decorators import action
from rest_framework.exceptions import NotFound, PermissionDenied
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.core.audit import audit
from apps.core.exceptions import BusinessError
from apps.core.models import SystemSetting

from . import builder, formula
from .automation import context_for, run_rule
from .fields import ENTITIES, available_variables, can_read, entity_model, valid_entity
from .models import (FIELD_TYPES, AutomationExecution, AutomationRule, ConfigVersion, CustomModule, CustomRecord,
                     DashboardDefinition, FieldDefinition, FormLayout, ReportDefinition, SavedView, Task,
                     UserPreference)
from .serializers import (AutomationRuleSerializer, ConfigVersionSerializer, CustomModuleSerializer,
                          CustomRecordSerializer, DashboardSerializer, FieldDefinitionSerializer, FormLayoutSerializer,
                          ReportDefinitionSerializer, SavedViewSerializer, TaskSerializer, field_usage_count)
from .versioning import VersionedMixin, diff, record

MANAGE = "custom.manage"


def _token_ok(request, code):
    token = getattr(request, "auth", None)
    return not (token is not None and hasattr(token, "scopes") and code not in token.scopes)


def require(request, code):
    if not (request.user.has_code(code) and _token_ok(request, code)):
        raise PermissionDenied("No tiene permisos para realizar esta acción.")


# --------------------------------------------------------------------------- campos y formularios

class FieldDefinitionViewSet(VersionedMixin, viewsets.ModelViewSet):
    serializer_class = FieldDefinitionSerializer
    version_kind = "field"
    perm_map = {"list": None, "retrieve": None, "create": MANAGE, "update": MANAGE, "partial_update": MANAGE,
                "destroy": MANAGE, "impact": MANAGE, "reorder": MANAGE, "check_formula": MANAGE, "catalog": None,
                "restore_archived": MANAGE}
    filterset_fields = ["entity", "field_type", "is_active", "archived"]
    search_fields = ["label", "key", "description"]
    pagination_class = None

    def get_queryset(self):
        qs = FieldDefinition.objects.select_related("option_list").prefetch_related("sections", "categories",
                                                                                     "option_list__items")
        user = self.request.user
        if not user.has_code(MANAGE):
            qs = qs.filter(archived=False, is_active=True)
            return qs.filter(pk__in=[d.pk for d in qs if can_read(d, user)])
        if self.action == "list" and self.request.query_params.get("archived") is None:
            qs = qs.filter(archived=False)
        return qs

    def get_serializer_context(self):
        return {**super().get_serializer_context(), "with_usage": self.request.user.has_code(MANAGE) and self.action != "list"}

    def perform_create(self, serializer):
        super().perform_create(serializer)
        audit("create", request=self.request, obj=serializer.instance, entity="fielddefinition",
              detail=f"Campo {serializer.instance}")

    def perform_update(self, serializer):
        super().perform_update(serializer)
        audit("update", request=self.request, obj=serializer.instance, entity="fielddefinition",
              detail=f"Campo {serializer.instance}")

    def destroy(self, request, *args, **kwargs):
        """Un campo con datos se archiva (los valores se conservan y pueden recuperarse); sin datos se elimina."""
        obj = self.get_object()
        used = field_usage_count(obj)
        if used or request.query_params.get("archive") == "1":
            obj.archived, obj.is_active = True, False
            obj.save(update_fields=["archived", "is_active", "updated_at"])
            record("field", obj.pk, self._snap(obj), request.user, self._reason(), "update")
            audit("archive", request=request, obj=obj, entity="fielddefinition", detail=f"{obj} ({used} registros con datos)")
            return Response({"archived": True, "records_with_data": used})
        self.perform_destroy(obj)
        audit("delete", request=request, entity="fielddefinition", detail=str(obj))
        return Response(status=204)

    @action(detail=True, methods=["post"], url_path="restore")
    def restore_archived(self, request, pk=None):
        obj = get_object_or_404(FieldDefinition, pk=pk)
        obj.archived, obj.is_active = False, True
        obj.save(update_fields=["archived", "is_active", "updated_at"])
        record("field", obj.pk, self._snap(obj), request.user, self._reason(), "restore")
        return Response(self.get_serializer(obj).data)

    @action(detail=True)
    def impact(self, request, pk=None):
        """Análisis de impacto antes de modificar o eliminar (36.18)."""
        obj = self.get_object()
        key = obj.key
        refs = []
        for d in FieldDefinition.objects.filter(entity=obj.entity, archived=False).exclude(pk=obj.pk):
            for attr in ("formula", "visible_if", "required_if"):
                if key in formula_variables(getattr(d, attr)):
                    refs.append({"type": "field", "name": d.label, "detail": f"usa «{obj.label}» en {attr}"})
        for r in AutomationRule.objects.all():
            if key in formula_variables(r.condition) or any(a.get("field") == key for a in r.actions or []) \
                    or (r.params or {}).get("field") == key:
                refs.append({"type": "automation", "name": r.name, "detail": "condición o acción"})
        prefix = f"{obj.entity.replace(':', '_')}.{key}"
        for rep in ReportDefinition.objects.all():
            if prefix in rep.columns or rep.group_by == prefix or any(f.get("field") == prefix for f in rep.filters or []):
                refs.append({"type": "report", "name": rep.name, "detail": "columna, filtro o agrupación"})
        for dash in DashboardDefinition.objects.all():
            if any(prefix in (w.get("field"), w.get("group_by")) for w in dash.widgets or []):
                refs.append({"type": "dashboard", "name": dash.name, "detail": "widget"})
        from apps.inventory.models import LabelTemplate
        for t in LabelTemplate.objects.all():
            if (obj.entity in ("lot", "location") and f"cf.{key}" in (t.fields or [])) or \
                    (obj.entity == "product" and f"pcf.{key}" in (t.fields or [])):
                refs.append({"type": "label", "name": t.name, "detail": "plantilla de etiqueta"})
        return Response({"records_with_data": field_usage_count(obj), "references": refs})

    @action(detail=False, methods=["post"], url_path="check-formula")
    def check_formula(self, request):
        """Valida una fórmula o condición y la evalúa con valores de ejemplo."""
        text = str(request.data.get("formula", ""))
        entity = str(request.data.get("entity", ""))
        try:
            used = sorted(formula.variables(text))
        except formula.FormulaError as e:
            return Response({"ok": False, "error": str(e)})
        known = {k.lower() for k in available_variables(entity)} if entity else set()
        unknown = [v for v in used if v.lower() not in known]
        if unknown:
            return Response({"ok": False, "error": f"Campos desconocidos: {', '.join(unknown)}.", "variables": used})
        sample = request.data.get("sample") or {}
        try:
            value = formula.evaluate(text, {**{v: sample.get(v) for v in used}, **sample})
        except formula.FormulaError as e:
            return Response({"ok": True, "variables": used, "sample_error": str(e)})
        return Response({"ok": True, "variables": used, "sample_result": value})

    @action(detail=False, methods=["post"])
    def reorder(self, request):
        """[{id, group, position}] — usado por el editor de formularios de arrastrar y soltar."""
        items = request.data if isinstance(request.data, list) else request.data.get("items", [])
        with transaction.atomic():
            for i, it in enumerate(items):
                FieldDefinition.objects.filter(pk=it.get("id")).update(
                    position=it.get("position", i), group=str(it.get("group") or "")[:80],
                    width=max(1, min(3, int(it.get("width") or 1))))
        entities = set(FieldDefinition.objects.filter(pk__in=[i.get("id") for i in items]).values_list("entity", flat=True))
        for e in entities:
            record("layout-order", e, list(FieldDefinition.objects.filter(entity=e).values("key", "group", "position", "width")),
                   request.user, request.data.get("reason", "") if isinstance(request.data, dict) else "", "update")
        return Response({"ok": True})

    @action(detail=False)
    def catalog(self, request):
        """Entidades, tipos de campo y variables disponibles para el editor."""
        from .models import CustomModule
        entities = [{"code": c, "label": l} for c, l in ENTITIES] + [
            {"code": m.entity, "label": f"Módulo: {m.name}"} for m in CustomModule.objects.filter(archived=False)]
        entity = request.query_params.get("entity")
        return Response({"entities": entities, "types": [{"code": c, "label": l} for c, l in FIELD_TYPES],
                         "variables": sorted(available_variables(entity)) if entity and valid_entity(entity) else [],
                         "functions": FUNCTION_HELP})


FUNCTION_HELP = [
    {"name": "hoy()", "help": "Fecha actual."},
    {"name": "dias(fecha)", "help": "Días que faltan desde hoy hasta la fecha (negativo si ya pasó)."},
    {"name": "dias(desde, hasta)", "help": "Días entre dos fechas."},
    {"name": "sumar_dias(fecha, n)", "help": "Fecha más n días."},
    {"name": "si(condición, valor_si, valor_no)", "help": "Valor condicional."},
    {"name": "redondear(x, decimales)", "help": "Redondeo."},
    {"name": "min(a, b, …) / max(a, b, …)", "help": "Mínimo o máximo."},
    {"name": "abs(x)", "help": "Valor absoluto."},
    {"name": "vacio(x)", "help": "Verdadero si el valor está vacío."},
    {"name": "contiene(texto, buscado)", "help": "Verdadero si el texto contiene lo buscado."},
    {"name": "numero(x) / texto(x)", "help": "Conversión de tipo."},
    {"name": "anio(fecha) / mes(fecha)", "help": "Año o mes de una fecha."},
]


def formula_variables(text):
    try:
        return formula.variables(text) if str(text or "").strip() else set()
    except formula.FormulaError:
        return set()


class FormLayoutViewSet(VersionedMixin, mixins.ListModelMixin, mixins.RetrieveModelMixin, mixins.UpdateModelMixin,
                        viewsets.GenericViewSet):
    serializer_class = FormLayoutSerializer
    queryset = FormLayout.objects.all()
    lookup_field = "entity"
    lookup_value_regex = "[^/]+"
    version_kind = "layout"
    perm_map = {"list": None, "retrieve": None, "update": MANAGE, "partial_update": MANAGE}
    pagination_class = None

    def version_key(self, obj):
        return obj.entity

    def get_object(self):
        entity = self.kwargs["entity"]
        if not valid_entity(entity):
            raise NotFound("Entidad no válida.")
        obj, _ = FormLayout.objects.get_or_create(entity=entity, defaults={"groups": []})
        return obj


# --------------------------------------------------------------------------- módulos personalizados

class CustomModuleViewSet(VersionedMixin, viewsets.ModelViewSet):
    serializer_class = CustomModuleSerializer
    version_kind = "module"
    perm_map = {"list": None, "retrieve": None, "create": MANAGE, "update": MANAGE, "partial_update": MANAGE,
                "destroy": MANAGE}
    lookup_field = "code"
    pagination_class = None

    def get_queryset(self):
        qs = CustomModule.objects.all()
        user = self.request.user
        if user.has_code(MANAGE):
            return qs if self.request.query_params.get("archived") == "1" else qs.filter(archived=False)
        return qs.filter(archived=False, is_active=True, code__in=[
            m.code for m in qs if user.has_code(m.perm("view"))])

    def perform_create(self, serializer):
        super().perform_create(serializer)
        m = serializer.instance
        if not m.statuses:
            m.statuses = [{"key": "abierto", "label": "Abierto", "color": "blue", "initial": True},
                          {"key": "cerrado", "label": "Cerrado", "color": "gray", "final": True}]
            m.transitions = [{"from": "abierto", "to": "cerrado", "label": "Cerrar", "perm": "manage"},
                             {"from": "cerrado", "to": "abierto", "label": "Reabrir", "perm": "approve",
                              "require_comment": True}]
            m.save(update_fields=["statuses", "transitions"])
        audit("create", request=self.request, obj=m, entity="custommodule", detail=f"Módulo {m.name}")

    def destroy(self, request, *args, **kwargs):
        m = self.get_object()
        if m.records.exists():
            m.archived, m.is_active = True, False
            m.save(update_fields=["archived", "is_active"])
            record("module", m.pk, self._snap(m), request.user, self._reason(), "update")
            audit("archive", request=request, obj=m, entity="custommodule", detail=m.name)
            return Response({"archived": True, "records": m.records.count()})
        self.perform_destroy(m)
        return Response(status=204)


class CustomRecordViewSet(viewsets.ModelViewSet):
    """Registros de un módulo: `?module=<código>`. Permisos dinámicos mod.<código>.view/manage/approve."""

    serializer_class = CustomRecordSerializer
    perm_map = {"list": None, "retrieve": None, "create": None, "update": None, "partial_update": None,
                "destroy": None, "transition": None}
    search_fields = ["number"]
    filterset_fields = ["status", "section", "archived"]
    custom_entity = None

    def module(self):
        if not hasattr(self, "_module"):
            code = self.request.query_params.get("module") or self.request.data.get("module") if hasattr(self.request, "data") else None
            if self.kwargs.get("pk"):
                rec = CustomRecord.objects.select_related("module").filter(pk=self.kwargs["pk"]).first()
                if rec is None:
                    raise NotFound()
                self._module = rec.module
            else:
                self._module = CustomModule.objects.filter(code=code or "", archived=False).first()
                if self._module is None:
                    raise NotFound("Módulo no encontrado.")
            self.custom_entity = self._module.entity
        return self._module

    def initial(self, request, *args, **kwargs):
        super().initial(request, *args, **kwargs)
        m = self.module()
        need = {"list": "view", "retrieve": "view", "transition": "view"}.get(self.action, "manage")
        require(request, m.perm(need))
        if not m.is_active and self.action not in ("list", "retrieve"):
            raise BusinessError("El módulo está desactivado.")

    def get_queryset(self):
        m = self.module()
        qs = CustomRecord.objects.filter(module=m).select_related("module", "section", "created_by", "updated_by")
        ids = self.request.user.section_ids()
        if ids is not None and m.section_scoped:
            qs = qs.filter(Q(section_id__in=ids) | Q(section__isnull=True))
        if self.action == "list" and self.request.query_params.get("archived") is None:
            qs = qs.filter(archived=False)
        return qs

    def get_serializer_context(self):
        return {**super().get_serializer_context(), "module": self.module(), "detail": self.action != "list"}

    def perform_create(self, serializer):
        from .automation import fire
        from .workflow import next_number
        m = self.module()
        rec = serializer.save(module=m, number=next_number(m), status=m.initial_status, created_by=self.request.user)
        audit("create", request=self.request, obj=rec, entity=m.entity, detail=f"{m.name} {rec.number}")
        fire("record_created", rec, user=self.request.user)

    def perform_update(self, serializer):
        before = dict(serializer.instance.data or {})
        rec = serializer.save(updated_by=self.request.user)
        changes = {k: [before.get(k), v] for k, v in rec.data.items() if not k.startswith("_") and before.get(k) != v}
        if changes:
            audit("update", request=self.request, obj=rec, entity=rec.module.entity, changes=changes)

    def destroy(self, request, *args, **kwargs):
        rec = self.get_object()
        rec.archived = True
        rec.save(update_fields=["archived", "updated_at"])
        audit("archive", request=request, obj=rec, entity=rec.module.entity, detail=rec.number)
        return Response(status=204)

    @action(detail=True, methods=["post"])
    def transition(self, request, pk=None):
        from .workflow import change_status
        rec = self.get_object()
        change_status(rec, request.user, str(request.data.get("to", "")), str(request.data.get("comment", "")), request)
        return Response(self.get_serializer(rec).data)


# --------------------------------------------------------------------------- automatizaciones y tareas

class AutomationRuleViewSet(VersionedMixin, viewsets.ModelViewSet):
    serializer_class = AutomationRuleSerializer
    queryset = AutomationRule.objects.select_related("module").prefetch_related("executions")
    version_kind = "automation"
    perm_map = {k: MANAGE for k in ("list", "retrieve", "create", "update", "partial_update", "destroy", "test",
                                    "executions", "events")}
    session_only = True

    def perform_create(self, serializer):
        serializer.save(created_by=self.request.user)
        record(self.version_kind, serializer.instance.pk, self._snap(serializer.instance), self.request.user,
               self._reason(), "create")

    @action(detail=True, methods=["post"])
    def test(self, request, pk=None):
        """Prueba en seco: evalúa la condición contra un registro (opcional) sin ejecutar acciones."""
        rule = self.get_object()
        obj = None
        ref = request.data.get("object")  # {"entity": "lot", "id": 5}
        if ref and ref.get("entity") and ref.get("id"):
            obj = entity_model(ref["entity"]).objects.filter(pk=ref["id"]).first()
        result = run_rule(rule, obj, user=request.user, dry_run=True)
        return Response({**result, "context": {k: str(v) for k, v in context_for(obj).items()} if obj else {}})

    @action(detail=True)
    def executions(self, request, pk=None):
        rule = self.get_object()
        rows = AutomationExecution.objects.filter(rule=rule)[:100]
        return Response([{"id": e.id, "status": e.status, "object": e.object_ref, "detail": e.detail,
                          "created_at": e.created_at} for e in rows])

    @action(detail=False)
    def events(self, request):
        from .automation import ACTIONS
        return Response({"events": [{"code": c, "label": l} for c, l in AutomationRule.EVENTS],
                         "actions": list(ACTIONS)})


class TaskViewSet(viewsets.ModelViewSet):
    serializer_class = TaskSerializer
    perm_map = {k: "tasks.view" for k in ("list", "retrieve", "create", "update", "partial_update", "complete", "reopen")}
    perm_map["destroy"] = MANAGE
    filterset_fields = ["assignee", "section"]

    def get_queryset(self):
        user = self.request.user
        qs = Task.objects.select_related("assignee", "role", "done_by")
        if not user.has_code(MANAGE) or self.request.query_params.get("mine") == "1":
            qs = qs.filter(Q(assignee=user) | Q(assignee__isnull=True, role__in=user.roles.all())
                           | Q(assignee__isnull=True, role__isnull=True))
            ids = user.section_ids()
            if ids is not None:
                qs = qs.filter(Q(section__isnull=True) | Q(section_id__in=ids))
        status = self.request.query_params.get("status")
        if status == "open":
            qs = qs.filter(done_at__isnull=True)
        elif status == "done":
            qs = qs.filter(done_at__isnull=False)
        return qs

    def perform_create(self, serializer):
        d = serializer.validated_data
        extra = {} if d.get("assignee") or d.get("role") else {"assignee": self.request.user}
        if not self.request.user.has_code("users.view"):
            extra = {"assignee": self.request.user, "role": None}
        serializer.save(source=f"Creada por {self.request.user.username}", **extra)

    @action(detail=True, methods=["post"])
    def complete(self, request, pk=None):
        task = self.get_object()
        task.done_at, task.done_by = timezone.now(), request.user
        task.save(update_fields=["done_at", "done_by"])
        return Response(self.get_serializer(task).data)

    @action(detail=True, methods=["post"])
    def reopen(self, request, pk=None):
        task = self.get_object()
        task.done_at, task.done_by = None, None
        task.save(update_fields=["done_at", "done_by"])
        return Response(self.get_serializer(task).data)


# --------------------------------------------------------------------------- tableros e informes

class DashboardViewSet(VersionedMixin, viewsets.ModelViewSet):
    serializer_class = DashboardSerializer
    version_kind = "dashboard"
    perm_map = {"list": None, "retrieve": None, "data": None, "create": None, "update": None, "partial_update": None,
                "destroy": None}
    pagination_class = None

    def get_queryset(self):
        user = self.request.user
        qs = DashboardDefinition.objects.prefetch_related("roles", "sections")
        if user.has_code("custom.design") and self.request.query_params.get("all") == "1":
            return qs
        return qs.filter(Q(owner=user) | Q(owner__isnull=True, roles__isnull=True) |
                         Q(owner__isnull=True, roles__in=user.roles.all())).distinct()

    def _can_edit(self, obj):
        user = self.request.user
        return obj.owner_id == user.pk or (obj.owner_id is None and user.has_code("custom.design"))

    def perform_create(self, serializer):
        shared = self.request.data.get("shared") and self.request.user.has_code("custom.design")
        serializer.save(owner=None if shared else self.request.user)
        record(self.version_kind, serializer.instance.pk, self._snap(serializer.instance), self.request.user,
               self._reason(), "create")

    def perform_update(self, serializer):
        if not self._can_edit(serializer.instance):
            raise PermissionDenied("Solo puede modificar sus propios tableros.")
        super().perform_update(serializer)

    def perform_destroy(self, instance):
        if not self._can_edit(instance):
            raise PermissionDenied("Solo puede eliminar sus propios tableros.")
        super().perform_destroy(instance)

    @action(detail=True)
    def data(self, request, pk=None):
        dash = self.get_object()
        params = {k: request.query_params.get(k) for k in ("section", "date_from", "date_to") if request.query_params.get(k)}
        return Response({"widgets": [widget_data(w, request.user, params) for w in dash.widgets or []]})


def widget_data(w, user, params):
    out = {"id": w.get("id"), "type": w.get("type")}
    try:
        t = w.get("type")
        if t == "text":
            return {**out, "text": w.get("text", "")}
        if t in ("alerts", "expiring", "low_stock", "approvals", "tasks"):
            return {**out, **builtin_widget(t, user, params, int(w.get("limit") or 8))}
        src_params = {**params}
        if w.get("days"):
            src_params["date_from"] = (timezone.localdate() - datetime.timedelta(days=int(w["days"]))).isoformat()
        filters = w.get("filters") or []
        if t == "kpi":
            header, rows = builder.run(w["source"], user, filters=filters, params=src_params,
                                       group_by="", columns=[w["field"]] if w.get("field") else [])
            fn = w.get("fn", "count")
            values = [r[0] for r in rows] if rows and w.get("field") else rows
            return {**out, "value": builder.aggregate(fn, values)}
        if t in ("bar", "line", "pie"):
            agg = [{"fn": w.get("fn", "count"), "field": w.get("field")}]
            header, rows = builder.run(w["source"], user, filters=filters, params=src_params, group_by=w["group_by"],
                                       aggregates=agg, order_by=w.get("order_by", "-value" if t != "line" else ""))
            rows = rows[: int(w.get("limit") or 12)]
            return {**out, "series": [{"label": str(r[0]), "value": float(r[1] or 0)} for r in rows]}
        if t == "table":
            header, rows = builder.run(w["source"], user, columns=w.get("columns") or [], filters=filters,
                                       params=src_params, order_by=w.get("order_by", ""), limit=int(w.get("limit") or 10))
            from apps.reports.export import _text
            return {**out, "columns": header, "rows": [[_text(c) for c in r] for r in rows]}
    except BusinessError as e:
        return {**out, "error": e.message}
    except (KeyError, ValueError) as e:
        return {**out, "error": f"Widget mal configurado ({e})."}
    return {**out, "error": "Tipo de widget no válido."}


def builtin_widget(kind, user, params, limit):
    today = timezone.localdate()
    if kind == "tasks":
        qs = Task.objects.filter(done_at__isnull=True).filter(
            Q(assignee=user) | Q(assignee__isnull=True, role__in=user.roles.all())).distinct()[:limit]
        return {"items": [{"title": t.title, "detail": t.due_date.strftime("%d-%m-%Y") if t.due_date else "",
                           "link": t.link or "/tareas"} for t in qs]}
    if kind == "alerts":
        from apps.core.models import Notification
        qs = Notification.objects.filter(user=user, read_at__isnull=True)[:limit]
        return {"items": [{"title": n.title, "detail": n.body[:120], "link": n.link} for n in qs]}
    if kind == "expiring":
        if not user.has_code("inventory.view"):
            return {"error": "Sin permiso."}
        header, rows = builder.run("stock", user, columns=["product", "lot", "expiry", "quantity", "section"],
                                   filters=[{"field": "expiry", "op": "lte", "value": f"hoy+{params.get('days', 30)}"},
                                            {"field": "expiry", "op": "notnull"}],
                                   params=params, order_by="expiry", limit=limit)
        return {"items": [{"title": f"{r[0]} · {r[1]}", "detail": f"Vence {r[2]:%d-%m-%Y} · {r[3]} · {r[4]}"
                           if isinstance(r[2], datetime.date) else str(r[2]), "link": "/existencias?state=expiring"}
                          for r in rows]}
    if kind == "low_stock":
        if not user.has_code("inventory.view"):
            return {"error": "Sin permiso."}
        from apps.purchasing.services import suggestions
        items = suggestions()[:limit]
        return {"items": [{"title": s["name"], "detail": f"Stock {s['stock']} / mínimo {s['threshold']}",
                           "link": "/compras"} for s in items]}
    if kind == "approvals":
        items = []
        if user.has_code("transfers.approve"):
            from apps.inventory.models import Transfer
            for t in Transfer.objects.filter(status="requested")[:limit]:
                items.append({"title": f"Transferencia {t.number}", "detail": "Pendiente de aprobación", "link": "/transferencias"})
        if user.has_code("purchasing.approve"):
            from apps.purchasing.workflow import pending_for_user
            for r in pending_for_user(user)[:limit]:
                items.append({"title": f"Solicitud {r.number}", "detail": r.get_status_display(),
                              "link": f"/solicitudes/{r.pk}"})
        for m in CustomModule.objects.filter(archived=False, is_active=True):
            if user.has_code(m.perm("approve")):
                pending = [s["key"] for s in m.statuses or [] if s.get("kind") == "pending"]
                for rec in CustomRecord.objects.filter(module=m, status__in=pending, archived=False)[:limit]:
                    items.append({"title": f"{m.name} {rec.number}", "detail": "Pendiente", "link": f"/m/{m.code}?id={rec.pk}"})
        return {"items": items[:limit]}
    return {"error": "Widget desconocido."}


class ReportDefinitionViewSet(VersionedMixin, viewsets.ModelViewSet):
    serializer_class = ReportDefinitionSerializer
    queryset = ReportDefinition.objects.all()
    version_kind = "report"
    perm_map = {k: "custom.design" for k in ("list", "retrieve", "create", "update", "partial_update", "destroy",
                                             "preview")}
    perm_map["sources"] = None

    @action(detail=False, methods=["post"])
    def preview(self, request):
        d = request.data
        try:
            header, rows = builder.run(d.get("source", ""), request.user, columns=d.get("columns") or [],
                                       filters=d.get("filters") or [], group_by=d.get("group_by", ""),
                                       aggregates=d.get("aggregates") or [], order_by=d.get("order_by", ""),
                                       params=d.get("params") or {}, limit=200)
        except BusinessError as e:
            return Response({"detail": e.message}, status=400)
        from apps.reports.export import _text
        return Response({"columns": header, "rows": [[_text(c) for c in r] for r in rows], "count": len(rows)})

    @action(detail=False)
    def sources(self, request):
        return Response([{**s, "fields": [{k: f[k] for k in ("key", "label", "type")} for f in s["fields"]]}
                         for s in builder.source_list(request.user)])


# --------------------------------------------------------------------------- vistas guardadas y preferencias

class SavedViewViewSet(viewsets.ModelViewSet):
    serializer_class = SavedViewSerializer
    perm_map = {k: None for k in ("list", "retrieve", "create", "update", "partial_update", "destroy")}
    filterset_fields = ["page"]
    pagination_class = None

    def get_queryset(self):
        user = self.request.user
        return SavedView.objects.filter(Q(user=user) | Q(shared=True, roles__isnull=True) |
                                        Q(shared=True, roles__in=user.roles.all())).distinct()

    def _check(self, obj=None, data=None):
        shared = (data or {}).get("shared") if data is not None else obj.shared
        if shared and not self.request.user.has_code(MANAGE):
            raise PermissionDenied("Solo un administrador de la personalización comparte vistas.")
        if obj is not None and obj.user_id not in (None, self.request.user.pk) and not self.request.user.has_code(MANAGE):
            raise PermissionDenied("Solo puede modificar sus propias vistas.")

    def perform_create(self, serializer):
        self._check(data=serializer.validated_data)
        if serializer.validated_data.get("is_default"):
            SavedView.objects.filter(user=self.request.user, page=serializer.validated_data["page"]).update(is_default=False)
        serializer.save(user=self.request.user)

    def perform_update(self, serializer):
        self._check(serializer.instance, serializer.validated_data)
        if serializer.validated_data.get("is_default"):
            SavedView.objects.filter(user=self.request.user, page=serializer.instance.page).update(is_default=False)
        serializer.save()

    def perform_destroy(self, instance):
        self._check(instance)
        instance.delete()


class UserPreferenceView(APIView):
    """Preferencias de interfaz del usuario (columnas, densidad, tablero de inicio…) por clave."""

    perm_map = {"GET": None, "PUT": None}

    def get(self, request, key):
        pref = UserPreference.objects.filter(user=request.user, key=key).first()
        return Response(pref.value if pref else {})

    def put(self, request, key):
        if len(key) > 80:
            raise BusinessError("Clave demasiado larga.")
        pref, _ = UserPreference.objects.update_or_create(user=request.user, key=key, defaults={"value": request.data})
        return Response(pref.value)


# --------------------------------------------------------------------------- terminología, módulos, tema

PERSONALIZATION_KEYS = ("terminology", "modules", "theme", "section_overrides", "webhook_allowlist", "tours_enabled",
                        "language")


class PersonalizationView(APIView):
    perm_map = {"GET": None, "PUT": MANAGE}

    def get(self, request):
        return Response({k: SystemSetting.get(k) for k in PERSONALIZATION_KEYS})

    def put(self, request):
        reason = str(request.data.get("reason", ""))
        changes = {}
        for key in PERSONALIZATION_KEYS:
            if key not in request.data:
                continue
            value = request.data[key]
            validate_personalization(key, value)
            old = SystemSetting.get(key)
            if old != value:
                SystemSetting.put(key, value, request.user)
                record("setting", key, value, request.user, reason, "update")
                changes[key] = [old, value]
        if changes:
            audit("settings_update", request=request, entity="personalization", changes=changes)
        return self.get(request)


def validate_personalization(key, value):
    if key == "terminology":
        if not isinstance(value, dict) or not all(isinstance(k, str) and isinstance(v, str) for k, v in value.items()):
            raise BusinessError("La terminología debe ser una lista de pares término → reemplazo.")
    elif key == "modules":
        if not isinstance(value, dict):
            raise BusinessError("Formato de módulos no válido.")
        if value.get("settings", {}).get("enabled") is False or value.get("personalizacion", {}).get("enabled") is False:
            raise BusinessError("La configuración y la personalización no pueden desactivarse.")
    elif key == "theme":
        if not isinstance(value, dict):
            raise BusinessError("Formato de tema no válido.")
        for img in ("logo", "favicon"):
            v = value.get(img) or ""
            if v and (not v.startswith("data:image/") or len(v) > 400_000):
                raise BusinessError("El logo y el ícono deben ser imágenes de menos de 300 KB.")
        if value.get("density") not in (None, "", "compact", "normal", "comfortable"):
            raise BusinessError("Densidad no válida.")
        for color in ("secondary_color", "navy_color", "accent_color"):
            if value.get(color) and not re.fullmatch(r"#[0-9a-fA-F]{6}", str(value[color])):
                raise BusinessError("Los colores deben indicarse en formato #RRGGBB.")
        if value.get("sidebar_style") not in (None, "", "institutional", "light"):
            raise BusinessError("Estilo de barra lateral no válido.")
    elif key == "section_overrides":
        if not isinstance(value, dict):
            raise BusinessError("Formato no válido.")
        for sid, ov in value.items():
            bad = set(ov) - set(SystemSetting.SECTION_OVERRIDABLE)
            if bad:
                raise BusinessError(f"Ajustes no configurables por sección: {', '.join(sorted(bad))}.")
    elif key == "webhook_allowlist":
        if not isinstance(value, list) or not all(isinstance(h, str) and "/" not in h for h in value):
            raise BusinessError("Indique solo nombres de host (sin http:// ni rutas).")


# --------------------------------------------------------------------------- versiones, exportación, importación

class ConfigVersionViewSet(viewsets.ReadOnlyModelViewSet):
    serializer_class = ConfigVersionSerializer
    queryset = ConfigVersion.objects.select_related("user")
    perm_map = {"list": "custom.history", "retrieve": "custom.history", "compare": "custom.history",
                "restore": MANAGE}
    filterset_fields = ["kind", "object_key", "action"]

    @action(detail=True)
    def compare(self, request, pk=None):
        v = self.get_object()
        against = request.query_params.get("against")
        other = ConfigVersion.objects.filter(pk=against).first() if against else ConfigVersion.objects.filter(
            kind=v.kind, object_key=v.object_key, version__lt=v.version).order_by("-version").first()
        return Response({"from": other.version if other else None, "to": v.version,
                         "changes": diff(other.data if other else {}, v.data)})

    @action(detail=True, methods=["post"])
    def restore(self, request, pk=None):
        require(request, "custom.history")
        v = self.get_object()
        reason = str(request.data.get("reason", "")).strip()
        if not reason:
            raise BusinessError("Indique el motivo de la restauración.")
        restore_version(v, request.user, reason)
        audit("config_restore", request=request, entity="configversion", detail=f"{v.kind} {v.object_key} v{v.version}: {reason}")
        return Response({"ok": True})


RESTORABLE = {
    "field": (FieldDefinition, FieldDefinitionSerializer),
    "module": (CustomModule, CustomModuleSerializer),
    "automation": (AutomationRule, AutomationRuleSerializer),
    "dashboard": (DashboardDefinition, DashboardSerializer),
    "report": (ReportDefinition, ReportDefinitionSerializer),
}


class _Req:
    def __init__(self, user):
        self.user = user
        self.query_params = {}
        self.data = {}


@transaction.atomic
def restore_version(v, user, reason):
    data = dict(v.data or {})
    if v.kind == "setting":
        SystemSetting.put(v.object_key, data if not isinstance(v.data, list) else v.data, user)
        record("setting", v.object_key, v.data, user, reason, "restore")
        return
    if v.kind == "layout":
        obj, _ = FormLayout.objects.get_or_create(entity=v.object_key)
        obj.groups = data.get("groups", [])
        obj.save()
        record("layout", v.object_key, data, user, reason, "restore")
        return
    if v.kind not in RESTORABLE:
        raise BusinessError("Este tipo de configuración no se puede restaurar.")
    model, ser_class = RESTORABLE[v.kind]
    instance = model.objects.filter(pk=v.object_key).first()
    ctx = {"request": _Req(user), "module": None}
    payload = {k: val for k, val in data.items() if k not in ("id", "created_at", "updated_at", "usage", "choices",
                                                               "entity_label", "type_label", "record_count", "can",
                                                               "event_label", "last_run", "mine", "owner")}
    ser = ser_class(instance, data=payload, context=ctx, partial=instance is not None)
    ser.is_valid(raise_exception=True)
    obj = ser.save(**({"created_by": user} if v.kind == "automation" and instance is None else {}))
    record(v.kind, obj.pk, dict(ser_class(obj, context=ctx).data), user, reason, "restore")


EXPORT_KINDS = ("fields", "layouts", "modules", "automations", "dashboards", "reports", "settings")


def export_config():
    from apps.catalog.models import Category
    from apps.core.models import OptionList, Section
    fields = []
    for d in FieldDefinition.objects.filter(archived=False).prefetch_related("sections", "categories"):
        row = {f.name: getattr(d, f.name) for f in FieldDefinition._meta.concrete_fields
               if f.name not in ("id", "option_list", "created_at", "updated_at", "next_number")}
        row["option_list"] = d.option_list.code if d.option_list_id else None
        row["sections"] = [s.code for s in d.sections.all()]
        row["categories"] = [c.name for c in d.categories.all()]
        fields.append(row)
    return {
        "format": "labstock-config", "version": 1, "app_version": settings.APP_VERSION,
        "exported_at": timezone.now().isoformat(),
        "fields": fields,
        "layouts": list(FormLayout.objects.values("entity", "groups")),
        "modules": list(CustomModule.objects.filter(archived=False).values(
            "code", "name", "description", "icon", "menu_position", "number_prefix", "section_scoped", "statuses",
            "transitions", "is_active")),
        "automations": [{"name": r.name, "description": r.description, "event": r.event,
                         "module": r.module.code if r.module_id else None, "condition": r.condition, "params": r.params,
                         "actions": r.actions, "recipients": r.recipients, "cooldown_hours": r.cooldown_hours,
                         "is_active": r.is_active} for r in AutomationRule.objects.select_related("module")],
        "dashboards": [{"name": d.name, "description": d.description, "widgets": d.widgets, "is_default": d.is_default,
                        "roles": [r.code for r in d.roles.all()]} for d in DashboardDefinition.objects.filter(owner__isnull=True)],
        "reports": list(ReportDefinition.objects.values(
            "code", "name", "description", "source", "columns", "filters", "group_by", "aggregates", "order_by",
            "orientation", "paper", "signatures", "header_note", "perm", "is_active")),
        "settings": {k: SystemSetting.get(k) for k in ("terminology", "modules", "theme", "webhook_allowlist")},
    }


def _same(obj, data, keys):
    return all(getattr(obj, k) == data.get(k) for k in keys if k in data)


@transaction.atomic
def import_config(payload, user, apply=False, reason=""):
    """Compara (y con `apply`, aplica) una configuración exportada. Se identifican los elementos por su clave
    natural: entidad+identificador, código o nombre. Nunca elimina lo que no viene en el archivo."""
    from apps.accounts.models import Role
    from apps.catalog.models import Category
    from apps.core.models import OptionList, Section
    if not isinstance(payload, dict) or payload.get("format") != "labstock-config":
        raise BusinessError("El archivo no es una configuración exportada de LabStock.")
    plan = {k: {"create": [], "update": [], "unchanged": []} for k in EXPORT_KINDS}
    sid = transaction.savepoint()
    for row in payload.get("fields", []):
        row = dict(row)
        sections, categories, ol = row.pop("sections", []), row.pop("categories", []), row.pop("option_list", None)
        obj = FieldDefinition.objects.filter(entity=row["entity"], key=row["key"]).first()
        name = f"{row['entity']}.{row['key']}"
        simple = {k: v for k, v in row.items() if k in {f.name for f in FieldDefinition._meta.concrete_fields}}
        if obj is None:
            plan["fields"]["create"].append(name)
            obj = FieldDefinition.objects.create(**simple)
        elif _same(obj, simple, simple.keys()):
            plan["fields"]["unchanged"].append(name)
        else:
            plan["fields"]["update"].append(name)
            for k, v in simple.items():
                setattr(obj, k, v)
            obj.save()
        obj.option_list = OptionList.objects.filter(code=ol).first() if ol else None
        obj.save(update_fields=["option_list"])
        obj.sections.set(Section.objects.filter(code__in=sections))
        obj.categories.set(Category.objects.filter(name__in=categories))
    for row in payload.get("layouts", []):
        obj = FormLayout.objects.filter(entity=row["entity"]).first()
        if obj is None:
            plan["layouts"]["create"].append(row["entity"])
            FormLayout.objects.create(entity=row["entity"], groups=row.get("groups", []))
        elif obj.groups == row.get("groups"):
            plan["layouts"]["unchanged"].append(row["entity"])
        else:
            plan["layouts"]["update"].append(row["entity"])
            obj.groups = row.get("groups", [])
            obj.save()
    for row in payload.get("modules", []):
        obj = CustomModule.objects.filter(code=row["code"]).first()
        if obj is None:
            plan["modules"]["create"].append(row["name"])
            CustomModule.objects.create(**row)
        elif _same(obj, row, row.keys()):
            plan["modules"]["unchanged"].append(row["name"])
        else:
            plan["modules"]["update"].append(row["name"])
            CustomModule.objects.filter(pk=obj.pk).update(**row)
    for row in payload.get("automations", []):
        row = dict(row)
        module = CustomModule.objects.filter(code=row.pop("module")).first() if row.get("module") else None
        row.pop("module", None)
        obj = AutomationRule.objects.filter(name=row["name"]).first()
        if obj is None:
            plan["automations"]["create"].append(row["name"])
            AutomationRule.objects.create(module=module, created_by=user, **row)
        elif _same(obj, row, row.keys()) and obj.module_id == getattr(module, "pk", None):
            plan["automations"]["unchanged"].append(row["name"])
        else:
            plan["automations"]["update"].append(row["name"])
            AutomationRule.objects.filter(pk=obj.pk).update(module=module, **row)
    for row in payload.get("dashboards", []):
        row = dict(row)
        roles = row.pop("roles", [])
        obj = DashboardDefinition.objects.filter(name=row["name"], owner__isnull=True).first()
        if obj is None:
            plan["dashboards"]["create"].append(row["name"])
            obj = DashboardDefinition.objects.create(**row)
        elif _same(obj, row, row.keys()):
            plan["dashboards"]["unchanged"].append(row["name"])
        else:
            plan["dashboards"]["update"].append(row["name"])
            DashboardDefinition.objects.filter(pk=obj.pk).update(**row)
        obj.roles.set(Role.objects.filter(code__in=roles))
    for row in payload.get("reports", []):
        obj = ReportDefinition.objects.filter(code=row["code"]).first()
        if obj is None:
            plan["reports"]["create"].append(row["name"])
            ReportDefinition.objects.create(**row)
        elif _same(obj, row, row.keys()):
            plan["reports"]["unchanged"].append(row["name"])
        else:
            plan["reports"]["update"].append(row["name"])
            ReportDefinition.objects.filter(pk=obj.pk).update(**row)
    for key, value in (payload.get("settings") or {}).items():
        if key not in ("terminology", "modules", "theme", "webhook_allowlist"):
            continue
        if SystemSetting.get(key) == value:
            plan["settings"]["unchanged"].append(key)
        else:
            plan["settings"]["update"].append(key)
            SystemSetting.put(key, value, user)
            record("setting", key, value, user, reason or "Importación de configuración", "import")
    if apply:
        transaction.savepoint_commit(sid)
    else:
        transaction.savepoint_rollback(sid)
    return plan


class ConfigExportView(APIView):
    perm_map = {"GET": MANAGE}
    session_only = True

    def get(self, request):
        audit("export", request=request, entity="configuration", detail="Exportación de la personalización")
        return Response(export_config())


class ConfigImportView(APIView):
    perm_map = {"POST": MANAGE}
    session_only = True

    def post(self, request):
        apply = bool(request.data.get("apply"))
        reason = str(request.data.get("reason", ""))
        if apply and not reason.strip():
            raise BusinessError("Indique el motivo de la importación.")
        try:
            plan = import_config(request.data.get("data"), request.user, apply=apply, reason=reason)
        except (KeyError, TypeError, ValueError) as e:
            raise BusinessError(f"El archivo tiene un formato inesperado ({e}).")
        if apply:
            audit("config_import", request=request, entity="configuration", detail=reason,
                  changes={k: [None, {a: len(v) for a, v in p.items()}] for k, p in plan.items()})
        return Response({"applied": apply, "plan": plan})
