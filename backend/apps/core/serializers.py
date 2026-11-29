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
    class Meta:
        model = OptionItem
        fields = ["id", "option_list", "code", "label", "color", "position", "is_default", "is_active", "behavior"]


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
