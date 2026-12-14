"""Carga datos ficticios de demostración. Nunca se ejecuta automáticamente.

Los datos se crean mediante los mismos servicios transaccionales que usa la aplicación,
por lo que el libro de movimientos y los saldos quedan consistentes.
"""
import datetime
from decimal import Decimal

from django.contrib.auth import get_user_model
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from apps.accounts.defaults import ensure_default_roles
from apps.accounts.models import Role
from apps.catalog.models import Brand, Category, Product, ProductSupplier, Supplier, UnitOfMeasure, normalize_name
from apps.core.defaults import ensure_base_catalogs
from apps.core.models import OptionItem, Section, SystemSetting
from apps.inventory import services
from apps.inventory.models import Location, Lot


from apps.organization.services import adopt_location


class Command(BaseCommand):
    help = "Carga datos de demostración (secciones, productos, lotes y movimientos ficticios)."

    def add_arguments(self, parser):
        parser.add_argument("--admin-user", help="Usuario que figurará como responsable de los movimientos.")

    @transaction.atomic
    def handle(self, *args, **opts):
        User = get_user_model()
        if Product.objects.filter(internal_code__startswith="DEMO-").exists():
            raise CommandError("Los datos de demostración ya fueron cargados.")
        admin = (User.objects.filter(username=opts["admin_user"]).first() if opts["admin_user"]
                 else User.objects.filter(is_superuser=True).first())
        if admin is None:
            raise CommandError("Primero complete el asistente inicial para crear el administrador.")
        ensure_default_roles()
        ensure_base_catalogs()
        today = datetime.date.today()

        sections = {c: Section.objects.get_or_create(code=c, defaults={"name": n})[0] for c, n in [
            ("BM", "Biología Molecular"), ("MIC", "Microbiología"), ("HEM", "Hematología"),
            ("QC", "Química Clínica"), ("BOD", "Bodega central")]}
        locs = {}
        for code, name, typ, sec, tmin, tmax, parent in [
            ("BM-REF01", "Refrigerador 01", "fridge", "BM", 2, 8, None),
            ("BM-REF01-B2", "Bandeja 02", "tray", "BM", 2, 8, "BM-REF01"),
            ("BM-CON01", "Congelador -20 °C", "freezer", "BM", -25, -15, None),
            ("MIC-REF01", "Refrigerador Microbiología", "fridge", "MIC", 2, 8, None),
            ("HEM-EST01", "Estantería Hematología", "shelf", "HEM", 15, 25, None),
            ("QC-REF01", "Refrigerador Química", "fridge", "QC", 2, 8, None),
            ("BOD-EST01", "Estantería A", "shelf", "BOD", 15, 25, None),
            ("BOD-CUA01", "Área de cuarentena", "quarantine", "BOD", None, None, None),
        ]:
            locs[code] = Location.objects.get_or_create(code=code, defaults={
                "name": name, "type": typ, "section": sections[sec], "temp_min": tmin, "temp_max": tmax,
                "parent": locs.get(parent)})[0]
            # 1.7.0: cada ubicación de demostración queda registrada en la estructura física central.
            adopt_location(locs[code], note="Datos de demostración.")

        cats = {n: Category.objects.get_or_create(name=n, parent=None)[0]
                for n in ["Reactivos", "Controles", "Calibradores", "Consumibles"]}
        unit = {u.code: u for u in UnitOfMeasure.objects.all()}
        sup1 = Supplier.objects.get_or_create(legal_name="Proveedor Demo Diagnóstica SpA", defaults={
            "trade_name": "DemoDiag", "tax_id": "76.000.001-K", "lead_time_days": 15, "email": "ventas@demodiag.example"})[0]
        sup2 = Supplier.objects.get_or_create(legal_name="Insumos Demo Ltda.", defaults={
            "trade_name": "InsuDemo", "tax_id": "76.000.002-8", "lead_time_days": 7})[0]

        brands = {n: Brand.objects.get_or_create(normalized_name=normalize_name(n), defaults={"name": n})[0]
                  for n in ["DemoGen", "MicroDemo", "HemaDemo", "QuimDemo", "PlastiDemo"]}
        sup1.brands.add(brands["DemoGen"], brands["HemaDemo"], brands["QuimDemo"], brands["PlastiDemo"])
        sup2.brands.add(brands["MicroDemo"], brands["PlastiDemo"])
        temps = {o.code: o for o in OptionItem.objects.filter(option_list__code="temperaturas_almacenamiento")}
        equipos = {o.label: o for o in OptionItem.objects.filter(option_list__code__in=["equipos", "metodologias"])}

        def product(code, name, cat, u, brand=None, suppliers=(), temp=None, equipment=(), **kw):
            p = Product.objects.create(internal_code=code, name=name, category=cats[cat], unit=unit[u],
                                       brand=brands.get(brand), storage_temperature=temps.get(temp), **kw)
            for i, s in enumerate(suppliers):
                ProductSupplier.objects.create(product=p, supplier=s, is_preferred=i == 0)
            for label in equipment:
                if label in equipos:
                    (p.equipment if equipos[label].option_list.code == "equipos" else p.methodologies).add(equipos[label])
            return p

        p_pcr = product("DEMO-0001", "Kit PCR SARS-CoV-2 (100 rx)", "Reactivos", "kit", brand="DemoGen", suppliers=[sup1],
                        temp="menos_20", equipment=["CFX96", "PCR en tiempo real"],
                        catalog_number="DG-100", manufacturer_barcode="07800000000017", tests_per_kit=100,
                        min_stock=4, reference_price=Decimal("480000"), regulatory_class="IVD", requires_quarantine=True,
                        stability_after_opening_days=30)
        p_ext = product("DEMO-0002", "Kit extracción de ácidos nucleicos (50 prep)", "Reactivos", "kit",
                        brand="DemoGen", suppliers=[sup1], temp="15_a_25", equipment=["Extracción de ácidos nucleicos"],
                        catalog_number="DG-EX50", min_stock=3, reference_price=Decimal("310000"), regulatory_class="IVD")
        p_agar = product("DEMO-0003", "Agar sangre, placa 90 mm", "Reactivos", "un", brand="MicroDemo", suppliers=[sup2],
                         temp="2_a_8", min_stock=50, reference_price=Decimal("650"))
        p_ctrl = product("DEMO-0004", "Control hematológico nivel normal", "Controles", "frasco",
                         brand="HemaDemo", suppliers=[sup1], temp="2_a_8", min_stock=2,
                         reference_price=Decimal("85"), currency="USD", stability_after_opening_days=14)
        p_gluc = product("DEMO-0005", "Reactivo glucosa oxidasa 4x100 mL", "Reactivos", "kit",
                         brand="QuimDemo", suppliers=[sup1], temp="2_a_8", min_stock=5, reference_price=Decimal("42000"))
        p_tips = product("DEMO-0006", "Puntas con filtro 200 µL (caja 96)", "Consumibles", "caja",
                         brand="PlastiDemo", suppliers=[sup2, sup1], temp="temperatura_ambiente", min_stock=20,
                         has_expiry=False, reference_price=Decimal("6500"))
        p_tube = product("DEMO-0007", "Tubos EDTA 4 mL (rack 100)", "Consumibles", "caja",
                         brand="PlastiDemo", suppliers=[sup2], temp="temperatura_ambiente", min_stock=10,
                         reference_price=Decimal("12000"))

        def d(days):
            return today + datetime.timedelta(days=days)

        def receive(sec, supplier, items, back=0):
            services.register_receipt(
                user=admin, section=sections[sec], supplier=supplier, received_at=d(-back),
                document_number=f"GD-DEMO-{sec}-{back}", items=[
                    {"product": p, "location": locs[loc], "lot_number": lot, "expiry_date": exp, "quantity": q,
                     "unit_price": p.reference_price, "currency": p.currency} for p, loc, lot, exp, q in items])

        receive("BM", sup1, [(p_pcr, "BM-CON01", "PCR2401", d(45), 3), (p_pcr, "BM-CON01", "PCR2402", d(200), 6),
                             (p_ext, "BM-REF01-B2", "EXT889", d(20), 2), (p_tips, "BM-REF01", "TIP001", None, 30)], 40)
        receive("MIC", sup2, [(p_agar, "MIC-REF01", "AG-0412", d(12), 120), (p_agar, "MIC-REF01", "AG-0398", d(-3), 15)], 25)
        receive("HEM", sup1, [(p_ctrl, "HEM-EST01", "HC7781", d(90), 4), (p_tube, "HEM-EST01", "ED5520", d(400), 8)], 20)
        receive("QC", sup1, [(p_gluc, "QC-REF01", "GLU3301", d(150), 4), (p_gluc, "QC-REF01", "GLU3290", d(25), 2)], 15)
        receive("BOD", sup2, [(p_tips, "BOD-EST01", "TIP002", None, 60), (p_tube, "BOD-EST01", "ED5600", d(500), 25)], 10)

        # Un lote de PCR liberado y otro que permanece en cuarentena.
        services.set_quality_status(lot=Lot.objects.get(lot_number="PCR2401"), status="approved", user=admin,
                                    notes="Datos de demostración")
        reason = OptionItem.objects.get(option_list__code="motivos_egreso", code="consumo_rutinario")
        SystemSetting.put("duplicate_scan_seconds", 0)
        for lot_no, loc, qty in [("PCR2401", "BM-CON01", 1), ("AG-0412", "MIC-REF01", 35), ("TIP001", "BM-REF01", 12),
                                 ("GLU3290", "QC-REF01", 1), ("ED5520", "HEM-EST01", 3), ("HC7781", "HEM-EST01", 1)]:
            services.consume(user=admin, lot=Lot.objects.get(lot_number=lot_no), location=locs[loc], quantity=qty,
                             reason=reason, notes="Datos de demostración")
        SystemSetting.put("duplicate_scan_seconds", SystemSetting.DEFAULTS["duplicate_scan_seconds"])

        if not User.objects.filter(username="operador.demo").exists():
            op = User(username="operador.demo", first_name="Operador", last_name="Demo",
                      default_section=sections["BM"], is_active=False)
            op.set_unusable_password()
            op.save()
            op.roles.add(Role.objects.get(code="operator"))
            op.sections.add(sections["BM"])
        self.stdout.write(self.style.SUCCESS(
            "Datos de demostración cargados. El usuario «operador.demo» queda inactivo y sin contraseña: "
            "asígnele una desde Usuarios si desea probar el rol operador."))
