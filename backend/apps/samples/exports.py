"""Exportaciones del módulo de muestras (CSV, Excel, PDF) con las utilidades comunes de informes."""
from django.http import HttpResponse
from django.utils import timezone
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4, landscape
from reportlab.lib.units import mm
from reportlab.platypus import Table, TableStyle

from apps.core import pdf
from apps.reports import export

from . import config, services

CTYPES = {"csv": "text/csv; charset=utf-8", "xlsx": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
          "pdf": "application/pdf"}


def _d(v):
    if not v:
        return ""
    if hasattr(v, "hour"):
        return timezone.localtime(v, config.tz()).strftime("%d-%m-%Y %H:%M")
    return v.strftime("%d-%m-%Y")


def _respond(title, columns, rows, meta, fmt, user, slug):
    if fmt == "csv":
        content = export.to_csv(columns, rows)
    elif fmt == "xlsx":
        content = export.to_xlsx(title, columns, rows, meta)
    else:
        content = export.to_pdf(title, columns, rows, meta, user=user)
    resp = HttpResponse(content, content_type=CTYPES[fmt])
    resp["Content-Disposition"] = f'attachment; filename="{slug}-{config.local_today():%Y%m%d}.{fmt}"'
    return resp


SAMPLE_COLUMNS = ["Código", "Código LIS", "Muestra original", "Tipo de muestra", "Recipiente", "Volumen (mL)", "Sección propietaria",
                  "Estado", "Almacenada", "Eliminación programada", "Retenida", "Sede", "Piso", "Sección física", "Equipo",
                  "Temperatura nominal", "Compartimento", "Rack", "Fila", "Columna", "Posición"]


def sample_values(s):
    loc = services.sample_location(s) or {}
    return [s.barcode, s.external_code, s.parent.barcode if s.parent_id else "", s.sample_type.name if s.sample_type_id else "",
            s.container_type.name if s.container_type_id else "", s.volume_ml, s.section.name, s.get_status_display(),
            _d(s.stored_at), _d(s.discard_due), "Sí" if s.on_hold else "", loc.get("site", ""), loc.get("floor", ""),
            loc.get("section", ""), (loc.get("equipment") or {}).get("name", ""), loc.get("temperature", ""),
            " / ".join(c["name"] for c in loc.get("compartments", [])), (loc.get("rack") or {}).get("display_name", ""),
            loc.get("row", ""), loc.get("col", ""), loc.get("position", "")]


def samples_file(title, samples, fmt, user):
    rows = [sample_values(s) for s in samples]
    return _respond(title, SAMPLE_COLUMNS, rows, [("Registros", len(rows))], fmt, user, "muestras")


def history_file(events, fmt, user):
    columns = ["Fecha", "Muestra", "Acción", "Usuario", "Ubicación anterior", "Ubicación nueva", "Motivo", "Cambios"]
    rows = [[_d(e.created_at), e.sample.barcode, e.get_action_display(), e.user.username if e.user_id else "", e.from_location,
             e.to_location, e.reason, "; ".join(f"{k}: {v[0]} → {v[1]}" for k, v in (e.changes or {}).items() if isinstance(v, list))]
            for e in events]
    return _respond("Historial de movimientos de muestras", columns, rows, [("Registros", len(rows))], fmt, user, "historial-muestras")


def retrieval_file(result, fmt, user):
    columns = ["Equipo", "Temperatura", "Compartimento", "Rack", "Posición", "Muestra", "Tipo"]
    rows = []
    for g in result["groups"]:
        for s in g["samples"]:
            rows.append([(g["equipment"] or {}).get("name", ""), g["temperature"], " / ".join(g["compartments"]),
                         g["rack"]["display_name"], s["position"], s["barcode"], s["sample_type"]])
    for code in result["missing"]:
        rows.append(["", "", "", "", "", code, "NO ENCONTRADA"])
    for s in result["not_stored"]:
        rows.append(["", "", "", "", "", s["barcode"], s["status_label"]])
    meta = [("Solicitadas", result["requested"]), ("Ubicadas", result["found"]), ("No encontradas", len(result["missing"]))]
    return _respond("Lista de recuperación de muestras", columns, rows, meta, fmt, user, "recuperacion")


def occupancy_file(dash, fmt, user):
    columns = ["Tipo", "Nombre", "Temperatura", "Capacidad útil", "Ocupadas", "% ocupación"]
    rows = [["Equipo", d["name"], d.get("temperature", ""), d["capacity"], d["occupied"], d["pct"]] for d in dash["by_equipment"]]
    rows += [["Sección", d["name"], "", d["capacity"], d["occupied"], d["pct"]] for d in dash["by_section"]]
    meta = [("Capacidad física", dash["physical_capacity"]), ("Capacidad útil", dash["useful_capacity"]),
            ("Posiciones ocupadas", dash["occupied"]), ("Ocupación", f"{dash['occupancy_pct']} %")]
    return _respond("Informe de ocupación", columns, rows, meta, fmt, user, "ocupacion")


