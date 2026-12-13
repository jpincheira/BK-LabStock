"""Integridad a nivel de PostgreSQL y catálogos iniciales del módulo de muestras.

- Historial inmutable: eventos de muestras, movimientos de racks, lecturas, actas de descarte y versiones de plantillas
  rechazan UPDATE y DELETE aunque se use SQL directo (mismo disparador que el libro de movimientos).
- Jerarquías sin ciclos: un nivel físico o una división de un equipo no puede quedar dentro de sí mismo.
- Tipos de muestra, tipos de recipiente y plantillas de ejemplo (editables y desactivables).
"""
from django.db import migrations

IMMUTABLE = ["samples_sampleevent", "samples_rackmovement", "samples_storagescanevent", "samples_sampledisposal",
             "samples_racktemplateversion"]

FORWARD = "\n".join(
    f"CREATE TRIGGER {t}_immutable BEFORE UPDATE OR DELETE ON {t} FOR EACH ROW EXECUTE FUNCTION labstock_forbid_change();"
    for t in IMMUTABLE) + """
CREATE OR REPLACE FUNCTION labstock_samples_no_cycle() RETURNS trigger AS $$
DECLARE
    found boolean;
BEGIN
    IF NEW.parent_id IS NULL THEN
        RETURN NEW;
    END IF;
    EXECUTE format(
        'WITH RECURSIVE up(id, parent_id, depth) AS ('
        '  SELECT id, parent_id, 1 FROM %I WHERE id = $1'
        '  UNION ALL SELECT t.id, t.parent_id, up.depth + 1 FROM %I t JOIN up ON t.id = up.parent_id WHERE up.depth < 200'
        ') SELECT EXISTS (SELECT 1 FROM up WHERE id = $2)', TG_TABLE_NAME, TG_TABLE_NAME)
        INTO found USING NEW.parent_id, NEW.id;
    IF found THEN
        RAISE EXCEPTION 'La jerarquía no puede contener ciclos (%).', TG_TABLE_NAME USING ERRCODE = 'check_violation';
    END IF;
    RETURN NEW;
END;
$$ LANGUAGE plpgsql;
CREATE TRIGGER samples_storagenode_no_cycle BEFORE INSERT OR UPDATE OF parent_id ON samples_storagenode
    FOR EACH ROW EXECUTE FUNCTION labstock_samples_no_cycle();
CREATE TRIGGER samples_storagecompartment_no_cycle BEFORE INSERT OR UPDATE OF parent_id ON samples_storagecompartment
    FOR EACH ROW EXECUTE FUNCTION labstock_samples_no_cycle();
"""
REVERSE = "\n".join(f"DROP TRIGGER IF EXISTS {t}_immutable ON {t};" for t in IMMUTABLE) + """
DROP TRIGGER IF EXISTS samples_storagenode_no_cycle ON samples_storagenode;
DROP TRIGGER IF EXISTS samples_storagecompartment_no_cycle ON samples_storagecompartment;
DROP FUNCTION IF EXISTS labstock_samples_no_cycle();
"""

SAMPLE_TYPES = [("sangre-total", "Sangre total"), ("plasma", "Plasma"), ("suero", "Suero"), ("dna", "DNA extraído"),
                ("rna", "RNA extraído"), ("tejido", "Tejido"), ("hisopado", "Hisopado"), ("orina", "Orina"), ("otros", "Otros")]
CONTAINERS = [("microtubo-1-5", "Microtubo 1,5 mL", "1.5"), ("microtubo-0-5", "Microtubo 0,5 mL", "0.5"),
              ("tubo-primario-3-5", "Tubo de muestra primaria 3,5 mL", "3.5"), ("microtubo-2", "Microtubo 2 mL", "2"),
              ("criotubo", "Criotubo", None), ("otro", "Otro recipiente", None)]
TEMPLATES = [("Microtubos 1,5 mL — 9 × 9", 9, 9, "microtubo-1-5"), ("Microtubos 1,5 mL — 8 × 12", 8, 12, "microtubo-1-5"),
             ("Microtubos 0,5 mL — 10 × 10", 10, 10, "microtubo-0-5"), ("Tubos 3,5 mL — 6 × 8", 6, 8, "tubo-primario-3-5")]


def seed(apps, schema_editor):
    SampleType = apps.get_model("samples", "SampleType")
    ContainerType = apps.get_model("samples", "ContainerType")
    RackTemplate = apps.get_model("samples", "RackTemplate")
    RackTemplateVersion = apps.get_model("samples", "RackTemplateVersion")
    for i, (code, name) in enumerate(SAMPLE_TYPES):
        SampleType.objects.get_or_create(code=code, defaults={"name": name, "position": i * 10})
    for i, (code, name, vol) in enumerate(CONTAINERS):
        ContainerType.objects.get_or_create(code=code, defaults={"name": name, "volume_ml": vol, "position": i * 10})
    for name, rows, cols, ct in TEMPLATES:
        container = ContainerType.objects.get(code=ct)
        tpl, created = RackTemplate.objects.get_or_create(name=name, defaults={
            "rows": rows, "cols": cols, "container_type": container, "tube_volume_ml": container.volume_ml,
            "rack_type": "Gradilla", "shape": "circle", "naming": "alpha_num", "fill_order": "rows", "disabled_positions": []})
        if created:
            cfg = {"rows": rows, "cols": cols, "naming": "alpha_num", "fill_order": "rows", "row_prefix": "", "col_prefix": "",
                   "separator": "-", "seq_digits": 3, "disabled_positions": [], "shape": "circle", "orientation": "horizontal",
                   "rack_type": "Gradilla", "container_type": container.id, "color": "",
                   "tube_volume_ml": str(container.volume_ml) if container.volume_ml is not None else None,
                   "tube_diameter_mm": None, "width_mm": None, "depth_mm": None, "height_mm": None, "spacing_mm": None}
            RackTemplateVersion.objects.create(template=tpl, version=1, config=cfg)


class Migration(migrations.Migration):
    dependencies = [("samples", "0001_initial"), ("inventory", "0002_immutable_ledger")]
    operations = [migrations.RunSQL(FORWARD, REVERSE), migrations.RunPython(seed, migrations.RunPython.noop)]
