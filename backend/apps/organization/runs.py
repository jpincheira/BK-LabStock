"""Registro retrospectivo de relaciones. No realiza egresos ni interpreta resultados."""
from decimal import Decimal

from django.db import transaction
from django.db.models import Q
from django.utils import timezone
from rest_framework import mixins, serializers, viewsets
from rest_framework.exceptions import PermissionDenied

from apps.core.audit import audit
from apps.inventory.models import Lot, StockBalance
from apps.samples import config
from apps.samples.models import Sample
from apps.samples.services import check_section
from .models import LabRun, Instrument, RunLot, RunSample
from .rules import section_stock_q, product_authorized_q


class RunMaterial(serializers.Serializer):
    code = serializers.CharField(max_length=40)
    quantity = serializers.DecimalField(max_digits=14, decimal_places=4, min_value=Decimal("0.0001"))


class RunData(serializers.ModelSerializer):
    instrument = serializers.PrimaryKeyRelatedField(queryset=Instrument.objects.all())
    equipment = serializers.CharField(source="instrument.name", read_only=True)
    operator = serializers.CharField(source="user.username", read_only=True)
    sample_codes = serializers.ListField(child=serializers.CharField(max_length=80), write_only=True,
                                        min_length=1, max_length=2000)
    inputs = RunMaterial(many=True, write_only=True, allow_empty=False, max_length=150)
    outputs = serializers.IntegerField(min_value=1, max_value=1000000)

    class Meta:
        model = LabRun
        fields = ["id", "code", "performed_on", "equipment", "operator", "instrument", "sample_codes", "inputs",
                  "sheet", "outputs", "created_at"]
        extra_kwargs = {"sheet": {"write_only": True, "required": False, "allow_null": True}}

    def validate(self, data):
        user = self.context["request"].user
        section = data["instrument"].section_id
        check_section(user, section)
        if data["performed_on"] > timezone.localdate():
            raise serializers.ValidationError("La fecha de corrida no puede ser futura.")
        if data.get("sheet") and (not user.has_code("products.view_prices") or data["sheet"].section_id != section):
            raise PermissionDenied("La ficha de costos no está disponible para esta corrida.")
        codes = data["sample_codes"]
        lots = [x["code"] for x in data["inputs"]]
        if len(codes) != len(set(codes)) or len(lots) != len(set(lots)):
            raise serializers.ValidationError("Hay códigos repetidos. Consolide el consumo de cada lote.")
        return data

    def create(self, data):
        sid = data["instrument"].section_id
        codes, inputs = data.pop("sample_codes"), data.pop("inputs")
        samples = list(Sample.objects.select_for_update().filter(section_id=sid, barcode__in=codes)
                       .exclude(status=Sample.Status.DISCARDED).order_by("pk"))
        if len(samples) != len(codes):
            raise serializers.ValidationError("Revise las muestras activas y la sección del equipo.")
        balances = StockBalance.objects.filter(section_stock_q(sid)).values("lot_id")
        lots = {l.internal_code: l for l in Lot.objects.filter(
            product_authorized_q([sid]), id__in=balances, internal_code__in=[i["code"] for i in inputs]
        ).select_for_update().order_by("pk")}
        if len(lots) != len(inputs):
            raise serializers.ValidationError("Revise los códigos internos de lote y su sección.")
        if sheet := data.get("sheet"):
            data["sheet_snapshot"] = {"name": sheet.name, "reference": str(round(sheet.total / sheet.outputs, 2))}
        obj = LabRun.objects.create(section_id=sid, **data)
        RunSample.objects.bulk_create([RunSample(run=obj, sample=s, code=s.barcode) for s in samples])
        for entry in inputs:
            lot = lots[entry["code"]]
            RunLot.objects.create(run=obj, lot=lot, quantity=entry["quantity"], recorded_state=lot.quality_status,
                                  price_clp=lot.unit_price if lot.currency == "CLP" else None)
        return obj

    def to_representation(self, obj):
        out = super().to_representation(obj)
        out["samples"] = [s.code for s in obj.runsample_set.all()]
        links = list(obj.runlot_set.all())
        out["materials"] = [{"code": l.lot.internal_code, "product": l.lot.product.name, "lot": l.lot.lot_number,
                             "quantity": str(l.quantity), "unit": l.lot.product.unit.name,
                             "recorded_state": l.recorded_state, "current": l.lot.get_quality_status_display(),
                             "warning": l.lot.quality_status != Lot.Quality.APPROVED} for l in links]
        if self.context["request"].user.has_code("products.view_prices"):
            cost = None
            if links and all(l.price_clp is not None for l in links):
                cost = round(sum(l.price_clp * l.quantity for l in links) / obj.outputs, 2)
            out["direct_cost"] = cost
            out["reference"] = Decimal(obj.sheet_snapshot["reference"]) if obj.sheet_snapshot else None
            out["sheet_name"] = obj.sheet_snapshot["name"] if obj.sheet_snapshot else ""
        return out


class RunViewSet(mixins.ListModelMixin, mixins.RetrieveModelMixin, mixins.CreateModelMixin, viewsets.GenericViewSet):
    session_only = True
    perm_map = {"list": "samples.search", "retrieve": "samples.search", "create": "samples.register"}
    serializer_class = RunData

    def check_permissions(self, request):
        super().check_permissions(request)
        if not config.enabled() or not all(request.user.has_code(p) for p in ("inventory.view", "samples.search", "organization.view")):
            raise PermissionDenied()

    def get_queryset(self):
        qs = LabRun.objects.select_related("instrument", "user", "sheet").prefetch_related(
            "runsample_set", "runlot_set__lot__product__unit")
        ids = self.request.user.section_ids()
        if ids is not None:
            qs = qs.filter(section_id__in=ids)
        term = self.request.query_params.get("search", "").strip()
        if term:
            qs = qs.filter(Q(code__icontains=term) | Q(runsample__code=term) | Q(instrument__code__iexact=term)
                           | Q(lots__lot_number__iexact=term) | Q(lots__internal_code__iexact=term)).distinct()
        return qs

    @transaction.atomic
    def perform_create(self, serializer):
        obj = serializer.save(user=self.request.user)
        audit("run_registered", request=self.request, obj=obj, detail=obj.code)
