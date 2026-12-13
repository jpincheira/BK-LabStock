"""Importación de muestras existentes desde Excel o CSV (se registra en el importador común de BK-LabStock:
asignación de columnas, vista previa que no guarda nada y todo o nada)."""
import datetime

from django.utils import timezone

from apps.core.importer import F, Importer, RowError, norm, text, to_date, to_decimal, to_int
from apps.core.models import Section

from . import config, services
from .geometry import Geometry, alpha_index
from .models import ContainerType, Rack, RackPosition, Sample, SampleEvent, SampleType, StorageCompartment, StorageEquipment


class SampleImporter(Importer):
    title = "Muestras biológicas"
    fields = [
        F("barcode", "Código de muestra", True, "3213401", aliases=("codigo", "codigo de barras", "muestra")),
        F("external_code", "Código LIS", example="LIS-99812", aliases=("lis", "codigo externo")),
        F("parent", "Muestra original", example="", aliases=("codigo original",)),
        F("sample_type", "Tipo de muestra", example="Plasma"),
        F("container_type", "Tipo de recipiente", example="Microtubo 1,5 mL", aliases=("recipiente",)),
        F("stored_date", "Fecha de almacenamiento", example="13-12-2026"),
        F("section", "Sección", True, "BM", aliases=("seccion propietaria", "codigo de seccion")),
        F("equipment", "Equipo", example="CONG-01"),
        F("compartment", "Compartimento", example="CAJ-02"),
        F("rack", "Rack", example="R-BM-20261213-001"),
        F("row", "Fila", example="C"),
        F("col", "Columna", example="5"),
        F("position", "Posición", example="C5"),
        F("volume_ml", "Volumen (mL)", example="1,5"),
        F("notes", "Observaciones"),
    ]

    def __init__(self, user, update_existing=False):
        super().__init__(user, update_existing=False)
        self.positions_seen = set()

    def _lookup(self, model, value, label, fields=("code", "name")):
        if value in (None, ""):
            return None
        v = text(value, label)
        for f in fields:
            obj = model.objects.filter(**{f"{f}__iexact": v}).first()
            if obj:
                return obj
        by_norm = {norm(getattr(o, fields[-1])): o for o in model.objects.all()}
        obj = by_norm.get(norm(v))
        if obj is None:
            raise RowError(f"{label} «{v}» no existe.")
        return obj

    def row(self, r):
        if not config.enabled():
            raise RowError("El módulo de muestras está desactivado.")
        barcode = services.normalize_code(text(r["barcode"], "Código de muestra", True, 80))
        invalid = services.validate_code(barcode, config.get())
        if invalid:
            raise RowError(invalid)
        self.unique(barcode, "Código de muestra")
        if Sample.objects.filter(barcode=barcode).exclude(status=Sample.Status.DISCARDED).exists():
            raise RowError(f"El código {barcode} ya existe en el sistema (no se sobrescriben registros).")
        section = Section.objects.filter(code__iexact=text(r["section"], "Sección", True)).first() or \
            Section.objects.filter(name__iexact=text(r["section"], "Sección", True)).first()
        if section is None:
            raise RowError(f"La sección «{r['section']}» no existe.")
        if not self.user.can_access_section(section.id):
            raise RowError("No tiene acceso a esa sección.")
        sample_type = self._lookup(SampleType, r.get("sample_type"), "Tipo de muestra")
        container = self._lookup(ContainerType, r.get("container_type"), "Tipo de recipiente")
        parent = None
        if r.get("parent"):
            parent = Sample.objects.filter(barcode=text(r["parent"], "Muestra original")).exclude(status="discarded").first()
            if parent is None:
                raise RowError("La muestra original no existe (debe estar registrada o ir antes en el archivo).")
        stored_date = to_date(r.get("stored_date"), "Fecha de almacenamiento")
        if stored_date and stored_date > config.local_today():
            raise RowError("La fecha de almacenamiento no puede ser futura.")
        position = None
        rack_value = r.get("rack")
        if rack_value not in (None, ""):
            rv = text(rack_value, "Rack")
            rack = Rack.objects.filter(barcode__iexact=rv).first() or Rack.objects.filter(display_name__iexact=rv).first()
            if rack is None:
                raise RowError(f"El rack «{rv}» no existe. Créelo antes de importar.")
            if not self.user.can_access_section(rack.section_id):
                raise RowError("No tiene acceso a la sección propietaria del rack.")
            equipment = self._lookup(StorageEquipment, r.get("equipment"), "Equipo")
            if equipment is not None and rack.equipment_id != equipment.id:
                raise RowError(f"Conflicto de ubicación: el rack {rack.display_name} no está en el equipo {equipment.name}.")
            if r.get("compartment") not in (None, ""):
                cv = text(r["compartment"], "Compartimento")
                if rack.compartment_id is None or norm(cv) not in (norm(rack.compartment.code), norm(rack.compartment.name)):
                    raise RowError(f"Conflicto de ubicación: el rack {rack.display_name} no está en el compartimento «{cv}».")
            if rack.state in (Rack.State.ARCHIVED, Rack.State.OUT_OF_SERVICE):
                raise RowError(f"El rack {rack.display_name} está {rack.get_state_display().lower()}.")
            g = Geometry.from_config(rack.geometry)
            coords = None
            if r.get("position") not in (None, ""):
                coords = g.parse(text(r["position"], "Posición"))
                if coords is None:
                    raise RowError(f"La posición «{r['position']}» no existe en el rack {rack.display_name}.")
            elif r.get("row") not in (None, "") and r.get("col") not in (None, ""):
                coords = (self._axis(r["row"], g, "row"), self._axis(r["col"], g, "col"))
                if not (0 <= coords[0] < g.rows and 0 <= coords[1] < g.cols):
                    raise RowError("Fila o columna fuera de la cuadrícula del rack.")
            else:
                raise RowError("Indique la posición (o fila y columna) dentro del rack.")
            position = RackPosition.objects.filter(rack=rack, row=coords[0], col=coords[1], removed=False).first()
            if position is None or position.fill_index is None or position.state == RackPosition.State.BLOCKED:
                raise RowError(f"La posición {g.label(*coords)} está bloqueada o no existe físicamente.")
            if position.state == RackPosition.State.RESERVED:
                raise RowError(f"La posición {position.label} está reservada.")
            key = (rack.id, position.id)
            if key in self.positions_seen:
                raise RowError(f"La posición {position.label} del rack {rack.display_name} se repite en el archivo.")
            self.positions_seen.add(key)
            if Sample.objects.filter(position=position).exists():
                raise RowError(f"La posición {position.label} del rack {rack.display_name} ya está ocupada.")
            if rack.container_type_id and container and container.id != rack.container_type_id:
                raise RowError(f"Tipo de recipiente incompatible con el rack ({rack.container_type.name}).")
            conflict = services.temperature_conflict(sample_type, rack)
            if conflict:
                raise RowError(conflict)
        elif r.get("position") or r.get("equipment"):
            raise RowError("Para ubicar la muestra indique el rack.")
        stored_at = None
        if position is not None:
            sd = stored_date or config.local_today()
            stored_at = timezone.now() if sd == config.local_today() else datetime.datetime.combine(sd, datetime.time(12), tzinfo=config.tz())
        sample = Sample(barcode=barcode, external_code=text(r.get("external_code"), "Código LIS", max_length=80), parent=parent,
                        sample_type=sample_type, container_type=container or (position.rack.container_type if position else None),
                        section=section, volume_ml=to_decimal(r.get("volume_ml"), "Volumen", minimum=0),
                        notes=text(r.get("notes"), "Observaciones"), created_by=self.user,
                        status=Sample.Status.STORED if position else Sample.Status.REGISTERED, position=position, stored_at=stored_at)
        services.apply_retention(sample, position.rack if position else None)
        if position is None and sample.retention_policy is None:
            sample.discard_due = None
        try:
            sample.full_clean(exclude=["uid"])
        except Exception as exc:  # noqa: BLE001
            raise RowError(str(exc))
        sample.save()
        if position is not None:
            rack = position.rack
            if position.fill_index + 1 > rack.fill_cursor:
                Rack.objects.filter(pk=rack.pk).update(fill_cursor=position.fill_index + 1)
        services.event(sample, SampleEvent.Action.IMPORTED, self.user, to_pos=position, reason="Importación masiva")
        self.created += 1

    @staticmethod
    def _axis(value, g, which):
        v = str(value).strip()
        if v.endswith(".0"):
            v = v[:-2]
        uses_alpha = (which == "row" and g.naming == "alpha_num") or (which == "col" and g.naming == "num_alpha")
        prefix = g.row_prefix if which == "row" else g.col_prefix
        if prefix and v.upper().startswith(prefix.upper()):
            v = v[len(prefix):]
        try:
            return alpha_index(v) if uses_alpha and not v.isdigit() else to_int(v, "Fila" if which == "row" else "Columna") - 1
        except (ValueError, TypeError):
            raise RowError(f"{'Fila' if which == 'row' else 'Columna'} «{value}» no válida.")
