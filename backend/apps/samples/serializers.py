from rest_framework import serializers

from apps.core.exceptions import BusinessError

from . import services
from .geometry import FILLS, NAMINGS
from .models import (ContainerType, Rack, RackTemplate, RetentionPolicy, Sample, SampleType, StorageCompartment,
                     StorageEquipment, StorageNode)


class SampleTypeSerializer(serializers.ModelSerializer):
    class Meta:
        model = SampleType
        fields = ["id", "code", "name", "temp_min", "temp_max", "color", "position", "is_active"]


class ContainerTypeSerializer(serializers.ModelSerializer):
    class Meta:
        model = ContainerType
        fields = ["id", "code", "name", "volume_ml", "diameter_mm", "position", "is_active"]


class StorageNodeSerializer(serializers.ModelSerializer):
    kind_label = serializers.CharField(source="get_kind_display", read_only=True)
    section_name = serializers.CharField(source="section.name", read_only=True, default=None)
    path = serializers.SerializerMethodField()

    class Meta:
        model = StorageNode
        fields = ["id", "uid", "code", "name", "kind", "kind_label", "parent", "section", "section_name", "position", "notes",
                  "is_active", "path"]
        read_only_fields = ["section"]  # 1.7.0: la infraestructura física es independiente de las secciones

    def get_path(self, obj):
        return " / ".join(n.name for n in obj.chain())

    def validate(self, attrs):
        from apps.organization import services as org

        node = self.instance or StorageNode()
        parent = attrs.get("parent", getattr(self.instance, "parent", None))
        services.check_node_parent(node, parent)
        if self.instance is not None and attrs.get("is_active") is False and self.instance.is_active:
            _require(self, "organization.deactivate", "desactivar niveles de la infraestructura")
            org.check_node_can_deactivate(self.instance)
        return attrs


def _temp_range(attrs, instance):
    lo = attrs.get("temp_min", getattr(instance, "temp_min", None))
    hi = attrs.get("temp_max", getattr(instance, "temp_max", None))
    if lo is not None and hi is not None and lo > hi:
        raise serializers.ValidationError({"temp_max": "La temperatura máxima debe ser mayor o igual que la mínima."})


RESTRICTION_FIELDS = ("usage_mode", "sections", "purpose", "temp_min", "temp_max", "temperature_label", "conditions")


def _require(serializer, code, what):
    user = serializer.context["request"].user
    if not user.has_code(code):
        raise serializers.ValidationError({"detail": f"No tiene permiso para {what}."})


def _restrictions_changed(serializer, attrs):
    inst = serializer.instance
    for f in RESTRICTION_FIELDS:
        if f not in attrs:
            continue
        if inst is None:
            continue
        old = set(inst.sections.values_list("id", flat=True)) if f == "sections" else getattr(inst, f)
        new = {s.pk for s in attrs[f]} if f == "sections" else attrs[f]
        if old != new:
            return True
    return False


