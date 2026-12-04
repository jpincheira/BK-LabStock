import datetime
import threading
from decimal import Decimal

import pytest
from django.db import connection, connections
from django.db.models import Sum
from django.db.utils import IntegrityError, InternalError, ProgrammingError

from apps.core.exceptions import BusinessError, ConfirmationRequired
from apps.core.models import AuditLog, ImmutableError, OptionItem, SystemSetting
from apps.inventory import gs1, services
from apps.inventory.models import Lot, StockBalance, StockMovement

from .conftest import World, days


def balance(lot, location):
    return StockBalance.objects.get(lot=lot, location=location).quantity


def consume(w, lot, qty=1, user=None, location=None, **kw):
    return services.consume(user=user or w.operator, lot=lot, location=location or w.loc_a, quantity=qty,
                            reason=kw.pop("reason", w.reason), **kw)


# ------------------------------------------------------------------ ingresos

def test_receipt_with_multiple_lots_creates_balances_and_movements(world):
    w = world
    receipt, _ = services.register_receipt(user=w.admin, section=w.sec_a, items=[
        {"product": w.product, "location": w.loc_a, "lot_number": "L1", "expiry_date": days(30), "quantity": 5},
        {"product": w.product, "location": w.loc_a2, "lot_number": "L2", "expiry_date": days(60), "quantity": 3},
        {"product": w.product, "location": w.loc_a2, "lot_number": "L1", "expiry_date": days(30), "quantity": 2},
    ])
    assert receipt.number.startswith("ING-")
    assert Lot.objects.count() == 2
    l1 = Lot.objects.get(lot_number="L1")
    assert l1.internal_code and balance(l1, w.loc_a) == 5 and balance(l1, w.loc_a2) == 2
    assert StockMovement.objects.filter(type="IN").count() == 3


def test_receipt_is_all_or_nothing(world):
    w = world
    with pytest.raises(BusinessError):
        services.register_receipt(user=w.admin, section=w.sec_a, items=[
            {"product": w.product, "location": w.loc_a, "lot_number": "L1", "expiry_date": days(30), "quantity": 5},
            {"product": w.product, "location": w.loc_b, "lot_number": "L2", "expiry_date": days(30), "quantity": 1},
        ])
    assert not Lot.objects.exists() and not StockMovement.objects.exists()


def test_product_requiring_quarantine_enters_blocked_and_can_be_released(world):
    w = world
    w.product.requires_quarantine = True
    w.product.save()
    lot = w.receive("Q1", 4)
    assert lot.quality_status == "quarantine"
    with pytest.raises(services.LotBlocked):
        consume(w, lot)
    services.set_quality_status(lot=lot, status="approved", user=w.supervisor)
    consume(w, lot)
    assert balance(lot, w.loc_a) == 3
    assert AuditLog.objects.filter(action="lot_status_change", object_id=str(lot.pk)).exists()


def test_invalid_quality_transition_is_rejected(world):
    lot = world.receive("W1", 1)
    services.set_quality_status(lot=lot, status="withdrawn", user=world.admin)
    with pytest.raises(BusinessError):
        services.set_quality_status(lot=lot, status="approved", user=world.admin)


def test_storage_temperature_conflict_generates_warning(world):
    w = world
    w.product.storage_temperature = OptionItem.objects.get(option_list__code="temperaturas_almacenamiento", code="menos_20")
    w.product.save()
    _, warnings = services.register_receipt(user=w.admin, section=w.sec_a, items=[
        {"product": w.product, "location": w.loc_a, "lot_number": "T1", "expiry_date": days(30), "quantity": 1}])
    assert warnings and "no cumple" in warnings[0]


# ------------------------------------------------------------------ consumo

def test_consume_discounts_and_records_before_after(world):
    lot = world.receive("L1", 5)
    mv = consume(world, lot, 2)
    assert (mv.balance_before, mv.quantity, mv.balance_after) == (5, -2, 3)
    assert balance(lot, world.loc_a) == 3


def test_stock_can_never_go_negative(world):
    lot = world.receive("L1", 2)
    with pytest.raises(services.InsufficientStock):
        consume(world, lot, 3)
    assert balance(lot, world.loc_a) == 2
    with pytest.raises(IntegrityError):  # la base de datos también lo impide
        StockBalance.objects.filter(lot=lot).update(quantity=-1)


