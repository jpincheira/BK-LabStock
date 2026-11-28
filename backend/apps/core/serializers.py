from rest_framework import serializers

from .models import AuditLog, OptionItem, OptionList, Section


class SectionSerializer(serializers.ModelSerializer):
    parent_name = serializers.CharField(source="parent.name", read_only=True, default=None)

    class Meta:
        model = Section
        fields = ["id", "code", "name", "parent", "parent_name", "cost_center", "responsibles", "is_active"]

    def validate(self, attrs):
        parent = attrs.get("parent")
        node = parent
        while node is not None and self.instance is not None:
            if node.pk == self.instance.pk:
                raise serializers.ValidationError({"parent": "Una sección no puede depender de sí misma."})
            node = node.parent
        return attrs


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
