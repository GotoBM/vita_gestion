from django.conf import settings
from django.db import models
from django.utils import timezone

from comunidades.models import Comunidad
from incidencias.models import Incidencia
from mantenciones.models import Mantencion
from proveedores.models import Proveedor


class Tarea(models.Model):
    class Estado(models.TextChoices):
        PENDIENTE = 'pendiente', 'Pendiente'
        EN_PROCESO = 'en_proceso', 'En proceso'
        EN_REVISION = 'en_revision', 'En revisión'
        COMPLETADA = 'completada', 'Completada'
        CANCELADA = 'cancelada', 'Cancelada'

    class Prioridad(models.TextChoices):
        BAJA = 'baja', 'Baja'
        MEDIA = 'media', 'Media'
        ALTA = 'alta', 'Alta'
        URGENTE = 'urgente', 'Urgente'

    class Categoria(models.TextChoices):
        ADMINISTRATIVA = 'administrativa', 'Administrativa'
        LIMPIEZA = 'limpieza', 'Limpieza'
        MANTENCION = 'mantencion', 'Mantención'
        REPARACION = 'reparacion', 'Reparación'
        SEGURIDAD = 'seguridad', 'Seguridad'
        JARDINERIA = 'jardineria', 'Jardinería'
        OTRA = 'otra', 'Otra'

    class TipoResponsable(models.TextChoices):
        INTERNO = 'interno', 'Personal interno'
        EXTERNO = 'externo', 'Proveedor externo'

    ESTADOS_ABIERTOS = (Estado.PENDIENTE, Estado.EN_PROCESO, Estado.EN_REVISION)

    titulo = models.CharField('Título', max_length=150)
    comunidad = models.ForeignKey(
        Comunidad, verbose_name='Comunidad', on_delete=models.PROTECT, related_name='tareas'
    )
    descripcion = models.TextField('Descripción', blank=True)
    categoria = models.CharField('Categoría', max_length=20, choices=Categoria.choices, default=Categoria.ADMINISTRATIVA)
    prioridad = models.CharField('Prioridad', max_length=10, choices=Prioridad.choices, default=Prioridad.MEDIA)
    estado = models.CharField('Estado', max_length=12, choices=Estado.choices, default=Estado.PENDIENTE)

    tipo_responsable = models.CharField(
        'Tipo de responsable', max_length=10, choices=TipoResponsable.choices, default=TipoResponsable.INTERNO
    )
    responsable = models.ForeignKey(
        settings.AUTH_USER_MODEL, verbose_name='Responsable interno', on_delete=models.SET_NULL,
        null=True, blank=True, related_name='tareas_asignadas',
    )
    proveedor = models.ForeignKey(
        Proveedor, verbose_name='Proveedor registrado', on_delete=models.PROTECT, null=True, blank=True,
        related_name='tareas',
    )
    proveedor_externo = models.CharField(
        'Proveedor externo', max_length=150, blank=True,
        help_text='Nombre de la empresa o persona externa a cargo.',
    )

    requiere_revision = models.BooleanField(
        'Requiere revisión del administrador', default=False,
        help_text='Al terminarla pasa a "En revisión" hasta que un administrador valide el cierre.',
    )
    fecha_inicio = models.DateField('Fecha de inicio', null=True, blank=True)
    fecha_limite = models.DateField('Fecha límite', null=True, blank=True)
    completada_en = models.DateTimeField('Completada el', null=True, blank=True)
    motivo_cancelacion = models.TextField('Motivo de cancelación', blank=True)

    incidencia = models.ForeignKey(
        Incidencia, verbose_name='Incidencia de origen', on_delete=models.SET_NULL, null=True, blank=True,
        related_name='tareas',
    )
    mantencion = models.ForeignKey(
        Mantencion, verbose_name='Mantención de origen', on_delete=models.SET_NULL, null=True, blank=True,
        related_name='tareas',
    )

    creada_por = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name='tareas_creadas'
    )
    creada = models.DateTimeField(auto_now_add=True)
    actualizada = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['-creada']
        verbose_name = 'Tarea'
        verbose_name_plural = 'Tareas'
        permissions = [('validar_tarea', 'Puede validar el cierre de tareas en revisión')]

    def __str__(self):
        return f'{self.codigo} · {self.titulo}'

    @property
    def codigo(self):
        return f'OP-{self.pk:04d}' if self.pk else 'OP-nueva'

    @property
    def abierta(self):
        return self.estado in self.ESTADOS_ABIERTOS

    @property
    def atrasada(self):
        return bool(self.abierta and self.fecha_limite and self.fecha_limite < timezone.localdate())

    @property
    def responsable_nombre(self):
        if self.tipo_responsable == self.TipoResponsable.EXTERNO:
            if self.proveedor_id:
                return self.proveedor.nombre_visible
            return self.proveedor_externo or 'Proveedor sin nombre'
        if self.responsable:
            return self.responsable.get_full_name() or self.responsable.username
        return 'Sin asignar'


class ComentarioTarea(models.Model):
    tarea = models.ForeignKey(Tarea, on_delete=models.CASCADE, related_name='comentarios')
    autor = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True)
    texto = models.TextField('Comentario', max_length=2000)
    creado = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['creado']
        verbose_name = 'Comentario'
        verbose_name_plural = 'Comentarios'

    def __str__(self):
        return f'Comentario en {self.tarea.codigo}'


class HistorialTarea(models.Model):
    """Registro de cambios de una tarea (trazabilidad)."""

    tarea = models.ForeignKey(Tarea, on_delete=models.CASCADE, related_name='historial')
    usuario = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True)
    accion = models.CharField(max_length=200)
    creado = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-creado', '-id']
        verbose_name = 'Movimiento'
        verbose_name_plural = 'Historial de tareas'

    def __str__(self):
        return f'{self.tarea.codigo}: {self.accion}'