class StorageEquipmentSerializer(serializers.ModelSerializer):
    """Unidad de almacenamiento (1.7.0). `section` es el dato heredado de 1.6.0: al escribirlo se traduce a
    modalidad exclusiva; la fuente de verdad es `usage_mode` + `sections`."""

    type_label = serializers.SerializerMethodField()
    status_label = serializers.CharField(source="get_status_display", read_only=True)
    section_name = serializers.CharField(source="section.name", read_only=True, default=None)
    usage_label = serializers.CharField(source="get_usage_mode_display", read_only=True)
    purpose_label = serializers.CharField(source="get_purpose_display", read_only=True)
    section_names = serializers.SerializerMethodField()
    node_path = serializers.SerializerMethodField()
    physical_path = serializers.SerializerMethodField()
    location_id = serializers.SerializerMethodField()

    class Meta:
        model = StorageEquipment
        fields = ["id", "uid", "code", "name", "equipment_type", "type_label", "type_detail", "manufacturer", "model",
                  "serial_number", "node", "node_path", "physical_path", "section", "section_name", "location_detail",
                  "temperature_label", "temp_min", "temp_max", "status", "status_label", "notes", "is_active",
                  "created_at", "supply_role", "usage_mode", "usage_label", "sections", "section_names", "purpose", "purpose_label",
                  "responsibles", "conditions", "description", "barcode", "position", "location_id"]
        extra_kwargs = {"sections": {"required": False}, "responsibles": {"required": False},
                        "barcode": {"required": False, "allow_null": True, "allow_blank": True}}

    def get_type_label(self, obj):
        return obj.type_detail if obj.equipment_type == "other" and obj.type_detail else obj.get_equipment_type_display()

    def get_section_names(self, obj):
        return [s.name for s in obj.sections.all()]

    def get_node_path(self, obj):
        return " / ".join(n.name for n in obj.node.chain()) if obj.node_id else ""

    def get_physical_path(self, obj):
        from apps.organization.services import physical_path

        return physical_path(obj)["text"]

    def get_location_id(self, obj):
        loc = obj.stock_locations.filter(compartment__isnull=True).first()
        return loc.id if loc else None

    def validate_barcode(self, value):
        return value or None

    def validate(self, attrs):
        from apps.organization import rules as R
        from apps.organization import services as org
        from apps.samples.models import PURPOSE_KINDS, UsageMode

        _temp_range(attrs, self.instance)
        inst = self.instance
        user = self.context["request"].user
        old_role = inst.supply_role if inst else "independent"
        role = attrs.get("supply_role", old_role)
        if old_role != role:
            _require(self, "organization.restrictions_manage", "cambiar la función de abastecimiento")
            if inst:
                from apps.inventory.models import SupplyPolicy
                from django.db.models import Q
                linked = SupplyPolicy.objects.filter(Q(source__storage_unit=inst) | Q(destination__storage_unit=inst))
                if linked.filter(enabled=True).exists() or linked.filter(orders__state="open").exists():
                    raise serializers.ValidationError("Cierre las reposiciones y desactive las reglas de esta unidad primero.")
        if role != "independent" and "reagents" not in PURPOSE_KINDS[attrs.get("purpose", inst.purpose if inst else "both")]:
            raise serializers.ValidationError("Una bodega de abastecimiento debe admitir reactivos e insumos.")
        # Compatibilidad 1.6.0: `section` sin `usage_mode` = uso exclusivo de esa sección (o general si se vacía).
        if "section" in attrs and "usage_mode" not in attrs and "sections" not in attrs:
            section = attrs["section"]
            attrs["usage_mode"] = UsageMode.EXCLUSIVE if section else UsageMode.GENERAL
            attrs["sections"] = [section] if section else []
        mode = attrs.get("usage_mode", inst.usage_mode if inst else UsageMode.GENERAL)
        sections = attrs["sections"] if "sections" in attrs else (list(inst.sections.all()) if inst else [])
        if mode == UsageMode.GENERAL:
            if "usage_mode" in attrs or "sections" in attrs:
                attrs["sections"] = sections = []
        try:
            R.validate_usage(mode, sections, label="Una unidad")
        except BusinessError as exc:
            raise serializers.ValidationError({"sections": exc.message})
        attrs["section"] = sections[0] if mode == UsageMode.EXCLUSIVE and sections else None
        for s in sections:
            services.check_section(user, s.id, f"la sección {s.name}")
        if inst is not None:
            services.check_equipment(user, inst)
            if _restrictions_changed(self, attrs):
                _require(self, "organization.restrictions_manage", "modificar las restricciones de almacenamiento")
            if "purpose" in attrs and attrs["purpose"] != inst.purpose:
                org.check_purpose_change(inst, None, PURPOSE_KINDS[attrs["purpose"]])
            deactivating = (attrs.get("is_active") is False and inst.is_active) or (
                attrs.get("status") == StorageEquipment.Status.RETIRED and inst.status != StorageEquipment.Status.RETIRED)
            if deactivating:
                _require(self, "organization.deactivate", "desactivar unidades de almacenamiento")
                org.check_can_deactivate(inst)
        return attrs

    def _after_save(self, unit):
        from apps.organization import services as org

        org.sync_unit(unit)
        return unit

    def create(self, validated_data):
        return self._after_save(super().create(validated_data))

    def update(self, instance, validated_data):
        return self._after_save(super().update(instance, validated_data))


