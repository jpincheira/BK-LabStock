from django.db import transaction
from django.db.models import Q
from django.shortcuts import get_object_or_404
from rest_framework import mixins, serializers, viewsets
from rest_framework.decorators import action
from rest_framework.response import Response

from apps.core.audit import audit
from apps.core.exceptions import BusinessError
from apps.core.models import Notification
from apps.inventory.models import StockBalance, OpenedReagent
from apps.samples.models import StorageEquipment, UsageMode, Sample
from apps.samples.services import check_equipment, visible_samples
from .models import TemperatureReading, TemperatureReview
from .rules import effective
from .services import scope_locations, scope_racks


def units(user):
    qs = StorageEquipment.objects.all()
    ids = user.section_ids()
    if ids is None:
        return qs
    return qs.filter(Q(usage_mode=UsageMode.GENERAL) | Q(sections__in=ids)).distinct()


class ReadingData(serializers.ModelSerializer):
    name = serializers.CharField(source="unit.name", read_only=True)
    operator = serializers.CharField(source="user.username", read_only=True)
    action = serializers.CharField(source="review.action", default="", read_only=True)
    reviewed_by = serializers.CharField(source="review.user.username", default="", read_only=True)
    reviewed_at = serializers.DateTimeField(source="review.created_at", default=None, read_only=True)

    class Meta:
        model = TemperatureReading
        fields = ["id", "unit", "name", "measured", "minimum", "maximum", "deviation", "notes", "operator",
                  "created_at", "action", "reviewed_by", "reviewed_at"]
        read_only_fields = ["minimum", "maximum", "deviation"]


def snapshot(unit):
    locations = scope_locations(unit)
    return {
        "stock": list(StockBalance.objects.filter(location__in=locations, quantity__gt=0)
                      .values_list("lot_id", "section_id")),
        "opened": list(OpenedReagent.objects.filter(location__in=locations, status="in_use")
                       .values_list("pk", "section_id")),
        "samples": list(Sample.objects.filter(position__rack__in=scope_racks(unit)).values_list("pk", flat=True)),
    }


class TemperatureViewSet(mixins.ListModelMixin, mixins.CreateModelMixin, viewsets.GenericViewSet):
    serializer_class = ReadingData
    session_only = True
    perm_map = {"list": "organization.view", "create": "organization.temperature_record",
                "resolve": "organization.units_manage", "affected": "organization.view"}
    filterset_fields = ["unit"]

    def get_queryset(self):
        qs = TemperatureReading.objects.filter(unit__in=units(self.request.user)).select_related(
            "unit", "user", "review__user")
        if self.request.query_params.get("open") == "1":
            qs = qs.filter(deviation=True, review__isnull=True)
        return qs

    @transaction.atomic
    def perform_create(self, serializer):
        unit = get_object_or_404(StorageEquipment.objects.select_for_update(),
                                 pk=serializer.validated_data["unit"].pk, is_active=True)
        check_equipment(self.request.user, unit)
        lo, hi = unit.temp_min, unit.temp_max
        if lo is None and hi is None:
            raise BusinessError("Configure al menos un límite de temperatura en la unidad.")
        value = serializer.validated_data["measured"]
        alarm = (lo is not None and value < lo) or (hi is not None and value > hi)
        row = serializer.save(unit=unit, user=self.request.user, minimum=lo, maximum=hi, deviation=alarm,
                              affected=snapshot(unit) if alarm else {})
        audit("temperature_read", request=self.request, obj=row, detail=f"{unit.code} · {value} °C")
        if alarm:
            rules = effective(unit)
            for user in unit.responsibles.filter(is_active=True):
                if user.has_code("organization.view") and rules.usable_by_user(user):
                    Notification.objects.create(user=user, kind="temperature_deviation", severity="critical",
                        title=f"Temperatura fuera de rango · {unit.code}", body=f"{value} °C. Requiere revisión.",
                        link=f"/temperaturas?unit={unit.pk}&open=1", dedupe_key=f"temperature:{row.pk}")

    @action(detail=True, methods=["post"])
    @transaction.atomic
    def resolve(self, request, pk=None):
        r = get_object_or_404(self.get_queryset().select_for_update(of=("self",)), pk=pk)
        detail = serializers.CharField(max_length=900).run_validation(request.data.get("action"))
        if not r.deviation or hasattr(r, "review"):
            raise BusinessError("La lectura no tiene una desviación pendiente.")
        review = TemperatureReview.objects.create(reading=r, user=request.user, action=detail)
        audit("temperature_review", request=request, obj=r, detail=f"Revisión #{review.pk}")
        return Response({"review": review.pk})

    @action(detail=True)
    def affected(self, request, pk=None):
        from apps.inventory.models import Lot
        from .rules import product_authorized_q
        user = request.user
        reading = self.get_object()
        result = {}
        ids = user.section_ids()
        if user.has_code("inventory.view"):
            pairs = reading.affected.get("stock", [])
            lots = Lot.objects.filter(pk__in=[pk for pk, sid in pairs if ids is None or sid is None or sid in ids])
            if ids is not None:
                lots = lots.filter(product_authorized_q(ids))
            result["lots"] = list(lots.values_list("product__name", "lot_number"))
            result["opened"] = list(OpenedReagent.objects.filter(pk__in=[
                pk for pk, sid in reading.affected.get("opened", []) if ids is None or sid in ids
            ]).values_list("code", flat=True))
        if user.has_code("samples.search"):
            from apps.samples import config
            if config.get()["enabled"]:
                result["samples"] = list(visible_samples(user).filter(pk__in=reading.affected.get("samples", []))
                                         .values_list("barcode", flat=True))
        audit("temperature_impact_view", request=request, obj=reading)
        return Response(result)
