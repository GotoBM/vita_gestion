from django.db import migrations

# (nombre, tipo, es_gasto_comun, restringida)
CATEGORIAS = [
    ('Gastos comunes', 'ingreso', True, False),
    ('Fondo de reserva', 'ingreso', False, False),
    ('Multas e intereses', 'ingreso', False, False),
    ('Arriendo de espacios comunes', 'ingreso', False, False),
    ('Otros ingresos', 'ingreso', False, False),
    ('Remuneraciones', 'egreso', False, True),
    ('Servicios básicos', 'egreso', False, False),
    ('Mantención y reparaciones', 'egreso', False, False),
    ('Aseo y jardines', 'egreso', False, False),
    ('Seguridad', 'egreso', False, False),
    ('Administración', 'egreso', False, False),
    ('Seguros', 'egreso', False, False),
    ('Otros egresos', 'egreso', False, False),
]


def crear(apps, schema_editor):
    Categoria = apps.get_model('finanzas', 'CategoriaFinanciera')
    for orden, (nombre, tipo, gasto_comun, restringida) in enumerate(CATEGORIAS, start=1):
        Categoria.objects.get_or_create(nombre=nombre, tipo=tipo, defaults={
            'es_gasto_comun': gasto_comun, 'restringida': restringida, 'orden': orden * 10})


def quitar(apps, schema_editor):
    apps.get_model('finanzas', 'CategoriaFinanciera').objects.filter(
        nombre__in=[c[0] for c in CATEGORIAS], movimientos__isnull=True, presupuestos__isnull=True).delete()


class Migration(migrations.Migration):
    dependencies = [('finanzas', '0001_initial')]
    operations = [migrations.RunPython(crear, quitar)]
