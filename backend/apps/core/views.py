from django.conf import settings
from django.contrib.auth import get_user_model, login
from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError as DjangoValidationError
from django.db import connection, transaction
from rest_framework import mixins, serializers, viewsets
from rest_framework.decorators import action
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.views import APIView

from .audit import AuditedViewSetMixin, audit, visible_audit
from .dependencies import DependencyAwareMixin
from .exceptions import BusinessError
from .models import AuditLog, HelpArticle, OptionItem, OptionList, Section, SystemSetting
from .serializers import AuditLogSerializer, HelpArticleSerializer, OptionItemSerializer, OptionListSerializer, SectionSerializer


class NoDeleteModelViewSet(
    AuditedViewSetMixin,
    mixins.CreateModelMixin,
    mixins.RetrieveModelMixin,
    mixins.UpdateModelMixin,
    mixins.ListModelMixin,
    viewsets.GenericViewSet,
):
    """CRUD sin eliminación física: los registros se desactivan para conservar la trazabilidad."""


def crud_perms(view_perm, manage_perm):
    return {
        "list": view_perm,
        "retrieve": view_perm,
        "create": manage_perm,
        "update": manage_perm,
        "partial_update": manage_perm,
    }


class PublicInfoView(APIView):
    """Datos mínimos para la pantalla de acceso y el asistente inicial (sin autenticación)."""

    permission_classes = [AllowAny]
    authentication_classes = []

    def get(self, request):
        values = SystemSetting.all_values()
        data = {k: values[k] for k in SystemSetting.PUBLIC_KEYS}
        data["needs_setup"] = not get_user_model().objects.exists()
        data["version"] = settings.APP_VERSION
        from apps.custom.branding import icon_info

        data["icon"] = icon_info()
        return Response(data)


class SetupSerializer(serializers.Serializer):
    lab_name = serializers.CharField(max_length=150)
    app_name = serializers.CharField(max_length=80, required=False, default="LabStock Manager")
    username = serializers.CharField(max_length=150)
    email = serializers.EmailField()
    first_name = serializers.CharField(max_length=150, required=False, allow_blank=True, default="")
    last_name = serializers.CharField(max_length=150, required=False, allow_blank=True, default="")
    password = serializers.CharField(write_only=True)
    load_base_catalogs = serializers.BooleanField(required=False, default=True)

    def validate_password(self, value):
        try:
            validate_password(value)
        except DjangoValidationError as exc:
            raise serializers.ValidationError(list(exc.messages))
        return value


class SetupView(APIView):
    """Asistente inicial: crea el administrador principal. Solo funciona si no existe ningún usuario."""

    permission_classes = [AllowAny]
    authentication_classes = []

    @transaction.atomic
    def post(self, request):
        User = get_user_model()
        # Bloqueo consultivo: evita que dos solicitudes simultáneas creen dos administradores.
        with connection.cursor() as cur:
            cur.execute("SELECT pg_advisory_xact_lock(741001)")
        if User.objects.exists():
            raise BusinessError("El sistema ya fue configurado.")
        ser = SetupSerializer(data=request.data)
        ser.is_valid(raise_exception=True)
        d = ser.validated_data
        user = User.objects.create_superuser(
            username=d["username"], email=d["email"], password=d["password"],
            first_name=d["first_name"], last_name=d["last_name"], all_sections=True,
        )
        from apps.accounts.defaults import ensure_default_roles
        from apps.core.defaults import ensure_base_catalogs

        ensure_default_roles()
        user.roles.add(*user.roles.model.objects.filter(code="superadmin"))
        if d["load_base_catalogs"]:
            ensure_base_catalogs()
        SystemSetting.put("lab_name", d["lab_name"], user)
        SystemSetting.put("app_name", d["app_name"], user)
        SystemSetting.put("setup_completed", True, user)
        audit("setup_completed", user=user, request=request, detail="Configuración inicial y creación del administrador.")
        login(request._request, user, backend="django.contrib.auth.backends.ModelBackend")
        return Response({"ok": True}, status=201)


class DemoDataView(APIView):
    """Carga los datos ficticios de demostración desde el asistente de puesta en marcha."""

    perm_map = {"POST": "settings.manage"}
    session_only = True

    def post(self, request):
        from django.core.management import CommandError, call_command
        try:
            call_command("seed_demo", admin_user=request.user.username)
        except CommandError as exc:
            raise BusinessError(str(exc))
        audit("demo_data_loaded", request=request, detail="Datos de demostración cargados desde el asistente.")
        return Response({"ok": True})


