import re

from rest_framework import serializers

from apps.accounts.models import Role
from apps.catalog.models import Category
from apps.core.models import OptionList, Section

from . import formula
from .fields import (ENTITY_LABELS, available_variables, can_read, choices, clean_values, entity_model, readable,
                     valid_entity)
from .models import (FIELD_TYPES, AutomationRule, ConfigVersion, CustomModule, CustomRecord, DashboardDefinition,
                     FieldDefinition, FormLayout, ReportDefinition, SavedView, Task)

KEY_RE = re.compile(r"^[a-z][a-z0-9_]{0,59}$")


def _check_formula(text, entity, own_key=None, what="La fórmula"):
    if not str(text or "").strip():
        return text
    try:
        used = formula.variables(text)
    except formula.FormulaError as e:
        raise serializers.ValidationError(f"{what} no es válida: {e}")
    known = {k.lower() for k in available_variables(entity)} | ({own_key.lower()} if own_key else set())
    unknown = sorted(v for v in used if v.lower() not in known)
    if unknown:
        raise serializers.ValidationError(f"{what} usa campos desconocidos: {', '.join(unknown)}.")
    return text


class FieldDefinitionSerializer(serializers.ModelSerializer):
    sections = serializers.PrimaryKeyRelatedField(many=True, queryset=Section.objects.all(), required=False)
    categories = serializers.PrimaryKeyRelatedField(many=True, queryset=Category.objects.all(), required=False)
    option_list = serializers.PrimaryKeyRelatedField(queryset=OptionList.objects.all(), required=False, allow_null=True)
    type_label = serializers.CharField(source="get_field_type_display", read_only=True)
    entity_label = serializers.SerializerMethodField()
    choices = serializers.SerializerMethodField()
    usage = serializers.SerializerMethodField()

    class Meta:
        model = FieldDefinition
        exclude = ["next_number"]
        read_only_fields = ["created_at", "updated_at"]

    def get_entity_label(self, obj):
        if obj.entity.startswith("mod:"):
            m = CustomModule.objects.filter(code=obj.entity[4:]).first()
            return f"Módulo: {m.name}" if m else obj.entity
        return ENTITY_LABELS.get(obj.entity, obj.entity)

    def get_choices(self, obj):
        return choices(obj) if obj.field_type in ("select", "multiselect", "radio") else []

    def get_usage(self, obj):
        if not self.context.get("with_usage"):
            return None
        return field_usage_count(obj)

    def validate_entity(self, value):
        if not valid_entity(value):
            raise serializers.ValidationError("Entidad no válida.")
        if self.instance and value != self.instance.entity:
            raise serializers.ValidationError("No se puede cambiar la entidad de un campo existente.")
        return value

    def validate_key(self, value):
        value = value.strip().lower()
        if not KEY_RE.match(value):
            raise serializers.ValidationError("Use minúsculas, números y guion bajo, comenzando con una letra.")
        if self.instance and value != self.instance.key and field_usage_count(self.instance):
            raise serializers.ValidationError("El campo ya tiene datos: no se puede cambiar su identificador interno.")
        return value

    def validate_options(self, value):
        out, seen = [], set()
        for o in value or []:
            if isinstance(o, str):
                o = {"value": o, "label": o}
            v = str(o.get("value", "")).strip()
            if not v:
                raise serializers.ValidationError("Cada opción necesita un valor.")
            if v in seen:
                raise serializers.ValidationError(f"Opción repetida: {v}.")
            seen.add(v)
            out.append({"value": v, "label": str(o.get("label") or v), **({"color": o["color"]} if o.get("color") else {})})
        return out

    def validate_validation(self, value):
        if value.get("regex"):
            try:
                re.compile(value["regex"])
            except re.error:
                raise serializers.ValidationError("La expresión regular no es válida.")
        return value

    def validate(self, attrs):
        entity = attrs.get("entity") or getattr(self.instance, "entity", None)
        key = attrs.get("key") or getattr(self.instance, "key", None)
        ftype = attrs.get("field_type") or getattr(self.instance, "field_type", None)
        if self.instance is None and FieldDefinition.objects.filter(entity=entity, key=key).exists():
            raise serializers.ValidationError({"key": "Ya existe un campo con este identificador en la entidad."})
        if self.instance and "field_type" in attrs and attrs["field_type"] != self.instance.field_type \
                and field_usage_count(self.instance):
            raise serializers.ValidationError({"field_type": "El campo ya tiene datos: cree un campo nuevo en lugar de "
                                                             "cambiar su tipo."})
        if ftype == "formula":
            if not (attrs.get("formula") or getattr(self.instance, "formula", "")).strip():
                raise serializers.ValidationError({"formula": "Un campo calculado necesita una fórmula."})
        for name, what in (("formula", "La fórmula"), ("visible_if", "La condición de visibilidad"),
                           ("required_if", "La condición de obligatoriedad")):
            if name in attrs:
                try:
                    _check_formula(attrs[name], entity, key, what)
                except serializers.ValidationError as e:
                    raise serializers.ValidationError({name: e.detail})
        if ftype in ("select", "multiselect", "radio") and not (attrs.get("options") or attrs.get("option_list")
                                                                 or getattr(self.instance, "options", None)
                                                                 or getattr(self.instance, "option_list_id", None)):
            raise serializers.ValidationError({"options": "Defina las opciones o elija una lista centralizada."})
        if ftype == "relation" and not (attrs.get("relation_entity") or getattr(self.instance, "relation_entity", "")):
            raise serializers.ValidationError({"relation_entity": "Indique con qué entidad se relaciona."})
        if attrs.get("relation_entity") and not valid_entity(attrs["relation_entity"]):
            raise serializers.ValidationError({"relation_entity": "Entidad no válida."})
        for p in ("read_perm", "edit_perm"):
            if attrs.get(p):
                from apps.accounts.permissions import all_permission_codes
                if attrs[p] not in all_permission_codes():
                    raise serializers.ValidationError({p: "Permiso desconocido."})
        return attrs


