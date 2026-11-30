from django.db import migrations

CATEGORIAS = [
    'Ascensores', 'Seguridad y vigilancia', 'Electricidad', 'Gasfitería', 'Climatización', 'Aseo',
    'Jardinería', 'Pintura', 'Construcción y reparaciones', 'Control de plagas', 'Extintores', 'Otros servicios',
]


def crear(apps, schema_editor):
    Categoria = apps.get_model('proveedores', 'CategoriaProveedor')
    for nombre in CATEGORIAS:
        Categoria.objects.get_or_create(nombre=nombre)


def quitar(apps, schema_editor):
    apps.get_model('proveedores', 'CategoriaProveedor').objects.filter(
        nombre__in=CATEGORIAS, proveedores__isnull=True).delete()


class Migration(migrations.Migration):
    dependencies = [('proveedores', '0001_initial')]
    operations = [migrations.RunPython(crear, quitar)]
