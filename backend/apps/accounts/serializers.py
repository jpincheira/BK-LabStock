from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError as DjangoValidationError
from rest_framework import serializers

from .models import Role, User
from .permissions import all_permission_codes, must_setup_2fa
from apps.custom.fields import CustomFieldsMixin


def _check_perms(value):
    unknown = sorted(set(value) - all_permission_codes())
    if unknown:
        raise serializers.ValidationError(f"Permisos desconocidos: {', '.join(unknown)}")
    return sorted(set(value))


class RoleSerializer(serializers.ModelSerializer):
    user_count = serializers.IntegerField(source="users.count", read_only=True)

    class Meta:
        model = Role
        fields = ["id", "code", "name", "description", "permissions", "is_system", "is_active", "user_count"]
        read_only_fields = ["is_system"]

    def validate_permissions(self, value):
        return _check_perms(value)

    def validate(self, attrs):
        if self.instance and self.instance.code == "superadmin" and (
            "permissions" in attrs or attrs.get("is_active") is False
        ):
            raise serializers.ValidationError("El rol Superadministrador está protegido.")
        return attrs


class UserSerializer(CustomFieldsMixin, serializers.ModelSerializer):
    custom_entity = "user"
    password = serializers.CharField(write_only=True, required=False, allow_blank=False)
    role_names = serializers.SlugRelatedField(source="roles", slug_field="name", many=True, read_only=True)

    class Meta:
        model = User
        fields = ["custom", "id", "username", "email", "first_name", "last_name", "is_active", "is_superuser", "roles",
                  "role_names", "sections", "default_section", "all_sections", "last_login", "password", "totp_enabled",
                  "email_alerts", "email_weekly_summary", "extra_permissions", "revoked_permissions"]
        read_only_fields = ["is_superuser", "last_login", "totp_enabled"]

    def validate_extra_permissions(self, value):
        return _check_perms(value)

    def validate_revoked_permissions(self, value):
        return _check_perms(value)

    def validate_password(self, value):
        try:
            validate_password(value, self.instance)
        except DjangoValidationError as exc:
            raise serializers.ValidationError(list(exc.messages))
        return value

    def validate(self, attrs):
        if self.instance is None and not attrs.get("password"):
            raise serializers.ValidationError({"password": "La contraseña es obligatoria."})
        request = self.context.get("request")
        if self.instance and request and self.instance.pk == request.user.pk and attrs.get("is_active") is False:
            raise serializers.ValidationError({"is_active": "No puede desactivar su propia cuenta."})
        if request and not request.user.is_superuser:
            # Evita la escalada de privilegios: solo un superadministrador gestiona superadministradores.
            if self.instance and self.instance.is_superuser:
                raise serializers.ValidationError("Solo un superadministrador puede modificar esta cuenta.")
            if any(r.code == "superadmin" for r in attrs.get("roles", [])):
                raise serializers.ValidationError({"roles": "Solo un superadministrador puede asignar ese rol."})
        return super().validate(attrs)

    def create(self, validated):
        password = validated.pop("password")
        roles = validated.pop("roles", [])
        sections = validated.pop("sections", [])
        user = User(**validated)
        user.set_password(password)
        user.save()
        user.roles.set(roles)
        user.sections.set(sections)
        return user

    def update(self, instance, validated):
        password = validated.pop("password", None)
        user = super().update(instance, validated)
        if password:
            user.set_password(password)
            user.save(update_fields=["password"])
        return user


class MeSerializer(serializers.ModelSerializer):
    permissions = serializers.SerializerMethodField()
    section_ids = serializers.SerializerMethodField()
    must_setup_2fa = serializers.SerializerMethodField()
    roles = serializers.SlugRelatedField(slug_field="code", many=True, read_only=True)

    class Meta:
        model = User
        fields = ["id", "username", "email", "first_name", "last_name", "is_superuser", "default_section",
                  "all_sections", "permissions", "section_ids", "totp_enabled", "must_setup_2fa",
                  "email_alerts", "email_weekly_summary", "roles"]

    def get_must_setup_2fa(self, obj):
        return must_setup_2fa(obj)

    def get_permissions(self, obj):
        return sorted(obj.perm_codes())

    def get_section_ids(self, obj):
        ids = obj.section_ids()
        return None if ids is None else sorted(ids)


class PreferencesSerializer(serializers.ModelSerializer):
    class Meta:
        model = User
        fields = ["email", "email_alerts", "email_weekly_summary"]
        read_only_fields = ["email"]

    def validate(self, attrs):
        alerts = attrs.get("email_alerts", self.instance.email_alerts)
        weekly = attrs.get("email_weekly_summary", self.instance.email_weekly_summary)
        if (alerts != User.EmailAlerts.OFF or weekly) and not self.instance.email:
            raise serializers.ValidationError("Su usuario no tiene correo registrado; pida a un administrador que lo agregue.")
        return attrs
