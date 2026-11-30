# Generated manually for Vita Gestión Sprint 2.
from django.db import migrations, models
import django.db.models.deletion

class Migration(migrations.Migration):
    initial = True
    dependencies = []
    operations = [
        migrations.CreateModel(
            name='Comunidad',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('nombre', models.CharField(max_length=150, verbose_name='Nombre de la comunidad')),
                ('tipo', models.CharField(choices=[('condominio', 'Condominio'), ('edificio', 'Edificio'), ('conjunto', 'Conjunto residencial')], default='condominio', max_length=30, verbose_name='Tipo')),
                ('direccion', models.CharField(max_length=200, verbose_name='Dirección')),
                ('comuna', models.CharField(max_length=100, verbose_name='Comuna')),
                ('region', models.CharField(default='Región Metropolitana', max_length=100, verbose_name='Región')),
                ('cantidad_unidades', models.PositiveIntegerField(default=0, verbose_name='Cantidad de unidades')),
                ('cantidad_torres', models.PositiveIntegerField(default=1, verbose_name='Cantidad de torres')),
                ('administrador', models.CharField(blank=True, max_length=150, verbose_name='Administrador responsable')),
                ('correo_contacto', models.EmailField(blank=True, max_length=254, verbose_name='Correo de contacto')),
                ('telefono_contacto', models.CharField(blank=True, max_length=30, verbose_name='Teléfono de contacto')),
                ('fecha_inicio', models.DateField(blank=True, null=True, verbose_name='Inicio de administración')),
                ('estado', models.CharField(choices=[('activa', 'Activa'), ('inactiva', 'Inactiva')], default='activa', max_length=10)),
                ('observaciones', models.TextField(blank=True, verbose_name='Observaciones')),
                ('creada', models.DateTimeField(auto_now_add=True)),
                ('actualizada', models.DateTimeField(auto_now=True)),
            ],
            options={'verbose_name': 'Comunidad', 'verbose_name_plural': 'Comunidades', 'ordering': ['nombre']},
        ),
        migrations.CreateModel(
            name='Unidad',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('identificador', models.CharField(max_length=40, verbose_name='Unidad / departamento')),
                ('torre', models.CharField(blank=True, max_length=60, verbose_name='Torre')),
                ('piso', models.CharField(blank=True, max_length=20, verbose_name='Piso')),
                ('tipo', models.CharField(choices=[('departamento', 'Departamento'), ('casa', 'Casa'), ('local', 'Local'), ('estacionamiento', 'Estacionamiento'), ('bodega', 'Bodega')], default='departamento', max_length=30, verbose_name='Tipo de unidad')),
                ('activa', models.BooleanField(default=True)),
                ('comunidad', models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name='unidades', to='comunidades.comunidad')),
            ],
            options={'ordering': ['torre', 'identificador']},
        ),
        migrations.AddConstraint(
            model_name='unidad',
            constraint=models.UniqueConstraint(fields=('comunidad', 'identificador', 'torre'), name='unidad_unica_por_comunidad_torre'),
        ),
    ]