class SettingsView(APIView):
    perm_map = {"GET": None, "PUT": "settings.manage"}

    # Claves que se administran por su propio endpoint validado (p. ej. el ícono, que se sanea al subirlo).
    MANAGED_ELSEWHERE = ("setup_completed", "app_icon", "supply_preferences")

    @staticmethod
    def _values():
        values = SystemSetting.all_values()
        values.pop("app_icon", None)
        values.pop("supply_preferences", None)
        return values

    def get(self, request):
        return Response(self._values())

    def put(self, request):
        current = SystemSetting.all_values()
        policy = request.data.get("reception_purchase_without_order")
        if policy is not None and policy not in ("allow", "permission", "deny"):
            raise BusinessError("Política de ingresos por compra sin orden no válida.")
        if request.data.get("require_2fa") is True and not current.get("require_2fa") and not request.user.totp_enabled:
            return Response({"detail": "Active primero la verificación en dos pasos en su propia cuenta "
                                       "(menú de usuario › Seguridad); de lo contrario quedaría sin acceso."}, status=400)
        changes = {}
        for key, value in request.data.items():
            if key not in SystemSetting.DEFAULTS or key in self.MANAGED_ELSEWHERE:
                continue
            if current.get(key) != value:
                changes[key] = [current.get(key), value]
                SystemSetting.put(key, value, request.user)
        if changes:
            audit("settings_update", request=request, entity="systemsetting", changes=changes)
        return Response(self._values())


class SectionViewSet(NoDeleteModelViewSet):
    queryset = Section.objects.select_related("parent")
    serializer_class = SectionSerializer
    perm_map = crud_perms(None, "sections.manage")
    filterset_fields = ["is_active", "parent"]
    search_fields = ["name", "code"]

    def get_queryset(self):
        qs = super().get_queryset()
        ids = self.request.user.section_ids()
        return qs if ids is None else qs.filter(id__in=ids)


class OptionListViewSet(NoDeleteModelViewSet):
    queryset = OptionList.objects.prefetch_related("items")
    serializer_class = OptionListSerializer
    perm_map = crud_perms(None, "catalogs.manage")
    lookup_field = "code"
    pagination_class = None


class OptionItemViewSet(DependencyAwareMixin, NoDeleteModelViewSet):
    """Opciones de las listas de Categorías y listas. Se eliminan solo si nada las usa; si no, se desactivan."""

    queryset = OptionItem.objects.select_related("option_list")
    serializer_class = OptionItemSerializer
    perm_map = {**crud_perms(None, "catalogs.manage"), "destroy": "catalogs.manage", "usage": None,
                "reorder": "catalogs.manage", "move": "catalogs.manage"}
    filterset_fields = ["option_list", "option_list__code", "is_active"]
    search_fields = ["label", "code"]
    pagination_class = None
    entity_label = "La opción"

    MOVABLE = {"equipos": "equipment", "metodologias": "methodologies"}

    @action(detail=True, methods=["post"])
    @transaction.atomic
    def move(self, request, pk=None):
        """Mueve una opción entre Equipos y Metodologías llevando consigo sus asociaciones con reactivos."""
        from apps.catalog.models import Product, normalize_name

        item = self.get_object()
        target = OptionList.objects.filter(code=request.data.get("to")).first()
        if item.option_list.code not in self.MOVABLE or target is None or target.code not in self.MOVABLE \
                or target.pk == item.option_list_id:
            raise BusinessError("Solo se puede mover una opción entre las listas Equipos y Metodologías.")
        if any(normalize_name(x) == normalize_name(item.label) for x in target.items.values_list("label", flat=True)):
            raise BusinessError(f"Ya existe «{item.label}» en {target.name}.")
        old_field, new_field = self.MOVABLE[item.option_list.code], self.MOVABLE[target.code]
        products = list(Product.objects.filter(**{old_field: item}))
        for p in products:
            getattr(p, old_field).remove(item)
            getattr(p, new_field).add(item)
        source = item.option_list.name
        item.option_list = target
        item.position = target.items.count()
        if OptionItem.objects.filter(option_list=target, code=item.code).exists():
            item.code = f"{item.code[:50]}_{item.pk}"
        item.save()
        audit("update", request=request, obj=item, changes={"option_list": [source, target.name]},
              detail=f"Movida con {len(products)} reactivos asociados.")
        return Response(OptionItemSerializer(item).data)


