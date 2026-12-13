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

    def get_path(self, obj):
        return " / ".join(n.name for n in obj.chain())

    def validate(self, attrs):
        node = self.instance or StorageNode()
        parent = attrs.get("parent", getattr(self.instance, "parent", None))
        services.check_node_parent(node, parent)
        return attrs


def _temp_range(attrs, instance):
    lo = attrs.get("temp_min", getattr(instance, "temp_min", None))
    hi = attrs.get("temp_max", getattr(instance, "temp_max", None))
    if lo is not None and hi is not None and lo > hi:
        raise serializers.ValidationError({"temp_max": "La temperatura máxima debe ser mayor o igual que la mínima."})


class StorageEquipmentSerializer(serializers.ModelSerializer):
    type_label = serializers.CharField(source="get_equipment_type_display", read_only=True)
    status_label = serializers.CharField(source="get_status_display", read_only=True)
    section_name = serializers.CharField(source="section.name", read_only=True, default=None)
    node_path = serializers.SerializerMethodField()

    class Meta:
        model = StorageEquipment
        fields = ["id", "uid", "code", "name", "equipment_type", "type_label", "type_detail", "manufacturer", "model",
                  "serial_number", "node", "node_path", "section", "section_name", "location_detail", "temperature_label",
                  "temp_min", "temp_max", "status", "status_label", "notes", "is_active", "created_at"]

    def get_node_path(self, obj):
        return " / ".join(n.name for n in obj.node.chain()) if obj.node_id else ""

    def validate(self, attrs):
        _temp_range(attrs, self.instance)
        section = attrs.get("section")
        user = self.context["request"].user
        if section is not None:
            services.check_section(user, section.id, f"la sección {section.name}")
        if self.instance is not None:
            services.check_equipment(user, self.instance)
        return attrs


class StorageCompartmentSerializer(serializers.ModelSerializer):
    kind_label = serializers.CharField(source="get_kind_display", read_only=True)
    path = serializers.SerializerMethodField()

    class Meta:
        model = StorageCompartment
        fields = ["id", "uid", "equipment", "parent", "code", "name", "kind", "kind_label", "position", "notes",
                  "temperature_label", "temp_min", "temp_max", "is_active", "path"]

    def get_path(self, obj):
        return " / ".join(c.name for c in obj.chain())

    def validate(self, attrs):
        _temp_range(attrs, self.instance)
        equipment = attrs.get("equipment", getattr(self.instance, "equipment", None))
        if self.instance is not None and "equipment" in attrs and attrs["equipment"].id != self.instance.equipment_id:
            raise serializers.ValidationError({"equipment": "Una división no cambia de equipo. Cree una nueva."})
        parent = attrs.get("parent", getattr(self.instance, "parent", None))
        services.check_compartment_parent(self.instance or StorageCompartment(), parent, equipment)
        services.check_equipment(self.context["request"].user, equipment)
        return attrs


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
