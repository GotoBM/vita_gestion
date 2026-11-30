import uuid
from pathlib import Path

from django.conf import settings
from django.core.files.storage import FileSystemStorage
from django.db import models
from django.utils import timezone

from comunidades.models import Comunidad, Unidad
from residentes.models import Residente

# Las fotografías se guardan fuera de /static y /media: no tienen URL pública
# y solo se entregan a usuarios con sesión mediante la vista `incidencias:foto`.
def almacenamiento_privado():
    # Función (no instancia) para que la migración no guarde la ruta absoluta de este equipo.
    return FileSystemStorage(location=settings.PRIVATE_MEDIA_ROOT, base_url=None)


def ruta_foto(instancia, nombre_original):
    extension = Path(nombre_original).suffix.lower()
    # Nombre aleatorio: evita exponer el nombre original (puede tener datos personales)
    return f'incidencias/{timezone.now():%Y/%m}/{uuid.uuid4().hex}{extension}'


class Incidencia(models.Model):
    class Estado(models.TextChoices):
        REPORTADA = 'reportada', 'Reportada'
        EN_EVALUACION = 'en_evaluacion', 'En evaluación'
        ASIGNADA = 'asignada', 'Asignada'
        EN_RESOLUCION = 'en_resolucion', 'En resolución'
        RESUELTA = 'resuelta', 'Resuelta'
        CERRADA = 'cerrada', 'Cerrada'
        NO_PROCEDE = 'no_procede', 'No procede'

    class Prioridad(models.TextChoices):
        BAJA = 'baja', 'Baja'
        MEDIA = 'media', 'Media'
        ALTA = 'alta', 'Alta'
        URGENTE = 'urgente', 'Urgente'

    class Categoria(models.TextChoices):
        AGUA = 'agua', 'Agua'
        ELECTRICIDAD = 'electricidad', 'Electricidad'
        INFRAESTRUCTURA = 'infraestructura', 'Infraestructura'
        SEGURIDAD = 'seguridad', 'Seguridad'
        ASEO = 'aseo', 'Aseo'
        OTRA = 'otra', 'Otra'

    class Origen(models.TextChoices):
        RESIDENTE = 'residente', 'Residente'
        ADMINISTRACION = 'administracion', 'Administración'
        PERSONAL = 'personal', 'Personal autorizado'

    ESTADOS_ABIERTOS = (Estado.REPORTADA, Estado.EN_EVALUACION, Estado.ASIGNADA, Estado.EN_RESOLUCION)

    titulo = models.CharField('Título', max_length=150)
    comunidad = models.ForeignKey(Comunidad, verbose_name='Comunidad', on_delete=models.PROTECT, related_name='incidencias')
    unidad = models.ForeignKey(
        Unidad, verbose_name='Unidad relacionada', on_delete=models.SET_NULL, null=True, blank=True,
        related_name='incidencias',
    )
    ubicacion = models.CharField('Ubicación', max_length=150, help_text='Ej.: Torre B, piso 3, pasillo norte.')
    categoria = models.CharField('Categoría', max_length=20, choices=Categoria.choices)
    prioridad = models.CharField('Prioridad', max_length=10, choices=Prioridad.choices, default=Prioridad.MEDIA)
    estado = models.CharField('Estado', max_length=15, choices=Estado.choices, default=Estado.REPORTADA)
    descripcion = models.TextField('Descripción')
    fecha_reporte = models.DateTimeField('Fecha y hora del reporte', default=timezone.now)

    origen = models.CharField('Reportado por', max_length=15, choices=Origen.choices, default=Origen.ADMINISTRACION)
    residente = models.ForeignKey(
        Residente, verbose_name='Residente que reporta', on_delete=models.SET_NULL, null=True, blank=True,
        related_name='incidencias',
    )
    reportante_nombre = models.CharField('Nombre de quien reporta', max_length=150, blank=True)

    responsable = models.ForeignKey(
        settings.AUTH_USER_MODEL, verbose_name='Responsable', on_delete=models.SET_NULL, null=True, blank=True,
        related_name='incidencias_asignadas',
    )
    justificacion = models.TextField('Justificación de "no procede"', blank=True)
    resuelta_en = models.DateTimeField(null=True, blank=True)
    cerrada_en = models.DateTimeField(null=True, blank=True)

    registrada_por = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name='incidencias_registradas'
    )
    creada = models.DateTimeField(auto_now_add=True)
    actualizada = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['-fecha_reporte', '-id']
        verbose_name = 'Incidencia'
        verbose_name_plural = 'Incidencias'

    def __str__(self):
        return f'{self.codigo} · {self.titulo}'

    @property
    def codigo(self):
        return f'IN-{self.pk:04d}' if self.pk else 'IN-nueva'

    @property
    def abierta(self):
        return self.estado in self.ESTADOS_ABIERTOS

    @property
    def reportante(self):
        if self.residente:
            return self.residente.nombre_completo
        return self.reportante_nombre or self.get_origen_display()

    @property
    def responsable_nombre(self):
        if self.responsable:
            return self.responsable.get_full_name() or self.responsable.username
        return 'Sin asignar'


class FotoIncidencia(models.Model):
    class Tipo(models.TextChoices):
        ANTES = 'antes', 'Antes'
        DESPUES = 'despues', 'Después'
        EVIDENCIA = 'evidencia', 'Evidencia'

    incidencia = models.ForeignKey(Incidencia, on_delete=models.CASCADE, related_name='fotos')
    archivo = models.FileField(upload_to=ruta_foto, storage=almacenamiento_privado)
    tipo = models.CharField(max_length=10, choices=Tipo.choices, default=Tipo.EVIDENCIA)
    descripcion = models.CharField('Descripción', max_length=200, blank=True)
    subida_por = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True)
    creada = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['creada']
        verbose_name = 'Fotografía'
        verbose_name_plural = 'Fotografías'

    def __str__(self):
        return f'Foto {self.get_tipo_display()} · {self.incidencia.codigo}'


class ComentarioIncidencia(models.Model):
    incidencia = models.ForeignKey(Incidencia, on_delete=models.CASCADE, related_name='comentarios')
    autor = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True)
    texto = models.TextField('Comentario', max_length=2000)
    creado = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['creado']
        verbose_name = 'Comentario'
        verbose_name_plural = 'Comentarios'


class HistorialIncidencia(models.Model):
    incidencia = models.ForeignKey(Incidencia, on_delete=models.CASCADE, related_name='historial')
    usuario = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True)
    accion = models.CharField(max_length=200)
    creado = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-creado', '-id']
        verbose_name = 'Movimiento'
        verbose_name_plural = 'Historial de incidencias'

    def __str__(self):
        return f'{self.incidencia.codigo}: {self.accion}'