def test_expired_lot_blocked_for_routine_use_but_can_be_written_off(world):
    w = world
    lot = w.receive("OLD", 3, expiry=-1)
    with pytest.raises(services.LotBlocked):
        consume(w, lot)
    with pytest.raises(services.Forbidden):  # el operador no puede dar de baja
        consume(w, lot, reason=w.reason_for("vencimiento"))
    mv = consume(w, lot, 3, user=w.supervisor, reason=w.reason_for("vencimiento"))
    assert mv.balance_after == 0


def test_fefo_warning_and_override(world):
    w = world
    older = w.receive("SOON", 2, expiry=20)
    newer = w.receive("LATER", 2, expiry=200)
    consume(w, older)  # el lote más próximo no genera advertencia
    with pytest.raises(ConfirmationRequired) as exc:
        consume(w, newer)
    fefo = exc.value.extra["fefo"]
    assert fefo["recommended_lot"] == "SOON" and fefo["recommended_location"] == "Refrigerador 1"
    with pytest.raises(services.Forbidden):  # operador sin permiso de continuar
        consume(w, newer, confirm_fefo=True, justification="x")
    with pytest.raises(BusinessError):  # supervisor debe justificar
        consume(w, newer, user=w.supervisor, confirm_fefo=True)
    mv = consume(w, newer, user=w.supervisor, confirm_fefo=True, justification="Lote SOON reservado para QC")
    assert mv.justification


def test_fefo_ignores_blocked_expired_and_out_of_scope_lots(world):
    w = world
    w.receive("EXPIRED", 2, expiry=-5)
    quarantined = w.receive("QUAR", 2, expiry=10)
    services.set_quality_status(lot=quarantined, status="quarantine", user=w.admin)
    w.receive("OTHER-SECTION", 2, expiry=10, location=w.loc_b)
    newer = w.receive("LATER", 2, expiry=200)
    consume(w, newer)  # ninguna alternativa válida dentro del ámbito del operador


def test_effective_expiry_uses_most_restrictive_date(world):
    w = world
    lot = w.receive("OPEN", 2, expiry=200)
    assert lot.effective_expiry == days(200)
    lot.opened_at = days(-10)
    lot.save()
    assert lot.effective_expiry == days(20)  # apertura + 30 días de estabilidad
    lot.opened_at = days(-31)
    lot.save()
    assert lot.is_expired
    with pytest.raises(services.LotBlocked):
        consume(w, Lot.objects.get(pk=lot.pk))
    short = w.receive("SHORT", 1, expiry=5)
    short.opened_at = days(0)
    assert short.effective_expiry == days(5)  # el vencimiento original es más restrictivo


def test_duplicate_scan_requires_confirmation(world):
    w = world
    SystemSetting.put("duplicate_scan_seconds", 5)
    lot = w.receive("L1", 5)
    consume(w, lot)
    with pytest.raises(ConfirmationRequired) as exc:
        consume(w, lot)
    assert exc.value.extra["confirm"] == "duplicate"
    consume(w, lot, confirm_duplicate=True)
    assert balance(lot, w.loc_a) == 3


def test_idempotency_key_prevents_double_discount(world):
    lot = world.receive("L1", 5)
    first = consume(world, lot, idempotency_key="abc-123")
    again = consume(world, lot, idempotency_key="abc-123")
    assert first.pk == again.pk and balance(lot, world.loc_a) == 4


def test_user_cannot_consume_outside_their_sections(world):
    lot = world.receive("L1", 5, location=world.loc_b)
    with pytest.raises(services.Forbidden):
        consume(world, lot, location=world.loc_b)


# ------------------------------------------------------------------ reversión e inmutabilidad

def test_reversal_compensates_and_cannot_be_repeated(world):
    w = world
    lot = w.receive("L1", 5)
    mv = consume(w, lot, 2)
    rev = services.reverse_movement(movement=mv, user=w.supervisor, justification="Error de digitación")
    assert rev.quantity == 2 and balance(lot, w.loc_a) == 5 and rev.reverses_id == mv.pk
    with pytest.raises(BusinessError):
        services.reverse_movement(movement=mv, user=w.supervisor, justification="otra vez")
    with pytest.raises(BusinessError):
        services.reverse_movement(movement=rev, user=w.supervisor, justification="revertir reversión")


