"""Administración de reglas de formatos propietarios: validación, contradicciones y versiones."""
from django.db import transaction

from apps.core.audit import audit
from apps.core.exceptions import BusinessError

from .barcode import rules as rules_mod
from .barcode.interpret import interpret
from .models import BarcodeFormatRule, BarcodeFormatRuleVersion


def _comparable(res):
    return {k: v for k, v in (res or {}).get("data", {}).items() if k != "extra"}


def _precedes(a_prio, a_before, b_prio, b_before):
    """True si la regla A se prueba antes que la B (primero las «antes que GS1», luego por prioridad)."""
    return (bool(a_before) and not b_before) or (bool(a_before) == bool(b_before) and a_prio < b_prio)


def check_rule(data, instance=None):
    """Errores que impiden guardar la regla y advertencias informativas."""
    errors = rules_mod.validate_rule(data)
    warnings = []
    samples = [s for s in (data.get("samples") or []) if str(s).strip()]
    if not samples:
        errors.append("Agregue al menos un código de ejemplo: se usa para validar la regla y detectar contradicciones.")
    if errors:
        return errors, warnings
    for sample in samples:
        res = rules_mod.apply(data, sample)
        if res is None:
            errors.append(f"El ejemplo «{sample}» no cumple los filtros de la regla (prefijo, sufijo, longitud o "
                          "expresión).")
        elif res["messages"]:
            errors += [f"Ejemplo «{sample}»: {m['text']}" for m in res["messages"] if m["level"] == "error"]
    if not data.get("is_active", True):
        return errors, warnings
    others = BarcodeFormatRule.objects.filter(is_active=True)
    if instance is not None and instance.pk:
        others = others.exclude(pk=instance.pk)
    prio = int(data.get("priority") or 100)
    for other in others:
        od = other.as_dict()
        for sample in samples:
            theirs = rules_mod.apply(od, sample)
            if theirs is None:
                continue
            mine = rules_mod.apply(data, sample)
            if other.priority == prio and other.before_gs1 == bool(data.get("before_gs1")) \
                    and _comparable(theirs) != _comparable(mine):
                errors.append(f"Contradicción: la regla «{other}» tiene la misma prioridad ({prio}) e interpreta el "
                              f"ejemplo «{sample}» de otra forma. Cambie la prioridad o los filtros.")
            elif _precedes(other.priority, other.before_gs1, prio, data.get("before_gs1")):
                errors.append(f"El ejemplo «{sample}» lo interpretaría primero la regla «{other}» (prioridad "
                              f"{other.priority}). Ajuste la prioridad o los filtros.")
        for sample in other.samples or []:
            mine = rules_mod.apply(data, sample)
            if mine is None:
                continue
            theirs = rules_mod.apply(od, sample)
            if other.priority == prio and other.before_gs1 == bool(data.get("before_gs1")) \
                    and _comparable(theirs) != _comparable(mine):
                errors.append(f"Contradicción: el ejemplo «{sample}» de la regla «{other}» se interpretaría de otra "
                              "forma con esta regla y ambas tienen la misma prioridad.")
            elif _precedes(prio, data.get("before_gs1"), other.priority, other.before_gs1):
                if _comparable(theirs) != _comparable(mine):
                    errors.append(f"Contradicción: esta regla se probaría antes que «{other}» e interpretaría su "
                                  f"ejemplo «{sample}» de otra forma. Ajuste la prioridad o los filtros.")
                else:
                    warnings.append(f"Esta regla también interpreta el ejemplo «{sample}» de «{other}» (con el "
                                    "mismo resultado).")
    for sample in samples:
        r = interpret(sample, rules=[])
        if r["content"] == "gs1" and not r["ambiguous"] and not data.get("before_gs1"):
            warnings.append(f"El ejemplo «{sample}» ya es un código GS1 válido y sin ambigüedad: la regla no se "
                            "aplicará salvo que marque «Aplicar antes que GS1».")
    return list(dict.fromkeys(errors)), list(dict.fromkeys(warnings))


@transaction.atomic
def save_rule(user, data, instance=None, request=None):
    errors, warnings = check_rule(data, instance)
    if errors:
        raise BusinessError("La regla no es válida. " + " ".join(errors), errors=errors, warnings=warnings)
    fields = {f: data.get(f) for f in BarcodeFormatRule.CONFIG_FIELDS if f in data}
    fields["samples"] = [s for s in (data.get("samples") or []) if str(s).strip()]
    if instance is None:
        rule = BarcodeFormatRule.objects.create(created_by=user, updated_by=user, description=data.get("description", ""),
                                                **fields)
        changes = {k: [None, v] for k, v in fields.items()}
        action = "barcode_rule_created"
    else:
        rule = BarcodeFormatRule.objects.select_for_update().get(pk=instance.pk)
        before = rule.as_dict()
        for k, v in fields.items():
            setattr(rule, k, v)
        if "description" in data:
            rule.description = data["description"]
        changes = {k: [before.get(k), v] for k, v in fields.items() if before.get(k) != v}
        if not changes and "description" not in data:
            return rule, warnings
        rule.version += 1
        rule.updated_by = user
        rule.save()
        action = "barcode_rule_updated"
    BarcodeFormatRuleVersion.objects.create(rule=rule, version=rule.version, data=rule.as_dict(), user=user)
    audit(action, user=user, request=request, obj=rule, entity="barcodeformatrule", changes=changes,
          detail=f"versión {rule.version}")
    return rule, warnings


def simulate(data, code):
    """Cómo se interpretaría `code`: con la regla en edición y con el motor completo (reglas activas)."""
    from . import services

    errors = rules_mod.validate_rule(data)
    alone = None if errors else rules_mod.apply(data, code)
    full = services.public_interpretation(services.analyze(code))
    return {"rule_errors": errors, "rule_matches": alone is not None, "rule_result": alone, "engine": full}
