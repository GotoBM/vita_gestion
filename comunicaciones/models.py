import uuid
from pathlib import Path

from django.conf import settings
from django.db import models
from django.utils import timezone

from comunidades.models import Comunidad, Unidad
from incidencias.models import almacenamiento_privado
from residentes.models import Residente


def ruta_adjunto(instancia, nombre_original):
    # Nombre aleatorio en disco; el original se guarda aparte para la descarga y el correo.
    return f'comunicaciones/{timezone.now():%Y/%m}/{uuid.uuid4().hex}{Path(nombre_original).suffix.lower()}'


class Comunicado(models.Model):
    class Tipo(models.TextChoices):
        GENERAL = 'general', 'Comunicado general'
        MANTENCION = 'mantencion', 'Mantención'
        URGENTE = 'urgente', 'Urgente'
        REUNION = 'reunion', 'Reunión o actividad'
        CONVIVENCIA = 'convivencia', 'Convivencia'

    class Prioridad(models.TextChoices):
        NORMAL = 'normal', 'Normal'
        IMPORTANTE = 'importante', 'Importante'
        URGENTE = 'urgente', 'Urgente'

    class Estado(models.TextChoices):
        BORRADOR = 'borrador', 'Borrador'
        PENDIENTE = 'pendiente', 'Pendiente de aprobación'
        PROGRAMADO = 'programado', 'Programado'
        PUBLICADO = 'publicado', 'Publicado'
        ARCHIVADO = 'archivado', 'Archivado'
        CANCELADO = 'cancelado', 'Cancelado'

    class Publico(models.TextChoices):
        TODOS = 'todos', 'Todos los residentes'
        PROPIETARIOS = 'propietarios', 'Solo propietarios'
        ARRENDATARIOS = 'arrendatarios', 'Arrendatarios y ocupantes'
        UNIDADES = 'unidades', 'Unidades seleccionadas'

    # Estados en que todavía se puede editar (al editar vuelve a borrador).
    ESTADOS_EDITABLES = (Estado.BORRADOR, Estado.PENDIENTE, Estado.PROGRAMADO)

    titulo = models.CharField('Título', max_length=160)
    tipo = models.CharField('Tipo', max_length=12, choices=Tipo.choices, default=Tipo.GENERAL)
    prioridad = models.CharField('Prioridad', max_length=10, choices=Prioridad.choices, default=Prioridad.NORMAL)
    comunidades = models.ManyToManyField(Comunidad, verbose_name='Comunidades', related_name='comunicados')
    publico = models.CharField('Destinatarios', max_length=14, choices=Publico.choices, default=Publico.TODOS)
    unidades = models.ManyToManyField(Unidad, verbose_name='Unidades', blank=True, related_name='comunicados')
    contenido = models.TextField('Contenido')
    publicar_en = models.DateTimeField(
        'Publicar el', null=True, blank=True, help_text='Vacío = se publica apenas se envía (o se aprueba).')
    expira = models.DateField('Visible hasta', null=True, blank=True,
                              help_text='Después de esta fecha deja de mostrarse como vigente.')
    canal_portal = models.BooleanField('Portal de residentes', default=True)
    canal_correo = models.BooleanField('Correo electrónico', default=False)
    estado = models.CharField('Estado', max_length=12, choices=Estado.choices, default=Estado.BORRADOR)
    creado_por = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, related_name='comunicados_creados')
    motivo_rechazo = models.CharField('Motivo del rechazo', max_length=300, blank=True)
    aprobado_por = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name='+')
    aprobado_en = models.DateTimeField(null=True, blank=True)
    publicado_en = models.DateTimeField(null=True, blank=True)
    creado = models.DateTimeField(auto_now_add=True)
    actualizado = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['-actualizado', '-id']
        verbose_name = 'Comunicado'
        verbose_name_plural = 'Comunicados'
        permissions = [('aprobar_comunicado', 'Puede aprobar o rechazar comunicados')]

    def __str__(self):
        return self.titulo

    @property
    def codigo(self):
        return f'COM-{self.pk:04d}'

    def lista_comunidades(self):
        # Usa el prefetch de la vista si existe.
        return list(self.comunidades.all())

    @property
    def es_masivo(self):
        """Va a más de una comunidad."""
        return len(self.lista_comunidades()) > 1

    @property
    def requiere_aprobacion(self):
        """Importantes, urgentes y masivos los revisa alguien con permiso de aprobación (RF-18)."""
        return (self.prioridad in (self.Prioridad.IMPORTANTE, self.Prioridad.URGENTE)
                or self.tipo == self.Tipo.URGENTE or self.es_masivo)

    @property
    def motivos_aprobacion(self):
        motivos = []
        if self.prioridad != self.Prioridad.NORMAL:
            motivos.append(f'prioridad {self.get_prioridad_display().lower()}')
        elif self.tipo == self.Tipo.URGENTE:
            motivos.append('tipo urgente')
        if self.es_masivo:
            motivos.append('va a varias comunidades')
        return motivos

    @property
    def editable(self):
        return self.estado in self.ESTADOS_EDITABLES

    @property
    def expirado(self):
        return bool(self.expira and self.expira < timezone.localdate())

    @property
    def fecha_referencia(self):
        """Fecha para ordenar cronológicamente: cuándo se publicó o se publicará."""
        return self.publicado_en or self.publicar_en or self.actualizado

    @property
    def canales(self):
        canales = []
        if self.canal_portal:
            canales.append('Portal')
        if self.canal_correo:
            canales.append('Correo')
        return canales

    @property
    def icono(self):
        return {
            self.Tipo.GENERAL: 'bi-megaphone', self.Tipo.MANTENCION: 'bi-tools', self.Tipo.URGENTE: 'bi-exclamation-octagon',
            self.Tipo.REUNION: 'bi-people', self.Tipo.CONVIVENCIA: 'bi-house-heart',
        }.get(self.tipo, 'bi-megaphone')