class StorageCompartmentSerializer(serializers.ModelSerializer):
    kind_label = serializers.SerializerMethodField()
    path = serializers.SerializerMethodField()
    physical_path = serializers.SerializerMethodField()
    effective = serializers.SerializerMethodField()
    section_names = serializers.SerializerMethodField()
    location_id = serializers.SerializerMethodField()

    class Meta:
        model = StorageCompartment
        fields = ["id", "uid", "equipment", "parent", "code", "name", "kind", "kind_label", "kind_detail", "position",
                  "notes", "temperature_label", "temp_min", "temp_max", "is_active", "path", "physical_path",
                  "description", "usage_mode", "sections", "section_names", "purpose", "conditions", "capacity",
                  "capacity_unit", "barcode", "effective", "location_id"]
        extra_kwargs = {"sections": {"required": False},
                        "barcode": {"required": False, "allow_null": True, "allow_blank": True}}

    def get_kind_label(self, obj):
        return obj.kind_detail or obj.get_kind_display()

    def get_path(self, obj):
        return " / ".join(c.name for c in obj.chain())

    def get_physical_path(self, obj):
        from apps.organization.services import physical_path

        return physical_path(obj.equipment, obj)["text"]

    def get_section_names(self, obj):
        return [s.name for s in obj.sections.all()]

    def get_location_id(self, obj):
        loc = getattr(obj, "stock_location", None)
        return loc.id if loc else None

    def get_effective(self, obj):
        """Restricciones efectivas tras heredar de la unidad y de las divisiones superiores."""
        from apps.organization import rules as R

        r = R.effective(obj.equipment, obj)
        return {"usage_mode": r.mode.value, "usage_label": r.mode.label,
                "sections": sorted(r.sections) if r.sections is not None else None, "kinds": sorted(r.kinds),
                "temp_min": r.temp_min, "temp_max": r.temp_max, "temperature": r.temp_label, "active": r.active}

    def validate_barcode(self, value):
        return value or None

    def validate(self, attrs):
        from apps.organization import rules as R
        from apps.organization import services as org
        from apps.samples.models import INHERIT, PURPOSE_KINDS

        _temp_range(attrs, self.instance)
        inst = self.instance
        equipment = attrs.get("equipment", getattr(inst, "equipment", None))
        if inst is not None and "equipment" in attrs and attrs["equipment"].id != inst.equipment_id:
            raise serializers.ValidationError({"equipment": "Una división no cambia de equipo. Cree una nueva."})
        parent = attrs.get("parent", getattr(inst, "parent", None))
        services.check_compartment_parent(inst or StorageCompartment(), parent, equipment)
        services.check_equipment(self.context["request"].user, equipment)
        mode = attrs.get("usage_mode", inst.usage_mode if inst else INHERIT)
        sections = attrs["sections"] if "sections" in attrs else (list(inst.sections.all()) if inst else [])
        if mode in (INHERIT, "general") and ("usage_mode" in attrs or "sections" in attrs):
            attrs["sections"] = sections = []
        purpose = attrs.get("purpose", inst.purpose if inst else INHERIT)
        try:
            R.validate_compartment_restrictions(equipment, parent, mode, sections, purpose)
        except BusinessError as exc:
            raise serializers.ValidationError({"usage_mode": exc.message})
        if inst is not None:
            if _restrictions_changed(self, attrs):
                _require(self, "organization.restrictions_manage", "modificar las restricciones de almacenamiento")
            if "purpose" in attrs and attrs["purpose"] != inst.purpose:
                upper = R.parent_rules(equipment, parent)
                kinds = upper.kinds if purpose == INHERIT else upper.kinds & frozenset(PURPOSE_KINDS[purpose])
                org.check_purpose_change(equipment, inst, kinds)
            if attrs.get("is_active") is False and inst.is_active:
                _require(self, "organization.deactivate", "desactivar compartimentos")
                org.check_can_deactivate(equipment, inst)
        elif mode != INHERIT or purpose != INHERIT:
            if not self.context["request"].user.has_code("organization.restrictions_manage") and \
                    not self.context["request"].user.has_code("samples.equipment_manage"):
                raise serializers.ValidationError({"detail": "No tiene permiso para definir restricciones de almacenamiento."})
        return attrs

    def _after_save(self, comp):
        from apps.organization import services as org

        org.sync_compartment(comp)
        return comp

    def create(self, validated_data):
        return self._after_save(super().create(validated_data))

    def update(self, instance, validated_data):
        return self._after_save(super().update(instance, validated_data))


