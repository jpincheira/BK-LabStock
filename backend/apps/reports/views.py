from django.http import HttpResponse
from django.utils import timezone
from rest_framework import serializers, viewsets
from rest_framework.decorators import action
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.catalog.models import Category
from apps.core.audit import AuditedViewSetMixin, audit
from apps.core.exceptions import BusinessError
from apps.core.models import Section, SystemSetting
from apps.inventory.models import Lot

from . import export, service, stats
from .definitions import all_reports, get_report
from .models import ReportSchedule

FILTER_KEYS = ("section", "category", "date_from", "date_to", "days", "lot", "user", "supplier",
               # 1.7.0: filtros de ubicación física, independientes del filtro por sección
               "brand", "site", "building", "floor", "unit", "compartment", "usage_mode")


def clean_params(query):
    import datetime

    params = {}
    for key in FILTER_KEYS:
        value = query.get(key)
        if value in (None, ""):
            continue
        try:
            if key in ("date_from", "date_to"):
                datetime.date.fromisoformat(value)
            elif key == "usage_mode":
                if value not in ("general", "shared", "exclusive"):
                    raise ValueError
            else:
                value = int(value)
        except ValueError:
            raise BusinessError(f"Filtro no válido: {key}.")
        params[key] = value
    return params


def describe_filters(params):
    out = []
    if params.get("section"):
        out.append(("Sección", Section.objects.filter(pk=params["section"]).values_list("name", flat=True).first() or ""))
    if params.get("category"):
        out.append(("Categoría", Category.objects.filter(pk=params["category"]).values_list("name", flat=True).first() or ""))
    if params.get("brand"):
        from apps.catalog.models import Brand
        out.append(("Marca", Brand.objects.filter(pk=params["brand"]).values_list("name", flat=True).first() or ""))
    if params.get("unit"):
        from apps.samples.models import StorageEquipment
        out.append(("Unidad de almacenamiento",
                    StorageEquipment.objects.filter(pk=params["unit"]).values_list("name", flat=True).first() or ""))
    if params.get("compartment"):
        from apps.samples.models import StorageCompartment
        out.append(("Compartimento",
                    StorageCompartment.objects.filter(pk=params["compartment"]).values_list("name", flat=True).first() or ""))
    for key, label in (("site", "Sede"), ("building", "Edificio"), ("floor", "Piso")):
        if params.get(key):
            from apps.samples.models import StorageNode
            out.append((label, StorageNode.objects.filter(pk=params[key]).values_list("name", flat=True).first() or ""))
    if params.get("usage_mode"):
        out.append(("Modalidad de uso", {"general": "Uso general", "shared": "Uso compartido",
                                         "exclusive": "Uso exclusivo"}[params["usage_mode"]]))
    if params.get("lot"):
        lot = Lot.objects.filter(pk=params["lot"]).select_related("product").first()
        out.append(("Lote", f"{lot.product.name} · {lot.lot_number}" if lot else ""))
    if params.get("user"):
        from apps.accounts.models import User
        out.append(("Usuario", User.objects.filter(pk=params["user"]).values_list("username", flat=True).first() or ""))
    if params.get("supplier"):
        from apps.catalog.models import Supplier
        s = Supplier.objects.filter(pk=params["supplier"]).first()
        out.append(("Proveedor", str(s) if s else ""))
    if params.get("date_from") or params.get("date_to"):
        fmt = lambda v: "-".join(reversed(v.split("-"))) if v else "…"  # noqa: E731
        out.append(("Período", f"{fmt(params.get('date_from'))} a {fmt(params.get('date_to'))}"))
    if params.get("days"):
        out.append(("Anticipación", f"{params['days']} días"))
    return out or [("Filtros", "Ninguno")]


class ReportListView(APIView):
    perm_map = {"GET": "reports.view"}

    def get(self, request):
        return Response([{"code": r["code"], "title": r["title"], "filters": r["filters"], "custom": r.get("custom", False)}
                         for r in all_reports() if not r["perm"] or request.user.has_code(r["perm"])])


class ReportView(APIView):
    """`format`: json (vista previa, máx. 200 filas), csv, xlsx o pdf."""

    perm_map = {"GET": "reports.view"}

    def get(self, request, code):
        spec = get_report(code)
        if spec is None or (spec["perm"] and not request.user.has_code(spec["perm"])):
            return Response({"detail": "Informe no disponible."}, status=404)
        params = clean_params(request.query_params)
        fmt = request.query_params.get("output", "json")
        filters = describe_filters(params)
        if fmt == "json":
            columns, rows = spec["fn"](request.user, params)
            return Response({"title": spec["title"], "columns": columns, "count": len(rows),
                             "rows": [[export._text(c) for c in r] for r in rows[:200]], "filters": filters})
        title, data, ctype, filename, count = service.render(code, request.user, params, fmt, filters)
        audit("export", request=request, entity="report", detail=f"{spec['title']} ({fmt}, {count} filas)",
              changes={"filtros": [None, {k: str(v) for k, v in params.items()}]})
        response = HttpResponse(data, content_type=ctype)
        disposition = "inline" if fmt == "pdf" else "attachment"
        response["Content-Disposition"] = f'{disposition}; filename="{filename}"'
        return response