def test_reversing_receipt_already_consumed_is_blocked(world):
    w = world
    lot = w.receive("L1", 5)
    receipt_mv = StockMovement.objects.get(type="IN")
    consume(w, lot, 4)
    with pytest.raises(services.InsufficientStock):
        services.reverse_movement(movement=receipt_mv, user=w.admin, justification="Ingreso erróneo")


def test_movements_are_immutable_in_orm_and_database(world):
    lot = world.receive("L1", 5)
    mv = StockMovement.objects.get()
    mv.quantity = 99
    with pytest.raises(ImmutableError):
        mv.save()
    with pytest.raises(ImmutableError):
        mv.delete()
    with pytest.raises(ImmutableError):
        StockMovement.objects.all().delete()
    for sql in ("UPDATE inventory_stockmovement SET quantity = 99", "DELETE FROM inventory_stockmovement",
                "DELETE FROM core_auditlog"):
        AuditLog.objects.create(action="x")
        with pytest.raises((InternalError, IntegrityError, ProgrammingError)):
            with connection.cursor() as cur, __import__("django").db.transaction.atomic():
                cur.execute(sql)
    assert StockMovement.objects.get().quantity == 5


def test_ledger_always_matches_balances(world):
    w = world
    a = w.receive("A", 10, expiry=30)
    b = w.receive("B", 7, expiry=30, location=w.loc_a2)
    consume(w, a, 3)
    mv = consume(w, b, 2, location=w.loc_a2)
    services.reverse_movement(movement=mv, user=w.admin, justification="prueba")
    consume(w, a, Decimal("0.5"))
    for bal in StockBalance.objects.all():
        total = StockMovement.objects.filter(lot=bal.lot, location=bal.location).aggregate(t=Sum("quantity"))["t"]
        assert total == bal.quantity


# ------------------------------------------------------------------ concurrencia

@pytest.mark.django_db(transaction=True)
def test_concurrent_consumption_never_oversells():
    w = World()
    lot = w.receive("RACE", 5)
    results, barrier = [], threading.Barrier(12)

    def worker():
        try:
            barrier.wait()
            consume(w, lot)
            results.append("ok")
        except services.InsufficientStock:
            results.append("insufficient")
        finally:
            connections.close_all()

    threads = [threading.Thread(target=worker) for _ in range(12)]
    [t.start() for t in threads]
    [t.join() for t in threads]
    assert results.count("ok") == 5 and results.count("insufficient") == 7
    assert balance(lot, w.loc_a) == 0
    assert StockMovement.objects.filter(type="OUT").count() == 5


# ------------------------------------------------------------------ escaneo y GS1

def test_gs1_parsing():
    raw = gs1.parse("0107800000000017172612311024A77\x1d21SER9")
    assert raw == {"gtin": "07800000000017", "expiry": datetime.date(2026, 12, 31), "lot": "24A77", "serial": "SER9"}
    par = gs1.parse("(01)07800000000017(17)260600(10)LOTE-1")
    assert par["expiry"] == datetime.date(2026, 6, 30) and par["lot"] == "LOTE-1"
    assert gs1.parse("]d20107800000000017")["gtin"] == "07800000000017"
    assert gs1.parse("P-001") == {} and gs1.parse("7800000000017") == {}


def test_scan_resolution(world):
    w = world
    l1 = w.receive("24A77", 3, expiry=30)
    w.receive("24B10", 3, expiry=90)
    w.receive("ELSEWHERE", 3, expiry=5, location=w.loc_b)
    by_lot = services.resolve_scan(l1.internal_code, w.operator)
    assert by_lot["lot"] == l1 and len(by_lot["candidates"]) == 1
    by_gs1 = services.resolve_scan("010780000000001717261231" + "1024A77", w.operator)
    assert by_gs1["lot"] == l1
    by_product = services.resolve_scan("07800000000017", w.operator)
    assert by_product["lot"] is None
    assert [c.lot.lot_number for c in by_product["candidates"]] == ["24A77", "24B10"]  # FEFO y solo su sección
    with pytest.raises(BusinessError):
        services.resolve_scan("NO-EXISTE", w.operator)
