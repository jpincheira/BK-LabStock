"""Protege el libro de movimientos y la auditoría a nivel de base de datos.

Aunque alguien eluda la aplicación (consola SQL, script), PostgreSQL rechaza UPDATE y DELETE
sobre estos registros. Las correcciones se hacen con movimientos de reversión.
"""
from django.db import migrations

FORWARD = """
CREATE OR REPLACE FUNCTION labstock_forbid_change() RETURNS trigger AS $$
BEGIN
    RAISE EXCEPTION 'Registro histórico inmutable: no se permite % en %', TG_OP, TG_TABLE_NAME
        USING ERRCODE = 'restrict_violation';
END;
$$ LANGUAGE plpgsql;

CREATE TRIGGER stockmovement_immutable BEFORE UPDATE OR DELETE ON inventory_stockmovement
    FOR EACH ROW EXECUTE FUNCTION labstock_forbid_change();
CREATE TRIGGER auditlog_immutable BEFORE UPDATE OR DELETE ON core_auditlog
    FOR EACH ROW EXECUTE FUNCTION labstock_forbid_change();
"""
REVERSE = """
DROP TRIGGER IF EXISTS stockmovement_immutable ON inventory_stockmovement;
DROP TRIGGER IF EXISTS auditlog_immutable ON core_auditlog;
DROP FUNCTION IF EXISTS labstock_forbid_change();
"""


class Migration(migrations.Migration):
    dependencies = [("inventory", "0001_initial"), ("core", "0001_initial")]
    operations = [migrations.RunSQL(FORWARD, REVERSE)]
