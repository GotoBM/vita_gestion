from django.db import migrations, models
import django.db.models.deletion
from django.db.models import Q

class Migration(migrations.Migration):
    initial = True
    dependencies = [('comunidades','0001_initial')]
    operations = [
        migrations.CreateModel(name='Residente', fields=[
            ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
            ('nombres', models.CharField(max_length=100, verbose_name='Nombres')),
            ('apellidos', models.CharField(max_length=100, verbose_name='Apellidos')),
            ('correo', models.EmailField(blank=True, max_length=254, verbose_name='Correo electrónico')),
            ('telefono', models.CharField(blank=True, max_length=30, verbose_name='Teléfono')),
            ('estado', models.CharField(choices=[('activo','Activo'),('inactivo','Inactivo')], default='activo', max_length=10)),
            ('observaciones', models.TextField(blank=True, verbose_name='Observaciones internas')),
            ('creado', models.DateTimeField(auto_now_add=True)),
            ('actualizado', models.DateTimeField(auto_now=True)),
        ], options={'ordering':['apellidos','nombres'],'verbose_name':'Residente','verbose_name_plural':'Residentes'}),
        migrations.CreateModel(name='RelacionUnidad', fields=[
            ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
            ('tipo', models.CharField(choices=[('propietario','Propietario/a'),('arrendatario','Arrendatario/a'),('ocupante_autorizado','Ocupante autorizado/a')], max_length=24, verbose_name='Relación con la unidad')),
            ('fecha_inicio', models.DateField(verbose_name='Desde')),
            ('fecha_termino', models.DateField(blank=True, null=True, verbose_name='Hasta')),
            ('observaciones', models.CharField(blank=True, max_length=250, verbose_name='Observaciones')),
            ('creada', models.DateTimeField(auto_now_add=True)),
            ('residente', models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name='relaciones', to='residentes.residente')),
            ('unidad', models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name='relaciones_residentes', to='comunidades.unidad')),
        ], options={'ordering':['-fecha_inicio','residente__apellidos'],'verbose_name':'Relación con unidad','verbose_name_plural':'Relaciones con unidades'}),
        migrations.AddConstraint(model_name='relacionunidad', constraint=models.UniqueConstraint(condition=Q(('fecha_termino__isnull', True)), fields=('residente','unidad','tipo'), name='relacion_activa_residente_unidad_tipo')),
    ]