class AuditLogViewSet(viewsets.ReadOnlyModelViewSet):
    def get_queryset(self):
        return visible_audit(self.request.user)

    queryset = AuditLog.objects.all()
    serializer_class = AuditLogSerializer
    perm_map = {"list": "audit.view", "retrieve": "audit.view"}
    filterset_fields = {"action": ["exact"], "entity": ["exact"], "user": ["exact"], "object_id": ["exact"],
                        "created_at": ["gte", "lte"]}
    search_fields = ["username", "object_repr", "detail", "action"]


class HelpArticleViewSet(AuditedViewSetMixin, viewsets.ModelViewSet):
    """Artículos de ayuda del laboratorio. Todos los usuarios leen los activos; `help.manage` los administra."""

    serializer_class = HelpArticleSerializer
    perm_map = {**crud_perms(None, "help.manage"), "destroy": "help.manage"}
    pagination_class = None
    search_fields = ["title", "module", "body"]
    audit_exclude = ("updated_by",)

    def get_queryset(self):
        qs = HelpArticle.objects.select_related("updated_by")
        return qs if self.request.user.has_code("help.manage") else qs.filter(is_active=True)

    def perform_create(self, serializer):
        serializer.validated_data["updated_by"] = self.request.user
        super().perform_create(serializer)

    def perform_update(self, serializer):
        serializer.validated_data["updated_by"] = self.request.user
        super().perform_update(serializer)

    def perform_destroy(self, instance):
        audit("delete", request=self.request, obj=instance, detail=instance.title)
        instance.delete()


class EmailSettingsView(APIView):
    """Servidor SMTP. La contraseña es de solo escritura: se guarda cifrada y nunca se devuelve."""

    perm_map = {"GET": "settings.manage", "PUT": "settings.manage"}
    session_only = True

    def get(self, request):
        from . import mailer

        return Response(mailer.public_config())

    def put(self, request):
        from . import mailer

        before = mailer.public_config()
        try:
            mailer.save_config(request.data, request.user)
        except mailer.MailError as exc:
            raise BusinessError(str(exc))
        after = mailer.public_config()
        changes = {k: [before[k], after[k]] for k in after if before.get(k) != after[k]}
        if request.data.get("password"):
            changes["password"] = ["***", "*** (cambiada)"]
        audit("email_settings_update", request=request, entity="systemsetting", changes=changes)
        return Response(after)


class EmailTestView(APIView):
    perm_map = {"POST": "settings.manage"}

    def post(self, request):
        from . import mailer

        to = request.data.get("to") or request.user.email
        if not to:
            raise BusinessError("Indique un destinatario (su usuario no tiene correo).")
        app = SystemSetting.get("app_name") or "LabStock Manager"
        try:
            entry = mailer.send(kind="test", to=to, user=request.user, subject=f"{app}: correo de prueba",
                                body="Este es un correo de prueba. Si lo recibió, el envío de correo está bien configurado.")
        except mailer.MailError as exc:
            raise BusinessError(str(exc))
        return Response({"ok": True, "to": entry.to})


class EmailLogSerializer(serializers.ModelSerializer):
    username = serializers.CharField(source="user.username", default=None, read_only=True)
    kind_label = serializers.SerializerMethodField()
    KINDS = {"test": "Prueba", "alerts": "Alertas", "alerts_digest": "Resumen diario de alertas",
             "section_alerts": "Alertas de sección", "weekly_summary": "Resumen semanal",
             "scheduled_report": "Informe programado", "report": "Informe", "purchase_order": "Orden de compra"}

    class Meta:
        from .models import EmailLog

        model = EmailLog
        fields = ["id", "kind", "kind_label", "to", "subject", "status", "error", "username", "created_at"]

    def get_kind_label(self, obj):
        return self.KINDS.get(obj.kind, obj.kind)


class EmailLogViewSet(viewsets.ReadOnlyModelViewSet):
    serializer_class = EmailLogSerializer
    perm_map = {"list": "settings.manage", "retrieve": "settings.manage"}
    filterset_fields = ["status", "kind"]

    def get_queryset(self):
        from .models import EmailLog

        return EmailLog.objects.select_related("user")