def field_usage_count(defn):
    model = entity_model(defn.entity)
    column = "data" if defn.entity.startswith("mod:") else "custom"
    qs = model.objects.filter(**{f"{column}__has_key": defn.key})
    if defn.entity.startswith("mod:"):
        qs = qs.filter(module__code=defn.entity[4:])
    return qs.count()


class FormLayoutSerializer(serializers.ModelSerializer):
    class Meta:
        model = FormLayout
        fields = ["entity", "groups", "updated_at"]

    def validate_groups(self, value):
        names = set()
        for g in value:
            if not isinstance(g, dict) or not str(g.get("name", "")).strip():
                raise serializers.ValidationError("Cada grupo necesita un nombre.")
            if g["name"] in names:
                raise serializers.ValidationError(f"Grupo repetido: {g['name']}.")
            names.add(g["name"])
            if g.get("kind", "section") not in ("section", "tab", "collapsible"):
                raise serializers.ValidationError("Tipo de grupo no válido.")
        return value


class CustomModuleSerializer(serializers.ModelSerializer):
    record_count = serializers.SerializerMethodField()
    can = serializers.SerializerMethodField()

    class Meta:
        model = CustomModule
        exclude = ["next_number"]
        read_only_fields = ["created_at"]

    def get_record_count(self, obj):
        return obj.records.filter(archived=False).count()

    def get_can(self, obj):
        request = self.context.get("request")
        user = getattr(request, "user", None)
        return {a: bool(user and user.has_code(obj.perm(a))) for a in ("view", "manage", "approve")}

    def validate_code(self, value):
        value = value.strip().lower()
        if not KEY_RE.match(value.replace("-", "_")):
            raise serializers.ValidationError("Use minúsculas, números y guion bajo.")
        if self.instance and value != self.instance.code and self.instance.records.exists():
            raise serializers.ValidationError("El módulo ya tiene registros: no se puede cambiar su código.")
        return value

    def validate(self, attrs):
        statuses = attrs.get("statuses", getattr(self.instance, "statuses", []) or [])
        keys = [s.get("key") for s in statuses]
        if any(not k for k in keys) or len(keys) != len(set(keys)):
            raise serializers.ValidationError({"statuses": "Cada estado necesita una clave única."})
        if sum(1 for s in statuses if s.get("initial")) > 1:
            raise serializers.ValidationError({"statuses": "Solo un estado puede ser el inicial."})
        for t in attrs.get("transitions", getattr(self.instance, "transitions", []) or []):
            if t.get("from") not in keys + ["*"] or t.get("to") not in keys:
                raise serializers.ValidationError({"transitions": f"Transición con estados inexistentes: {t.get('from')} → {t.get('to')}."})
            if t.get("perm", "manage") not in ("view", "manage", "approve"):
                raise serializers.ValidationError({"transitions": "Permiso de transición no válido."})
        if self.instance and "statuses" in attrs:
            removed = set(s["key"] for s in self.instance.statuses or []) - set(keys)
            used = self.instance.records.filter(status__in=removed).count() if removed else 0
            if used:
                raise serializers.ValidationError({"statuses": f"Hay {used} registro(s) en estados que intenta eliminar."})
        return attrs


