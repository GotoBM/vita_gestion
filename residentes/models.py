from django.conf import settings
from django.db import models
from django.db.models import Q
from comunidades.models import Unidad
from django.utils import timezone

class Residente(models.Model):
    class Estado(models.TextChoices):
        ACTIVO = 'activo', 'Activo'
        INACTIVO = 'inactivo', 'Inactivo'
    nombres = models.CharField('Nombres', max_length=100)
    apellidos = models.CharField('Apellidos', max_length=100)
    correo = models.EmailField('Correo electrónico', blank=True)
    telefono = models.CharField('Teléfono', max_length=30, blank=True)
    estado = models.CharField(max_length=10, choices=Estado.choices, default=Estado.ACTIVO)
    observaciones = models.TextField('Observaciones internas', blank=True)
    usuario = models.OneToOneField(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name='residente',
        help_text='Cuenta con la que entra al portal de residentes.')
    recibe_correos = models.BooleanField(
        'Recibir comunicados por correo', default=True,
        help_text='Los comunicados urgentes llegan por correo igual.')
    creado = models.DateTimeField(auto_now_add=True)
    actualizado = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['apellidos', 'nombres']
        verbose_name = 'Residente'
        verbose_name_plural = 'Residentes'

    def __str__(self):
        return f'{self.nombres} {self.apellidos}'

    @property
    def nombre_completo(self):
        return str(self)

class RelacionUnidad(models.Model):
    class Tipo(models.TextChoices):
        PROPIETARIO = 'propietario', 'Propietario/a'
        ARRENDATARIO = 'arrendatario', 'Arrendatario/a'
        AUTORIZADO = 'ocupante_autorizado', 'Ocupante autorizado/a'
    residente = models.ForeignKey(Residente, on_delete=models.PROTECT, related_name='relaciones')
    unidad = models.ForeignKey(Unidad, on_delete=models.PROTECT, related_name='relaciones_residentes')
    tipo = models.CharField('Relación con la unidad', max_length=24, choices=Tipo.choices)
    fecha_inicio = models.DateField('Desde')
    fecha_termino = models.DateField('Hasta', null=True, blank=True)
    observaciones = models.CharField('Observaciones', max_length=250, blank=True)
    creada = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-fecha_inicio', 'residente__apellidos']
        constraints = [models.UniqueConstraint(fields=['residente','unidad','tipo'], condition=Q(fecha_termino__isnull=True), name='relacion_activa_residente_unidad_tipo')]
        verbose_name = 'Relación con unidad'
        verbose_name_plural = 'Relaciones con unidades'

    def __str__(self):
        return f'{self.residente} · {self.unidad} · {self.get_tipo_display()}'

    @property
    def vigente(self):
        hoy = timezone.localdate()

        return (
            self.fecha_inicio <= hoy
            and (
                self.fecha_termino is None
                or self.fecha_termino >= hoy
        )
    )

    @property
    def pendiente(self):
        return self.fecha_inicio > timezone.localdate()


    @property
    def finalizada(self):
        return (
            self.fecha_termino is not None
            and self.fecha_termino < timezone.localdate()
    )