class AdjuntoComunicado(models.Model):
    comunicado = models.ForeignKey(Comunicado, on_delete=models.CASCADE, related_name='adjuntos')
    archivo = models.FileField(upload_to=ruta_adjunto, storage=almacenamiento_privado)
    nombre_original = models.CharField(max_length=200)
    tamano = models.PositiveIntegerField(default=0)
    subido_por = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True)
    creado = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['creado', 'id']
        verbose_name = 'Adjunto'
        verbose_name_plural = 'Adjuntos'

    def __str__(self):
        return self.nombre_original

    @property
    def extension(self):
        return Path(self.nombre_original).suffix.lower().lstrip('.')

    @property
    def previsualizable(self):
        return self.extension in ('pdf', 'jpg', 'jpeg', 'png')

    @property
    def icono(self):
        return {
            'pdf': 'bi-file-earmark-pdf', 'docx': 'bi-file-earmark-word', 'xlsx': 'bi-file-earmark-excel',
        }.get(self.extension, 'bi-file-earmark-image')


class EnvioComunicado(models.Model):
    """Un envío por correo a un residente. Guarda una copia del nombre y correo usados,
    para que el registro no cambie si después se edita la ficha del residente."""

    class Estado(models.TextChoices):
        PENDIENTE = 'pendiente', 'Pendiente'
        ENVIADO = 'enviado', 'Enviado'
        ERROR = 'error', 'Error'
        SIN_CORREO = 'sin_correo', 'Sin correo registrado'
        OMITIDO = 'omitido', 'No desea correos'

    comunicado = models.ForeignKey(Comunicado, on_delete=models.CASCADE, related_name='envios')
    residente = models.ForeignKey(Residente, on_delete=models.SET_NULL, null=True, related_name='comunicados_recibidos')
    comunidad = models.ForeignKey(Comunidad, on_delete=models.SET_NULL, null=True, related_name='+')
    nombre = models.CharField(max_length=210)
    correo = models.EmailField(blank=True)
    unidades = models.CharField(max_length=250, blank=True)
    canal = models.CharField(max_length=10, default='correo')
    estado = models.CharField(max_length=12, choices=Estado.choices, default=Estado.PENDIENTE)
    error = models.CharField(max_length=300, blank=True)
    intentos = models.PositiveSmallIntegerField(default=0)
    enviado_en = models.DateTimeField(null=True, blank=True)
    creado = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['nombre', 'id']
        verbose_name = 'Envío'
        verbose_name_plural = 'Envíos'

    def __str__(self):
        return f'{self.comunicado.codigo} → {self.nombre}'


class HistorialComunicado(models.Model):
    comunicado = models.ForeignKey(Comunicado, on_delete=models.CASCADE, related_name='historial')
    usuario = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True)
    accion = models.CharField(max_length=250)
    creado = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-creado', '-id']
        verbose_name = 'Movimiento'
        verbose_name_plural = 'Historial de comunicados'

    def __str__(self):
        return f'{self.comunicado.codigo}: {self.accion}'
