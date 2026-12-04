from rest_framework import serializers

from .models import HelpArticle, AuditLog, OptionItem, OptionList, Section
from apps.custom.fields import CustomFieldsMixin


class SectionSerializer(CustomFieldsMixin, serializers.ModelSerializer):
    custom_entity = "section"
    parent_name = serializers.CharField(source="parent.name", read_only=True, default=None)

    class Meta:
        model = Section
        fields = ["custom", "id", "code", "name", "parent", "parent_name", "cost_center", "responsibles", "expiry_alert_days", "alert_emails", "is_active"]

    def validate_alert_emails(self, value):
        from .mailer import MailError, parse_recipients

        try:
            return ", ".join(parse_recipients(value))
        except MailError as exc:
            raise serializers.ValidationError(str(exc))

    def validate(self, attrs):
        parent = attrs.get("parent")
        node = parent
        while node is not None and self.instance is not None:
            if node.pk == self.instance.pk:
                raise serializers.ValidationError({"parent": "Una sección no puede depender de sí misma."})
            node = node.parent
        return super().validate(attrs)


class OptionItemSerializer(serializers.ModelSerializer):
    list_code = serializers.CharField(source="option_list.code", read_only=True)
    code = serializers.SlugField(max_length=60, required=False, allow_blank=True)

    class Meta:
        model = OptionItem
        fields = ["id", "option_list", "list_code", "code", "label", "color", "position", "is_default", "is_active",
                  "behavior"]
        # La unicidad (lista, código) se comprueba en validate(): el código es opcional y se genera.
        validators = []

    def validate(self, attrs):
        from decimal import Decimal, InvalidOperation

        from apps.catalog.legacy import slug
        from apps.catalog.models import clean_name, normalize_name

        option_list = attrs.get("option_list") or getattr(self.instance, "option_list", None)
        if "label" in attrs:
            attrs["label"] = clean_name(attrs["label"])
            if not attrs["label"]:
                raise serializers.ValidationError({"label": "Indique el nombre de la opción."})
            others = OptionItem.objects.filter(option_list=option_list)
            if self.instance is not None:
                others = others.exclude(pk=self.instance.pk)
            if any(normalize_name(o) == normalize_name(attrs["label"]) for o in others.values_list("label", flat=True)):
                raise serializers.ValidationError({"label": f"Ya existe «{attrs['label']}» en esta lista."})
        if self.instance is None and not attrs.get("code"):
            base, code, n = slug(attrs.get("label", "")), slug(attrs.get("label", "")), 1
            while OptionItem.objects.filter(option_list=option_list, code=code).exists():
                n += 1
                code = f"{base[:55]}_{n}"
            attrs["code"] = code
        elif "code" in attrs and not attrs["code"]:
            attrs.pop("code")
        elif attrs.get("code"):
            clash = OptionItem.objects.filter(option_list=option_list, code=attrs["code"])
            if self.instance is not None:
                clash = clash.exclude(pk=self.instance.pk)
            if clash.exists():
                raise serializers.ValidationError({"code": "Ya existe una opción con ese código en esta lista."})
        if self.instance is None and "position" not in attrs and option_list is not None:
            attrs["position"] = OptionItem.objects.filter(option_list=option_list).count()
        if option_list is not None and option_list.code == "temperaturas_almacenamiento" and "behavior" in attrs:
            behavior = dict(attrs["behavior"] or {})
            limits = {}
            for key, label in (("temp_min", "mínima"), ("temp_max", "máxima")):
                value = behavior.get(key)
                if value in (None, ""):
                    behavior.pop(key, None)
                    continue
                try:
                    limits[key] = Decimal(str(value).replace(",", "."))
                except InvalidOperation:
                    raise serializers.ValidationError({"behavior": f"La temperatura {label} debe ser un número."})
                behavior[key] = float(limits[key])
            if len(limits) == 2 and limits["temp_min"] > limits["temp_max"]:
                raise serializers.ValidationError({"behavior": "La temperatura mínima no puede superar a la máxima."})
            attrs["behavior"] = behavior
        return attrs


class OptionListSerializer(serializers.ModelSerializer):
    items = OptionItemSerializer(many=True, read_only=True)

    class Meta:
        model = OptionList
        fields = ["id", "code", "name", "is_system", "items"]
        read_only_fields = ["is_system"]


class AuditLogSerializer(serializers.ModelSerializer):
    class Meta:
        model = AuditLog
        fields = "__all__"


class HelpArticleSerializer(serializers.ModelSerializer):
    updated_by_name = serializers.CharField(source="updated_by.username", read_only=True, default="")

    class Meta:
        model = HelpArticle
        fields = ["id", "title", "kind", "module", "body", "position", "is_active", "updated_at", "updated_by_name"]
        read_only_fields = ["updated_at"]