class CustomRecordSerializer(serializers.ModelSerializer):
    section_name = serializers.CharField(source="section.name", read_only=True, default=None)
    status_label = serializers.SerializerMethodField()
    created_by_name = serializers.CharField(source="created_by.username", read_only=True)
    updated_by_name = serializers.CharField(source="updated_by.username", read_only=True, default=None)
    history = serializers.SerializerMethodField()
    transitions = serializers.SerializerMethodField()
    module = serializers.SlugRelatedField(slug_field="code", read_only=True)

    class Meta:
        model = CustomRecord
        fields = ["id", "module", "number", "section", "section_name", "status", "status_label", "data", "archived",
                  "created_by_name", "updated_by_name", "created_at", "updated_at", "history", "transitions"]
        read_only_fields = ["number", "status", "created_at", "updated_at"]

    def get_status_label(self, obj):
        return {s["key"]: s.get("label", s["key"]) for s in obj.module.statuses or []}.get(obj.status, obj.status)

    def get_history(self, obj):
        return (obj.data or {}).get("_history", []) if self.context.get("detail") else None

    def get_transitions(self, obj):
        from .workflow import available_transitions
        request = self.context.get("request")
        if not request or not self.context.get("detail"):
            return None
        return [{"to": t["to"], "label": t.get("label") or t["to"], "require_comment": bool(t.get("require_comment"))}
                for t in available_transitions(obj, request.user)]

    def to_representation(self, instance):
        data = super().to_representation(instance)
        request = self.context.get("request")
        values = {k: v for k, v in (data.get("data") or {}).items() if not k.startswith("_")}
        data["data"] = readable(instance.module.entity, values, getattr(request, "user", None))
        return data

    def validate(self, attrs):
        module = self.context["module"]
        request = self.context.get("request")
        section = attrs.get("section", getattr(self.instance, "section", None))
        if module.section_scoped and section is None:
            raise serializers.ValidationError({"section": "Seleccione la sección."})
        if section is not None and request and not request.user.can_access_section(section.pk):
            raise serializers.ValidationError({"section": "No tiene acceso a esa sección."})
        if "data" in attrs or self.instance is None:
            incoming = {k: v for k, v in (attrs.get("data") or {}).items() if not k.startswith("_")}
            try:
                cleaned = clean_values(module.entity, incoming, instance=self.instance,
                                       user=getattr(request, "user", None), section_id=getattr(section, "pk", None),
                                       partial=self.partial)
            except serializers.ValidationError as e:
                detail = e.detail.get("custom") if isinstance(e.detail, dict) else e.detail
                raise serializers.ValidationError({"data": detail})
            if self.instance is not None and "_history" in (self.instance.data or {}):
                cleaned["_history"] = self.instance.data["_history"]
            attrs["data"] = cleaned
        return attrs


class AutomationRuleSerializer(serializers.ModelSerializer):
    event_label = serializers.CharField(source="get_event_display", read_only=True)
    module = serializers.SlugRelatedField(slug_field="code", queryset=CustomModule.objects.all(), required=False, allow_null=True)
    last_run = serializers.SerializerMethodField()

    class Meta:
        model = AutomationRule
        exclude = ["created_by"]
        read_only_fields = ["created_at"]

    def get_last_run(self, obj):
        e = obj.executions.first()
        return {"status": e.status, "at": e.created_at, "detail": e.detail} if e else None

    def validate_actions(self, value):
        from .automation import ACTIONS
        if not value:
            raise serializers.ValidationError("Agregue al menos una acción.")
        for a in value:
            t = a.get("type")
            if t not in ACTIONS:
                raise serializers.ValidationError(f"Acción no válida: {t}.")
            if t == "webhook" and not str(a.get("url", "")).startswith(("http://", "https://")):
                raise serializers.ValidationError("El webhook necesita una URL http(s).")
            if t == "set_status" and not a.get("status"):
                raise serializers.ValidationError("Indique el estado de destino.")
            if t == "set_field" and not a.get("field"):
                raise serializers.ValidationError("Indique el campo a modificar.")
        return value

    def validate_condition(self, value):
        if value.strip():
            try:
                formula.compile_formula(value)
            except formula.FormulaError as e:
                raise serializers.ValidationError(f"Condición inválida: {e}")
        return value


