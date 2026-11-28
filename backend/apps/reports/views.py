from django.http import HttpResponse
from django.utils import timezone
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.catalog.models import Category
from apps.core.audit import audit
from apps.core.exceptions import BusinessError
from apps.core.models import Section
from apps.inventory.models import Lot

from . import export, stats
from .definitions import REPORTS

FILTER_KEYS = ("section", "category", "date_from", "date_to", "days", "lot")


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
    if params.get("lot"):
        lot = Lot.objects.filter(pk=params["lot"]).select_related("product").first()
        out.append(("Lote", f"{lot.product.name} · {lot.lot_number}" if lot else ""))
    if params.get("date_from") or params.get("date_to"):
        fmt = lambda v: "-".join(reversed(v.split("-"))) if v else "…"  # noqa: E731
        out.append(("Período", f"{fmt(params.get('date_from'))} a {fmt(params.get('date_to'))}"))
    if params.get("days"):
        out.append(("Anticipación", f"{params['days']} días"))
    return out or [("Filtros", "Ninguno")]


class ReportListView(APIView):
    perm_map = {"GET": "reports.view"}

    def get(self, request):
        return Response([{"code": r["code"], "title": r["title"], "filters": r["filters"]}
                         for r in REPORTS.values() if not r["perm"] or request.user.has_code(r["perm"])])


class ReportView(APIView):
    """`format`: json (vista previa, máx. 200 filas), csv, xlsx o pdf."""

    perm_map = {"GET": "reports.view"}

    def get(self, request, code):
        spec = REPORTS.get(code)
        if spec is None or (spec["perm"] and not request.user.has_code(spec["perm"])):
            return Response({"detail": "Informe no disponible."}, status=404)
        params = clean_params(request.query_params)
        columns, rows = spec["fn"](request.user, params)
        fmt = request.query_params.get("output", "json")
        filters = describe_filters(params)
        if fmt == "json":
            return Response({"title": spec["title"], "columns": columns, "count": len(rows),
                             "rows": [[export._text(c) for c in r] for r in rows[:200]], "filters": filters})
        stamp = timezone.localtime().strftime("%Y%m%d-%H%M")
        meta = filters + [("Fecha de emisión", timezone.localtime().strftime("%d-%m-%Y %H:%M")),
                          ("Usuario responsable", request.user.get_full_name() or request.user.username)]
        if fmt == "csv":
            data, ctype = export.to_csv(columns, rows), "text/csv; charset=utf-8"
        elif fmt == "xlsx":
            data = export.to_xlsx(spec["title"], columns, rows, meta)
            ctype = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
        elif fmt == "pdf":
            if len(rows) > 5000:
                raise BusinessError("El informe supera las 5.000 filas: acote los filtros o exporte a Excel o CSV.")
            data, ctype = export.to_pdf(spec["title"], columns, rows, filters, user=request.user,
                                        signatures=spec["signatures"]), "application/pdf"
        else:
            raise BusinessError("Formato no válido.")
        audit("export", request=request, entity="report", detail=f"{spec['title']} ({fmt}, {len(rows)} filas)",
              changes={"filtros": [None, {k: str(v) for k, v in params.items()}]})
        response = HttpResponse(data, content_type=ctype)
        disposition = "inline" if fmt == "pdf" else "attachment"
        response["Content-Disposition"] = f'{disposition}; filename="{code}-{stamp}.{fmt}"'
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
