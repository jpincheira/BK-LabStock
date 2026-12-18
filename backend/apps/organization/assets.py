import datetime

from django.db import transaction
from django.http import HttpResponse
from django.utils import timezone
from rest_framework import serializers, viewsets
from rest_framework.decorators import action
from rest_framework.response import Response

from apps.core.audit import audit
from apps.core.models import Section
from apps.inventory.labels import render
from apps.samples.services import check_section
from .models import Instrument, Intervention


class InstrumentData(serializers.ModelSerializer):
    section_name = serializers.CharField(source="section.name", read_only=True)
    section = serializers.PrimaryKeyRelatedField(queryset=Section.objects.filter(is_active=True))
    status_label = serializers.CharField(source="get_status_display", read_only=True)
    due = serializers.SerializerMethodField()

    class Meta:
        model = Instrument
        fields = "__all__"

    def validate(self, data):
        if "section" in data:
            check_section(self.context["request"].user, data["section"].id)
            if self.instance and self.instance.section_id != data["section"].id:
                raise serializers.ValidationError("La sección propietaria se conserva por trazabilidad.")
        start = data.get("installed", getattr(self.instance, "installed", None))
        end = data.get("warranty", getattr(self.instance, "warranty", None))
        if start and end and end < start:
            raise serializers.ValidationError("La garantía vence antes de la instalación.")
        return data

    def get_due(self, obj):
        deadlines = [x for x in (obj.maintenance_due, obj.calibration_due) if x]
        if obj.status == "retired" or not deadlines:
            return None
        return (min(deadlines) - timezone.localdate()).days


class InterventionData(serializers.ModelSerializer):
    operator = serializers.CharField(source="user.username", read_only=True)
    label = serializers.CharField(source="get_kind_display", read_only=True)

    class Meta:
        model = Intervention
        fields = ["id", "operator", "label", "kind", "date", "details", "provider", "cost_clp", "next_date"]

    def get_fields(self):
        fields = super().get_fields()
        if not self.context["request"].user.has_code("products.view_prices"):
            fields.pop("cost_clp")
        return fields

    def validate(self, data):
        if data["date"] > timezone.localdate():
            raise serializers.ValidationError("La intervención no puede ser futura.")
        if data["kind"] in ("maintenance", "calibration") and not data.get("next_date"):
            raise serializers.ValidationError("Indique la próxima fecha.")
        if data.get("next_date") and (data["next_date"] <= data["date"] or data["kind"] not in ("maintenance", "calibration")):
            raise serializers.ValidationError("La próxima fecha debe ser posterior y corresponder a mantención o calibración.")
        return data


class InstrumentViewSet(viewsets.ModelViewSet):
    session_only = True
    http_method_names = ["get", "post", "patch", "head", "options"]
    perm_map = {"list": "organization.view", "retrieve": "organization.view", "label": "organization.view",
                "create": "organization.units_manage", "partial_update": "organization.units_manage",
                "intervene": "organization.units_manage", "history": "organization.view"}
    serializer_class = InstrumentData
    filterset_fields = ["section", "status"]
    search_fields = ["code", "name", "brand", "model", "serial", "place"]

    def get_queryset(self):
        qs = Instrument.objects.select_related("section")
        ids = self.request.user.section_ids()
        if ids is not None:
            qs = qs.filter(section_id__in=ids)
        if self.action == "list" and self.request.query_params.get("due") == "1":
            from django.db.models import Q
            soon = timezone.localdate() + datetime.timedelta(days=30)
            qs = qs.exclude(status="retired").filter(Q(maintenance_due__lte=soon) | Q(calibration_due__lte=soon))
        return qs

    @transaction.atomic
    def perform_create(self, serializer):
        obj = serializer.save()
        audit("instrument_created", request=self.request, obj=obj)

    @transaction.atomic
    def perform_update(self, serializer):
        old = InstrumentData(serializer.instance).data
        obj = serializer.save()
        changes = {k: [old[k], v] for k, v in serializer.data.items() if k in old and old[k] != v}
        audit("instrument_updated", request=self.request, obj=obj, changes=changes)

    @action(detail=True)
    def history(self, request, pk=None):
        events = self.get_object().events.select_related("user")
        return Response(InterventionData(events, many=True, context={"request": request}).data)

    @action(detail=True, methods=["post"])
    @transaction.atomic
    def intervene(self, request, pk=None):
        obj = self.get_queryset().select_for_update(of=("self",)).get(pk=self.get_object().pk)
        ser = InterventionData(data=request.data, context={"request": request})
        ser.is_valid(raise_exception=True)
        row = ser.save(instrument=obj, user=request.user)
        if row.kind in ("maintenance", "calibration") and not obj.events.filter(kind=row.kind, date__gt=row.date).exists():
            field = row.kind + "_due"
            setattr(obj, field, row.next_date)
            obj.save(update_fields=[field])
        audit("instrument_service", request=request, obj=obj, detail=f"{row.get_kind_display()} · #{row.pk}")
        return Response(ser.data, status=201)

    @action(detail=True)
    def label(self, request, pk=None):
        obj = self.get_object()
        url = request.build_absolute_uri(f"/equipos?id={obj.pk}")
        data = {"name": obj.name, "code": url, "lines": [obj.code, obj.serial, obj.place]}
        return HttpResponse(render([data], width_mm=70, height_mm=32, style={"show_barcode": False}),
                            content_type="application/pdf")