class TaskSerializer(serializers.ModelSerializer):
    assignee_name = serializers.CharField(source="assignee.username", read_only=True, default=None)
    role_name = serializers.CharField(source="role.name", read_only=True, default=None)
    done_by_name = serializers.CharField(source="done_by.username", read_only=True, default=None)
    role = serializers.SlugRelatedField(slug_field="code", queryset=Role.objects.all(), required=False, allow_null=True)

    class Meta:
        model = Task
        fields = ["id", "title", "detail", "link", "assignee", "assignee_name", "role", "role_name", "section", "due_date",
                  "done_at", "done_by_name", "source", "created_at"]
        read_only_fields = ["done_at", "source", "created_at"]


WIDGET_TYPES = {"kpi", "bar", "line", "pie", "table", "alerts", "expiring", "low_stock", "tasks", "text", "approvals"}


class DashboardSerializer(serializers.ModelSerializer):
    roles = serializers.SlugRelatedField(slug_field="code", many=True, queryset=Role.objects.all(), required=False)
    mine = serializers.SerializerMethodField()

    class Meta:
        model = DashboardDefinition
        fields = ["id", "name", "description", "widgets", "roles", "sections", "is_default", "mine", "owner",
                  "created_at", "updated_at"]
        read_only_fields = ["owner", "created_at", "updated_at"]

    def get_mine(self, obj):
        request = self.context.get("request")
        return bool(request and obj.owner_id == request.user.pk)

    def validate_widgets(self, value):
        for i, w in enumerate(value):
            if w.get("type") not in WIDGET_TYPES:
                raise serializers.ValidationError(f"Widget {i + 1}: tipo no válido.")
            w.setdefault("id", f"w{i + 1}")
        return value


class ReportDefinitionSerializer(serializers.ModelSerializer):
    class Meta:
        model = ReportDefinition
        fields = "__all__"
        read_only_fields = ["created_at", "updated_at"]

    def validate_code(self, value):
        from apps.reports.definitions import REPORTS
        value = value.strip().lower()
        if value in REPORTS:
            raise serializers.ValidationError("Ese código pertenece a un informe del sistema.")
        return value

    def validate(self, attrs):
        from . import builder
        request = self.context["request"]
        source = attrs.get("source") or getattr(self.instance, "source", "")
        src = builder.get_source(source)
        keys = {f["key"] for f in builder.source_fields(src, request.user)}
        for c in attrs.get("columns", []):
            if (c if isinstance(c, str) else c.get("field")) not in keys:
                raise serializers.ValidationError({"columns": f"Columna no disponible: {c}."})
        attrs["columns"] = [c if isinstance(c, str) else c["field"] for c in attrs.get("columns", getattr(self.instance, "columns", []))]
        if attrs.get("group_by") and attrs["group_by"] not in keys:
            raise serializers.ValidationError({"group_by": "Campo de agrupación no disponible."})
        if not attrs.get("perm") and not getattr(self.instance, "perm", ""):
            attrs["perm"] = "reports.view"
        return attrs


class SavedViewSerializer(serializers.ModelSerializer):
    roles = serializers.SlugRelatedField(slug_field="code", many=True, queryset=Role.objects.all(), required=False)
    mine = serializers.SerializerMethodField()

    class Meta:
        model = SavedView
        fields = ["id", "page", "name", "filters", "columns", "page_size", "shared", "roles", "is_default", "mine"]

    def get_mine(self, obj):
        request = self.context.get("request")
        return bool(request and obj.user_id == request.user.pk)


class ConfigVersionSerializer(serializers.ModelSerializer):
    username = serializers.CharField(source="user.username", read_only=True, default=None)

    class Meta:
        model = ConfigVersion
        fields = ["id", "kind", "object_key", "version", "action", "reason", "username", "created_at", "data"]