class StatsView(APIView):
    perm_map = {"GET": "reports.view"}

    def get(self, request):
        params = clean_params(request.query_params)
        if request.query_params.get("group"):
            params["group"] = request.query_params["group"]
        return Response(stats.overview(request.user, params))


class ForecastView(APIView):
    perm_map = {"GET": "reports.view"}

    def get(self, request):
        return Response(stats.forecast(request.user, clean_params(request.query_params)))


class ReportEmailView(APIView):
    """Genera el informe con los filtros indicados y lo envía por correo como adjunto."""

    perm_map = {"POST": "reports.view"}

    def post(self, request, code):
        from apps.core import mailer

        params = clean_params(request.data.get("filters") or {})
        fmt = request.data.get("output") or "pdf"
        title, data, ctype, filename, count = service.render(code, request.user, params, fmt, describe_filters(params))
        app = SystemSetting.get("app_name") or "LabStock Manager"
        note = str(request.data.get("message") or "").strip()
        try:
            entry = mailer.send(kind="report", to=request.data.get("to") or "", user=request.user,
                                subject=f"{app}: {title}",
                                body=(note + "\n\n" if note else "") +
                                f"Se adjunta el informe «{title}» ({count} filas), generado por "
                                f"{request.user.get_full_name() or request.user.username}.",
                                attachments=[(filename, data, ctype.split(";")[0])])
        except mailer.MailError as exc:
            raise BusinessError(str(exc))
        audit("export", request=request, entity="report", detail=f"{title} ({fmt}, {count} filas) enviado a {entry.to}",
              changes={"filtros": [None, {k: str(v) for k, v in params.items()}]})
        return Response({"ok": True, "to": entry.to})


class ReportScheduleSerializer(serializers.ModelSerializer):
    created_by_name = serializers.CharField(source="created_by.username", read_only=True)
    report_title = serializers.SerializerMethodField()

    class Meta:
        model = ReportSchedule
        fields = ["id", "name", "report", "report_title", "output", "filters", "frequency", "hour", "weekday",
                  "day_of_month", "period_days", "recipients", "is_active", "created_by", "created_by_name",
                  "created_at", "last_run_at", "last_status", "last_error"]
        read_only_fields = ["created_by", "created_at", "last_run_at", "last_status", "last_error"]

    def get_report_title(self, obj):
        return (get_report(obj.report) or {}).get("title", obj.report)

    def validate_report(self, value):
        spec = get_report(value)
        user = self.context["request"].user
        if spec is None or (spec["perm"] and not user.has_code(spec["perm"])):
            raise serializers.ValidationError("Informe no disponible.")
        return value

    def validate_output(self, value):
        if value not in service.CONTENT_TYPES:
            raise serializers.ValidationError("Formato no válido.")
        return value

    def validate_filters(self, value):
        value = {k: v for k, v in (value or {}).items() if k not in ("date_from", "date_to")}
        return clean_params(value)

    def validate_recipients(self, value):
        from apps.core import mailer

        try:
            items = mailer.parse_recipients(value)
        except mailer.MailError as exc:
            raise serializers.ValidationError(str(exc))
        if not items:
            raise serializers.ValidationError("Indique al menos un destinatario.")
        return ", ".join(items)

    def validate(self, attrs):
        if not 0 <= attrs.get("hour", 7) <= 23:
            raise serializers.ValidationError({"hour": "Hora entre 0 y 23."})
        if not 0 <= attrs.get("weekday", 0) <= 6:
            raise serializers.ValidationError({"weekday": "Día de la semana entre 0 (lunes) y 6 (domingo)."})
        if not 1 <= attrs.get("day_of_month", 1) <= 28:
            raise serializers.ValidationError({"day_of_month": "Día del mes entre 1 y 28."})
        if attrs.get("period_days", 0) > 366:
            raise serializers.ValidationError({"period_days": "Máximo 366 días."})
        return attrs


class ReportScheduleViewSet(AuditedViewSetMixin, viewsets.ModelViewSet):
    """Informes programados. Cada usuario ve los suyos; el superusuario ve todos.
    Se generan con los permisos y secciones de quien los creó."""

    serializer_class = ReportScheduleSerializer
    perm_map = {"list": "reports.view", "retrieve": "reports.view", "create": "reports.schedule",
                "update": "reports.schedule", "partial_update": "reports.schedule", "destroy": "reports.schedule",
                "run": "reports.schedule"}

    def get_queryset(self):
        qs = ReportSchedule.objects.select_related("created_by")
        return qs if self.request.user.is_superuser else qs.filter(created_by=self.request.user)

    def perform_create(self, serializer):
        serializer.save(created_by=self.request.user)
        audit("create", request=self.request, obj=serializer.instance, entity="reportschedule")

    def perform_destroy(self, instance):
        audit("delete", request=self.request, obj=instance, entity="reportschedule", detail=instance.name)
        instance.delete()

    @action(detail=True, methods=["post"])
    def run(self, request, pk=None):
        """Envía el informe ahora (prueba), sin esperar a la fecha programada."""
        from apps.core.emails import run_schedule

        sched = run_schedule(self.get_object())
        if sched.last_status != "ok":
            raise BusinessError(sched.last_error or "No se pudo enviar.")
        return Response(self.get_serializer(sched).data)