def rack_file(rack, grid, fmt, user, as_map=False):
    loc = services.rack_location(rack)
    meta = [("Rack", rack.display_name), ("Código", rack.barcode), ("Sección propietaria", rack.section.name),
            ("Ubicación", loc["text"]), ("Dimensiones", f"{rack.rows} × {rack.cols}"),
            ("Ocupación", f"{grid['rack']['summary']['occupied']} de {grid['rack']['summary']['capacity']}")]
    if as_map and fmt == "pdf":
        return _map_pdf(rack, grid, meta, user)
    if as_map:
        by = {(p["row"], p["col"]): p for p in grid["positions"]}
        columns = [""] + grid["col_labels"]
        rows = []
        for r, rl in enumerate(grid["row_labels"]):
            line = [rl]
            for c in range(len(grid["col_labels"])):
                p = by.get((r, c))
                line.append("X" if p is None or not p["exists"] else p["sample"]["barcode"] if p["sample"] else
                            "Reservada" if p["state"] == "reserved" else "Bloqueada" if p["state"] == "blocked" else "")
            rows.append(line)
        return _respond(f"Mapa del rack {rack.display_name}", columns, rows, meta, fmt, user, "mapa-rack")
    columns = ["Posición", "Fila", "Columna", "Estado", "Muestra", "Código LIS", "Tipo", "Almacenada", "Eliminación programada"]
    rows = []
    for p in sorted(grid["positions"], key=lambda p: (p["fill_index"] is None, p["fill_index"] or 0)):
        s = p["sample"]
        state = "Ocupada" if s else {"available": "Disponible", "blocked": "Bloqueada", "reserved": "Reservada"}[p["state"]]
        rows.append([p["label"], grid["row_labels"][p["row"]], grid["col_labels"][p["col"]], state, s["barcode"] if s else "",
                     s["external_code"] if s else "", s["sample_type"] if s else "", _d(s["stored_at"]) if s else "",
                     _d(s["discard_due"]) if s else ""])
    return _respond(f"Contenido del rack {rack.display_name}", columns, rows, meta, fmt, user, "rack")


def _map_pdf(rack, grid, meta, user):
    """Mapa imprimible: cuadrícula con el código de cada muestra en su posición."""
    by = {(p["row"], p["col"]): p for p in grid["positions"]}
    head = [""] + grid["col_labels"]
    data = [head]
    style = [("GRID", (1, 1), (-1, -1), 0.3, colors.HexColor("#999999")), ("ALIGN", (0, 0), (-1, -1), "CENTER"),
             ("VALIGN", (0, 0), (-1, -1), "MIDDLE"), ("FONTSIZE", (0, 0), (-1, -1), 6),
             ("TEXTCOLOR", (0, 0), (-1, 0), colors.HexColor("#555555")), ("TEXTCOLOR", (0, 0), (0, -1), colors.HexColor("#555555"))]
    for r, rl in enumerate(grid["row_labels"]):
        line = [rl]
        for c in range(len(grid["col_labels"])):
            p = by.get((r, c))
            if p is None or not p["exists"]:
                line.append("×")
                style.append(("BACKGROUND", (c + 1, r + 1), (c + 1, r + 1), colors.HexColor("#d4d4d8")))
            elif p["sample"]:
                line.append(p["sample"]["barcode"])
                style.append(("BACKGROUND", (c + 1, r + 1), (c + 1, r + 1), colors.HexColor("#dbeafe")))
            elif p["state"] == "reserved":
                line.append("Reservada")
                style.append(("BACKGROUND", (c + 1, r + 1), (c + 1, r + 1), colors.HexColor("#fef3c7")))
            elif p["state"] == "blocked":
                line.append("×")
                style.append(("BACKGROUND", (c + 1, r + 1), (c + 1, r + 1), colors.HexColor("#d4d4d8")))
            else:
                line.append("")
        data.append(line)
    width = 261 * mm
    n = len(head)
    t = Table(data, colWidths=[10 * mm] + [(width - 10 * mm) / max(1, n - 1)] * (n - 1), repeatRows=1)
    t.setStyle(TableStyle(style))
    story = [pdf.field_grid(meta, columns=2, total_width=261 * mm), pdf.Spacer(1, 6), t, pdf.Spacer(1, 4),
             pdf.p("Azul: ocupada · Amarillo: reservada · Gris con ×: bloqueada o inexistente · Blanco: disponible.", pdf.LABEL)]
    content = pdf.build(f"Mapa del rack {rack.display_name}", story, user=user, pagesize=landscape(A4))
    resp = HttpResponse(content, content_type=CTYPES["pdf"])
    resp["Content-Disposition"] = f'attachment; filename="mapa-rack-{rack.barcode}.pdf"'
    return resp
