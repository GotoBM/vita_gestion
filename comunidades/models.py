from django.db import models

class Comunidad(models.Model):
    class Estado(models.TextChoices):
        ACTIVA = 'activa', 'Activa'
        INACTIVA = 'inactiva', 'Inactiva'

    nombre = models.CharField('Nombre de la comunidad', max_length=150)
    tipo = models.CharField('Tipo', max_length=30, choices=[('condominio','Condominio'),('edificio','Edificio'),('conjunto','Conjunto residencial')], default='condominio')
    direccion = models.CharField('Dirección', max_length=200)
    comuna = models.CharField('Comuna', max_length=100)
    region = models.CharField('Región', max_length=100, default='Región Metropolitana')
    cantidad_unidades = models.PositiveIntegerField('Cantidad de unidades', default=0)
    cantidad_torres = models.PositiveIntegerField('Cantidad de torres', default=1)
    administrador = models.CharField('Administrador responsable', max_length=150, blank=True)
    correo_contacto = models.EmailField('Correo de contacto', blank=True)
    telefono_contacto = models.CharField('Teléfono de contacto', max_length=30, blank=True)
    fecha_inicio = models.DateField('Inicio de administración', null=True, blank=True)
    estado = models.CharField(max_length=10, choices=Estado.choices, default=Estado.ACTIVA)
    observaciones = models.TextField('Observaciones', blank=True)
    creada = models.DateTimeField(auto_now_add=True)
    actualizada = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['nombre']
        verbose_name = 'Comunidad'
        verbose_name_plural = 'Comunidades'

    def __str__(self):
        return self.nombre

class Unidad(models.Model):
    comunidad = models.ForeignKey(Comunidad, on_delete=models.CASCADE, related_name='unidades')
    identificador = models.CharField('Unidad / departamento', max_length=40)
    torre = models.CharField('Torre', max_length=60, blank=True)
    piso = models.CharField('Piso', max_length=20, blank=True)
    tipo = models.CharField('Tipo de unidad', max_length=30, choices=[('departamento','Departamento'),('casa','Casa'),('local','Local'),('estacionamiento','Estacionamiento'),('bodega','Bodega')], default='departamento')
    activa = models.BooleanField(default=True)

    class Meta:
        ordering = ['torre', 'identificador']
        constraints = [models.UniqueConstraint(fields=['comunidad','identificador','torre'], name='unidad_unica_por_comunidad_torre')]

    def __str__(self):
        return f'{self.identificador} · {self.comunidad.nombre}'