class RackTemplateSerializer(serializers.ModelSerializer):
    container_type_name = serializers.CharField(source="container_type.name", read_only=True, default=None)
    capacity = serializers.SerializerMethodField()
    rack_count = serializers.IntegerField(read_only=True, default=0)

    class Meta:
        model = RackTemplate
        fields = ["id", "name", "rack_type", "rows", "cols", "shape", "orientation", "container_type", "container_type_name",
                  "tube_volume_ml", "tube_diameter_mm", "width_mm", "depth_mm", "height_mm", "spacing_mm", "color",
                  "naming", "row_prefix", "col_prefix", "separator", "seq_digits", "fill_order", "disabled_positions",
                  "notes", "version", "is_active", "capacity", "rack_count", "created_at", "updated_at"]
        read_only_fields = ["version"]

    def get_capacity(self, obj):
        return obj.rows * obj.cols - len(obj.disabled_positions or [])

    def validate_naming(self, v):
        if v not in NAMINGS:
            raise serializers.ValidationError("Nomenclatura no válida.")
        return v

    def validate_fill_order(self, v):
        if v not in FILLS:
            raise serializers.ValidationError("Orden de llenado no válido.")
        return v

    def validate_disabled_positions(self, v):
        try:
            pairs = sorted({(int(r), int(c)) for r, c in (v or [])})
        except (TypeError, ValueError):
            raise serializers.ValidationError("Formato de posiciones deshabilitadas no válido.")
        return [list(p) for p in pairs]


class RetentionPolicySerializer(serializers.ModelSerializer):
    sample_type_name = serializers.CharField(source="sample_type.name", read_only=True, default=None)
    section_name = serializers.CharField(source="section.name", read_only=True, default=None)
    container_type_name = serializers.CharField(source="container_type.name", read_only=True, default=None)

    class Meta:
        model = RetentionPolicy
        fields = ["id", "name", "sample_type", "sample_type_name", "section", "section_name", "container_type",
                  "container_type_name", "temperature_label", "days", "warn_days", "is_active", "notes"]


def rack_row(rack, counts):
    loc = services.rack_location(rack)
    return {
        "id": rack.id, "uid": str(rack.uid), "display_name": rack.display_name, "barcode": rack.barcode,
        "section": rack.section_id, "section_name": rack.section.name, "created_date": rack.created_date,
        "sequence_number": rack.sequence_number, "rows": rack.rows, "cols": rack.cols,
        "template": rack.template_id, "template_name": rack.template.name if rack.template_id else None,
        "template_version": rack.template_version.version if rack.template_version_id else None,
        "container_type": rack.container_type_id, "container_type_name": rack.container_type.name if rack.container_type_id else None,
        "equipment": rack.equipment_id, "compartment": rack.compartment_id, "location": loc,
        "temperature": loc["temperature"], "state": rack.state, "state_label": rack.get_state_display(),
        "fill_mode": rack.fill_mode, "fill_mode_label": rack.get_fill_mode_display(), "notes": rack.notes,
        "temperature_label": rack.temperature_label, "temp_min": rack.temp_min, "temp_max": rack.temp_max,
        "locked": bool(rack.locked_by_id), "summary": services.rack_summary(rack, counts[rack.id]),
        "color": (rack.geometry or {}).get("color") or "", "created_at": rack.created_at,
    }


class RackCreateSerializer(serializers.Serializer):
    section = serializers.IntegerField()
    template = serializers.PrimaryKeyRelatedField(queryset=RackTemplate.objects.all())
    container_type = serializers.PrimaryKeyRelatedField(queryset=ContainerType.objects.filter(is_active=True), required=False, allow_null=True)
    equipment = serializers.PrimaryKeyRelatedField(queryset=StorageEquipment.objects.all(), required=False, allow_null=True)
    compartment = serializers.PrimaryKeyRelatedField(queryset=StorageCompartment.objects.all(), required=False, allow_null=True)
    temperature_label = serializers.CharField(required=False, allow_blank=True, max_length=40)
    temp_min = serializers.DecimalField(max_digits=6, decimal_places=1, required=False, allow_null=True)
    temp_max = serializers.DecimalField(max_digits=6, decimal_places=1, required=False, allow_null=True)
    fill_mode = serializers.ChoiceField(choices=Rack.FillMode.choices, required=False)
    notes = serializers.CharField(required=False, allow_blank=True)


