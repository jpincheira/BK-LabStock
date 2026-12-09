"""Registros asociados a un elemento de lista o maestro: para consultarlos y para impedir eliminar lo que se usa."""
from django.db import transaction
from rest_framework.decorators import action
from rest_framework.response import Response

from .audit import audit
from .exceptions import BusinessError

# Nombres legibles de cada relación (modelo, campo) → etiqueta.
LABELS = {
    ("catalog.product", "equipment"): "Reactivos (equipos compatibles)",
    ("catalog.product", "methodologies"): "Reactivos (metodologías asociadas)",
    ("catalog.product", "storage_temperature"): "Reactivos (temperatura de almacenamiento)",
    ("catalog.product", "brand"): "Reactivos",
    ("catalog.product", "category"): "Reactivos",
    ("catalog.product", "unit"): "Reactivos (unidad base)",
    ("catalog.productunit", "unit"): "Unidades alternativas de reactivos",
    ("catalog.category", "parent"): "Subcategorías",
    ("catalog.supplierbrand", "brand"): "Proveedores que la comercializan",
    ("inventory.movement", "reason"): "Movimientos (motivo)",
    ("inventory.movement", "equipment"): "Consumos registrados (equipo o metodología)",
    ("inventory.receipt", "reason"): "Ingresos (motivo)",
    ("custom.fielddefinition", "option_list"): "Campos personalizados",
    ("custom.fielddefinition", "categories"): "Campos personalizados (restringidos a la categoría)",
}


def _label(rel):
    key = (rel.related_model._meta.label_lower, rel.field.name)
    if key in LABELS:
        return LABELS[key]
    return f"{str(rel.related_model._meta.verbose_name_plural).capitalize()} ({rel.field.verbose_name})"


def dependencies(obj, limit=20):
    """[{label, count, items}] con los registros que apuntan a `obj` (incluidas relaciones ocultas)."""
    out = []
    for rel in obj._meta.related_objects:
        model = rel.related_model
        qs = model._base_manager.filter(**{rel.field.name: obj})
        count = qs.count()
        if count:
            out.append({"label": _label(rel), "count": count, "items": [str(x) for x in qs.order_by("pk")[:limit]]})
    return out


class DependencyAwareMixin:
    """Agrega a un ViewSet: eliminar solo sin dependencias, consultar registros asociados y reordenar.

    El ViewSet declara `perm_map` con "destroy", "usage" y "reorder"."""

    entity_label = "El registro"

    def destroy(self, request, *args, **kwargs):
        obj = self.get_object()
        deps = dependencies(obj)
        if deps:
            detail = "; ".join(f"{d['label']}: {d['count']}" for d in deps)
            raise BusinessError(f"{self.entity_label} «{obj}» tiene registros asociados y no puede eliminarse ({detail}). "
                                "Desactívelo para que no se ofrezca en asignaciones nuevas.", dependencies=deps)
        audit("delete", request=request, obj=obj, detail=str(obj))
        obj.delete()
        return Response(status=204)

    @action(detail=True, methods=["get"])
    def usage(self, request, *args, **kwargs):
        obj = self.get_object()
        deps = dependencies(obj)
        return Response({"id": obj.pk, "name": str(obj), "total": sum(d["count"] for d in deps), "relations": deps})

    @action(detail=False, methods=["post"])
    def reorder(self, request, *args, **kwargs):
        """Recibe {"ids": [...]} en el orden deseado y guarda la posición de cada uno."""
        ids = request.data.get("ids") or []
        if not isinstance(ids, list) or not all(str(i).isdigit() for i in ids):
            raise BusinessError("Indique la lista de identificadores en el orden deseado.")
        model = self.get_queryset().model
        with transaction.atomic():
            objs = {o.pk: o for o in model.objects.filter(pk__in=ids)}
            for pos, pk in enumerate(ids):
                o = objs.get(int(pk))
                if o is not None and o.position != pos:
                    o.position = pos
                    o.save(update_fields=["position"])
        audit("reorder", request=request, entity=model._meta.model_name, detail=f"{len(ids)} elementos reordenados.")
        return Response({"ok": True})
