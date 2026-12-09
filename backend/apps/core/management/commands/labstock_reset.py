"""Reseteos de BK-LabStock invocados por el Manager.

    python manage.py labstock_reset --level 2 [--apply]
    python manage.py labstock_reset --level 3 --groups catalogo,proveedores [--apply]
    python manage.py labstock_reset --list-groups

Sin --apply solo informa (JSON) qué se eliminaría, los bloqueos por dependencias y las consecuencias.
El Manager exige respaldo verificado, credenciales y confirmación antes de llamar con --apply.
"""
import json

from django.core.management.base import BaseCommand, CommandError

from apps.core.maintenance import GROUPS, ResetError, apply_reset, plan_reset, reset_preferences


class Command(BaseCommand):
    help = "Reseteo de preferencias (nivel 2) o de datos seleccionados (nivel 3), con análisis previo."

    def add_arguments(self, parser):
        parser.add_argument("--level", type=int, choices=[2, 3])
        parser.add_argument("--groups", default="")
        parser.add_argument("--apply", action="store_true")
        parser.add_argument("--list-groups", action="store_true")

    def handle(self, *args, **opts):
        if opts["list_groups"]:
            self.stdout.write(json.dumps({k: {"label": v["label"], "requires": v.get("requires", [])}
                                          for k, v in GROUPS.items()}, ensure_ascii=False))
            return
        if opts["level"] == 2:
            result = reset_preferences(apply=opts["apply"])
        elif opts["level"] == 3:
            groups = [g.strip() for g in opts["groups"].split(",") if g.strip()]
            if not groups:
                raise CommandError("Indique --groups.")
            try:
                result = apply_reset(groups) if opts["apply"] else plan_reset(groups)
            except ResetError as exc:
                raise CommandError(str(exc))
        else:
            raise CommandError("Indique --level 2 o 3, o --list-groups.")
        self.stdout.write(json.dumps(result, ensure_ascii=False, default=str))