class SampleRegisterSerializer(serializers.Serializer):
    barcode = serializers.CharField(max_length=80)
    section = serializers.IntegerField()
    sample_type = serializers.PrimaryKeyRelatedField(queryset=SampleType.objects.filter(is_active=True), required=False, allow_null=True)
    container_type = serializers.PrimaryKeyRelatedField(queryset=ContainerType.objects.filter(is_active=True), required=False, allow_null=True)
    external_code = serializers.CharField(required=False, allow_blank=True, max_length=80)
    volume_ml = serializers.DecimalField(max_digits=8, decimal_places=3, required=False, allow_null=True)
    received_date = serializers.DateField(required=False, allow_null=True)
    notes = serializers.CharField(required=False, allow_blank=True)
    parent = serializers.PrimaryKeyRelatedField(queryset=Sample.objects.all(), required=False, allow_null=True)


class SampleUpdateSerializer(serializers.Serializer):
    external_code = serializers.CharField(required=False, allow_blank=True, max_length=80)
    sample_type = serializers.PrimaryKeyRelatedField(queryset=SampleType.objects.all(), required=False, allow_null=True)
    container_type = serializers.PrimaryKeyRelatedField(queryset=ContainerType.objects.all(), required=False, allow_null=True)
    volume_ml = serializers.DecimalField(max_digits=8, decimal_places=3, required=False, allow_null=True)
    received_date = serializers.DateField(required=False, allow_null=True)
    notes = serializers.CharField(required=False, allow_blank=True)
    reason = serializers.CharField(required=False, allow_blank=True, max_length=300)


def sample_row(s, with_location=True):
    out = {
        "id": s.id, "uid": str(s.uid), "barcode": s.barcode, "external_code": s.external_code,
        "parent": s.parent_id, "parent_barcode": s.parent.barcode if s.parent_id else None,
        "sample_type": s.sample_type_id, "sample_type_name": s.sample_type.name if s.sample_type_id else "",
        "container_type": s.container_type_id, "container_type_name": s.container_type.name if s.container_type_id else "",
        "volume_ml": s.volume_ml, "section": s.section_id, "section_name": s.section.name,
        "received_date": s.received_date, "stored_at": s.stored_at, "discard_due": s.discard_due, "on_hold": s.on_hold,
        "retention_policy": s.retention_policy_id, "retention_policy_name": s.retention_policy.name if s.retention_policy_id else None,
        "status": s.status, "status_label": s.get_status_display(), "notes": s.notes,
        "created_by": s.created_by.username if s.created_by_id else None, "created_at": s.created_at,
        "rack": s.position.rack_id if s.position_id else None, "position": s.position.label if s.position_id else None,
    }
    if with_location:
        loc = services.sample_location(s)
        out["location"] = loc
        out["last_known_location"] = None if loc else services.last_known_location(s)
    return out


def event_row(e):
    return {"id": e.id, "sample": e.sample_id, "barcode": e.sample.barcode, "action": e.action, "action_label": e.get_action_display(),
            "user": e.user.username if e.user_id else None, "created_at": e.created_at, "from_location": e.from_location,
            "to_location": e.to_location, "reason": e.reason, "changes": e.changes,
            "session": e.session_id, "rack_movement": e.rack_movement_id, "disposal": e.disposal_id}


def rack_movement_row(m):
    return {"id": m.id, "rack": m.rack_id, "rack_name": m.rack.display_name, "action": m.action, "action_label": m.get_action_display(),
            "user": m.user.username if m.user_id else None, "created_at": m.created_at, "from_location": m.from_location,
            "to_location": m.to_location, "reason": m.reason, "sample_count": m.sample_count, "data": m.data}


def require(data, *keys):
    missing = [k for k in keys if data.get(k) in (None, "")]
    if missing:
        raise BusinessError("Faltan datos: " + ", ".join(missing) + ".")
