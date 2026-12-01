import datetime
from decimal import Decimal

import pytest
from rest_framework.test import APIClient

from apps.accounts.defaults import ensure_default_roles
from apps.accounts.models import Role, User
from apps.catalog.models import Product, UnitOfMeasure
from apps.core.defaults import ensure_base_catalogs
from apps.core.models import OptionItem, Section, SystemSetting
from apps.inventory import services
from apps.inventory.models import Location

PASSWORD = "Clave-de-prueba-2025"


def days(n):
    return datetime.date.today() + datetime.timedelta(days=n)


class World:
    """Escenario mínimo: dos secciones, ubicaciones, un producto y usuarios por rol."""

    def __init__(self):
        ensure_default_roles()
        ensure_base_catalogs()
        SystemSetting.put("duplicate_scan_seconds", 0)
        self.sec_a = Section.objects.create(code="BM", name="Biología Molecular")
        self.sec_b = Section.objects.create(code="MIC", name="Microbiología")
        self.loc_a = Location.objects.create(code="BM-R1", name="Refrigerador 1", section=self.sec_a,
                                             type="fridge", temp_min=2, temp_max=8)
        self.loc_a2 = Location.objects.create(code="BM-R2", name="Refrigerador 2", section=self.sec_a)
        self.loc_b = Location.objects.create(code="MIC-R1", name="Refrigerador M", section=self.sec_b)
        self.unit = UnitOfMeasure.objects.get(code="kit")
        self.product = Product.objects.create(internal_code="P-001", name="Kit PCR", unit=self.unit,
                                              manufacturer_barcode="07800000000017", min_stock=2,
                                              reference_price=Decimal("1000"), stability_after_opening_days=30)
        self.admin = User.objects.create_superuser("admin", "a@example.com", PASSWORD)
        self.supervisor = self.user("supervisor", "supervisor", [self.sec_a])
        self.operator = self.user("operador", "operator", [self.sec_a])
        self.operator_b = self.user("operador_b", "operator", [self.sec_b])
        self.auditor = self.user("auditor", "auditor", [self.sec_a, self.sec_b])
        self.reason = self.reason_for("consumo_rutinario")

    def user(self, username, role, sections):
        u = User.objects.create_user(username, password=PASSWORD)
        u.roles.add(Role.objects.get(code=role))
        u.sections.set(sections)
        return u

    def reason_for(self, code):
        return OptionItem.objects.get(option_list__code="motivos_egreso", code=code)

    def receive(self, lot_number, qty, expiry=120, location=None, product=None, user=None):
        location = location or self.loc_a
        receipt, _ = services.register_receipt(
            user=user or self.admin, section=location.section,
            items=[{"product": product or self.product, "location": location, "lot_number": lot_number,
                    "expiry_date": days(expiry) if expiry is not None else None, "quantity": qty}])
        return receipt.items.get().lot

    def client(self, user):
        c = APIClient()
        c.force_authenticate(user)
        return c


@pytest.fixture
def world(db):
    return World()
